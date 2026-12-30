#!/usr/bin/env python3
"""Phase 6 Continuous Integration Smoke Check — boots CivicPulse, checks DB integrity & core endpoints."""
from __future__ import annotations

import json
import sys
import threading
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.config import Config
from server import create_app


def main() -> int:
    cfg = Config.from_env({"port": 0, "data_dir": str(ROOT / "data")})
    httpd, ctx = create_app(cfg, enable_logging=False)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        db = ctx["db"]
        ic = db.query_one("PRAGMA integrity_check;")
        print("INTEGRITY:", ic)
        for tbl in (
            "departments",
            "users",
            "incidents",
            "incident_photos",
            "status_history",
            "duplicate_flags",
            "notifications",
            "audit_logs",
        ):
            print(f"  {tbl}: {db.query_one(f'SELECT COUNT(*) AS c FROM {tbl}')['c']}")

        endpoints = [
            "/api/health",
            "/api/ready",
            "/api/meta",
            "/api/analytics/public",
            "/api/incidents?scope=public",
            "/api/ai/hotspots",
            "/api/ai/status",
            "/api/open311/v2/services.json",
            "/api/open311/v2/requests.json",
            "/",
            "/css/tokens.css",
            "/css/base.css",
            "/css/components.css",
            "/css/views.css",
            "/js/app.js",
            "/js/components/map.js",
            "/js/views/admin.js",
            "/js/views/citizen.js",
            "/js/views/staff.js",
            "/js/views/incident_detail.js",
            "/js/views/public.js",
        ]
        for ep in endpoints:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}{ep}", timeout=10) as r:
                body = r.read()
                ctype = r.headers.get("Content-Type", "")
                print(f"GET {ep} -> {r.status} ({len(body)} B) [{ctype}]")
                assert r.status == 200, f"Unexpected status on {ep}: {r.status}"

        photo = db.query_one("SELECT storage_key FROM incident_photos LIMIT 1")
        assert photo, "Expected seeded photo"
        key = photo["storage_key"]
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/photos/{key}", timeout=10) as r:
            b = r.read()
            ctype = r.headers.get("Content-Type", "")
            print(f"GET /api/photos/{key} -> {r.status} ({len(b)} B) [{ctype}]")
            assert b.startswith(b"\x89PNG"), "Photo is not valid PNG"

        # Print sample AI status & duplicate flag
        dup = db.query_one("SELECT similarity_score, distance_meters, reasons_json FROM duplicate_flags LIMIT 1")
        print("SEEDED_DUP_FLAG:", dup)
        pub = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/analytics/public").read().decode())
        print("PUBLIC_SUMMARY:", json.dumps(pub))
        print("SMOKE_CHECK_PASSED")
        return 0
    finally:
        httpd.shutdown()
        httpd.server_close()
        db.close_all()


if __name__ == "__main__":
    raise SystemExit(main())
