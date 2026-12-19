FROM python:3.12-slim

ARG PIP_INDEX_URL=""

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DB_PATH=/data/bourse.db \
    PORT=8000

WORKDIR /app

# Lightweight runtime deps only (no Chromium/Playwright for Runflare 2.5 GB RAM)
COPY backend/requirements.txt /app/requirements.txt
RUN if [ -n "$PIP_INDEX_URL" ]; then \
      pip install --no-cache-dir -i "$PIP_INDEX_URL" -r /app/requirements.txt; \
    else \
      pip install --no-cache-dir -r /app/requirements.txt; \
    fi

COPY backend/app /app/app
COPY backend/entrypoint.sh /app/entrypoint.sh

# Create non-root appuser and persistent SQLite WAL mount directory
RUN mkdir -p /data \
    && chmod +x /app/entrypoint.sh \
    && useradd --create-home --shell /bin/bash appuser \
    && chown -R appuser:appuser /app /data

VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os, urllib.request; p = os.getenv('PORT', '8000'); urllib.request.urlopen(f'http://127.0.0.1:{p}/api/v1/system/health', timeout=4)" || exit 1

# Entrypoint fixes /data ownership on freshly mounted Runflare volumes, then drops to appuser.
ENTRYPOINT ["/app/entrypoint.sh"]
