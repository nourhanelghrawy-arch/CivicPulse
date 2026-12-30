"""Multi-channel Notification (in-app, SMTP email, Twilio SMS), Preferences, Delivery Retry & Audit Services (Agent 8 & Agent 11)."""
from __future__ import annotations

import base64
import datetime as dt
import json
import smtplib
import ssl
import urllib.parse
import urllib.request
from email.message import EmailMessage
from typing import Any

from ..config import Config
from ..db import Database
from ..logger import JsonLogger
from ..security import utc_iso, utc_now


class EmailProvider:
    """Zero-dependency SMTP transactional email sender (TLS/STARTTLS supported)."""

    def __init__(self, config: Config):
        self.config = config

    @property
    def configured(self) -> bool:
        return bool(self.config.smtp_host and self.config.smtp_from)

    def send(self, to_email: str, subject: str, body: str) -> None:
        if not self.configured:
            raise RuntimeError("SMTP provider is not configured (SMTP_HOST missing).")
        msg = EmailMessage()
        msg["From"] = self.config.smtp_from
        msg["To"] = to_email
        msg["Subject"] = subject[:160]
        msg.set_content(body)

        if self.config.smtp_use_ssl:
            ctx = ssl.create_default_context()
            with smtplib.SMTP_SSL(self.config.smtp_host, self.config.smtp_port, timeout=10, context=ctx) as server:
                if self.config.smtp_user:
                    server.login(self.config.smtp_user, self.config.smtp_password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(self.config.smtp_host, self.config.smtp_port, timeout=10) as server:
                if self.config.smtp_use_tls:
                    ctx = ssl.create_default_context()
                    server.starttls(context=ctx)
                if self.config.smtp_user:
                    server.login(self.config.smtp_user, self.config.smtp_password)
                server.send_message(msg)


class SmsProvider:
    """Optional zero-dependency Twilio REST SMS adapter."""

    def __init__(self, config: Config):
        self.config = config

    @property
    def configured(self) -> bool:
        return bool(
            self.config.sms_provider == "twilio"
            and self.config.twilio_account_sid
            and self.config.twilio_auth_token
            and self.config.twilio_from_number
        )

    def send(self, to_phone: str, body: str) -> None:
        if not self.configured:
            raise RuntimeError("SMS provider is not configured (SMS_PROVIDER=twilio and Twilio credentials required).")
        url = f"https://api.twilio.com/2010-04-01/Accounts/{self.config.twilio_account_sid}/Messages.json"
        payload = urllib.parse.urlencode(
            {"From": self.config.twilio_from_number, "To": to_phone, "Body": body[:480]}
        ).encode("utf-8")
        creds = base64.b64encode(
            f"{self.config.twilio_account_sid}:{self.config.twilio_auth_token}".encode("utf-8")
        ).decode("ascii")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={
                "Authorization": f"Basic {creds}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            if resp.status not in (200, 201):
                raise RuntimeError(f"Twilio API returned HTTP {resp.status}")


def _notif_category(notif_type: str) -> str:
    if notif_type in ("task_assigned", "rework_requested"):
        return "assignments"
    if notif_type in ("comment",):
        return "comments"
    return "status_updates"


class NotificationService:
    def __init__(
        self,
        db: Database,
        config: Config | None = None,
        logger: JsonLogger | None = None,
        metrics: Any = None,
    ):
        self.db = db
        self.config = config
        self.logger = logger
        self.metrics = metrics
        self.email = EmailProvider(config) if config else None
        self.sms = SmsProvider(config) if config else None

    def provider_status(self) -> dict[str, Any]:
        return {
            "in_app": True,
            "email_configured": bool(self.email and self.email.configured),
            "email_host": self.config.smtp_host if (self.config and self.config.smtp_host) else None,
            "sms_configured": bool(self.sms and self.sms.configured),
            "sms_provider": self.config.sms_provider if (self.config and self.config.sms_provider) else None,
        }

    def _record_metric(self, channel: str, status: str) -> None:
        if self.metrics is not None:
            self.metrics.record_notification(channel, status)

    def get_preferences(self, user_id: int) -> dict[str, Any]:
        row = self.db.query_one(
            "SELECT * FROM notification_preferences WHERE user_id = ?",
            (user_id,),
        )
        if not row:
            return {
                "user_id": user_id,
                "in_app_enabled": True,
                "email_enabled": True,
                "sms_enabled": False,
                "status_updates": True,
                "assignments": True,
                "comments": True,
            }
        return {
            "user_id": row["user_id"],
            "in_app_enabled": bool(row["in_app_enabled"]),
            "email_enabled": bool(row["email_enabled"]),
            "sms_enabled": bool(row["sms_enabled"]),
            "status_updates": bool(row["status_updates"]),
            "assignments": bool(row["assignments"]),
            "comments": bool(row["comments"]),
            "updated_at": row.get("updated_at"),
        }

    def update_preferences(self, user_id: int, data: dict[str, Any]) -> dict[str, Any]:
        cur = self.get_preferences(user_id)
        for key in ("in_app_enabled", "email_enabled", "sms_enabled", "status_updates", "assignments", "comments"):
            if key in data:
                cur[key] = data[key] in (True, 1, "1", "true", "on")
        b = self.db.expr_bool
        existing = self.db.query_one("SELECT user_id FROM notification_preferences WHERE user_id = ?", (user_id,))
        now_s = utc_iso()
        if existing:
            self.db.execute(
                """
                UPDATE notification_preferences
                SET in_app_enabled = ?, email_enabled = ?, sms_enabled = ?,
                    status_updates = ?, assignments = ?, comments = ?, updated_at = ?
                WHERE user_id = ?
                """,
                (
                    b(cur["in_app_enabled"]),
                    b(cur["email_enabled"]),
                    b(cur["sms_enabled"]),
                    b(cur["status_updates"]),
                    b(cur["assignments"]),
                    b(cur["comments"]),
                    now_s,
                    user_id,
                ),
            )
        else:
            self.db.execute(
                """
                INSERT INTO notification_preferences (
                    user_id, in_app_enabled, email_enabled, sms_enabled,
                    status_updates, assignments, comments, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    b(cur["in_app_enabled"]),
                    b(cur["email_enabled"]),
                    b(cur["sms_enabled"]),
                    b(cur["status_updates"]),
                    b(cur["assignments"]),
                    b(cur["comments"]),
                    now_s,
                ),
            )
        return self.get_preferences(user_id)

    def _enqueue_delivery(
        self,
        *,
        notification_id: int | None,
        user_id: int,
        channel: str,
        recipient: str,
        subject: str,
        body: str,
        status: str = "pending",
        last_error: str = "",
    ) -> int:
        sent_at = utc_iso() if status == "sent" else None
        return self.db.execute(
            """
            INSERT INTO notification_deliveries (
                notification_id, user_id, channel, recipient, subject, body,
                status, attempts, max_attempts, last_error, next_retry_at, sent_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 3, ?, ?, ?)
            """,
            (
                notification_id,
                user_id,
                channel,
                recipient[:220],
                subject[:160],
                body[:1000],
                status,
                1 if status == "sent" else 0,
                last_error[:300],
                utc_iso() if status == "pending" else None,
                sent_at,
            ),
        )

    def notify(
        self,
        user_id: int,
        notif_type: str,
        title: str,
        body: str,
        incident_id: int | None = None,
    ) -> int:
        prefs = self.get_preferences(user_id)
        cat = _notif_category(notif_type)
        if not prefs.get(cat, True):
            return 0

        notif_id = 0
        if prefs["in_app_enabled"]:
            notif_id = self.db.execute(
                """
                INSERT INTO notifications (user_id, incident_id, type, title, body)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, incident_id, notif_type, title[:140], body[:500]),
            )
            self._record_metric("in_app", "sent")

        # Optional email / SMS delivery tracking (never blocks core app if unconfigured)
        user_row = self.db.query_one("SELECT email, phone FROM users WHERE id = ?", (user_id,))
        if user_row and prefs["email_enabled"] and user_row.get("email"):
            if self.email and self.email.configured:
                did = self._enqueue_delivery(
                    notification_id=notif_id or None,
                    user_id=user_id,
                    channel="email",
                    recipient=user_row["email"],
                    subject=f"[CivicPulse] {title}",
                    body=body,
                    status="pending",
                )
                self._attempt_delivery(did)
            else:
                self._enqueue_delivery(
                    notification_id=notif_id or None,
                    user_id=user_id,
                    channel="email",
                    recipient=user_row["email"],
                    subject=f"[CivicPulse] {title}",
                    body=body,
                    status="skipped",
                    last_error="SMTP not configured",
                )
                self._record_metric("email", "skipped")

        if user_row and prefs["sms_enabled"] and user_row.get("phone"):
            if self.sms and self.sms.configured:
                did = self._enqueue_delivery(
                    notification_id=notif_id or None,
                    user_id=user_id,
                    channel="sms",
                    recipient=user_row["phone"],
                    subject=title,
                    body=body,
                    status="pending",
                )
                self._attempt_delivery(did)
            else:
                self._enqueue_delivery(
                    notification_id=notif_id or None,
                    user_id=user_id,
                    channel="sms",
                    recipient=user_row["phone"],
                    subject=title,
                    body=body,
                    status="skipped",
                    last_error="SMS provider not configured",
                )
                self._record_metric("sms", "skipped")

        return notif_id

    def send_transactional_email(self, user_id: int | None, to_email: str, subject: str, body: str) -> bool:
        """Send security/auth email (password reset, email verification) with delivery tracking."""
        if not to_email or not user_id:
            return False
        if not (self.email and self.email.configured):
            self._enqueue_delivery(
                notification_id=None,
                user_id=user_id,
                channel="email",
                recipient=to_email,
                subject=subject,
                body=body,
                status="skipped",
                last_error="SMTP not configured",
            )
            self._record_metric("email", "skipped")
            return False
        did = self._enqueue_delivery(
            notification_id=None,
            user_id=user_id,
            channel="email",
            recipient=to_email,
            subject=subject,
            body=body,
            status="pending",
        )
        return self._attempt_delivery(did)

    def _attempt_delivery(self, delivery_id: int) -> bool:
        row = self.db.query_one("SELECT * FROM notification_deliveries WHERE id = ?", (delivery_id,))
        if not row or row["status"] not in ("pending", "failed"):
            return False
        attempts = int(row["attempts"]) + 1
        max_attempts = int(row["max_attempts"] or 3)
        now_s = utc_iso()
        try:
            if row["channel"] == "email":
                if not self.email or not self.email.configured:
                    raise RuntimeError("SMTP not configured")
                self.email.send(row["recipient"], row["subject"], row["body"])
            elif row["channel"] == "sms":
                if not self.sms or not self.sms.configured:
                    raise RuntimeError("SMS provider not configured")
                self.sms.send(row["recipient"], row["body"])
            else:
                raise RuntimeError(f"Unsupported channel: {row['channel']}")

            self.db.execute(
                """
                UPDATE notification_deliveries
                SET status = 'sent', attempts = ?, sent_at = ?, last_error = '', next_retry_at = NULL, updated_at = ?
                WHERE id = ?
                """,
                (attempts, now_s, now_s, delivery_id),
            )
            self._record_metric(row["channel"], "sent")
            return True
        except Exception as exc:
            err = str(exc)[:300]
            backoff_min = 2 ** min(attempts, 5)
            retry_at = utc_iso(utc_now() + dt.timedelta(minutes=backoff_min)) if attempts < max_attempts else None
            new_status = "pending" if attempts < max_attempts else "failed"
            self.db.execute(
                """
                UPDATE notification_deliveries
                SET status = ?, attempts = ?, last_error = ?, next_retry_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (new_status, attempts, err, retry_at, now_s, delivery_id),
            )
            self._record_metric(row["channel"], "failed")
            if self.logger:
                self.logger.warn("notification_delivery_failed", id=delivery_id, channel=row["channel"], attempts=attempts, error=err)
            return False

    def process_pending_deliveries(self, limit: int = 25) -> dict[str, int]:
        """Retry due pending email/SMS deliveries with exponential backoff."""
        now_s = utc_iso()
        rows = self.db.query_all(
            """
            SELECT id FROM notification_deliveries
            WHERE status = 'pending' AND (next_retry_at IS NULL OR next_retry_at <= ?)
            ORDER BY id ASC
            LIMIT ?
            """,
            (now_s, max(1, min(100, int(limit)))),
        )
        sent = 0
        failed = 0
        for r in rows:
            if self._attempt_delivery(r["id"]):
                sent += 1
            else:
                failed += 1
        return {"processed": len(rows), "sent": sent, "failed": failed}

    def list_deliveries(self, user_id: int | None = None, limit: int = 50) -> list[dict[str, Any]]:
        limit = max(1, min(200, int(limit)))
        if user_id is not None:
            return self.db.query_all(
                """
                SELECT id, notification_id, channel, recipient, subject, status,
                       attempts, max_attempts, last_error, next_retry_at, sent_at, created_at
                FROM notification_deliveries
                WHERE user_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (user_id, limit),
            )
        return self.db.query_all(
            """
            SELECT id, notification_id, user_id, channel, recipient, subject, status,
                   attempts, max_attempts, last_error, next_retry_at, sent_at, created_at
            FROM notification_deliveries
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            (limit,),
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
            raw = r.pop("details_json", "{}")
            if isinstance(raw, dict):
                r["details"] = raw
            else:
                try:
                    r["details"] = json.loads(raw or "{}")
                except Exception:
                    r["details"] = {}
        total = self.db.query_one("SELECT COUNT(*) AS c FROM audit_logs")
        return {"items": rows, "total": int(total["c"]) if total else 0}
