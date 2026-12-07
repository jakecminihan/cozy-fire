# 🔥 cozy-fire

A Docker container that broadcasts an endless, procedurally generated crackling
fireplace (video + audio) over your local network. Nothing is a loop: the
flames, sparks and crackles are generated live, so it never repeats.

## Run

```bash
docker compose up -d --build
```

Then, from any device on your LAN:

| How                     | Where                                         |
|-------------------------|-----------------------------------------------|
| Browser / phone / TV    | `http://<host-ip>:8080/` (click to unmute, **F** = fullscreen) |
| VLC, mpv, Kodi, etc.    | `http://<host-ip>:8080/hls/fire.m3u8`         |

## Settings (environment variables)

| Var             | Default    |
|-----------------|------------|
| `RESOLUTION`    | `1280x720` |
| `FPS`           | `24`       |
| `VIDEO_BITRATE` | `2500k`    |
| `PORT`          | `8080`     |

Uses roughly one CPU core at the defaults (x264 encode + the fire simulation).

## Files

- `fire.py` – the fire renderer (heat-diffusion flames, glowing logs, coals, sparks)
- `run.py` – pipes frames + synthesized crackle audio into ffmpeg → HLS, and serves the web player
- `www/index.html` – the full-screen player (hls.js is bundled at build time, so viewers don't need internet)
