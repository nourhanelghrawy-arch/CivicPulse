"""Core Incident/Report, Task Assignment, Verification, Duplicate & Photo Service (Agent 8)."""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
from typing import Any

from ..ai.local_engine import (
    CATEGORIES,
    CATEGORY_DEPT_CODE,
    CATEGORY_LABELS,
    haversine_meters,
)
from ..ai.service import AIService
from ..config import Config
from ..db import Database
from ..errors import ForbiddenError, NotFoundError, ValidationError
from ..security import (
    sanitize_csv_cell,
    utc_iso,
    utc_now,
    validate_and_sanitize_image,
)
from ..storage import LocalObjectStorage, ObjectStorage
from .notification_service import AuditService, NotificationService

VALID_STATUSES = (
    "submitted",
    "triaged",
    "assigned",
    "in_progress",
    "pending_verification",
    "resolved",
    "duplicate",
    "rejected",
    "reopened",
)
VALID_SEVERITIES = ("low", "medium", "high", "critical")

# Strict status transition matrix: current -> allowed targets
TRANSITIONS: dict[str, set[str]] = {
    "submitted": {"triaged", "assigned", "duplicate", "rejected"},
    "triaged": {"assigned", "in_progress", "duplicate", "rejected"},
    "assigned": {"in_progress", "assigned", "pending_verification", "duplicate", "rejected"},
    "in_progress": {"pending_verification", "assigned", "resolved", "rejected"},
    "pending_verification": {"resolved", "in_progress", "reopened"},
    "resolved": {"reopened"},
    "duplicate": {"triaged", "reopened"},
    "rejected": {"reopened", "triaged"},
    "reopened": {"assigned", "in_progress", "triaged", "resolved"},
}

STAFF_ALLOWED_TARGETS = {"in_progress", "pending_verification"}


