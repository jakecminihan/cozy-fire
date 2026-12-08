"""Cozy fire broadcaster: renders the fire, encodes it to HLS with ffmpeg,
and serves a little web player on the LAN."""
import http.server
import os
import shutil
import socketserver
import subprocess
import sys
import threading
import time

import glob
import json
import random

import fire

PORT = int(os.environ.get("PORT", "8766"))
FPS = int(os.environ.get("FPS", "24"))
SIZE = os.environ.get("RESOLUTION", "1280x720")
VBITRATE = os.environ.get("VIDEO_BITRATE", "2500k")
VIDEO_DIR = os.environ.get("VIDEO_DIR", "/video")
VIDEO_FILE = os.environ.get("VIDEO_FILE", "")  # optional; else first video in VIDEO_DIR
MUSIC_DIR = os.environ.get("MUSIC_DIR", "/music")
MUSIC_VOLUME = float(os.environ.get("MUSIC_VOLUME", "0.8"))
MUSIC_MUFFLE = int(os.environ.get("MUSIC_MUFFLE", "3200"))       # Hz; lower = further away
MUSIC_ROOM = float(os.environ.get("MUSIC_ROOM", "0.35"))         # reverb amount 0..1
MUSIC_CRACKLE = float(os.environ.get("MUSIC_CRACKLE", "0.5"))    # 0 = off
MUSIC_EXTS = ("mp3", "m4a", "aac", "ogg", "opus", "flac", "wav")
HLS_DIR = "/tmp/hls"
MUSIC_HLS = "/tmp/hls-music"
WWW = os.path.join(os.path.dirname(os.path.abspath(__file__)), "www")

# Crackling fire audio, built entirely from ffmpeg generators:
#  * a low brown-noise "roar" whose level breathes slowly
#  * frequent small ticks plus rarer big pops (decaying noise bursts)
#  * a faint hiss for the sizzle of sap
ROAR = ("anoisesrc=color=brown:amplitude=0.6:r=44100,lowpass=f=350,"
        "volume='if(isnan(t),0.55,0.55+0.25*sin(2*PI*t/7)*sin(2*PI*t/11.3))':eval=frame")
CRACKLE = ("aevalsrc=exprs="
           "'st(1,if(lt(random(0),0.00022),0.15+0.85*pow(random(3),3),ld(1)*0.9965));"
           "st(4,if(lt(random(5),0.000012),1,ld(4)*0.9993));"
           "(random(2)*2-1)*(ld(1)*0.9+ld(4)*1.2)':s=44100,"
           "highpass=f=500,lowpass=f=7000")
HISS = "anoisesrc=color=pink:amplitude=0.02:r=44100,highpass=f=2500"


def ffmpeg_cmd():
    return [
        "ffmpeg", "-hide_banner", "-loglevel", "warning",
        "-thread_queue_size", "64", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{fire.W}x{fire.H}",
        "-framerate", str(FPS), "-i", "pipe:0",
        "-re", "-f", "lavfi", "-i", ROAR,
        "-re", "-f", "lavfi", "-i", CRACKLE,
        "-re", "-f", "lavfi", "-i", HISS,
        "-filter_complex",
        f"[0:v]scale={SIZE.replace('x', ':')}:flags=bicubic,"
        "gblur=sigma=1.2,format=yuv420p[v];"
        "[1:a][2:a][3:a]amix=inputs=3:normalize=0,"
        "alimiter=limit=0.9,aformat=channel_layouts=stereo[a]",
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "veryfast", "-tune", "film",
        "-b:v", VBITRATE, "-maxrate", VBITRATE, "-bufsize", "5000k",
        "-g", str(FPS * 2), "-keyint_min", str(FPS * 2), "-sc_threshold", "0",
        "-c:a", "aac", "-b:a", "128k",
        "-f", "hls", "-hls_time", "2", "-hls_list_size", "6",
        "-hls_flags", "delete_segments+omit_endlist+temp_file",
        os.path.join(HLS_DIR, "fire.m3u8"),
    ]


def find_video():
    if VIDEO_FILE:
        p = VIDEO_FILE if os.path.isabs(VIDEO_FILE) else os.path.join(VIDEO_DIR, VIDEO_FILE)
        return p if os.path.isfile(p) else None
    files = [f for ext in ("mp4", "mkv", "webm", "mov", "m4v", "avi")
             for f in glob.glob(os.path.join(VIDEO_DIR, f"*.{ext}"))]
    return sorted(files)[0] if files else None


