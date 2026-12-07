# 🔥 cozy-fire

A Docker container that broadcasts an endless crackling fireplace (video + audio)
over your local network: either a procedurally generated one, or a video of your own. Nothing is a loop: the
flames, sparks and crackles are generated live, so it never repeats.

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

## Settings (environment variables)

| Var             | Default    |
|-----------------|------------|
| `RESOLUTION`    | `1280x720` |
| `FPS`           | `24`       |
| `VIDEO_BITRATE` | `2500k`    |
| `PORT`          | `8766`     |
| `VIDEO_FILE`    | first file in `videos/` |

Uses roughly one CPU core at the defaults (x264 encode + the fire simulation).

## Files

- `fire.py` – the fire renderer (heat-diffusion flames, glowing logs, coals, sparks)
- `run.py` – pipes frames + synthesized crackle audio into ffmpeg → HLS, and serves the web player
- `www/index.html` – the full-screen player (hls.js is bundled at build time, so viewers don't need internet)
