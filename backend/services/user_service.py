"""User, staff, and department management service (Agent 8)."""
from __future__ import annotations

from typing import Any

from ..db import Database
from ..errors import ConflictError, NotFoundError, ValidationError
from ..security import hash_password, make_initials, validate_email, validate_password_strength
from .auth_service import public_user_dict
from .notification_service import AuditService


class UserService:
    def __init__(self, db: Database, audit: AuditService):
        self.db = db
        self.audit = audit

    def list_departments(self) -> list[dict[str, Any]]:
        return self.db.query_all(
            """
            SELECT d.*,
                   (SELECT COUNT(*) FROM users u WHERE u.department_id = d.id AND u.role = 'staff' AND u.is_active = 1) AS staff_count,
                   (SELECT COUNT(*) FROM incidents i WHERE i.department_id = d.id AND i.status NOT IN ('resolved', 'duplicate', 'rejected')) AS open_incidents
            FROM departments d
            ORDER BY d.name ASC
            """
        )

    def list_staff_with_workload(self) -> list[dict[str, Any]]:
        return self.db.query_all(
            """
            SELECT u.id, u.email, u.full_name, u.role, u.phone, u.job_title, u.is_active,
                   u.department_id, d.name AS department_name, u.avatar_initials, u.last_login_at,
                   SUM(CASE WHEN i.status IN ('assigned', 'in_progress', 'reopened') THEN 1 ELSE 0 END) AS active_tasks,
                   SUM(CASE WHEN i.status = 'pending_verification' THEN 1 ELSE 0 END) AS pending_verification_tasks,
                   SUM(CASE WHEN i.status = 'resolved' THEN 1 ELSE 0 END) AS resolved_tasks
            FROM users u
            LEFT JOIN departments d ON d.id = u.department_id
            LEFT JOIN incidents i ON i.assigned_to_id = u.id
            WHERE u.role = 'staff'
            GROUP BY u.id, u.email, u.full_name, u.role, u.phone, u.job_title, u.is_active,
                     u.department_id, d.name, u.avatar_initials, u.last_login_at
            ORDER BY u.is_active DESC, active_tasks ASC, u.full_name ASC
            """
        )

    def list_users(self, role: str = "", q: str = "", is_active: str = "") -> list[dict[str, Any]]:
        sql = """
            SELECT u.*, d.name AS department_name,
                   (SELECT COUNT(*) FROM incidents i WHERE i.reporter_id = u.id) AS reports_count,
                   (SELECT COUNT(*) FROM incidents i WHERE i.assigned_to_id = u.id AND i.status IN ('assigned', 'in_progress', 'reopened')) AS active_tasks
            FROM users u
            LEFT JOIN departments d ON d.id = u.department_id
            WHERE 1=1
        """
        params: list[Any] = []
        if role in ("citizen", "staff", "admin"):
            sql += " AND u.role = ?"
            params.append(role)
        if is_active in ("0", "1"):
            sql += " AND u.is_active = ?"
            params.append(self.db.expr_bool(is_active == "1"))
        if q:
            like = f"%{q.strip()}%"
            sql += " AND (u.full_name LIKE ? OR u.email LIKE ? OR u.job_title LIKE ?)"
            params.extend([like, like, like])
        sql += " ORDER BY CASE u.role WHEN 'admin' THEN 1 WHEN 'staff' THEN 2 ELSE 3 END, u.full_name ASC"
        rows = self.db.query_all(sql, params)
        out = []
        for r in rows:
            u = public_user_dict(r)
            u["reports_count"] = int(r["reports_count"] or 0)
            u["active_tasks"] = int(r["active_tasks"] or 0)
            out.append(u)
        return out

    def create_user(self, actor: dict[str, Any], data: dict[str, Any], ip: str = "") -> dict[str, Any]:
        full_name = (data.get("full_name") or "").strip()
        if len(full_name) < 2 or len(full_name) > 100:
            raise ValidationError("Full name must be between 2 and 100 characters.", field="full_name")
        email = validate_email(data.get("email", ""))
        password = data.get("password", "")
        validate_password_strength(password)
        role = (data.get("role") or "staff").strip().lower()
        if role not in ("citizen", "staff", "admin"):
            raise ValidationError("Invalid role.", field="role")
        if self.db.query_one("SELECT id FROM users WHERE LOWER(email) = LOWER(?)", (email,)):
            raise ConflictError("Email address already exists.")
        dept_id = data.get("department_id")
        if dept_id not in (None, ""):
            try:
                dept_id = int(dept_id)
            except (TypeError, ValueError):
                raise ValidationError("Invalid department.", field="department_id")
            if not self.db.query_one("SELECT id FROM departments WHERE id = ?", (dept_id,)):
                raise ValidationError("Invalid department.", field="department_id")
        else:
            dept_id = None
        uid = self.db.execute(
            """
            INSERT INTO users (email, full_name, role, password_hash, phone, department_id, job_title, avatar_initials, is_active)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                email,
                full_name,
                role,
                hash_password(password),
                (data.get("phone") or "").strip()[:30],
                dept_id,
                (data.get("job_title") or "").strip()[:80],
                make_initials(full_name),
                self.db.expr_bool(True),
            ),
        )
        self.audit.log(actor["id"], "user.create", "user", uid, {"role": role, "email": email}, ip)
        row = self.db.query_one(
            "SELECT u.*, d.name AS department_name FROM users u LEFT JOIN departments d ON d.id = u.department_id WHERE u.id = ?",
            (uid,),
        )
        return public_user_dict(row)

    def update_user(
        self, actor: dict[str, Any], user_id: int, data: dict[str, Any], ip: str = ""
    ) -> dict[str, Any]:
        target = self.db.query_one("SELECT * FROM users WHERE id = ?", (user_id,))
        if not target:
            raise NotFoundError("User not found.")

        updates: list[str] = []
        params: list[Any] = []

        if "full_name" in data:
            name = (data["full_name"] or "").strip()
            if len(name) < 2 or len(name) > 100:
                raise ValidationError("Full name must be 2–100 characters.", field="full_name")
            updates.extend(["full_name = ?", "avatar_initials = ?"])
            params.extend([name, make_initials(name)])

        if "role" in data:
            role = str(data["role"]).lower()
            if role not in ("citizen", "staff", "admin"):
                raise ValidationError("Invalid role.", field="role")
            if user_id == actor["id"] and role != "admin":
                raise ValidationError("Administrators cannot revoke their own admin role.")
            updates.append("role = ?")
            params.append(role)

        if "is_active" in data:
            active = data["is_active"] in (True, 1, "1", "true")
            if user_id == actor["id"] and not active:
                raise ValidationError("Administrators cannot deactivate their own account.")
            updates.append("is_active = ?")
            params.append(self.db.expr_bool(active))
            if not active:
                self.db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))

        if "department_id" in data:
            dval = data["department_id"]
            if dval in (None, ""):
                updates.append("department_id = NULL")
            else:
                try:
                    did = int(dval)
                except (TypeError, ValueError):
                    raise ValidationError("Invalid department.", field="department_id")
                if not self.db.query_one("SELECT id FROM departments WHERE id = ?", (did,)):
                    raise ValidationError("Department not found.", field="department_id")
                updates.append("department_id = ?")
                params.append(did)

        if "job_title" in data:
            updates.append("job_title = ?")
            params.append(str(data["job_title"] or "").strip()[:80])

        if "phone" in data:
            updates.append("phone = ?")
            params.append(str(data["phone"] or "").strip()[:30])

        if updates:
            params.append(user_id)
            self.db.execute(f"UPDATE users SET {', '.join(updates)} WHERE id = ?", params)
            self.audit.log(actor["id"], "user.update", "user", user_id, {"fields": list(data.keys())}, ip)

        row = self.db.query_one(
            "SELECT u.*, d.name AS department_name FROM users u LEFT JOIN departments d ON d.id = u.department_id WHERE u.id = ?",
            (user_id,),
        )
        return public_user_dict(row)
