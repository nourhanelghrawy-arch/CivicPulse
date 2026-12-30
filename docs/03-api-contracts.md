# CivicPulse — REST API & Interoperability Contracts

**Owner:** Agent 7 — Backend Architect  
**Phase:** 3 (Database & API Contracts)  
**Base URL:** `/api`  
**Content-Type:** `application/json` (except multipart photo uploads and CSV/binary downloads)

## Authentication & CSRF Contract
- Session cookie: `cp_session` (`HttpOnly`, `SameSite=Lax`, `Path=/`; `Secure` enabled automatically when `CIVICPULSE_ENV=production` or behind HTTPS).
- CSRF cookie/token: returned on `/api/auth/login`, `/api/auth/register`, and `/api/auth/me` as `csrf_token`.
- All state-changing authenticated requests (`POST`, `PUT`, `PATCH`, `DELETE`) require header `X-CSRF-Token: <csrf_token>`. (Unauthenticated `/auth/login`, `/auth/register`, and `/ai/preview` are exempt.)
- Standard error envelope:
```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Title must be between 4 and 160 characters.",
    "details": { "field": "title" }
  }
}
```

## Endpoint Catalog

### Health & System
| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/health` | Public | Liveness probe + app version + AI provider status |
| `GET` | `/api/ready` | Public | Readiness probe (verifies DB connectivity & migrations) |

### Authentication
| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/api/auth/register` | Public | Register citizen account (`full_name`, `email`, `password`, optional `phone`) |
| `POST` | `/api/auth/login` | Public | Authenticate (`email`, `password`) → sets `cp_session` cookie + returns user + `csrf_token` |
| `POST` | `/api/auth/logout` | Any | Destroys server session and clears cookie |
| `GET` | `/api/auth/me` | Any | Returns current authenticated user + `csrf_token` + unread notification count |

### Incidents / Reports
| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/incidents` | Public/Role-Scoped | Query params: `scope` (`public`, `mine`, `assigned`, `all`), `status`, `category`, `severity`, `district`, `q`, `sort`, `limit`, `offset`, `bbox` (`minLng,minLat,maxLng,maxLat`). Unauthenticated/citizen `public` omits PII emails/internal notes. |
| `GET` | `/api/incidents/export.csv` | Admin | Exports filtered incidents as CSV (with formula-injection neutralization) |
| `POST` | `/api/incidents` | Any auth | Create report (JSON or `multipart/form-data` with photo). Runs AI classification & duplicate detection automatically. |
| `GET` | `/api/incidents/:id` | Public (if public) / Owner / Assigned / Admin | Detailed incident, photos, status timeline, public comments (+ internal notes for staff/admin), duplicate flags (admin) |
| `PATCH` | `/api/incidents/:id` | Admin (or assigned staff for status/resolution_note) | Update metadata, priority, severity, due date, or category |
| `POST` | `/api/incidents/:id/transition` | Role-Checked | Validated status machine transition (`status`, `note`) |
| `POST` | `/api/incidents/:id/assign` | Admin | Assign/reassign staff (`assigned_to_id`, optional `due_date`, `priority_score`, `severity`, `note`) |
| `POST` | `/api/incidents/:id/verify` | Admin | Verify completion (`decision`: `approve`/`rework`, `note`) |
| `POST` | `/api/incidents/:id/photos` | Owner / Assigned Staff / Admin | Upload photo (`multipart/form-data`, `photo`, `photo_type`: `report`/`progress`/`completion`) |
| `GET` | `/api/photos/:storage_key` | Controlled | Streams image bytes safely with `nosniff`, `Cache-Control`, MIME check |
| `POST` | `/api/incidents/:id/comments` | Any auth (internal flag: staff/admin only) | Add public update or internal maintenance note |
| `POST` | `/api/incidents/:id/upvote` | Any auth | Toggle citizen support upvote on an incident |

### AI Intelligence Layer
| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/api/ai/preview` | Any auth | Live pre-submission AI categorization, severity/priority estimate & duplicate check |
| `POST` | `/api/ai/reanalyze/:id` | Admin | Re-run AI pipeline on existing incident |
| `GET` | `/api/ai/hotspots` | Public / Admin | Geographic hotspot grid clusters with severity density |
| `GET` | `/api/ai/status` | Public | Active AI provider (`local-xai`, `gemini`, `openai`) & fallback disclosure |
| `GET` | `/api/duplicates` | Admin | List pending/reviewed AI duplicate flags |
| `POST` | `/api/duplicates/:id/resolve` | Admin | `decision`: `confirm` (marks incident duplicate of canonical) or `dismiss` |

### Users, Staff & Departments
| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/departments` | Public | List municipal departments |
| `GET` | `/api/staff` | Admin | List maintenance staff with active workload counts |
| `GET` | `/api/users` | Admin | List all users (filterable by `role`, `q`, `is_active`) |
| `POST` | `/api/users` | Admin | Create staff or admin account |
| `PATCH` | `/api/users/:id` | Admin | Update user role, department, job title, or active status |

### Notifications, Analytics & Audit
| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/notifications` | Any auth | Current user's notifications + unread count |
| `POST` | `/api/notifications/read` | Any auth | Mark one (`id`) or all (`all: true`) notifications read |
| `GET` | `/api/analytics/public` | Public | Non-sensitive summary KPIs for landing page |
| `GET` | `/api/analytics/dashboard` | Admin | Full operational KPIs, status/category/district breakdowns, daily trend, staff leaderboard, SLA breaches, hotspots |
| `GET` | `/api/audit-logs` | Admin | Paginated security & operations audit trail |

### Open311 GeoReport v2 Compatibility (Read-Only)
| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/open311/v2/services.json` | Public | Returns supported service categories |
| `GET` | `/api/open311/v2/requests.json` | Public | Returns public incidents formatted per Open311 GeoReport v2 |
