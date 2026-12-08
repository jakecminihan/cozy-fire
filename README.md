# 🔥 cozy-fire

A Docker container that broadcasts an endless crackling fireplace (video + audio)
over your local network: either a procedurally generated one (flames, sparks and
crackles made live, so it never repeats) or a looping video of your own.

## Run

```bash
docker compose up -d --build
```

Then, from any device on your LAN:

| How                     | Where                                         |
|-------------------------|-----------------------------------------------|
| Browser / phone / TV    | `http://<host-ip>:8766/` (click to unmute, **F** = fullscreen) |
| VLC, mpv, Kodi, etc.    | `http://<host-ip>:8766/hls/fire.m3u8`         |

## Stream your own video

Put a video (`.mp4`, `.mkv`, `.webm`, `.mov`, `.m4v`, `.avi`) in `videos/` and restart:

```bash
docker compose up -d --force-recreate
```

It loops forever as the stream. h264, HEVC, VP9 and AV1 (what YouTube serves,
4K included) are passed straight through: full quality, almost no CPU. Other
codecs are re-encoded to h264 at `VIDEO_BITRATE`. If the folder holds several
videos, the first alphabetically is used unless you set `VIDEO_FILE`. With the
folder empty you get the generated fire.

Heads-up: Chrome, Edge, Firefox and VLC play VP9/AV1 fine; Safari, iPhones and
Apple TVs only play AV1 on recent hardware, and VP9 patchily.

## Background music

Put songs (`.mp3`, `.m4a`, `.aac`, `.ogg`, `.opus`, `.flac`, `.wav`) in `music/` and restart.
They play shuffled, on a loop, as if from a record player in the next room:
muffled, with a bit of room echo and a faint vinyl crackle. New songs added
while it's running are picked up at the next shuffle.

- In the browser it starts with the fire when you click. The faint buttons in
  the bottom-right corner pause/resume it and open the **room sound panel**:
  presets (Next room, Same room, Downstairs, Big hall, Old radio, Clean) and
  live sliders for volume, muffle (walls between you and the speaker), tinny
  (small speaker), room size, echo, vinyl crackle and record wobble. Your
  settings are remembered per browser.
- The effects run in the browser on a clean copy of the music, so changes are
  instant. iPhones/iPads get the pre-baked "next room" version, without the panel.
- For VLC, the pre-baked version is at `http://<host-ip>:8766/music/music.m3u8`.
  To hear it alongside the fire:
  `vlc http://<host-ip>:8766/hls/fire.m3u8 --input-slave=http://<host-ip>:8766/music/music.m3u8`

With `music/` empty there's no music and no button.

## Settings (environment variables)

| Var             | Default    |
|-----------------|------------|
| `RESOLUTION`    | `1280x720` |
| `FPS`           | `24`       |
| `VIDEO_BITRATE` | `2500k`    |
| `PORT`          | `8766`     |
| `VIDEO_FILE`    | first file in `videos/` |
| `MUSIC_VOLUME`  | `0.8` (music level) |
| `MUSIC_MUFFLE`  | `3200` (Hz; lower = further away) |
| `MUSIC_ROOM`    | `0.35` (room echo, 0 = none) |
| `MUSIC_CRACKLE` | `0.5` (vinyl crackle, 0 = none) |

The `MUSIC_*` settings shape the pre-baked VLC music and are the room panel's
starting point (and what its reset button returns to).

Uses roughly one CPU core at the defaults (x264 encode + the fire simulation).

## Files

- `fire.py` – the fire renderer (heat-diffusion flames, glowing logs, coals, sparks)
- `run.py` – pipes frames + synthesized crackle audio into ffmpeg → HLS, streams the background music, and serves the web player
- `www/index.html` – the full-screen player (hls.js is bundled at build time, so viewers don't need internet)
