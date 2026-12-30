# CivicPulse Production Dockerfile (Agent 13 — DevOps & Infrastructure)
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CIVICPULSE_ENV=production \
    CIVICPULSE_HOST=0.0.0.0 \
    CIVICPULSE_PORT=8080 \
    CIVICPULSE_DATA_DIR=/app/data

WORKDIR /app

# Create non-root application user
RUN addgroup --system civicpulse && adduser --system --ingroup civicpulse civicpulse

COPY server.py ./
COPY backend/ ./backend/
COPY db/ ./db/
COPY static/ ./static/
COPY scripts/ ./scripts/

RUN mkdir -p /app/data/uploads /app/data/backups && chown -R civicpulse:civicpulse /app

USER civicpulse
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/ready', timeout=4)" || exit 1

CMD ["python", "server.py", "--host", "0.0.0.0", "--port", "8080"]
