# CivicPulse — Deployment, Scaling, Backup & Recovery Guide

**Owners:** Agent 9 (Database Engineer), Agent 13 (DevOps & Infrastructure), Agent 14 (Performance & Reliability)  
**Updated:** 2026-12-30  

---

## 1. Local Development Deployment (Zero External Dependencies)
Requirements: **Python 3.12+**

```powershell
cd C:\Users\AM\Desktop\Application
copy .env.example .env    # optional; defaults work out of the box
python server.py --port 8080
```

Local defaults:
- Database: SQLite 3.49+ in WAL mode (`data/civicpulse.db`)
- Object storage: Local filesystem (`data/uploads/`) with EXIF metadata stripping
- Rate limiter & cache: In-process thread-safe sliding window + TTL cache
- AI: Transparent `local-xai` multimodal fallback (`GEMINI_API_KEY` / `OPENAI_API_KEY` optional)
- Notifications: In-app (`SMTP_HOST` / `TWILIO_*` optional)
- Demo accounts (when `CIVICPULSE_SEED_DEMO=true` in development): password `CivicPulse123!`

---

## 2. Docker Deployment (Single Host + Optional PostgreSQL 16 & Redis 7)

```bash
cp .env.example .env
# Edit .env: set strong POSTGRES_PASSWORD and CIVICPULSE_ENV=production

# SQLite single-container mode
docker compose up --build -d

# PostgreSQL 16 + Redis 7 profile
docker compose --profile postgres up --build -d
# Set DATABASE_URL=postgresql://civicpulse:<POSTGRES_PASSWORD>@postgres:5432/civicpulse in .env
```

---

## 3. Full Production Stack (TLS, PostgreSQL 16, Redis 7, MinIO S3, Prometheus)

Use `docker-compose.prod.yml` with Caddy automatic HTTPS:

```bash
cp .env.example .env
# Set strong unique secrets for:
#   POSTGRES_PASSWORD, MINIO_ROOT_USER, MINIO_ROOT_PASSWORD, CIVICPULSE_METRICS_TOKEN
#   CIVICPULSE_DOMAIN (in environment or deploy/caddy/Caddyfile)
#   GEMINI_API_KEY / OPENAI_API_KEY (optional)
#   SMTP_* / TWILIO_* (optional)

docker compose -f docker-compose.prod.yml up --build -d
```

Security defaults enforced in `docker-compose.prod.yml`:
- `CIVICPULSE_ENV=production`
- `CIVICPULSE_SEED_DEMO=false` (demo accounts disabled)
- `CIVICPULSE_COOKIE_SECURE=true`
- `CIVICPULSE_TRUST_PROXY=true` (HSTS + real client IP via reverse proxy)
- `CIVICPULSE_REQUIRE_ADMIN_MFA=true`
- `CIVICPULSE_EXPOSE_DEV_TOKENS=false`
- Container runs as non-root `10001:10001`, `no-new-privileges:true`, `cap_drop: ALL`
- `/api/metrics` blocked from public edge by Caddy & Nginx configs

### Alternative Reverse Proxy: Nginx
See `deploy/nginx/civicpulse.conf` for TLS 1.2/1.3 termination, HSTS, upload size limits (`12M`), and `/api/metrics` denial.

---

## 4. Database Migrations
Migrations live in:
- SQLite: `db/migrations/001_initial.sql`, `db/migrations/002_production_hardening.sql`
- PostgreSQL: `db/postgres/001_initial.sql`, `db/postgres/002_production_hardening.sql`

Migrations run automatically and idempotently on server startup and are tracked in `schema_migrations`.

Check applied migrations via readiness endpoint:
```bash
curl -s http://127.0.0.1:8080/api/ready
```

---

## 5. Backup & Recovery Procedures

### Online Backup (with SHA-256 manifest & retention pruning)
```bash
# SQLite (safe while server is live)
python scripts/backup.py --db data/civicpulse.db --out data/backups --keep 14

# PostgreSQL (requires pg_dump on PATH)
python scripts/backup.py --database-url "$DATABASE_URL" --out data/backups --keep 14
```

### Verified Restore
```bash
# SQLite (verifies SHA-256 checksum & PRAGMA integrity_check before/after; keeps .pre-restore copy)
python scripts/restore.py --from data/backups/civicpulse-YYYYMMDDTHHMMSSZ.db --db data/civicpulse.db

# PostgreSQL (requires pg_restore on PATH)
python scripts/restore.py --from data/backups/civicpulse-pg-YYYYMMDDTHHMMSSZ.dump --database-url "$DATABASE_URL"
```

### Object Storage Backups
- **Local mode:** Back up `data/uploads/` alongside the database dump.
- **S3 / MinIO mode:** Enable bucket versioning and lifecycle replication rules.

---

## 6. Monitoring & Alerting
- **Liveness:** `GET /api/health`
- **Readiness:** `GET /api/ready` (checks live DB connectivity, applied migrations, Redis status, storage & rate-limiter backend)
- **Prometheus Metrics:** `GET /api/metrics` (optionally protected by `Authorization: Bearer $CIVICPULSE_METRICS_TOKEN`)
- **Prometheus & Alert Rules:** `deploy/prometheus/prometheus.yml` and `deploy/prometheus/alerts.yml` (covers app down, DB unreachable, elevated 5xx rate, duplicate review backlog)
- **Logs:** Structured JSON emitted to `stdout` for container log collectors.

---

## 7. Rollback Procedure
1. Stop traffic / roll back container tag to the previous known-good image.
2. If a schema change must be rolled back, restore the pre-deployment backup using `scripts/restore.py`.
3. Confirm `/api/ready` returns HTTP `200` and `"status": "ready"`.
4. Run `python scripts/smoke_check.py` against staging/verification target.
