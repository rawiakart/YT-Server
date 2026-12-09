FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY maqami_audio_server.py .
ENV PORT=8787
CMD ["sh","-c","gunicorn -b 0.0.0.0:${PORT} -w 2 --threads 8 --timeout 900 maqami_audio_server:app"]
