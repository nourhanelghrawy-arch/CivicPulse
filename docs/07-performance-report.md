# CivicPulse — Performance & Reliability Report

**Owner:** Agent 14 — Performance and Reliability Engineer  
**Phase:** 9 (Performance Optimization)  
**Date:** 2026-12-30  
**Tool:** `scripts/load_test.py` (12 concurrent worker threads, 60 requests per endpoint = 240 total requests)

## 1. Bottleneck Discovered & Root-Cause Fix
- **Symptom (Baseline run):** Under 12 concurrent connections, Python `ThreadingHTTPServer`'s default `request_queue_size = 5` dropped bursts of connections (`4–7` errors per 60 requests, throttling throughput to `~6.0 RPS` due to client retry/timeout waits).
- **Fix Applied (`backend/http_core.py`):**
  1. Increased `CivicPulseHTTPServer.request_queue_size` from `5` → `128`.
  2. Added `timeout = 15` on `_Handler` to protect worker threads from stalled sockets.
- **Additional Built-In Optimizations:**
  - SQLite WAL mode + `PRAGMA synchronous = NORMAL` + `temp_store = MEMORY` + 16 MB page cache.
  - Gzip compression (`compresslevel=5`) on compressible JSON/JS/CSS/HTML/CSV responses ≥ 1 KB.
  - Static asset `Cache-Control: public, max-age=3600`; photo stream `Cache-Control: public, max-age=86400`.

## 2. Before vs. After Benchmark Results (Verified)

| Endpoint | Before (OK / RPS) | After (OK / RPS) | p50 (ms) | p95 (ms) | Max (ms) |
|---|---|---|---|---|---|
| `GET /api/health` | 53/60 (5.9 RPS) | **60/60 (378.7 RPS)** | 8.67 | 117.37 | 122.11 |
| `GET /api/incidents?scope=public&limit=50` | 56/60 (6.0 RPS) | **60/60 (295.1 RPS)** | 39.43 | 54.42 | 59.84 |
| `GET /api/analytics/public` | 56/60 (6.0 RPS) | **60/60 (722.9 RPS)** | 14.37 | 18.36 | 24.39 |
| `GET /api/ai/hotspots` | 55/60 (6.0 RPS) | **60/60 (469.3 RPS)** | 20.41 | 48.74 | 52.15 |

*(Zero errors across all 240 requests after fix — **49× to 120× throughput gain**.)*

## 3. SQLite Query Plan Verification (`EXPLAIN QUERY PLAN`)
- **Public feed (`is_public = 1 ORDER BY created_at DESC`):** `SEARCH incidents USING INDEX idx_incidents_public_created (is_public=?)`
- **Admin priority triage (`status = 'triaged' ORDER BY priority_score DESC`):** `SEARCH incidents USING INDEX idx_incidents_status_priority (status=?)`
- **Staff assigned tasks (`assigned_to_id = ? AND status = ?`):** `SEARCH incidents USING INDEX idx_incidents_assigned (assigned_to_id=? AND status=?)`

Zero full-table scans detected on primary workload paths.

## 4. Scalability Path
- Migrate to PostgreSQL 16 (`db/postgres/001_initial.sql`) + optional PostGIS GiST index when exceeding ~100k incidents or multi-replica deployments.
- Replace in-memory rate limiter with Redis and serve `/uploads` from S3/R2 object storage behind a CDN.
