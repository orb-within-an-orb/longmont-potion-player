FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LPC_HOST=0.0.0.0 \
    LPC_PORT=8000 \
    LPC_ROOT_DIR=/app \
    LPC_DB_PATH=/app/transcripts/transcripts.db \
    LPC_INDEX_PATH=/app/transcripts/index.json

WORKDIR /app

COPY . /app

RUN chmod +x /app/docker/entrypoint.sh

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/', timeout=3)"

ENTRYPOINT ["/app/docker/entrypoint.sh"]
