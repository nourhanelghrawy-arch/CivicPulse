"""Authentication & secure session service (Agent 8 & Agent 11)."""
from __future__ import annotations

import datetime as dt
from typing import Any

from ..config import Config
from ..db import Database
from ..errors import ConflictError, ForbiddenError, UnauthorizedError, ValidationError
from ..security import (
    generate_csrf_token,
    generate_session_token,
    hash_password,
    hash_session_token,
    make_initials,
    utc_iso,
    utc_now,
    validate_email,
    validate_password_strength,
    verify_password,
)
from .notification_service import AuditService


def public_user_dict(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "email": row["email"],
        "full_name": row["full_name"],
        "role": row["role"],
        "phone": row.get("phone", ""),
        "department_id": row.get("department_id"),
        "department_name": row.get("department_name"),
        "job_title": row.get("job_title", ""),
        "is_active": bool(row.get("is_active", 1)),
        "avatar_initials": row.get("avatar_initials") or make_initials(row["full_name"]),
        "last_login_at": row.get("last_login_at"),
        "created_at": row.get("created_at"),
    }


class AuthService:
    def __init__(self, db: Database, config: Config, audit: AuditService):
        self.db = db
        self.config = config
        self.audit = audit

    def register_citizen(
        self,
        *,
        full_name: str,
        email: str,
        password: str,
        phone: str = "",
        ip_address: str = "",
        user_agent: str = "",
    ) -> tuple[dict[str, Any], str, str]:
        name = (full_name or "").strip()
        if len(name) < 2 or len(name) > 100:
            raise ValidationError("Full name must be between 2 and 100 characters.", field="full_name")
        clean_email = validate_email(email)
        validate_password_strength(password)
        clean_phone = (phone or "").strip()[:30]

        existing = self.db.query_one("SELECT id FROM users WHERE email = ?", (clean_email,))
        if existing:
            raise ConflictError("An account with this email address already exists.")

        pw_hash = hash_password(password)
        initials = make_initials(name)
        user_id = self.db.execute(
            """
            INSERT INTO users (email, full_name, role, password_hash, phone, avatar_initials, is_active)
            VALUES (?, ?, 'citizen', ?, ?, ?, 1)
            """,
            (clean_email, name, pw_hash, clean_phone, initials),
        )
        self.audit.log(user_id, "user.register", "user", user_id, {"email": clean_email}, ip_address)
        return self._create_session_for_user(user_id, ip_address, user_agent)

    def login(
        self,
        *,
        email: str,
        password: str,
        ip_address: str = "",
        user_agent: str = "",
    ) -> tuple[dict[str, Any], str, str]:
        clean_email = (email or "").strip().lower()
        if not clean_email or not password:
            raise ValidationError("Email and password are required.")
        row = self.db.query_one(
            """
            SELECT u.*, d.name AS department_name
            FROM users u
            LEFT JOIN departments d ON d.id = u.department_id
            WHERE u.email = ?
            """,
            (clean_email,),
        )
        if not row or not verify_password(password, row["password_hash"]):
            self.audit.log(None, "auth.login_failed", "user", clean_email, {}, ip_address)
            raise UnauthorizedError("Invalid email or password.")
        if not row["is_active"]:
            raise ForbiddenError("Your account has been deactivated. Contact an administrator.")

        self.db.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (utc_iso(), row["id"]))
        self.audit.log(row["id"], "auth.login", "user", row["id"], {}, ip_address)
        return self._create_session_for_user(row["id"], ip_address, user_agent)

    def _create_session_for_user(
        self, user_id: int, ip_address: str, user_agent: str
    ) -> tuple[dict[str, Any], str, str]:
        raw_token = generate_session_token()
        token_hash = hash_session_token(raw_token)
        csrf_token = generate_csrf_token()
        expires = utc_iso(utc_now() + dt.timedelta(hours=self.config.session_ttl_hours))
        self.db.execute(
            """
            INSERT INTO sessions (token_hash, csrf_token, user_id, ip_address, user_agent, expires_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (token_hash, csrf_token, user_id, ip_address[:64], (user_agent or "")[:240], expires),
        )
        row = self.db.query_one(
            """
            SELECT u.*, d.name AS department_name
            FROM users u
            LEFT JOIN departments d ON d.id = u.department_id
            WHERE u.id = ?
            """,
            (user_id,),
        )
        return public_user_dict(row), raw_token, csrf_token

    def resolve_session(self, raw_token: str | None) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        if not raw_token:
            return None, None
        token_hash = hash_session_token(raw_token)
        row = self.db.query_one(
            """
            SELECT s.id AS session_id, s.csrf_token, s.expires_at,
                   u.*, d.name AS department_name
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            LEFT JOIN departments d ON d.id = u.department_id
            WHERE s.token_hash = ?
            """,
            (token_hash,),
        )
        if not row:
            return None, None
        if row["expires_at"] < utc_iso():
            self.db.execute("DELETE FROM sessions WHERE id = ?", (row["session_id"],))
            return None, None
        if not row["is_active"]:
            return None, None
        session = {
            "id": row["session_id"],
            "csrf_token": row["csrf_token"],
            "expires_at": row["expires_at"],
        }
        return public_user_dict(row), session

    def logout(self, raw_token: str | None, user_id: int | None = None, ip_address: str = "") -> None:
        if raw_token:
            self.db.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_session_token(raw_token),))
        if user_id:
            self.audit.log(user_id, "auth.logout", "user", user_id, {}, ip_address)
