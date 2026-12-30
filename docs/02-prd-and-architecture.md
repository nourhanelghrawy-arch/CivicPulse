# CivicPulse — Product Requirements Document & System Architecture

**Owners:** Agent 2 (Product Manager) & Agent 1 (Chief Technology Officer)  
**Phase:** 2 (Product Specification & Architecture)  
**Date:** 2026-12-30  

---

## 1. Product Vision & Goals
CivicPulse connects **Citizens**, **Maintenance Staff**, and **Administrators** in one closed-loop civic infrastructure platform featuring explainable AI triage, duplicate detection, interactive geospatial mapping, photographic completion verification, and operational analytics.

### Primary Success Metrics
- End-to-end resolution loop operates smoothly across all 3 roles (Journeys A–D).
- Explainable duplicate detection flags near-identical nearby reports before dispatch.
- Every closed incident supports before/after photographic verification.
- Zero unauthorized cross-role mutations (100% server-enforced RBAC).

## 2. User Roles & Capabilities Matrix

| Capability | Citizen | Maintenance Staff | Administrator |
|---|---|---|---|
| Public landing page & nearby incident map | YES | YES | YES |
| Register / Login / Logout / Profile | YES | YES (seeded/admin-created) | YES |
| Submit report with photo, GPS, address | YES | YES | YES |
| AI pre-classification & duplicate check | YES (preview + on submit) | YES | YES |
| View own submitted reports & status timeline | YES | YES | YES |
| Receive in-app status & assignment notifications | YES | YES | YES |
| View assigned tasks & task map | NO | YES | YES |
| Update assigned task status & add work notes | NO | YES (assigned only) | YES |
| Upload resolution/completion evidence photo | NO | YES (assigned only) | YES |
| View all incidents, filter, search, export CSV | NO (public summary only) | NO (assigned + nearby read) | YES |
| Assign/reassign staff & override priority/severity | NO | NO | YES |
| Review & merge/dismiss AI duplicate flags | NO | NO | YES |
| Verify completion photo & close/reopen incident | NO | NO | YES |
| Staff & user management (roles, active status, dept) | NO | NO | YES |
| Operational analytics & geographic hotspots | Public stats | Personal stats | Full admin dashboard |
| View security audit logs | NO | NO | YES |

## 3. Core User Journeys & Acceptance Criteria

### Journey A — Citizen Reporting & Tracking
1. Citizen registers a new account (or logs in) → session cookie issued securely.
2. Opens **Report Issue** → enters title/description, uploads photo (optional), picks GPS location on map (or enters lat/lng/address).
3. Runs AI preview (or submits directly) → server returns auto-category, suggested severity/urgency, priority score, confidence, signals, and possible duplicate matches with distances & reasons.
4. Submits report → persisted in DB with `tracking_code` (e.g., `CP-2026-0009`), status `submitted` (or `triaged` if AI confidence ≥ 0.70), photo stored safely, notification created.
5. Tracks report in **My Reports** and **Issue Detail**, sees live timeline updates & nearby problems map.

### Journey B — Administrator Triage & Dispatch
1. Admin logs in → views **Operations Dashboard** (KPIs, SLA breach count, category breakdown, trend chart, hotspot map).
2. Reviews incoming report in **All Incidents**, inspects AI explanation and any duplicate candidates (option to confirm merge as duplicate or dismiss).
3. Assigns maintenance staff member + optional due date + priority override.
4. Report transitions to `assigned`, task record updated, notification sent to **both** citizen and assigned staff, audit log recorded.

### Journey C — Field Maintenance Execution
1. Staff logs in → views **My Assigned Tasks** dashboard + task pin map.
2. Opens task detail → inspects citizen's original photo, GPS coordinates, address, AI summary.
3. Updates status to `in_progress`, adds field progress note → citizen notified.
4. Uploads completion verification photograph(s) and resolution note → submits for verification (`pending_verification`) → admin & citizen notified.

