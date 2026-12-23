# Portable production Dockerfile for Agri AI Knowledge Engine API (FastAPI + Docling)
# Compatible with Railway, Render, Fly.io, and Google Cloud Run.
# Recommend at least 2-4 GB RAM for PDF parsing/OCR with Docling + RapidOCR.

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000 \
    HOST=0.0.0.0 \
    APP_ENV=production \
    DEBUG=false

# System libraries needed by OpenCV / RapidOCR / Docling PDF rendering
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt requirements-docling.txt ./

# Install CPU-only PyTorch first to keep the container image lean (avoids multi-GB CUDA wheels)
RUN pip install --upgrade pip \
    && pip install --index-url https://download.pytorch.org/whl/cpu torch torchvision \
    && pip install -r requirements.txt -r requirements-docling.txt

COPY app ./app

RUN useradd --create-home --shell /usr/sbin/nologin appuser \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# Single worker keeps in-process Docling BackgroundTasks deterministic and avoids duplicate PyTorch memory
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
