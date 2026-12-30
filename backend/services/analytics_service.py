"""Operational & public analytics service (Agent 8 & Agent 14)."""
from __future__ import annotations

import datetime as dt
from typing import Any

from ..ai.local_engine import CATEGORY_LABELS
from ..ai.service import AIService
from ..db import Database
from ..security import utc_iso, utc_now


class AnalyticsService:
    def __init__(self, db: Database, ai: AIService):
        self.db = db
        self.ai = ai

    def public_summary(self) -> dict[str, Any]:
        row = self.db.query_one(
            """
            SELECT
                COUNT(*) AS total_reports,
                SUM(CASE WHEN status = 'resolved' THEN 1 ELSE 0 END) AS resolved_count,
                SUM(CASE WHEN status NOT IN ('resolved', 'duplicate', 'rejected') THEN 1 ELSE 0 END) AS active_count,
                SUM(CASE WHEN status IN ('in_progress', 'assigned') THEN 1 ELSE 0 END) AS in_progress_count,
                AVG(CASE WHEN status = 'resolved' AND resolved_at IS NOT NULL
                    THEN (julianday(resolved_at) - julianday(created_at)) * 24.0 END) AS avg_resolution_hours
            FROM incidents
            WHERE is_public = 1
            """
        )
        total = int(row["total_reports"] or 0) if row else 0
        resolved = int(row["resolved_count"] or 0) if row else 0
        rate = round((resolved / total) * 100, 1) if total > 0 else 0.0
        avg_h = round(float(row["avg_resolution_hours"]), 1) if row and row["avg_resolution_hours"] is not None else 0.0
        return {
            "total_reports": total,
            "resolved_count": resolved,
            "active_count": int(row["active_count"] or 0) if row else 0,
            "in_progress_count": int(row["in_progress_count"] or 0) if row else 0,
            "resolution_rate_pct": rate,
            "avg_resolution_hours": avg_h,
            "ai_status": self.ai.status(),
        }

    def dashboard(self) -> dict[str, Any]:
        now_s = utc_iso()
        kpis = self.db.query_one(
            """
            SELECT
                COUNT(*) AS total_incidents,
                SUM(CASE WHEN status NOT IN ('resolved', 'duplicate', 'rejected') THEN 1 ELSE 0 END) AS open_incidents,
                SUM(CASE WHEN status = 'submitted' OR status = 'triaged' THEN 1 ELSE 0 END) AS unassigned_queue,
                SUM(CASE WHEN status = 'pending_verification' THEN 1 ELSE 0 END) AS awaiting_verification,
                SUM(CASE WHEN status = 'resolved' THEN 1 ELSE 0 END) AS resolved_incidents,
                SUM(CASE WHEN status = 'duplicate' THEN 1 ELSE 0 END) AS duplicate_incidents,
                SUM(CASE WHEN severity = 'critical' AND status NOT IN ('resolved', 'duplicate', 'rejected') THEN 1 ELSE 0 END) AS critical_open,
                SUM(CASE WHEN due_date IS NOT NULL AND due_date < ? AND status NOT IN ('resolved', 'duplicate', 'rejected') THEN 1 ELSE 0 END) AS sla_overdue,
                AVG(CASE WHEN status = 'resolved' AND resolved_at IS NOT NULL
                    THEN (julianday(resolved_at) - julianday(created_at)) * 24.0 END) AS avg_resolution_hours
            FROM incidents
            """,
            (now_s,),
        )
        pending_dups = self.db.query_one("SELECT COUNT(*) AS c FROM duplicate_flags WHERE status = 'pending'")
        citizen_cnt = self.db.query_one("SELECT COUNT(*) AS c FROM users WHERE role = 'citizen' AND is_active = 1")
        staff_cnt = self.db.query_one("SELECT COUNT(*) AS c FROM users WHERE role = 'staff' AND is_active = 1")

        by_status = self.db.query_all(
            "SELECT status, COUNT(*) AS count FROM incidents GROUP BY status ORDER BY count DESC"
        )
        by_category = self.db.query_all(
            "SELECT category, COUNT(*) AS count FROM incidents GROUP BY category ORDER BY count DESC"
        )
        for c in by_category:
            c["label"] = CATEGORY_LABELS.get(c["category"], c["category"])

        by_severity = self.db.query_all(
            "SELECT severity, COUNT(*) AS count FROM incidents GROUP BY severity"
        )
        by_district = self.db.query_all(
            """
            SELECT district,
                   COUNT(*) AS total,
                   SUM(CASE WHEN status NOT IN ('resolved', 'duplicate', 'rejected') THEN 1 ELSE 0 END) AS open_count,
                   SUM(CASE WHEN status = 'resolved' THEN 1 ELSE 0 END) AS resolved_count
            FROM incidents
            GROUP BY district
            ORDER BY total DESC
            """
        )

        # Last 14 days trend
        today = utc_now().date()
        days = [(today - dt.timedelta(days=i)).isoformat() for i in range(13, -1, -1)]
        created_rows = {
            r["d"]: r["c"]
            for r in self.db.query_all(
                "SELECT substr(created_at, 1, 10) AS d, COUNT(*) AS c FROM incidents WHERE created_at >= ? GROUP BY d",
                (days[0],),
            )
        }
        resolved_rows = {
            r["d"]: r["c"]
            for r in self.db.query_all(
                "SELECT substr(resolved_at, 1, 10) AS d, COUNT(*) AS c FROM incidents WHERE resolved_at IS NOT NULL AND resolved_at >= ? GROUP BY d",
                (days[0],),
            )
        }
        trend = [
            {"date": d, "reported": int(created_rows.get(d, 0)), "resolved": int(resolved_rows.get(d, 0))}
            for d in days
        ]

        staff_perf = self.db.query_all(
            """
            SELECT u.id, u.full_name, u.job_title, d.name AS department_name, u.avatar_initials,
                   SUM(CASE WHEN i.status IN ('assigned', 'in_progress', 'reopened') THEN 1 ELSE 0 END) AS active_tasks,
                   SUM(CASE WHEN i.status = 'pending_verification' THEN 1 ELSE 0 END) AS pending_verification,
                   SUM(CASE WHEN i.status = 'resolved' THEN 1 ELSE 0 END) AS resolved_tasks
            FROM users u
            LEFT JOIN departments d ON d.id = u.department_id
            LEFT JOIN incidents i ON i.assigned_to_id = u.id
            WHERE u.role = 'staff' AND u.is_active = 1
            GROUP BY u.id
            ORDER BY resolved_tasks DESC, active_tasks ASC
            """
        )

        all_open = self.db.query_all(
            "SELECT id, latitude, longitude, severity, category, status, district FROM incidents WHERE status NOT IN ('resolved', 'duplicate', 'rejected')"
        )
        hotspots = self.ai.hotspots(all_open)

        total = int(kpis["total_incidents"] or 0) if kpis else 0
        resolved = int(kpis["resolved_incidents"] or 0) if kpis else 0
        resolution_rate = round((resolved / total) * 100, 1) if total > 0 else 0.0

        return {
            "kpis": {
                "total_incidents": total,
                "open_incidents": int(kpis["open_incidents"] or 0) if kpis else 0,
                "unassigned_queue": int(kpis["unassigned_queue"] or 0) if kpis else 0,
                "awaiting_verification": int(kpis["awaiting_verification"] or 0) if kpis else 0,
                "resolved_incidents": resolved,
                "duplicate_incidents": int(kpis["duplicate_incidents"] or 0) if kpis else 0,
                "critical_open": int(kpis["critical_open"] or 0) if kpis else 0,
                "sla_overdue": int(kpis["sla_overdue"] or 0) if kpis else 0,
                "pending_duplicates": int(pending_dups["c"]) if pending_dups else 0,
                "resolution_rate_pct": resolution_rate,
                "avg_resolution_hours": round(float(kpis["avg_resolution_hours"]), 1) if kpis and kpis["avg_resolution_hours"] is not None else 0.0,
                "active_citizens": int(citizen_cnt["c"]) if citizen_cnt else 0,
                "active_staff": int(staff_cnt["c"]) if staff_cnt else 0,
            },
            "by_status": by_status,
            "by_category": by_category,
            "by_severity": by_severity,
            "by_district": by_district,
            "trend_14d": trend,
            "staff_performance": staff_perf,
            "hotspots": hotspots,
            "ai_status": self.ai.status(),
        }
