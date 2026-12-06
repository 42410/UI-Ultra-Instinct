FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg espeak-ng fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt /app/engine-requirements.txt
COPY backend/requirements.txt /app/backend-requirements.txt
RUN pip install --no-cache-dir -r /app/engine-requirements.txt -r /app/backend-requirements.txt
COPY toonvid.py /app/toonvid.py
COPY backend /app/backend
WORKDIR /app/backend
ENV TOONVID_ENGINE_PATH=/app/toonvid.py
ENV TOONVID_DATA_DIR=/data
EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
