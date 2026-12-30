#!/usr/bin/env python3
"""Concurrent HTTP load & latency benchmark for CivicPulse (Agent 14 — Performance & Reliability)."""
from __future__ import annotations

import concurrent.futures
import json
import statistics
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.config import Config
from server import create_app


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    k = (len(s) - 1) * (p / 100.0)
    f = int(k)
    c = min(f + 1, len(s) - 1)
    return s[f] + (k - f) * (s[c] - s[f])


def hit(url: str) -> tuple[bool, float, int]:
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            body = r.read()
            return (r.status == 200), (time.perf_counter() - t0) * 1000.0, len(body)
    except Exception:
        return False, (time.perf_counter() - t0) * 1000.0, 0


def run_benchmark(workers: int = 12, requests_per_endpoint: int = 60) -> dict:
    with tempfile.TemporaryDirectory(prefix="civicpulse_load_") as tmp:
        cfg = Config.from_env(
            {"port": 0, "data_dir": tmp, "seed_demo_data": True, "rate_limit_api_per_min": 5000}
        )
        httpd, ctx = create_app(cfg, enable_logging=False)
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        endpoints = [
            "/api/health",
            "/api/incidents?scope=public&limit=50",
            "/api/analytics/public",
            "/api/ai/hotspots",
        ]
        results = {}
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
                for ep in endpoints:
                    t0 = time.perf_counter()
                    futs = [ex.submit(hit, base + ep) for _ in range(requests_per_endpoint)]
                    outs = [f.result() for f in futs]
                    wall = time.perf_counter() - t0
                    latencies = [o[1] for o in outs if o[0]]
                    ok_count = sum(1 for o in outs if o[0])
                    results[ep] = {
                        "requests": requests_per_endpoint,
                        "ok": ok_count,
                        "errors": requests_per_endpoint - ok_count,
                        "rps": round(requests_per_endpoint / max(0.001, wall), 1),
                        "p50_ms": round(percentile(latencies, 50), 2),
                        "p95_ms": round(percentile(latencies, 95), 2),
                        "max_ms": round(max(latencies) if latencies else 0, 2),
                        "mean_ms": round(statistics.mean(latencies) if latencies else 0, 2),
                    }
            # Verify query planner uses indexes
            db = ctx["db"]
            plans = {
                "public_priority": db.query_all(
                    "EXPLAIN QUERY PLAN SELECT * FROM incidents WHERE is_public = 1 ORDER BY created_at DESC LIMIT 20"
                ),
                "status_priority": db.query_all(
                    "EXPLAIN QUERY PLAN SELECT * FROM incidents WHERE status = 'triaged' ORDER BY priority_score DESC LIMIT 20"
                ),
                "assigned_tasks": db.query_all(
                    "EXPLAIN QUERY PLAN SELECT * FROM incidents WHERE assigned_to_id = 2 AND status = 'in_progress'"
                ),
            }
            return {"workers": workers, "endpoints": results, "query_plans": plans}
        finally:
            httpd.shutdown()
            httpd.server_close()
            ctx["db"].close_all()


if __name__ == "__main__":
    print(json.dumps(run_benchmark(), indent=2))
