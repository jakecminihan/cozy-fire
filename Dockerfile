FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg \
 && rm -rf /var/lib/apt/lists/* \
 && pip install --no-cache-dir numpy

WORKDIR /app
# vendor hls.js so the player works without internet on the viewing device
RUN mkdir www && python -c "import urllib.request,tarfile,io; \
t=tarfile.open(fileobj=io.BytesIO(urllib.request.urlopen('https://registry.npmjs.org/hls.js/-/hls.js-1.5.17.tgz').read())); \
open('www/hls.min.js','wb').write(t.extractfile('package/dist/hls.min.js').read())"
COPY fire.py run.py ./
COPY www/index.html www/

ENV PORT=8766 FPS=24 RESOLUTION=1280x720 VIDEO_BITRATE=2500k PYTHONUNBUFFERED=1
EXPOSE 8766
CMD ["python", "run.py"]
