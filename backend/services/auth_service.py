"""Authentication, Profile, Password Reset, Email Verification, TOTP MFA & Session Management (Agent 8 & Agent 11)."""
from __future__ import annotations

import datetime as dt
import json
from typing import Any

from ..config import Config
from ..db import Database
from ..errors import ConflictError, ForbiddenError, UnauthorizedError, ValidationError
from ..security import (
    generate_backup_codes,
    generate_csrf_token,
    generate_one_time_token,
    generate_session_token,
    generate_totp_secret,
    hash_backup_code,
    hash_password,
    hash_session_token,
    make_initials,
    totp_provisioning_uri,
    utc_iso,
    utc_now,
    validate_email,
    validate_password_strength,
    verify_and_consume_backup_code,
    verify_password,
    verify_totp,
)
from .notification_service import AuditService, NotificationService

MAX_FAILED_LOGINS = 5
LOCKOUT_MINUTES = 15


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
        "email_verified": bool(row.get("email_verified", 0)),
        "mfa_enabled": bool(row.get("mfa_enabled", 0)),
        "avatar_initials": row.get("avatar_initials") or make_initials(row["full_name"]),
        "last_login_at": row.get("last_login_at"),
        "created_at": row.get("created_at"),
    }


def _as_iso(val: Any) -> str:
    if isinstance(val, dt.datetime):
        if val.tzinfo is None:
            val = val.replace(tzinfo=dt.timezone.utc)
        return val.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return str(val or "")


