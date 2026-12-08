FROM python:3.13-slim

# Install FFmpeg and crisp fonts for storyboard animatic rendering & multi-scene stitching
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ ./backend/
COPY frontend/ ./frontend/

RUN mkdir -p /app/data/media /app/data/projects

ENV PORT=8080
ENV STUDIO_MODE=vertex
ENV GCP_LOCATION=us-central1

EXPOSE 8080

CMD ["sh", "-c", "uvicorn backend.main:app --host 0.0.0.0 --port ${PORT}"]