def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name",
         "-of", "json", path], capture_output=True, text=True, check=True).stdout
    codecs = {}
    for st in json.loads(out).get("streams", []):
        codecs.setdefault(st["codec_type"], st["codec_name"])
    return codecs.get("video"), codecs.get("audio")


def file_cmd(path):
    """Loop a video file forever as a live HLS stream.

    Codecs a browser/VLC can play from HLS (h264, hevc, vp9, av1 - i.e. what
    YouTube serves, including 4K) are passed through untouched, so full quality
    costs ~no CPU. Anything else is re-encoded to h264 at VIDEO_BITRATE.
    """
    vcodec, acodec = probe(path)
    print(f"📼 streaming {os.path.basename(path)} (video={vcodec}, audio={acodec})", flush=True)
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "warning",
           "-stream_loop", "-1", "-re", "-i", path, "-map", "0:v:0"]
    if acodec:
        cmd += ["-map", "0:a:0"]
    if vcodec in ("h264", "hevc", "vp9", "av1"):
        cmd += ["-c:v", "copy"]
        if vcodec == "hevc":
            cmd += ["-tag:v", "hvc1"]  # Safari/Apple TV want this tag
    else:
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-b:v", VBITRATE,
                "-pix_fmt", "yuv420p", "-force_key_frames", "expr:gte(t,n_forced*2)"]
    if acodec:
        cmd += ["-c:a", "copy"] if acodec == "aac" else ["-c:a", "aac", "-b:a", "192k", "-ac", "2"]
    return cmd + [
        "-f", "hls", "-hls_time", "4", "-hls_list_size", "6",
        "-hls_segment_type", "fmp4", "-hls_fmp4_init_filename", "init.mp4",
        "-hls_flags", "delete_segments+omit_endlist+temp_file",
        os.path.join(HLS_DIR, "fire.m3u8"),
    ]


def reset_hls():
    shutil.rmtree(HLS_DIR, ignore_errors=True)
    os.makedirs(HLS_DIR)


def broadcast_forever():
    video = find_video()
    if video:
        while True:
            reset_hls()
            subprocess.run(file_cmd(video))
            print("stream stopped, restarting in 2s…", file=sys.stderr, flush=True)
            time.sleep(2)
    while True:
        reset_hls()
        fp = fire.Fireplace()
        proc = subprocess.Popen(ffmpeg_cmd(), stdin=subprocess.PIPE)
        print("🔥 fire lit", flush=True)
        try:
            while True:
                proc.stdin.write(fp.frame())  # blocks: ffmpeg's -re paces us
        except (BrokenPipeError, OSError):
            pass
        proc.kill()
        proc.wait()
        print("fire went out, relighting in 2s…", file=sys.stderr, flush=True)
        time.sleep(2)


# ---------------------------------------------------------------- music ----
# A separate audio-only live stream (/music/music.m3u8) of the tracks in
# MUSIC_DIR, shuffled, made to sound like a record playing in the next room:
# bass and treble rolled off, a short synthetic room reverb, and a faint
# vinyl crackle. Kept apart from the fire stream so the web player can
# pause it on its own.

SR, CH = 44100, 2
GAP = b"\0" * int(SR * CH * 2 * 1.5)  # 1.5s of silence between tracks

# room: a cluster of early reflections fading out over ~170ms
ROOM_DELAYS = [19, 37, 53, 79, 113, 167]
ROOM_DECAYS = [0.32, 0.28, 0.24, 0.18, 0.13, 0.08]
# vinyl: faint hiss plus short, soft pops and the odd bigger one
VINYL = ("aevalsrc=exprs="
         "'st(1,if(lt(random(0),0.00009),0.25+0.75*pow(random(3),3),ld(1)*0.92));"
         "(random(2)*2-1)*(0.02+ld(1))'"
         f":s={SR},bandpass=f=2400:width_type=q:w=0.6")


def music_tracks():
    return [f for ext in MUSIC_EXTS for f in glob.glob(os.path.join(MUSIC_DIR, f"*.{ext}"))]


