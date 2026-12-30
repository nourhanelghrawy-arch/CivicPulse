"""In-app Notification and Security Audit Log services (Agent 8 & Agent 11)."""
from __future__ import annotations

import json
from typing import Any

from ..db import Database


class NotificationService:
    def __init__(self, db: Database):
        self.db = db

    def notify(
        self,
        user_id: int,
        notif_type: str,
        title: str,
        body: str,
        incident_id: int | None = None,
    ) -> int:
        return self.db.execute(
            """
            INSERT INTO notifications (user_id, incident_id, type, title, body)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, incident_id, notif_type, title[:140], body[:500]),
        )

    def notify_admins(
        self, notif_type: str, title: str, body: str, incident_id: int | None = None
    ) -> None:
        admins = self.db.query_all("SELECT id FROM users WHERE role = 'admin' AND is_active = 1")
        for a in admins:
            self.notify(a["id"], notif_type, title, body, incident_id)

    def list_for_user(self, user_id: int, limit: int = 40) -> dict[str, Any]:
        limit = max(1, min(100, int(limit)))
        items = self.db.query_all(
            """
            SELECT n.id, n.incident_id, n.type, n.title, n.body, n.is_read, n.created_at,
                   i.tracking_code
            FROM notifications n
            LEFT JOIN incidents i ON i.id = n.incident_id
            WHERE n.user_id = ?
            ORDER BY n.created_at DESC, n.id DESC
            LIMIT ?
            """,
            (user_id, limit),
        )
        unread = self.db.query_one(
            "SELECT COUNT(*) AS c FROM notifications WHERE user_id = ? AND is_read = 0",
            (user_id,),
        )
        return {"items": items, "unread_count": int(unread["c"]) if unread else 0}

    def mark_read(self, user_id: int, notif_id: int | None = None, mark_all: bool = False) -> int:
        if mark_all:
            return self.db.execute_rowcount(
                "UPDATE notifications SET is_read = 1 WHERE user_id = ? AND is_read = 0",
                (user_id,),
            )
        if notif_id is not None:
            return self.db.execute_rowcount(
                "UPDATE notifications SET is_read = 1 WHERE id = ? AND user_id = ?",
                (notif_id, user_id),
            )
        return 0


class AuditService:
    def __init__(self, db: Database):
        self.db = db

    def log(
        self,
        actor_id: int | None,
        action: str,
        entity_type: str,
        entity_id: Any,
        details: dict[str, Any] | None = None,
        ip_address: str = "",
    ) -> None:
        self.db.execute(
            """
            INSERT INTO audit_logs (actor_id, action, entity_type, entity_id, details_json, ip_address)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                actor_id,
                action,
                entity_type,
                str(entity_id),
                json.dumps(details or {}, default=str),
                ip_address,
            ),
        )

    def list_logs(self, limit: int = 80, offset: int = 0) -> dict[str, Any]:
        limit = max(1, min(200, int(limit)))
        offset = max(0, int(offset))
        rows = self.db.query_all(
            """
            SELECT a.id, a.actor_id, a.action, a.entity_type, a.entity_id,
                   a.details_json, a.ip_address, a.created_at,
                   u.full_name AS actor_name, u.email AS actor_email, u.role AS actor_role
            FROM audit_logs a
            LEFT JOIN users u ON u.id = a.actor_id
            ORDER BY a.created_at DESC, a.id DESC
            LIMIT ? OFFSET ?
            """,
            (limit, offset),
        )
        for r in rows:
            try:
                r["details"] = json.loads(r.pop("details_json") or "{}")
            except Exception:
                r["details"] = {}
        total = self.db.query_one("SELECT COUNT(*) AS c FROM audit_logs")
        return {"items": rows, "total": int(total["c"]) if total else 0}
