FROM node:22-bookworm-slim AS frontend
WORKDIR /build
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/opt/venv/bin:$PATH"
RUN python -m venv /opt/venv
COPY backend/requirements.txt /tmp/requirements.txt
RUN /opt/venv/bin/python -m pip install --no-cache-dir -r /tmp/requirements.txt \
    && rm -f /tmp/requirements.txt
ARG INSTALL_TTS=true
ARG PIPER_TTS_VERSION=1.8.0
ARG INSTALL_OCR=true
RUN if [ "$INSTALL_OCR" = "true" ]; then \
        apt-get update \
        && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-vie tesseract-ocr-eng tesseract-ocr-osd \
        && rm -rf /var/lib/apt/lists/*; \
    fi
COPY scripts/download_tts_model.py /tmp/download_tts_model.py
RUN if [ "$INSTALL_TTS" = "true" ]; then \
        /opt/venv/bin/python -m pip install --no-cache-dir "piper-tts==${PIPER_TTS_VERSION}" \
        && /opt/venv/bin/python /tmp/download_tts_model.py --dest /opt/piper-voices \
        && /opt/venv/bin/python -c "from piper.voice import PiperVoice; print('Piper TTS ready')"; \
    fi \
    && rm -f /tmp/download_tts_model.py
RUN useradd --uid 10001 --create-home app && mkdir -p /var/lib/library && chown app:app /var/lib/library
WORKDIR /app/backend
COPY backend/app ./app
COPY data/faq /app/data/faq
COPY scripts/ha.py /app/scripts/ha.py
COPY scripts/export_postgres_snapshot.py /app/scripts/export_postgres_snapshot.py
COPY scripts/restore.py /app/scripts/restore.py
COPY scripts/check_origin.py scripts/benchmark_load.py scripts/pg_ops_maintenance.py /app/scripts/
COPY scripts/collect_opac.py /app/scripts/collect_opac.py
COPY scripts/collect_dspace.py /app/scripts/collect_dspace.py
COPY --from=frontend /build/dist /app/frontend/dist
USER app
ENV DATA_DIR=/var/lib/library TTS_MODEL_DIR=/opt/piper-voices
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).close()"]
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-proxy-headers", "--no-access-log"]