class AuthService:
    def __init__(
        self,
        db: Database,
        config: Config,
        audit: AuditService,
        notifications: NotificationService | None = None,
    ):
        self.db = db
        self.config = config
        self.audit = audit
        self.notifications = notifications

    def _get_user_row(self, user_id: int) -> dict[str, Any] | None:
        return self.db.query_one(
            """
            SELECT u.*, d.name AS department_name
            FROM users u
            LEFT JOIN departments d ON d.id = u.department_id
            WHERE u.id = ?
            """,
            (user_id,),
        )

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

        existing = self.db.query_one("SELECT id FROM users WHERE LOWER(email) = LOWER(?)", (clean_email,))
        if existing:
            raise ConflictError("An account with this email address already exists.")

        pw_hash = hash_password(password)
        initials = make_initials(name)
        user_id = self.db.execute(
            """
            INSERT INTO users (email, full_name, role, password_hash, phone, avatar_initials, is_active)
            VALUES (?, ?, 'citizen', ?, ?, ?, ?)
            """,
            (clean_email, name, pw_hash, clean_phone, initials, self.db.expr_bool(True)),
        )
        self.audit.log(user_id, "user.register", "user", user_id, {"email": clean_email}, ip_address)
        try:
            self.send_email_verification(user_id, ip_address=ip_address)
        except Exception:
            pass
        return self._create_session_for_user(user_id, ip_address, user_agent)

    def login(
        self,
        *,
        email: str,
        password: str,
        ip_address: str = "",
        user_agent: str = "",
    ) -> dict[str, Any]:
        clean_email = (email or "").strip().lower()
        if not clean_email or not password:
            raise ValidationError("Email and password are required.")
        row = self.db.query_one(
            """
            SELECT u.*, d.name AS department_name
            FROM users u
            LEFT JOIN departments d ON d.id = u.department_id
            WHERE LOWER(u.email) = LOWER(?)
            """,
            (clean_email,),
        )
        now_s = utc_iso()
        if row and row.get("locked_until") and _as_iso(row["locked_until"]) > now_s:
            self.audit.log(row["id"], "auth.login_locked", "user", row["id"], {}, ip_address)
            raise ForbiddenError("Account temporarily locked due to repeated failed attempts. Try again later.")

        if not row or not verify_password(password, row["password_hash"]):
            if row:
                fails = int(row.get("failed_login_attempts") or 0) + 1
                locked = utc_iso(utc_now() + dt.timedelta(minutes=LOCKOUT_MINUTES)) if fails >= MAX_FAILED_LOGINS else None
                self.db.execute(
                    "UPDATE users SET failed_login_attempts = ?, locked_until = ? WHERE id = ?",
                    (fails, locked, row["id"]),
                )
            self.audit.log(None, "auth.login_failed", "user", clean_email, {}, ip_address)
            raise UnauthorizedError("Invalid email or password.")

        if not row["is_active"]:
            raise ForbiddenError("Your account has been deactivated. Contact an administrator.")

        # Reset lockout counter on valid password
        self.db.execute(
            "UPDATE users SET failed_login_attempts = 0, locked_until = NULL WHERE id = ?",
            (row["id"],),
        )

        # If user has MFA enabled, return a short-lived challenge token instead of a session
        if row.get("mfa_enabled"):
            raw_challenge = generate_one_time_token()
            exp = utc_iso(utc_now() + dt.timedelta(minutes=5))
            self.db.execute(
                """
                INSERT INTO auth_tokens (user_id, purpose, token_hash, expires_at, ip_address)
                VALUES (?, 'mfa_challenge', ?, ?, ?)
                """,
                (row["id"], hash_session_token(raw_challenge), exp, ip_address[:64]),
            )
            self.audit.log(row["id"], "auth.mfa_challenge", "user", row["id"], {}, ip_address)
            return {
                "mfa_required": True,
                "mfa_token": raw_challenge,
                "email": row["email"],
            }

        user, token, csrf = self._complete_login(row["id"], ip_address, user_agent)
        resp: dict[str, Any] = {
            "mfa_required": False,
            "user": user,
            "csrf_token": csrf,
            "_session_token": token,
        }
        if self.config.require_admin_mfa and user["role"] == "admin" and not user["mfa_enabled"]:
            resp["mfa_setup_recommended"] = True
        return resp

    def verify_mfa_login(
        self,
        *,
        mfa_token: str,
        code: str,
        ip_address: str = "",
        user_agent: str = "",
    ) -> tuple[dict[str, Any], str, str]:
        if not mfa_token or not code:
            raise ValidationError("Verification code and challenge token are required.")
        tok_hash = hash_session_token(mfa_token)
        tok = self.db.query_one(
            """
            SELECT * FROM auth_tokens
            WHERE token_hash = ? AND purpose = 'mfa_challenge' AND used_at IS NULL
            """,
            (tok_hash,),
        )
        if not tok or _as_iso(tok["expires_at"]) < utc_iso():
            raise UnauthorizedError("MFA challenge expired. Please sign in again.")

        row = self._get_user_row(tok["user_id"])
        if not row or not row["is_active"]:
            raise UnauthorizedError("Account unavailable.")

        ok = verify_totp(row.get("mfa_secret", ""), code, window=1)
        used_backup = False
        if not ok:
            ok, remaining_json = verify_and_consume_backup_code(
                row.get("mfa_backup_codes_json") or "[]", code
            )
            if ok:
                used_backup = True
                self.db.execute(
                    "UPDATE users SET mfa_backup_codes_json = ? WHERE id = ?",
                    (remaining_json, row["id"]),
                )
        if not ok:
            self.audit.log(row["id"], "auth.mfa_failed", "user", row["id"], {}, ip_address)
            raise UnauthorizedError("Invalid authentication code.")

        self.db.execute("UPDATE auth_tokens SET used_at = ? WHERE id = ?", (utc_iso(), tok["id"]))
        self.audit.log(row["id"], "auth.mfa_verified", "user", row["id"], {"used_backup_code": used_backup}, ip_address)
        return self._complete_login(row["id"], ip_address, user_agent)

    def _complete_login(self, user_id: int, ip_address: str, user_agent: str) -> tuple[dict[str, Any], str, str]:
        self.db.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (utc_iso(), user_id))
        self.audit.log(user_id, "auth.login", "user", user_id, {}, ip_address)
        return self._create_session_for_user(user_id, ip_address, user_agent)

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
        row = self._get_user_row(user_id)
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
        if _as_iso(row["expires_at"]) < utc_iso():
            self.db.execute("DELETE FROM sessions WHERE id = ?", (row["session_id"],))
            return None, None
        if not row["is_active"]:
            return None, None
        session = {
            "id": row["session_id"],
            "csrf_token": row["csrf_token"],
            "expires_at": _as_iso(row["expires_at"]),
        }
        return public_user_dict(row), session

    def logout(self, raw_token: str | None, user_id: int | None = None, ip_address: str = "") -> None:
        if raw_token:
            self.db.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_session_token(raw_token),))
        if user_id:
            self.audit.log(user_id, "auth.logout", "user", user_id, {}, ip_address)

    # --- Profile & Password Management ---

    def update_profile(self, user_id: int, data: dict[str, Any], ip_address: str = "") -> dict[str, Any]:
        updates: list[str] = []
        params: list[Any] = []
        if "full_name" in data:
            name = str(data.get("full_name") or "").strip()
            if len(name) < 2 or len(name) > 100:
                raise ValidationError("Full name must be between 2 and 100 characters.", field="full_name")
            updates.extend(["full_name = ?", "avatar_initials = ?"])
            params.extend([name, make_initials(name)])
        if "phone" in data:
            updates.append("phone = ?")
            params.append(str(data.get("phone") or "").strip()[:30])
        if updates:
            params.append(user_id)
            self.db.execute(f"UPDATE users SET {', '.join(updates)} WHERE id = ?", params)
            self.audit.log(user_id, "user.profile_update", "user", user_id, {"fields": list(data.keys())}, ip_address)
        return public_user_dict(self._get_user_row(user_id))

    def change_password(
        self,
        user_id: int,
        current_password: str,
        new_password: str,
        keep_session_id: int | None = None,
        ip_address: str = "",
    ) -> dict[str, Any]:
        row = self.db.query_one("SELECT id, password_hash FROM users WHERE id = ?", (user_id,))
        if not row or not verify_password(current_password or "", row["password_hash"]):
            raise UnauthorizedError("Current password is incorrect.")
        validate_password_strength(new_password)
        self.db.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (hash_password(new_password), user_id),
        )
        # Revoke all other active sessions
        if keep_session_id is not None:
            revoked = self.db.execute_rowcount(
                "DELETE FROM sessions WHERE user_id = ? AND id != ?",
                (user_id, keep_session_id),
            )
        else:
            revoked = self.db.execute_rowcount("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        self.audit.log(user_id, "auth.password_change", "user", user_id, {"revoked_sessions": revoked}, ip_address)
        return {"ok": True, "revoked_other_sessions": revoked}

    # --- Session Management & Revocation ---

    def list_sessions(self, user_id: int, current_session_id: int | None = None) -> list[dict[str, Any]]:
        rows = self.db.query_all(
            """
            SELECT id, ip_address, user_agent, expires_at, created_at
            FROM sessions
            WHERE user_id = ?
            ORDER BY created_at DESC, id DESC
            """,
            (user_id,),
        )
        return [
            {
                "id": r["id"],
                "ip_address": r["ip_address"],
                "user_agent": r["user_agent"],
                "expires_at": _as_iso(r["expires_at"]),
                "created_at": _as_iso(r["created_at"]),
                "is_current": bool(current_session_id and r["id"] == current_session_id),
            }
            for r in rows
        ]

    def revoke_session(self, user_id: int, session_id: int, ip_address: str = "") -> bool:
        cnt = self.db.execute_rowcount(
            "DELETE FROM sessions WHERE id = ? AND user_id = ?",
            (session_id, user_id),
        )
        if cnt:
            self.audit.log(user_id, "auth.session_revoke", "session", session_id, {}, ip_address)
        return cnt > 0

    def revoke_all_sessions(self, user_id: int, keep_session_id: int | None = None, ip_address: str = "") -> int:
        if keep_session_id is not None:
            cnt = self.db.execute_rowcount(
                "DELETE FROM sessions WHERE user_id = ? AND id != ?",
                (user_id, keep_session_id),
            )
        else:
            cnt = self.db.execute_rowcount("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        self.audit.log(user_id, "auth.sessions_revoke_all", "user", user_id, {"revoked": cnt}, ip_address)
        return cnt

    # --- Email Verification ---

    def send_email_verification(self, user_id: int, ip_address: str = "") -> dict[str, Any]:
        row = self._get_user_row(user_id)
        if not row:
            raise UnauthorizedError()
        if row.get("email_verified"):
            return {"ok": True, "already_verified": True}
        raw_token = generate_one_time_token()
        exp = utc_iso(utc_now() + dt.timedelta(hours=24))
        self.db.execute(
            """
            INSERT INTO auth_tokens (user_id, purpose, token_hash, expires_at, ip_address)
            VALUES (?, 'email_verify', ?, ?, ?)
            """,
            (user_id, hash_session_token(raw_token), exp, ip_address[:64]),
        )
        verify_url = f"{self.config.app_base_url}/#/verify-email?token={raw_token}"
        email_sent = False
        if self.notifications:
            email_sent = self.notifications.send_transactional_email(
                user_id,
                row["email"],
                "Verify your CivicPulse email address",
                f"Hello {row['full_name']},\n\nVerify your email address by visiting:\n{verify_url}\n\nThis link expires in 24 hours.",
            )
        self.audit.log(user_id, "auth.email_verify_sent", "user", user_id, {"email_sent": email_sent}, ip_address)
        result: dict[str, Any] = {
            "ok": True,
            "email_sent": email_sent,
            "message": "Verification email sent." if email_sent else "Verification token generated (SMTP not configured).",
        }
        if self.config.expose_dev_tokens:
            result["dev_token"] = raw_token
        return result

    def verify_email(self, raw_token: str, ip_address: str = "") -> dict[str, Any]:
        if not raw_token:
            raise ValidationError("Verification token is required.")
        tok = self.db.query_one(
            """
            SELECT * FROM auth_tokens
            WHERE token_hash = ? AND purpose = 'email_verify' AND used_at IS NULL
            """,
            (hash_session_token(raw_token.strip()),),
        )
        if not tok or _as_iso(tok["expires_at"]) < utc_iso():
            raise ValidationError("Invalid or expired verification token.")
        now_s = utc_iso()
        with self.db.transaction() as conn:
            conn.execute("UPDATE auth_tokens SET used_at = ? WHERE id = ?", (now_s, tok["id"]))
            conn.execute(
                "UPDATE users SET email_verified = ?, email_verified_at = ? WHERE id = ?",
                (self.db.expr_bool(True), now_s, tok["user_id"]),
            )
        self.audit.log(tok["user_id"], "auth.email_verified", "user", tok["user_id"], {}, ip_address)
        return {"ok": True, "email_verified": True}

    # --- Password Reset ---

    def request_password_reset(self, email: str, ip_address: str = "") -> dict[str, Any]:
        clean_email = (email or "").strip().lower()
        row = self.db.query_one("SELECT * FROM users WHERE LOWER(email) = LOWER(?) AND is_active = 1", (clean_email,))
        # Always return generic message to prevent email enumeration
        result: dict[str, Any] = {
            "ok": True,
            "message": "If an account exists for that email, password reset instructions have been sent.",
        }
        if not row:
            return result
        raw_token = generate_one_time_token()
        exp = utc_iso(utc_now() + dt.timedelta(hours=1))
        self.db.execute(
            """
            INSERT INTO auth_tokens (user_id, purpose, token_hash, expires_at, ip_address)
            VALUES (?, 'password_reset', ?, ?, ?)
            """,
            (row["id"], hash_session_token(raw_token), exp, ip_address[:64]),
        )
        reset_url = f"{self.config.app_base_url}/#/reset-password?token={raw_token}"
        email_sent = False
        if self.notifications:
            email_sent = self.notifications.send_transactional_email(
                row["id"],
                row["email"],
                "CivicPulse Password Reset",
                f"Hello {row['full_name']},\n\nReset your password by visiting:\n{reset_url}\n\nThis link expires in 1 hour. If you did not request this, ignore this email.",
            )
        self.audit.log(row["id"], "auth.password_reset_requested", "user", row["id"], {"email_sent": email_sent}, ip_address)
        if self.config.expose_dev_tokens:
            result["dev_token"] = raw_token
            result["email_sent"] = email_sent
        return result

    def confirm_password_reset(self, raw_token: str, new_password: str, ip_address: str = "") -> dict[str, Any]:
        if not raw_token:
            raise ValidationError("Reset token is required.")
        validate_password_strength(new_password)
        tok = self.db.query_one(
            """
            SELECT * FROM auth_tokens
            WHERE token_hash = ? AND purpose = 'password_reset' AND used_at IS NULL
            """,
            (hash_session_token(raw_token.strip()),),
        )
        if not tok or _as_iso(tok["expires_at"]) < utc_iso():
            raise ValidationError("Invalid or expired password reset token.")
        now_s = utc_iso()
        with self.db.transaction() as conn:
            conn.execute("UPDATE auth_tokens SET used_at = ? WHERE id = ?", (now_s, tok["id"]))
            conn.execute(
                "UPDATE users SET password_hash = ?, failed_login_attempts = 0, locked_until = NULL WHERE id = ?",
                (hash_password(new_password), tok["user_id"]),
            )
            conn.execute("DELETE FROM sessions WHERE user_id = ?", (tok["user_id"],))
        self.audit.log(tok["user_id"], "auth.password_reset_completed", "user", tok["user_id"], {}, ip_address)
        return {"ok": True, "message": "Password has been reset. Please sign in with your new password."}

    # --- TOTP Multi-Factor Authentication ---

    def setup_mfa(self, user_id: int, ip_address: str = "") -> dict[str, Any]:
        row = self._get_user_row(user_id)
        if not row:
            raise UnauthorizedError()
        secret = generate_totp_secret()
        self.db.execute(
            "UPDATE users SET mfa_secret = ?, mfa_enabled = ? WHERE id = ?",
            (secret, self.db.expr_bool(False), user_id),
        )
        uri = totp_provisioning_uri(secret, row["email"], issuer="CivicPulse")
        self.audit.log(user_id, "auth.mfa_setup_initiated", "user", user_id, {}, ip_address)
        return {"secret": secret, "otpauth_uri": uri}

    def enable_mfa(self, user_id: int, code: str, ip_address: str = "") -> dict[str, Any]:
        row = self._get_user_row(user_id)
        if not row or not row.get("mfa_secret"):
            raise ValidationError("Run MFA setup first.")
        if not verify_totp(row["mfa_secret"], code, window=1):
            raise ValidationError("Invalid 6-digit authenticator code.", field="code")
        backup_codes = generate_backup_codes(8)
        hashed = [hash_backup_code(c) for c in backup_codes]
        self.db.execute(
            "UPDATE users SET mfa_enabled = ?, mfa_backup_codes_json = ? WHERE id = ?",
            (self.db.expr_bool(True), json.dumps(hashed), user_id),
        )
        self.audit.log(user_id, "auth.mfa_enabled", "user", user_id, {}, ip_address)
        return {"ok": True, "mfa_enabled": True, "backup_codes": backup_codes}

    def disable_mfa(self, user_id: int, password: str, ip_address: str = "") -> dict[str, Any]:
        row = self._get_user_row(user_id)
        if not row or not verify_password(password or "", row["password_hash"]):
            raise UnauthorizedError("Valid password is required to disable MFA.")
        self.db.execute(
            "UPDATE users SET mfa_enabled = ?, mfa_secret = '', mfa_backup_codes_json = '[]' WHERE id = ?",
            (self.db.expr_bool(False), user_id),
        )
        self.audit.log(user_id, "auth.mfa_disabled", "user", user_id, {}, ip_address)
        return {"ok": True, "mfa_enabled": False}
