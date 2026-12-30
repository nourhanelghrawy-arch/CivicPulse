"""Thread-safe Prometheus-compatible metrics registry (Agent 13 / Agent 14)."""
from __future__ import annotations

import collections
import threading
import time


class MetricsRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._started_at = time.time()
        self._http_requests: dict[tuple[str, str, int], int] = collections.Counter()
        self._http_duration_sum_ms: dict[tuple[str, str], float] = collections.defaultdict(float)
        self._http_duration_count: dict[tuple[str, str], int] = collections.Counter()
        self._ai_calls: dict[tuple[str, str], int] = collections.Counter()
        self._notifications_sent: dict[tuple[str, str], int] = collections.Counter()

    @staticmethod
    def _normalize_path(path: str) -> str:
        # Collapse numeric IDs & 32-hex photo keys to avoid high cardinality
        parts = []
        for seg in path.split("/"):
            if seg.isdigit():
                parts.append(":id")
            elif len(seg) >= 32 and "." in seg:
                parts.append(":key")
            else:
                parts.append(seg)
        return "/".join(parts) or "/"

    def record_http(self, method: str, path: str, status: int, duration_ms: float) -> None:
        norm = self._normalize_path(path)
        with self._lock:
            self._http_requests[(method, norm, int(status))] += 1
            self._http_duration_sum_ms[(method, norm)] += float(duration_ms)
            self._http_duration_count[(method, norm)] += 1

    def record_ai(self, provider: str, outcome: str) -> None:
        with self._lock:
            self._ai_calls[(provider, outcome)] += 1

    def record_notification(self, channel: str, status: str) -> None:
        with self._lock:
            self._notifications_sent[(channel, status)] += 1

    def render_prometheus(self, *, db_ok: bool, open_incidents: int = 0, pending_dups: int = 0, rl_backend: str = "memory") -> str:
        lines: list[str] = []
        uptime = round(time.time() - self._started_at, 2)
        lines.append("# HELP civicpulse_uptime_seconds Process uptime in seconds.")
        lines.append("# TYPE civicpulse_uptime_seconds gauge")
        lines.append(f"civicpulse_uptime_seconds {uptime}")

        lines.append("# HELP civicpulse_db_up Database connectivity health (1=up, 0=down).")
        lines.append("# TYPE civicpulse_db_up gauge")
        lines.append(f"civicpulse_db_up {1 if db_ok else 0}")

        lines.append("# HELP civicpulse_incidents_open Current open incidents count.")
        lines.append("# TYPE civicpulse_incidents_open gauge")
        lines.append(f"civicpulse_incidents_open {int(open_incidents)}")

        lines.append("# HELP civicpulse_duplicates_pending Current pending duplicate flags.")
        lines.append("# TYPE civicpulse_duplicates_pending gauge")
        lines.append(f"civicpulse_duplicates_pending {int(pending_dups)}")

        lines.append("# HELP civicpulse_ratelimiter_backend Rate limiter backend info.")
        lines.append("# TYPE civicpulse_ratelimiter_backend gauge")
        lines.append(f'civicpulse_ratelimiter_backend{{backend="{rl_backend}"}} 1')

        with self._lock:
            lines.append("# HELP civicpulse_http_requests_total Total HTTP requests.")
            lines.append("# TYPE civicpulse_http_requests_total counter")
            for (method, path, status), cnt in sorted(self._http_requests.items()):
                lines.append(
                    f'civicpulse_http_requests_total{{method="{method}",path="{path}",status="{status}"}} {cnt}'
                )

            lines.append("# HELP civicpulse_http_request_duration_ms_sum Cumulative HTTP request duration in ms.")
            lines.append("# TYPE civicpulse_http_request_duration_ms_sum counter")
            for (method, path), total_ms in sorted(self._http_duration_sum_ms.items()):
                lines.append(
                    f'civicpulse_http_request_duration_ms_sum{{method="{method}",path="{path}"}} {total_ms:.2f}'
                )

            lines.append("# HELP civicpulse_http_request_duration_ms_count HTTP request duration observation count.")
            lines.append("# TYPE civicpulse_http_request_duration_ms_count counter")
            for (method, path), cnt in sorted(self._http_duration_count.items()):
                lines.append(
                    f'civicpulse_http_request_duration_ms_count{{method="{method}",path="{path}"}} {cnt}'
                )

            lines.append("# HELP civicpulse_ai_calls_total AI classification calls by provider and outcome.")
            lines.append("# TYPE civicpulse_ai_calls_total counter")
            for (provider, outcome), cnt in sorted(self._ai_calls.items()):
                lines.append(
                    f'civicpulse_ai_calls_total{{provider="{provider}",outcome="{outcome}"}} {cnt}'
                )

            lines.append("# HELP civicpulse_notifications_total Notification delivery attempts by channel and status.")
            lines.append("# TYPE civicpulse_notifications_total counter")
            for (channel, status), cnt in sorted(self._notifications_sent.items()):
                lines.append(
                    f'civicpulse_notifications_total{{channel="{channel}",status="{status}"}} {cnt}'
                )

        return "\n".join(lines) + "\n"