def music_cmd():
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "warning",
           "-thread_queue_size", "64",
           "-re", "-f", "s16le", "-ar", str(SR), "-ac", str(CH), "-i", "pipe:0"]
    # [dry] is the untouched music for the web player, which applies the room
    # effects itself (live-adjustable); the rest builds the pre-baked version.
    chain = ("[0:a]asplit=2[raw][dry];"
             f"[raw]highpass=f=120,lowpass=f={MUSIC_MUFFLE},"
             f"volume={MUSIC_VOLUME}[m];")
    if MUSIC_CRACKLE > 0:
        cmd += ["-re", "-f", "lavfi", "-i", VINYL]
        chain += (f"[1:a]aformat=channel_layouts=stereo,volume={MUSIC_CRACKLE * 0.12}[c];"
                  "[m][c]amix=inputs=2:normalize=0[m];")
    scale = MUSIC_ROOM / 0.35
    decays = "|".join(f"{min(d * scale, 0.95):.3f}" for d in ROOM_DECAYS)
    if MUSIC_ROOM > 0:
        chain += ("[m]aecho=in_gain=0.8:out_gain=0.6:"
                  f"delays={'|'.join(map(str, ROOM_DELAYS))}:decays={decays}[m];")
    chain += "[m]alimiter=limit=0.9,aformat=channel_layouts=stereo[a]"
    hls = ["-c:a", "aac", "-b:a", "128k",
           "-f", "hls", "-hls_time", "4", "-hls_list_size", "6",
           "-hls_flags", "delete_segments+omit_endlist+temp_file"]
    return cmd + [
        "-filter_complex", chain,
        "-map", "[a]", *hls, os.path.join(MUSIC_HLS, "music.m3u8"),   # effects baked in (VLC)
        "-map", "[dry]", *hls, os.path.join(MUSIC_HLS, "dry.m3u8"),   # clean (web player)
    ]


def music_forever():
    """Decode tracks one by one to raw PCM and feed them into one long-running
    encoder, so the stream never restarts between songs."""
    while True:
        shutil.rmtree(MUSIC_HLS, ignore_errors=True)
        os.makedirs(MUSIC_HLS)
        enc = subprocess.Popen(music_cmd(), stdin=subprocess.PIPE)
        try:
            while True:
                tracks = music_tracks()
                if not tracks:
                    enc.stdin.write(GAP)  # folder emptied: keep the stream alive quietly
                    continue
                random.shuffle(tracks)
                for t in tracks:
                    print(f"🎵 {os.path.basename(t)}", flush=True)
                    dec = subprocess.Popen(
                        ["ffmpeg", "-v", "error", "-i", t, "-vn", "-f", "s16le",
                         "-ar", str(SR), "-ac", str(CH), "pipe:1"],
                        stdout=subprocess.PIPE)
                    shutil.copyfileobj(dec.stdout, enc.stdin, 1 << 16)
                    dec.wait()
                    enc.stdin.write(GAP)
        except (BrokenPipeError, OSError):
            pass
        enc.kill()
        enc.wait()
        print("music stopped, restarting in 2s…", file=sys.stderr, flush=True)
        time.sleep(2)


class Handler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path.split("?", 1)[0] == "/config.json":
            body = json.dumps({"music": {
                "volume": MUSIC_VOLUME, "muffle": MUSIC_MUFFLE,
                "room": MUSIC_ROOM, "crackle": MUSIC_CRACKLE}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def translate_path(self, path):
        p = path.split("?", 1)[0]
        if p.startswith("/hls/"):
            return os.path.join(HLS_DIR, os.path.basename(p))
        if p.startswith("/music/"):
            return os.path.join(MUSIC_HLS, os.path.basename(p))
        return super().translate_path(path)

    def end_headers(self):
        if self.path.split("?")[0].endswith(".m3u8"):
            self.send_header("Cache-Control", "no-cache")
        self.send_header("Access-Control-Allow-Origin", "*")
        super().end_headers()

    def log_message(self, *args):
        pass


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


if __name__ == "__main__":
    threading.Thread(target=broadcast_forever, daemon=True).start()
    if music_tracks():
        threading.Thread(target=music_forever, daemon=True).start()
    handler = lambda *a, **kw: Handler(*a, directory=WWW, **kw)
    print(f"Serving on http://0.0.0.0:{PORT}  (stream: /hls/fire.m3u8"
          f"{', music: /music/music.m3u8' if music_tracks() else ''})", flush=True)
    Server(("0.0.0.0", PORT), handler).serve_forever()
