# CivicPulse Production Dockerfile (Agent 13 — DevOps & Infrastructure)
FROM python:3.12-slim AS runtime

ARG INSTALL_PROD_DEPS=true

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CIVICPULSE_ENV=production \
    CIVICPULSE_HOST=0.0.0.0 \
    CIVICPULSE_PORT=8080 \
    CIVICPULSE_DATA_DIR=/app/data \
    CIVICPULSE_SEED_DEMO=false

WORKDIR /app

COPY requirements.txt requirements-prod.txt ./
RUN if [ "$INSTALL_PROD_DEPS" = "true" ]; then \
      pip install --no-cache-dir -r requirements-prod.txt; \
    fi

# Create non-root system user with pinned UID/GID
RUN groupadd --system --gid 10001 civicpulse \
    && useradd --system --uid 10001 --gid civicpulse --home-dir /app --shell /usr/sbin/nologin civicpulse

COPY server.py ./
COPY backend/ ./backend/
COPY db/ ./db/
COPY static/ ./static/
COPY scripts/ ./scripts/

RUN mkdir -p /app/data/uploads /app/data/backups \
    && chown -R civicpulse:civicpulse /app

USER 10001:10001
EXPOSE 8080

STOPSIGNAL SIGTERM

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/ready', timeout=4)" || exit 1

CMD ["python", "server.py", "--host", "0.0.0.0", "--port", "8080", "--no-seed"]