### Journey D — Verification, Closure & Analytics
1. Admin reviews `pending_verification` incident → compares **Before (Citizen)** vs. **After (Staff)** photos side-by-side.
2. Admin clicks **Verify & Close** (transitions to `resolved`, records `resolved_at`, `verified_by`, closure note) or **Request Rework** (transitions back to `in_progress` with reason).
3. Citizen receives resolution notification.
4. Operations Analytics immediately reflects updated resolved count, resolution rate, avg resolution time, staff workload/completion metrics, and category/hotspot distributions.

## 4. Incident Status State Machine
```
submitted ──► triaged ──► assigned ──► in_progress ──► pending_verification ──► resolved
    │            │            │             │                   │                  │
    ├──► assigned│            ├──► in_prog  │                   └──► in_progress   └──► reopened ──► assigned
    ├──► duplicate / rejected │             └──► assigned (reassign) (rework)
    └─────────────────────────┴────────────────────────────────────────────────────► rejected / duplicate
```
Every transition validates `(current_status, target_status, actor_role)` server-side and writes an immutable `status_history` row + `audit_log` row + in-app `notifications`.

---

## 5. Architecture Decision Records (ADRs)

### ADR-001: Runtime & Persistence Stack Selection
- **Preferred in prompt:** Next.js + TypeScript + PostgreSQL + Prisma + Playwright.
- **Verified constraint:** `node`, `npm`, `pnpm`, `docker`, and `psql` are **not installed** in this environment; `Python 3.12.10` (`sqlite3 3.49.1`), `git 2.56.1`, Chrome, and Edge **are installed**.
- **Decision:** Build CivicPulse as a **zero-external-dependency full-stack web application**:
  - **Backend:** Python 3.12 modular REST API (`http.server.ThreadingHTTPServer` + custom router, middleware pipeline, RBAC, multipart parser, gzip compression, structured JSON logging).
  - **Database:** SQLite 3.49.1 in WAL mode with `PRAGMA foreign_keys = ON`, versioned SQL migrations (`db/migrations/`), indexes, and automated backup (`scripts/backup.py`). A full **PostgreSQL equivalent schema** (`db/postgres/001_initial.sql`) is delivered alongside `Dockerfile` + `docker-compose.yml` for containerized production deployment.
  - **Frontend:** Modular ES2022 + Semantic HTML5 + CSS3 Design-Token SPA (no build step required, fast load, accessible WCAG AA UI, reactive state store, client-side router, inline SVG data visualizations).
  - **Testing:** Python `unittest` automated suite (unit + DB + API + security + AI + E2E Journeys A–D against live HTTP server) + Chrome/browser visual verification.
- **Consequences:** 100% runnable and verifiable **right now** on this machine with zero external installs, zero fabricated results, and clean migration path to PostgreSQL/Docker.

### ADR-002: AI Provider Boundary & Explainable Fallback
- **Verified constraint:** No `GEMINI_API_KEY` or `OPENAI_API_KEY` in environment.
- **Decision:** Implement `backend/ai/service.py` with a clean provider interface:
  1. If `GEMINI_API_KEY` is set → calls Google Gemini REST API (`gemini-2.5-flash` configurable via `GEMINI_MODEL`) via stdlib `urllib.request`.
  2. Else if `OPENAI_API_KEY` is set → calls OpenAI REST API (`gpt-4o-mini` configurable via `OPENAI_MODEL`).
  3. Always falls back transparently (on missing key, timeout, or error) to the **Local Explainable Multimodal Engine** (`backend/ai/local_engine.py`): weighted NLP phrase/TF-IDF classifier, image header/dimensions/color-entropy/byte-signature heuristic analyzer, Haversine + temporal + Jaccard + perceptual image-hash duplicate detector, equity-aware urgency/priority calculator, and spatial grid hotspot clustering.
- Every AI result records `provider` (`local-xai`, `gemini`, `openai`), `confidence` (0–1), and `explanation` (human-readable signals).

