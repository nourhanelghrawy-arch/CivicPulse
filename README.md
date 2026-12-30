# CivicPulse — AI-Powered Infrastructure Management Platform

CivicPulse connects **Citizens**, **Maintenance Staff**, and **Administrators** in one closed-loop civic infrastructure platform featuring photo-verified repairs, explainable AI triage, multimodal duplicate detection, interactive geospatial mapping, and operational analytics.

## Key Features
- **Citizen Experience:** Fast registration, interactive map pin picker (plus GPS capture), drag-and-drop photo upload, live explainable AI preview & duplicate warnings, tracking codes (`CP-YYYY-NNNN`), status timeline, nearby issue explorer, upvotes, and live notifications.
- **Maintenance Staff Workspace:** Assigned task queue sorted by priority, embedded task map, status transitions (`assigned` → `in_progress` → `pending_verification`), internal crew notes, and completion photo evidence upload.
- **Admin Operations Control Center:** Real-time KPIs, 14-day SVG trend chart, status donut, category & district bars, spatial hotspot clustering, SLA tracking, dispatch/assignment controls, **side-by-side Before/After verification**, AI duplicate merge queue, staff/user provisioning, CSV export (formula-injection safe), and immutable security audit log.
- **Explainable AI Layer (`backend/ai/`):** Plug-and-play `GEMINI_API_KEY` or `OPENAI_API_KEY` REST integration with a transparent **local multimodal fallback** (`local-xai`) providing category classification, severity/urgency scoring, equity & hotspot boosts, perceptual image fingerprinting, and duplicate reasoning.
- **Open311 Interoperability:** Read-only GeoReport v2 endpoints at `/api/open311/v2/services.json` and `/api/open311/v2/requests.json`.
- **Security by Design:** PBKDF2-HMAC-SHA256 password hashing (210k iterations), SHA-256 hashed opaque `HttpOnly` sessions, constant-time CSRF tokens, server-side RBAC, magic-byte image validation, UUID storage keys, CSP/security headers, rate limiting, and audit logs.

## Architecture Note (ADR-001)
Built as a **zero-external-dependency Python 3.12 + SQLite 3.49+ (WAL mode) + ES2022/CSS3 SPA** so it runs natively without requiring Node.js or external package downloads. A full **PostgreSQL 16 production parity migration** (`db/postgres/001_initial.sql`), `Dockerfile`, and `docker-compose.yml` are included for containerized production deployments. See [docs/02-prd-and-architecture.md](docs/02-prd-and-architecture.md).

## Quick Start (Local — Zero Dependencies)
Requirements: **Python 3.12+**

```powershell
cd C:\Users\AM\.gemini\antigravity\scratch\civicpulse
copy .env.example .env    # optional; sensible defaults work out of the box
python server.py --port 8080
```
Open `http://127.0.0.1:8080` in your browser.

### Evaluation Demo Accounts
All seeded demo accounts use password: **`CivicPulse123!`**
| Role | Email |
|---|---|
| Administrator | `admin@civicpulse.local` |
| Maintenance Staff (Roads) | `staff.roads@civicpulse.local` |
| Maintenance Staff (Water) | `staff.water@civicpulse.local` |
| Maintenance Staff (Lighting) | `staff.lights@civicpulse.local` |
| Citizen | `citizen@civicpulse.local` |

*(Set `CIVICPULSE_SEED_DEMO=false` in `.env` for clean production deployments.)*

## Docker Deployment
```bash
cp .env.example .env
docker compose up --build -d
# Optional PostgreSQL 16 parity database:
docker compose --profile postgres up --build -d
```

## Verification & Operations Commands
```powershell
# Full unit, AI, security & E2E Journey A–D test suite
python -m unittest discover -s tests -p "test_*.py" -v

# Live boot & endpoint smoke check
python scripts/smoke_check.py

# Online SQLite backup & integrity verification
python scripts/backup.py --db data/civicpulse.db --out data/backups

# Concurrent HTTP load & query-plan benchmark
python scripts/load_test.py
```

## Documentation Index
- [FINAL_COMPLETION_REPORT.md](FINAL_COMPLETION_REPORT.md) — Production readiness completion report & verified results
- [HANDOVER.md](HANDOVER.md) — Living phase-by-phase handover document
- [TASK_BOARD.md](TASK_BOARD.md) — 15-agent organization task board & DoD
- [docs/01-market-research.md](docs/01-market-research.md) — Competitive research & market gaps
- [docs/02-prd-and-architecture.md](docs/02-prd-and-architecture.md) — PRD, Journeys A–D, ADRs & architecture
- [docs/03-api-contracts.md](docs/03-api-contracts.md) — Complete REST & Open311 API reference
- [docs/04-design-system.md](docs/04-design-system.md) — Design tokens, layout & accessibility spec
- [docs/05-security-assessment.md](docs/05-security-assessment.md) — Security controls & hardening checklist
- [docs/06-test-report.md](docs/06-test-report.md) — Test execution report
- [docs/07-performance-report.md](docs/07-performance-report.md) — Load benchmark & query-plan verification
- [docs/08-final-delivery-report.md](docs/08-final-delivery-report.md) — 15-agent sign-off & known limitations
- [docs/09-deployment-and-recovery.md](docs/09-deployment-and-recovery.md) — Docker, TLS, PostgreSQL, S3, Prometheus & backup/restore guide

## Known Limitations
- Local environment lacks Node.js/npm/Playwright (Firefox/WebKit), Docker, and live PostgreSQL/Redis/MinIO servers; production configs and adapters are implemented and unit-tested locally, while live Postgres/container execution runs in `.github/workflows/ci.yml`.
- No live `GEMINI_API_KEY` or `OPENAI_API_KEY` is configured locally; AI runs in transparent `local-xai` mode until configured (external provider retry/failover tested via controlled doubles).
- No SMTP/Twilio credentials are configured locally; in-app notifications work end to end and SMTP/SMS delivery tracking & retry queues are verified via mocks.