class ReportService:
    def __init__(
        self,
        db: Database,
        config: Config,
        ai: AIService,
        notifications: NotificationService,
        audit: AuditService,
        storage: ObjectStorage | None = None,
        on_change: Any = None,
    ):
        self.db = db
        self.config = config
        self.ai = ai
        self.notifications = notifications
        self.audit = audit
        self.storage = storage or LocalObjectStorage(config.upload_dir)
        self._on_change = on_change

    def _notify_change(self) -> None:
        if callable(self._on_change):
            try:
                self._on_change()
            except Exception:
                pass

    def _parse_incident_row(self, row: dict[str, Any], include_private: bool = False) -> dict[str, Any]:
        out = dict(row)
        out["category_label"] = CATEGORY_LABELS.get(out.get("category", "other"), "Other")
        try:
            out["ai_explanation"] = json.loads(out.get("ai_explanation") or "[]")
        except Exception:
            out["ai_explanation"] = []
        out["is_public"] = bool(out.get("is_public", 1))
        if not include_private:
            out.pop("reporter_email", None)
            out.pop("assigned_to_email", None)
        return out

    def _next_tracking_code(self, conn: Any = None) -> str:
        year = utc_now().year
        if conn is not None:
            row = conn.execute("SELECT COALESCE(MAX(id), 0) AS mx FROM incidents").fetchone()
            mx = int(row["mx"] if isinstance(row, dict) else row[0]) if row else 0
        else:
            row = self.db.query_one("SELECT COALESCE(MAX(id), 0) AS mx FROM incidents")
            mx = int(row["mx"] if row else 0)
        nxt = mx + 1
        candidate = f"CP-{year}-{nxt:04d}"
        # Guard against collisions under high concurrency
        if conn is None:
            check = self.db.query_one("SELECT 1 AS x FROM incidents WHERE tracking_code = ?", (candidate,))
        else:
            check = conn.execute("SELECT 1 AS x FROM incidents WHERE tracking_code = ?", (candidate,)).fetchone()
        if check:
            import secrets
            candidate = f"CP-{year}-{nxt:04d}-{secrets.token_hex(2).upper()}"
        return candidate

    def _district_and_cluster_context(self, district: str, lat: float, lng: float) -> tuple[int, int]:
        d_row = self.db.query_one(
            """
            SELECT COUNT(*) AS c FROM incidents
            WHERE district = ? AND status NOT IN ('resolved', 'duplicate', 'rejected')
            """,
            (district,),
        )
        district_open = int(d_row["c"]) if d_row else 0
        # Coarse bounding box (~350m) then exact Haversine 250m
        box = self.db.query_all(
            """
            SELECT latitude, longitude FROM incidents
            WHERE status NOT IN ('resolved', 'duplicate', 'rejected')
              AND latitude BETWEEN ? AND ?
              AND longitude BETWEEN ? AND ?
            """,
            (lat - 0.004, lat + 0.004, lng - 0.004, lng + 0.004),
        )
        nearby = sum(1 for b in box if haversine_meters(lat, lng, b["latitude"], b["longitude"]) <= 250.0)
        return district_open, nearby

    def _candidate_incidents_for_dup(self, lat: float, lng: float, exclude_id: int | None = None) -> list[dict[str, Any]]:
        sql = """
            SELECT i.id, i.tracking_code, i.title, i.description, i.category, i.status,
                   i.latitude, i.longitude,
                   (SELECT p.perceptual_hash FROM incident_photos p
                    WHERE p.incident_id = i.id AND p.photo_type = 'report'
                    ORDER BY p.id ASC LIMIT 1) AS perceptual_hash
            FROM incidents i
            WHERE i.status NOT IN ('duplicate', 'rejected')
              AND i.latitude BETWEEN ? AND ?
              AND i.longitude BETWEEN ? AND ?
        """
        params: list[Any] = [lat - 0.003, lat + 0.003, lng - 0.003, lng + 0.003]
        if exclude_id is not None:
            sql += " AND i.id != ?"
            params.append(exclude_id)
        return self.db.query_all(sql, params)

    def _resolve_dept_id(self, category: str) -> int | None:
        code = CATEGORY_DEPT_CODE.get(category, "PUBLIC_WORKS")
        row = self.db.query_one("SELECT id FROM departments WHERE code = ?", (code,))
        if row:
            return int(row["id"])
        fallback = self.db.query_one("SELECT id FROM departments LIMIT 1")
        return int(fallback["id"]) if fallback else None

    def preview_ai(
        self,
        *,
        title: str,
        description: str,
        latitude: float | None = None,
        longitude: float | None = None,
        district: str = "Central",
        category: str | None = None,
        image_bytes: bytes | None = None,
        filename: str = "",
        perceptual_hash: str = "",
    ) -> dict[str, Any]:
        district_open = 0
        nearby = 0
        if latitude is not None and longitude is not None:
            district_open, nearby = self._district_and_cluster_context(district, latitude, longitude)
        analysis = self.ai.analyze_report(
            title=title or "",
            description=description or "",
            image_bytes=image_bytes,
            filename=filename,
            district_open_count=district_open,
            nearby_cluster_count=nearby,
            user_category=category,
        )
        duplicates: list[dict[str, Any]] = []
        if latitude is not None and longitude is not None and (title or description):
            cands = self._candidate_incidents_for_dup(latitude, longitude)
            duplicates = self.ai.find_duplicates(
                title=title or "",
                description=description or "",
                category=category or analysis["suggested_category"],
                latitude=latitude,
                longitude=longitude,
                perceptual_hash=perceptual_hash,
                candidates=cands,
            )
        analysis["duplicate_candidates"] = duplicates
        return analysis

    def _validate_coords(self, lat_raw: Any, lng_raw: Any) -> tuple[float, float]:
        try:
            lat = float(lat_raw)
            lng = float(lng_raw)
        except (TypeError, ValueError):
            raise ValidationError("Valid latitude and longitude coordinates are required.", field="latitude")
        if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lng <= 180.0):
            raise ValidationError("Coordinates are out of valid geographic bounds.", field="latitude")
        return round(lat, 6), round(lng, 6)

    def create_incident(
        self,
        *,
        user: dict[str, Any],
        data: dict[str, Any],
        photo_file: dict[str, Any] | None = None,
        ip_address: str = "",
    ) -> dict[str, Any]:
        title = (data.get("title") or "").strip()
        if len(title) < 4 or len(title) > 160:
            raise ValidationError("Title must be between 4 and 160 characters.", field="title")
        description = (data.get("description") or "").strip()
        if len(description) < 10 or len(description) > 4000:
            raise ValidationError("Description must be between 10 and 4000 characters.", field="description")
        lat, lng = self._validate_coords(data.get("latitude"), data.get("longitude"))
        address = (data.get("address") or "").strip()[:220]
        district = (data.get("district") or "Central").strip()[:80] or "Central"
        user_cat = (data.get("category") or "").strip().lower()
        if user_cat and user_cat not in ("auto", "") and user_cat not in CATEGORIES:
            raise ValidationError("Invalid issue category.", field="category")
        is_public = 1 if str(data.get("is_public", "true")).lower() not in ("0", "false", "no") else 0

        # Validate & sanitize photo (strips EXIF/GPS metadata) BEFORE inserting incident
        photo_meta: dict[str, Any] | None = None
        image_bytes: bytes | None = None
        clean_image_bytes: bytes | None = None
        image_mime = "image/jpeg"
        filename = ""
        if photo_file and photo_file.get("data"):
            image_bytes = photo_file["data"]
            filename = photo_file.get("filename", "")
            photo_meta, clean_image_bytes = validate_and_sanitize_image(
                image_bytes,
                filename,
                self.config.max_upload_bytes,
            )
            image_bytes = clean_image_bytes
            image_mime = photo_meta["mime_type"]

        # Run AI classification + severity/priority scoring
        district_open, nearby = self._district_and_cluster_context(district, lat, lng)
        ai_res = self.ai.analyze_report(
            title=title,
            description=description,
            image_bytes=image_bytes,
            image_mime=image_mime,
            filename=filename,
            district_open_count=district_open,
            nearby_cluster_count=nearby,
            user_category=None if user_cat in ("", "auto") else user_cat,
        )

        final_category = ai_res["suggested_category"] if user_cat in ("", "auto") else user_cat
        final_status = "triaged" if ai_res["confidence"] >= 0.70 else "submitted"
        dept_id = self._resolve_dept_id(final_category)

        # Default SLA due date derived from severity
        sla_hours = {"critical": 12, "high": 36, "medium": 72, "low": 120}.get(
            ai_res["suggested_severity"], 72
        )
        due_date = utc_iso(utc_now() + dt.timedelta(hours=sla_hours))

        if photo_meta and clean_image_bytes is not None:
            self.storage.put(photo_meta["storage_key"], clean_image_bytes, photo_meta["mime_type"])

        with self.db.transaction() as conn:
            tracking_code = self._next_tracking_code(conn)
            cur = conn.execute(
                """
                INSERT INTO incidents (
                    tracking_code, title, description, category, status,
                    severity, urgency_score, priority_score, reporter_id, department_id,
                    latitude, longitude, address, district, due_date,
                    ai_provider, ai_confidence, ai_suggested_category, ai_suggested_severity,
                    ai_explanation, ai_analyzed_at, is_public
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tracking_code,
                    title,
                    description,
                    final_category,
                    final_status,
                    ai_res["suggested_severity"],
                    ai_res["urgency_score"],
                    ai_res["priority_score"],
                    user["id"],
                    dept_id,
                    lat,
                    lng,
                    address,
                    district,
                    due_date,
                    ai_res["provider"],
                    ai_res["confidence"],
                    ai_res["suggested_category"],
                    ai_res["suggested_severity"],
                    json.dumps(ai_res["explanation"]),
                    utc_iso(),
                    self.db.expr_bool(bool(is_public)),
                ),
            )
            incident_id = int(cur.lastrowid)

            if photo_meta:
                conn.execute(
                    """
                    INSERT INTO incident_photos (
                        incident_id, photo_type, storage_key, original_name,
                        mime_type, size_bytes, sha256_hash, perceptual_hash,
                        width, height, uploaded_by_id
                    ) VALUES (?, 'report', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        incident_id,
                        photo_meta["storage_key"],
                        photo_meta["original_name"],
                        photo_meta["mime_type"],
                        photo_meta["size_bytes"],
                        photo_meta["sha256_hash"],
                        photo_meta["perceptual_hash"],
                        photo_meta["width"],
                        photo_meta["height"],
                        user["id"],
                    ),
                )

            conn.execute(
                """
                INSERT INTO status_history (incident_id, from_status, to_status, changed_by_id, note)
                VALUES (?, NULL, ?, ?, ?)
                """,
                (
                    incident_id,
                    final_status,
                    user["id"],
                    (
                        f"Report submitted. AI ({ai_res['provider']}) triaged as "
                        f"{CATEGORY_LABELS.get(final_category, final_category)} "
                        f"({ai_res['suggested_severity']}, {int(ai_res['confidence']*100)}% confidence)."
                    ),
                ),
            )

        # Duplicate detection pass
        cands = self._candidate_incidents_for_dup(lat, lng, exclude_id=incident_id)
        dups = self.ai.find_duplicates(
            title=title,
            description=description,
            category=final_category,
            latitude=lat,
            longitude=lng,
            perceptual_hash=(photo_meta["perceptual_hash"] if photo_meta else ""),
            candidates=cands,
        )
        for d in dups:
            self.db.execute(
                """
                INSERT OR IGNORE INTO duplicate_flags (
                    incident_id, candidate_incident_id, similarity_score,
                    distance_meters, text_similarity, image_similarity, reasons_json, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')
                """,
                (
                    incident_id,
                    d["candidate_incident_id"],
                    d["similarity_score"],
                    d["distance_meters"],
                    d["text_similarity"],
                    d["image_similarity"],
                    json.dumps(d["reasons"]),
                ),
            )

        # Notifications & audit log
        self.notifications.notify(
            user["id"],
            "report_received",
            f"Report received: {tracking_code}",
            f"Your report '{title}' has been logged and prioritized as {ai_res['suggested_severity']}.",
            incident_id,
        )
        self.notifications.notify_admins(
            "new_incident",
            f"New {ai_res['suggested_severity']} report: {tracking_code}",
            f"{title} ({district})" + (f" — {len(dups)} possible duplicate(s) flagged." if dups else ""),
            incident_id,
        )
        self.audit.log(
            user["id"],
            "incident.create",
            "incident",
            incident_id,
            {"tracking_code": tracking_code, "category": final_category, "duplicates_flagged": len(dups)},
            ip_address,
        )
        self._notify_change()

        return self.get_incident_detail(incident_id, user)

    def list_incidents(
        self,
        *,
        user: dict[str, Any] | None,
        scope: str = "public",
        status: str = "",
        category: str = "",
        severity: str = "",
        district: str = "",
        q: str = "",
        sort: str = "priority",
        bbox: str = "",
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        limit = max(1, min(300, int(limit)))
        offset = max(0, int(offset))
        is_admin = bool(user and user["role"] == "admin")
        is_staff = bool(user and user["role"] == "staff")

        where = ["1=1"]
        params: list[Any] = []

        if scope == "mine":
            if not user:
                return {"items": [], "total": 0}
            where.append("i.reporter_id = ?")
            params.append(user["id"])
        elif scope == "assigned":
            if not user or (not is_staff and not is_admin):
                raise ForbiddenError("Staff or administrator access required.")
            where.append("i.assigned_to_id = ?")
            params.append(user["id"])
        elif scope == "all":
            if not is_admin:
                raise ForbiddenError("Administrator access required.")
        else:
            where.append("i.is_public = 1")

        if status:
            st_list = [s.strip() for s in status.split(",") if s.strip() in VALID_STATUSES]
            if st_list:
                where.append(f"i.status IN ({','.join('?' * len(st_list))})")
                params.extend(st_list)
        if category and category in CATEGORIES:
            where.append("i.category = ?")
            params.append(category)
        if severity and severity in VALID_SEVERITIES:
            where.append("i.severity = ?")
            params.append(severity)
        if district:
            where.append("i.district = ?")
            params.append(district)
        if q:
            like = f"%{q.strip()}%"
            where.append("(i.title LIKE ? OR i.description LIKE ? OR i.tracking_code LIKE ? OR i.address LIKE ?)")
            params.extend([like, like, like, like])
        if bbox:
            parts = bbox.split(",")
            if len(parts) == 4:
                try:
                    min_lng, min_lat, max_lng, max_lat = [float(p) for p in parts]
                    where.append("i.latitude BETWEEN ? AND ? AND i.longitude BETWEEN ? AND ?")
                    params.extend([min_lat, max_lat, min_lng, max_lng])
                except ValueError:
                    pass

        order_map = {
            "priority": "i.priority_score DESC, i.created_at DESC",
            "newest": "i.created_at DESC, i.id DESC",
            "oldest": "i.created_at ASC, i.id ASC",
            "updated": "i.updated_at DESC",
            "upvotes": "i.upvote_count DESC, i.priority_score DESC",
        }
        order_sql = order_map.get(sort, order_map["priority"])

        where_sql = " AND ".join(where)
        base_from = """
            FROM incidents i
            LEFT JOIN users r ON r.id = i.reporter_id
            LEFT JOIN users s ON s.id = i.assigned_to_id
            LEFT JOIN departments d ON d.id = i.department_id
        """
        total_row = self.db.query_one(f"SELECT COUNT(*) AS c {base_from} WHERE {where_sql}", params)
        rows = self.db.query_all(
            f"""
            SELECT i.*,
                   r.full_name AS reporter_name, r.email AS reporter_email,
                   s.full_name AS assigned_to_name, s.email AS assigned_to_email,
                   d.name AS department_name,
                   (SELECT COUNT(*) FROM incident_photos p WHERE p.incident_id = i.id) AS photo_count,
                   (SELECT p.storage_key FROM incident_photos p WHERE p.incident_id = i.id AND p.photo_type = 'report' ORDER BY p.id ASC LIMIT 1) AS cover_photo,
                   (SELECT COUNT(*) FROM duplicate_flags df WHERE (df.incident_id = i.id OR df.candidate_incident_id = i.id) AND df.status = 'pending') AS pending_duplicates
            {base_from}
            WHERE {where_sql}
            ORDER BY {order_sql}
            LIMIT ? OFFSET ?
            """,
            params + [limit, offset],
        )
        items = [self._parse_incident_row(r, include_private=is_admin) for r in rows]
        return {"items": items, "total": int(total_row["c"]) if total_row else 0}

    def get_incident_detail(self, incident_id: int, user: dict[str, Any] | None) -> dict[str, Any]:
        row = self.db.query_one(
            """
            SELECT i.*,
                   r.full_name AS reporter_name, r.email AS reporter_email,
                   s.full_name AS assigned_to_name, s.email AS assigned_to_email, s.job_title AS assigned_to_title,
                   v.full_name AS verified_by_name,
                   d.name AS department_name
            FROM incidents i
            LEFT JOIN users r ON r.id = i.reporter_id
            LEFT JOIN users s ON s.id = i.assigned_to_id
            LEFT JOIN users v ON v.id = i.verified_by_id
            LEFT JOIN departments d ON d.id = i.department_id
            WHERE i.id = ?
            """,
            (incident_id,),
        )
        if not row:
            raise NotFoundError("Incident not found.")

        is_admin = bool(user and user["role"] == "admin")
        is_owner = bool(user and user["id"] == row["reporter_id"])
        is_assigned = bool(user and row["assigned_to_id"] and user["id"] == row["assigned_to_id"])
        is_staff = bool(user and user["role"] == "staff")

        if not row["is_public"] and not (is_admin or is_owner or is_assigned):
            raise ForbiddenError("You do not have permission to view this incident.")

        inc = self._parse_incident_row(row, include_private=(is_admin or is_owner or is_assigned))
        inc["photos"] = self.db.query_all(
            """
            SELECT p.id, p.photo_type, p.storage_key, p.original_name, p.mime_type,
                   p.size_bytes, p.width, p.height, p.created_at, u.full_name AS uploaded_by_name
            FROM incident_photos p
            LEFT JOIN users u ON u.id = p.uploaded_by_id
            WHERE p.incident_id = ?
            ORDER BY p.created_at ASC, p.id ASC
            """,
            (incident_id,),
        )
        inc["history"] = self.db.query_all(
            """
            SELECT h.id, h.from_status, h.to_status, h.note, h.created_at,
                   u.full_name AS changed_by_name, u.role AS changed_by_role
            FROM status_history h
            LEFT JOIN users u ON u.id = h.changed_by_id
            WHERE h.incident_id = ?
            ORDER BY h.created_at ASC, h.id ASC
            """,
            (incident_id,),
        )
        comment_sql = """
            SELECT c.id, c.body, c.is_internal, c.created_at,
                   u.full_name AS author_name, u.role AS author_role, u.avatar_initials
            FROM incident_comments c
            LEFT JOIN users u ON u.id = c.author_id
            WHERE c.incident_id = ?
        """
        if not (is_admin or is_assigned or is_staff):
            comment_sql += " AND c.is_internal = 0"
        comment_sql += " ORDER BY c.created_at ASC, c.id ASC"
        inc["comments"] = self.db.query_all(comment_sql, (incident_id,))

        if user:
            uv = self.db.query_one(
                "SELECT 1 AS yes FROM incident_upvotes WHERE incident_id = ? AND user_id = ?",
                (incident_id, user["id"]),
            )
            inc["user_has_upvoted"] = bool(uv)
        else:
            inc["user_has_upvoted"] = False

        if is_admin:
            flags = self.db.query_all(
                """
                SELECT df.*, c.tracking_code AS candidate_tracking_code, c.title AS candidate_title,
                       c.status AS candidate_status, c.category AS candidate_category
                FROM duplicate_flags df
                JOIN incidents c ON c.id = df.candidate_incident_id
                WHERE df.incident_id = ?
                ORDER BY df.similarity_score DESC
                """,
                (incident_id,),
            )
            for f in flags:
                try:
                    f["reasons"] = json.loads(f.pop("reasons_json") or "[]")
                except Exception:
                    f["reasons"] = []
            inc["duplicate_flags"] = flags
        else:
            inc["duplicate_flags"] = []

        inc["can_manage"] = is_admin
        inc["can_work"] = is_admin or is_assigned
        return inc

    def assign_incident(
        self,
        *,
        incident_id: int,
        actor: dict[str, Any],
        data: dict[str, Any],
        ip_address: str = "",
    ) -> dict[str, Any]:
        inc = self.db.query_one("SELECT * FROM incidents WHERE id = ?", (incident_id,))
        if not inc:
            raise NotFoundError("Incident not found.")
        try:
            staff_id = int(data.get("assigned_to_id"))
        except (TypeError, ValueError):
            raise ValidationError("Please select a valid maintenance staff member.", field="assigned_to_id")

        staff = self.db.query_one(
            "SELECT * FROM users WHERE id = ? AND role IN ('staff', 'admin') AND is_active = 1",
            (staff_id,),
        )
        if not staff:
            raise ValidationError("Selected user is not an active staff member.", field="assigned_to_id")

        severity = inc["severity"]
        if data.get("severity") in VALID_SEVERITIES:
            severity = data["severity"]
        priority = inc["priority_score"]
        if data.get("priority_score") not in (None, ""):
            try:
                priority = max(1, min(100, int(data["priority_score"])))
            except ValueError:
                raise ValidationError("Priority must be a number between 1 and 100.", field="priority_score")
        due_date = data.get("due_date") or inc["due_date"]
        note = (data.get("note") or f"Assigned to {staff['full_name']}").strip()[:500]
        new_status = "assigned" if inc["status"] in ("submitted", "triaged", "reopened", "assigned") else inc["status"]

        with self.db.transaction() as conn:
            conn.execute(
                """
                UPDATE incidents
                SET assigned_to_id = ?, department_id = COALESCE(?, department_id),
                    severity = ?, priority_score = ?, due_date = ?, status = ?
                WHERE id = ?
                """,
                (staff_id, staff["department_id"], severity, priority, due_date, new_status, incident_id),
            )
            conn.execute(
                """
                INSERT INTO status_history (incident_id, from_status, to_status, changed_by_id, note)
                VALUES (?, ?, ?, ?, ?)
                """,
                (incident_id, inc["status"], new_status, actor["id"], note),
            )

        self.notifications.notify(
            staff_id,
            "task_assigned",
            f"New task assigned: {inc['tracking_code']}",
            f"{inc['title']} ({severity}, priority {priority}).",
            incident_id,
        )
        self.notifications.notify(
            inc["reporter_id"],
            "status_update",
            f"Update on {inc['tracking_code']}: Assigned",
            f"Your report has been assigned to a maintenance team member ({staff['full_name']}).",
            incident_id,
        )
        self.audit.log(
            actor["id"],
            "incident.assign",
            "incident",
            incident_id,
            {"assigned_to_id": staff_id, "severity": severity, "priority": priority},
            ip_address,
        )
        self._notify_change()
        return self.get_incident_detail(incident_id, actor)

    def transition_status(
        self,
        *,
        incident_id: int,
        actor: dict[str, Any],
        target_status: str,
        note: str = "",
        ip_address: str = "",
    ) -> dict[str, Any]:
        inc = self.db.query_one("SELECT * FROM incidents WHERE id = ?", (incident_id,))
        if not inc:
            raise NotFoundError("Incident not found.")
        target = (target_status or "").strip().lower()
        if target not in VALID_STATUSES:
            raise ValidationError("Invalid status.", field="status")

        is_admin = actor["role"] == "admin"
        is_assigned = bool(inc["assigned_to_id"] and actor["id"] == inc["assigned_to_id"])

        if not is_admin:
            if not is_assigned:
                raise ForbiddenError("Only the assigned staff member or an administrator can update status.")
            if target not in STAFF_ALLOWED_TARGETS:
                raise ForbiddenError("Staff may only move tasks to 'in_progress' or 'pending_verification'.")

        allowed = TRANSITIONS.get(inc["status"], set())
        if target not in allowed and target != inc["status"]:
            raise ValidationError(f"Cannot transition from '{inc['status']}' to '{target}'.")

        clean_note = (note or f"Status updated to {target.replace('_', ' ')}").strip()[:600]
        now_s = utc_iso()
        with self.db.transaction() as conn:
            if target == "resolved":
                conn.execute(
                    """
                    UPDATE incidents
                    SET status = ?, resolved_at = ?, verified_by_id = ?, verified_at = ?, resolution_note = ?
                    WHERE id = ?
                    """,
                    (target, now_s, actor["id"], now_s, clean_note, incident_id),
                )
            elif target == "pending_verification":
                conn.execute(
                    "UPDATE incidents SET status = ?, resolution_note = ? WHERE id = ?",
                    (target, clean_note, incident_id),
                )
            elif target == "reopened":
                conn.execute(
                    "UPDATE incidents SET status = ?, resolved_at = NULL, verified_at = NULL, verified_by_id = NULL WHERE id = ?",
                    (target, incident_id),
                )
            else:
                conn.execute("UPDATE incidents SET status = ? WHERE id = ?", (target, incident_id))

            conn.execute(
                """
                INSERT INTO status_history (incident_id, from_status, to_status, changed_by_id, note)
                VALUES (?, ?, ?, ?, ?)
                """,
                (incident_id, inc["status"], target, actor["id"], clean_note),
            )

        self.notifications.notify(
            inc["reporter_id"],
            "status_update",
            f"{inc['tracking_code']} is now {target.replace('_', ' ').title()}",
            clean_note,
            incident_id,
        )
        if target == "pending_verification":
            self.notifications.notify_admins(
                "verification_needed",
                f"Verification required: {inc['tracking_code']}",
                f"{actor['full_name']} submitted completion evidence for '{inc['title']}'.",
                incident_id,
            )
        self.audit.log(
            actor["id"],
            "incident.transition",
            "incident",
            incident_id,
            {"from": inc["status"], "to": target},
            ip_address,
        )
        self._notify_change()
        return self.get_incident_detail(incident_id, actor)

    def verify_incident(
        self,
        *,
        incident_id: int,
        actor: dict[str, Any],
        decision: str,
        note: str = "",
        ip_address: str = "",
    ) -> dict[str, Any]:
        dec = (decision or "").strip().lower()
        if dec not in ("approve", "rework"):
            raise ValidationError("Decision must be 'approve' or 'rework'.", field="decision")
        inc = self.db.query_one("SELECT * FROM incidents WHERE id = ?", (incident_id,))
        if not inc:
            raise NotFoundError("Incident not found.")
        if dec == "approve":
            return self.transition_status(
                incident_id=incident_id,
                actor=actor,
                target_status="resolved",
                note=note or "Completion verified and approved by administrator.",
                ip_address=ip_address,
            )
        res = self.transition_status(
            incident_id=incident_id,
            actor=actor,
            target_status="in_progress",
            note=note or "Rework requested by administrator after reviewing completion evidence.",
            ip_address=ip_address,
        )
        if inc.get("assigned_to_id"):
            self.notifications.notify(
                inc["assigned_to_id"],
                "rework_requested",
                f"Rework requested: {inc['tracking_code']}",
                note or "Administrator requested additional work before closing.",
                incident_id,
            )
        return res

    def update_metadata(
        self,
        *,
        incident_id: int,
        actor: dict[str, Any],
        data: dict[str, Any],
        ip_address: str = "",
    ) -> dict[str, Any]:
        inc = self.db.query_one("SELECT * FROM incidents WHERE id = ?", (incident_id,))
        if not inc:
            raise NotFoundError("Incident not found.")
        updates: list[str] = []
        params: list[Any] = []
        if data.get("category") in CATEGORIES:
            updates.append("category = ?")
            params.append(data["category"])
            updates.append("department_id = ?")
            params.append(self._resolve_dept_id(data["category"]))
        if data.get("severity") in VALID_SEVERITIES:
            updates.append("severity = ?")
            params.append(data["severity"])
        if "priority_score" in data and data["priority_score"] not in (None, ""):
            try:
                ps = max(1, min(100, int(data["priority_score"])))
            except (TypeError, ValueError):
                raise ValidationError("Priority must be a number between 1 and 100.", field="priority_score")
            updates.append("priority_score = ?")
            params.append(ps)
        if "due_date" in data:
            updates.append("due_date = ?")
            params.append(data["due_date"] or None)
        if "resolution_note" in data:
            updates.append("resolution_note = ?")
            params.append(str(data["resolution_note"] or "").strip()[:600])
        if "is_public" in data:
            updates.append("is_public = ?")
            params.append(self.db.expr_bool(data["is_public"] in (True, 1, "1", "true")))
        if updates:
            params.append(incident_id)
            self.db.execute(f"UPDATE incidents SET {', '.join(updates)} WHERE id = ?", params)
            self.audit.log(actor["id"], "incident.update", "incident", incident_id, {"fields": list(data.keys())}, ip_address)
            self._notify_change()
        return self.get_incident_detail(incident_id, actor)

    def add_photo(
        self,
        *,
        incident_id: int,
        actor: dict[str, Any],
        photo_file: dict[str, Any],
        photo_type: str = "report",
        ip_address: str = "",
    ) -> dict[str, Any]:
        inc = self.db.query_one("SELECT * FROM incidents WHERE id = ?", (incident_id,))
        if not inc:
            raise NotFoundError("Incident not found.")
        is_admin = actor["role"] == "admin"
        is_owner = actor["id"] == inc["reporter_id"]
        is_assigned = bool(inc["assigned_to_id"] and actor["id"] == inc["assigned_to_id"])
        ptype = (photo_type or "report").strip().lower()
        if ptype not in ("report", "progress", "completion"):
            raise ValidationError("Invalid photo type.", field="photo_type")
        if ptype in ("progress", "completion") and not (is_admin or is_assigned):
            raise ForbiddenError("Only assigned maintenance staff or admins can upload completion evidence.")
        if ptype == "report" and not (is_admin or is_owner or is_assigned):
            raise ForbiddenError("You cannot attach photos to this report.")

        meta, clean_bytes = validate_and_sanitize_image(
            photo_file["data"],
            photo_file.get("filename", "photo.jpg"),
            self.config.max_upload_bytes,
        )
        self.storage.put(meta["storage_key"], clean_bytes, meta["mime_type"])
        pid = self.db.execute(
            """
            INSERT INTO incident_photos (
                incident_id, photo_type, storage_key, original_name, mime_type,
                size_bytes, sha256_hash, perceptual_hash, width, height, uploaded_by_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                incident_id,
                ptype,
                meta["storage_key"],
                meta["original_name"],
                meta["mime_type"],
                meta["size_bytes"],
                meta["sha256_hash"],
                meta["perceptual_hash"],
                meta["width"],
                meta["height"],
                actor["id"],
            ),
        )
        self.audit.log(actor["id"], "incident.photo_upload", "incident", incident_id, {"photo_id": pid, "type": ptype}, ip_address)
        return {"id": pid, "photo_type": ptype, **meta}

    def add_comment(
        self,
        *,
        incident_id: int,
        actor: dict[str, Any],
        body: str,
        is_internal: bool = False,
    ) -> dict[str, Any]:
        inc = self.db.query_one("SELECT * FROM incidents WHERE id = ?", (incident_id,))
        if not inc:
            raise NotFoundError("Incident not found.")
        text = (body or "").strip()
        if not text or len(text) > 2000:
            raise ValidationError("Comment must be between 1 and 2000 characters.", field="body")
        internal_flag = 1 if (is_internal and actor["role"] in ("staff", "admin")) else 0
        if is_internal and actor["role"] not in ("staff", "admin"):
            raise ForbiddenError("Only staff or administrators may post internal notes.")
        cid = self.db.execute(
            "INSERT INTO incident_comments (incident_id, author_id, body, is_internal) VALUES (?, ?, ?, ?)",
            (incident_id, actor["id"], text, self.db.expr_bool(bool(internal_flag))),
        )
        if not internal_flag and actor["id"] != inc["reporter_id"]:
            self.notifications.notify(
                inc["reporter_id"],
                "comment",
                f"New update on {inc['tracking_code']}",
                f"{actor['full_name']}: {text[:140]}",
                incident_id,
            )
        return self.db.query_one(
            """
            SELECT c.id, c.body, c.is_internal, c.created_at,
                   u.full_name AS author_name, u.role AS author_role, u.avatar_initials
            FROM incident_comments c
            LEFT JOIN users u ON u.id = c.author_id
            WHERE c.id = ?
            """,
            (cid,),
        )

    def toggle_upvote(self, incident_id: int, user: dict[str, Any]) -> dict[str, Any]:
        inc = self.db.query_one("SELECT id, is_public, reporter_id FROM incidents WHERE id = ?", (incident_id,))
        if not inc:
            raise NotFoundError("Incident not found.")
        with self.db.transaction() as conn:
            exists = conn.execute(
                "SELECT 1 FROM incident_upvotes WHERE incident_id = ? AND user_id = ?",
                (incident_id, user["id"]),
            ).fetchone()
            if exists:
                conn.execute("DELETE FROM incident_upvotes WHERE incident_id = ? AND user_id = ?", (incident_id, user["id"]))
                upvoted = False
            else:
                conn.execute("INSERT INTO incident_upvotes (incident_id, user_id) VALUES (?, ?)", (incident_id, user["id"]))
                upvoted = True
            cnt = conn.execute("SELECT COUNT(*) FROM incident_upvotes WHERE incident_id = ?", (incident_id,)).fetchone()[0]
            conn.execute("UPDATE incidents SET upvote_count = ? WHERE id = ?", (cnt, incident_id))
        return {"upvoted": upvoted, "upvote_count": int(cnt)}

    def list_duplicates(self, status: str = "pending") -> list[dict[str, Any]]:
        sql = """
            SELECT df.*,
                   i.tracking_code AS incident_code, i.title AS incident_title, i.status AS incident_status, i.category AS incident_category,
                   c.tracking_code AS candidate_code, c.title AS candidate_title, c.status AS candidate_status, c.category AS candidate_category
            FROM duplicate_flags df
            JOIN incidents i ON i.id = df.incident_id
            JOIN incidents c ON c.id = df.candidate_incident_id
        """
        params: list[Any] = []
        if status in ("pending", "confirmed", "dismissed"):
            sql += " WHERE df.status = ?"
            params.append(status)
        sql += " ORDER BY df.similarity_score DESC, df.created_at DESC LIMIT 100"
        rows = self.db.query_all(sql, params)
        for r in rows:
            try:
                r["reasons"] = json.loads(r.pop("reasons_json") or "[]")
            except Exception:
                r["reasons"] = []
        return rows

    def resolve_duplicate(
        self, flag_id: int, actor: dict[str, Any], decision: str, ip_address: str = ""
    ) -> dict[str, Any]:
        dec = (decision or "").strip().lower()
        if dec not in ("confirm", "dismiss"):
            raise ValidationError("Decision must be 'confirm' or 'dismiss'.", field="decision")
        flag = self.db.query_one("SELECT * FROM duplicate_flags WHERE id = ?", (flag_id,))
        if not flag:
            raise NotFoundError("Duplicate flag not found.")
        now_s = utc_iso()
        new_state = "confirmed" if dec == "confirm" else "dismissed"
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE duplicate_flags SET status = ?, reviewed_by_id = ?, reviewed_at = ? WHERE id = ?",
                (new_state, actor["id"], now_s, flag_id),
            )
            if dec == "confirm":
                prev_row = conn.execute(
                    "SELECT status FROM incidents WHERE id = ?",
                    (flag["incident_id"],),
                ).fetchone()
                prev_status = (prev_row["status"] if isinstance(prev_row, dict) else prev_row[0]) if prev_row else None
                conn.execute(
                    "UPDATE incidents SET status = 'duplicate', duplicate_of_id = ? WHERE id = ?",
                    (flag["candidate_incident_id"], flag["incident_id"]),
                )
                conn.execute(
                    """
                    INSERT INTO status_history (incident_id, from_status, to_status, changed_by_id, note)
                    VALUES (?, ?, 'duplicate', ?, ?)
                    """,
                    (
                        flag["incident_id"],
                        prev_status,
                        actor["id"],
                        f"Confirmed duplicate of incident #{flag['candidate_incident_id']} ({int(flag['similarity_score']*100)}% match).",
                    ),
                )
        if dec == "confirm":
            inc = self.db.query_one("SELECT reporter_id, tracking_code FROM incidents WHERE id = ?", (flag["incident_id"],))
            cand = self.db.query_one("SELECT tracking_code FROM incidents WHERE id = ?", (flag["candidate_incident_id"],))
            if inc and cand:
                self.notifications.notify(
                    inc["reporter_id"],
                    "duplicate_merged",
                    f"{inc['tracking_code']} linked to {cand['tracking_code']}",
                    "Your report matched an existing open incident and was linked so crews coordinate faster.",
                    flag["incident_id"],
                )
        self.audit.log(actor["id"], f"duplicate.{new_state}", "duplicate_flag", flag_id, {}, ip_address)
        self._notify_change()
        return {"id": flag_id, "status": new_state}

    def get_photo_bytes(self, key: str) -> bytes | None:
        return self.storage.get(key)

    def reanalyze_incident(self, incident_id: int, actor: dict[str, Any]) -> dict[str, Any]:
        inc = self.db.query_one("SELECT * FROM incidents WHERE id = ?", (incident_id,))
        if not inc:
            raise NotFoundError("Incident not found.")
        photo_row = self.db.query_one(
            """
            SELECT storage_key, mime_type, original_name FROM incident_photos
            WHERE incident_id = ? AND photo_type = 'report'
            ORDER BY id ASC LIMIT 1
            """,
            (incident_id,),
        )
        img_bytes = None
        img_mime = "image/jpeg"
        img_name = ""
        if photo_row:
            img_bytes = self.storage.get(photo_row["storage_key"])
            img_mime = photo_row["mime_type"]
            img_name = photo_row["original_name"]
        district_open, nearby = self._district_and_cluster_context(inc["district"], inc["latitude"], inc["longitude"])
        res = self.ai.analyze_report(
            title=inc["title"],
            description=inc["description"],
            image_bytes=img_bytes,
            image_mime=img_mime,
            filename=img_name,
            district_open_count=district_open,
            nearby_cluster_count=nearby,
            user_category=inc["category"],
        )
        self.db.execute(
            """
            UPDATE incidents
            SET ai_provider = ?, ai_confidence = ?, ai_suggested_category = ?,
                ai_suggested_severity = ?, ai_explanation = ?, ai_analyzed_at = ?,
                urgency_score = ?, priority_score = ?
            WHERE id = ?
            """,
            (
                res["provider"],
                res["confidence"],
                res["suggested_category"],
                res["suggested_severity"],
                json.dumps(res["explanation"]),
                utc_iso(),
                res["urgency_score"],
                res["priority_score"],
                incident_id,
            ),
        )
        self._notify_change()
        return self.get_incident_detail(incident_id, actor)

    def export_csv(
        self,
        *,
        status: str = "",
        category: str = "",
        severity: str = "",
        district: str = "",
        q: str = "",
    ) -> bytes:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "Tracking Code", "Title", "Category", "Status", "Severity",
                "Priority Score", "District", "Address", "Latitude", "Longitude",
                "Assigned To", "AI Provider", "AI Confidence", "Created At", "Resolved At",
            ]
        )
        offset = 0
        page_size = 300
        while True:
            res = self.list_incidents(
                user={"role": "admin", "id": 0},
                scope="all",
                status=status,
                category=category,
                severity=severity,
                district=district,
                q=q,
                sort="newest",
                limit=page_size,
                offset=offset,
            )
            batch = res["items"]
            if not batch:
                break
            for i in batch:
                writer.writerow(
                    [
                        sanitize_csv_cell(i["tracking_code"]),
                        sanitize_csv_cell(i["title"]),
                        sanitize_csv_cell(i["category"]),
                        sanitize_csv_cell(i["status"]),
                        sanitize_csv_cell(i["severity"]),
                        i["priority_score"],
                        sanitize_csv_cell(i["district"]),
                        sanitize_csv_cell(i["address"]),
                        i["latitude"],
                        i["longitude"],
                        sanitize_csv_cell(i.get("assigned_to_name") or ""),
                        sanitize_csv_cell(i.get("ai_provider") or ""),
                        i.get("ai_confidence") or 0,
                        i["created_at"],
                        i.get("resolved_at") or "",
                    ]
                )
            if len(batch) < page_size:
                break
            offset += page_size
        return buf.getvalue().encode("utf-8-sig")

    def open311_services(self) -> list[dict[str, Any]]:
        return [
            {
                "service_code": code,
                "service_name": CATEGORY_LABELS[code],
                "description": f"Report {CATEGORY_LABELS[code].lower()} issues via CivicPulse.",
                "metadata": False,
                "type": "realtime",
                "group": CATEGORY_DEPT_CODE.get(code, "PUBLIC_WORKS"),
            }
            for code in CATEGORIES
        ]

    def open311_requests(self) -> list[dict[str, Any]]:
        rows = self.list_incidents(user=None, scope="public", sort="newest", limit=100)["items"]
        out = []
        for r in rows:
            out.append(
                {
                    "service_request_id": r["tracking_code"],
                    "status": "closed" if r["status"] in ("resolved", "duplicate", "rejected") else "open",
                    "status_notes": r["status"],
                    "service_name": CATEGORY_LABELS.get(r["category"], r["category"]),
                    "service_code": r["category"],
                    "description": r["description"],
                    "requested_datetime": r["created_at"],
                    "updated_datetime": r["updated_at"],
                    "address": r["address"],
                    "lat": r["latitude"],
                    "long": r["longitude"],
                }
            )
        return out