### ADR-003: Offline-Resilient Interactive Geospatial Map
- **Decision:** Build a custom, zero-dependency, interactive **pan/zoom/pin/cluster map engine** (`static/js/components/map.js`) implementing Web Mercator slippy-map tile math (`EPSG:3857`) compatible with OpenStreetMap raster tiles (`https://tile.openstreetmap.org/{z}/{x}/{y}.png`) when `online` **and** automatically rendering a crisp, styled architectural street/district vector basemap layer (SVG/Canvas) when offline or if tiles are blocked — with full pin clustering, hover tooltips, category-colored severity markers, hotspot heat circles, click-to-pick coordinates on the Report form, and keyboard-accessible controls.
- **Consequences:** Interactive maps work reliably both in air-gapped sandboxes AND in live production browsers with OpenStreetMap tiles (toggleable in UI).

## 6. System Architecture Diagram

```mermaid
flowchart LR
    subgraph Client["SPA Client (ES2022 + CSS3 Design System)"]
        UI["Citizen / Staff / Admin Views"]
        Map["Interactive OSM / Vector Map"]
        Charts["SVG Analytics Visualizations"]
        Store["Reactive Store + API Client (CSRF)"]
    end

    subgraph Server["CivicPulse Python 3.12 API Server"]
        MW["Middleware: Security Headers · Rate Limit · Session · CSRF · Logging"]
        Router["REST Router + Static Asset Server"]
        Auth["Auth & RBAC Service"]
        Reports["Reports & Workflow Service"]
        AI["AI Engine (Local XAI + Gemini/OpenAI Adapter)"]
        Storage["Safe File Storage (Magic Bytes + UUID)"]
        Notify["Notification & Audit Service"]
        O311["Open311 GeoReport v2 Adapter"]
    end

    subgraph Data["Persistence Layer"]
        DB["SQLite 3.49.1 (WAL + FK + Indexes)"]
        Uploads["Private Upload Store (/uploads via Auth/Controlled Serve)"]
        PG["Postgres Migration Ready (db/postgres/)"]
    end

    Client -->|"HTTPS/HTTP JSON + Multipart"| MW
    MW --> Router
    Router --> Auth & Reports & AI & Storage & Notify & O311
    Auth & Reports & AI & Notify & O311 --> DB
    Storage --> Uploads
    DB -.->|"Schema Parity"| PG
```

## 7. Repository Layout
```
civicpulse/
├── server.py                  # Entry point (CLI flags, env loader, graceful shutdown)
├── backend/
│   ├── config.py              # Typed env configuration
│   ├── db.py                  # Connection pool, WAL setup, migration runner, query helpers
│   ├── security.py            # PBKDF2-SHA256, sessions, CSRF, RBAC, rate limiter, upload sanitizer
│   ├── http_core.py           # Request/response wrapper, regex router, middleware, multipart parser
│   ├── logger.py              # Structured JSON logger
│   ├── ai/
│   │   ├── local_engine.py    # NLP classifier, image heuristic, duplicate detector, priority, hotspots
│   │   ├── providers.py       # Gemini & OpenAI REST adapters
│   │   └── service.py         # Orchestrator with transparent fallback
│   ├── services/
│   │   ├── auth_service.py
│   │   ├── report_service.py
│   │   ├── task_service.py
│   │   ├── analytics_service.py
│   │   ├── user_service.py
│   │   └── notification_service.py
│   └── routes.py              # All REST API + Open311 + health routes
├── db/
│   ├── migrations/
│   │   └── 001_initial.sql    # SQLite schema + indexes + triggers
│   ├── postgres/
│   │   └── 001_initial.sql    # PostgreSQL-compatible parity schema
│   └── seed.py                # Realistic demo users, staff, incidents, photos, history
├── static/
│   ├── index.html
│   ├── css/                   # tokens.css, base.css, components.css, views.css
│   └── js/                    # core/, components/, views/, app.js
├── scripts/
│   ├── backup.py              # Safe online SQLite backup & verify
│   └── load_test.py           # Concurrent HTTP load benchmark
├── tests/                     # Unit, DB, AI, Security, Integration, E2E Journeys A–D
├── docs/                      # Research, PRD, API, Design, Security, Test, Perf, Final Reports
├── .github/workflows/ci.yml   # Automated CI pipeline
├── Dockerfile
├── docker-compose.yml
├── .env.example
├── TASK_BOARD.md
├── HANDOVER.md
└── README.md
```
