"""REST API route registration wiring all services, RBAC, and CSRF protection (Agent 7 & Agent 8)."""
from __future__ import annotations

from . import APP_VERSION
from .ai.local_engine import CATEGORIES, CATEGORY_LABELS
from .ai.service import AIService
from .config import Config
from .db import Database
from .errors import NotFoundError, ValidationError
from .http_core import Request, Response, Router
from .security import (
    SESSION_COOKIE_NAME,
    STORAGE_KEY_RE,
    require_auth,
    require_csrf,
    require_role,
)
from .services.analytics_service import AnalyticsService
from .services.auth_service import AuthService
from .services.notification_service import AuditService, NotificationService
from .services.report_service import ReportService
from .services.user_service import UserService


def _parse_int(val: str, name: str = "id") -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        raise ValidationError(f"Invalid {name}.")


def build_router(
    *,
    db: Database,
    config: Config,
    ai: AIService,
    auth: AuthService,
    users: UserService,
    reports: ReportService,
    notifications: NotificationService,
    audit: AuditService,
    analytics: AnalyticsService,
) -> Router:
    r = Router()

    # --- Health & Readiness ---
    def health(_req: Request) -> Response:
        return Response.json(
            {
                "status": "ok",
                "app": "CivicPulse",
                "version": APP_VERSION,
                "ai": ai.status(),
                "map_center": {"lat": config.map_center_lat, "lng": config.map_center_lng},
            }
        )

    def ready(_req: Request) -> Response:
        ok = db.ping()
        return Response.json(
            {
                "status": "ready" if ok else "degraded",
                "database": "ok" if ok else "unreachable",
                "migrations": db.get_applied_migrations(),
            },
            status=200 if ok else 503,
        )

    r.get("/api/health", health)
    r.get("/api/ready", ready)
    r.get("/api/meta", lambda _req: Response.json({
        "categories": [{"code": c, "label": CATEGORY_LABELS[c]} for c in CATEGORIES],
        "severities": ["low", "medium", "high", "critical"],
        "districts": ["Downtown", "Midtown", "Harbor District", "Westside", "Eastside", "Northpark"],
        "map_center": {"lat": config.map_center_lat, "lng": config.map_center_lng},
        "ai_status": ai.status(),
    }))

    # --- Auth ---
    def register(req: Request) -> Response:
        d = req.json()
        user, token, csrf = auth.register_citizen(
            full_name=d.get("full_name", ""),
            email=d.get("email", ""),
            password=d.get("password", ""),
            phone=d.get("phone", ""),
            ip_address=req.client_ip,
            user_agent=req.header("user-agent"),
        )
        resp = Response.json({"user": user, "csrf_token": csrf}, status=201)
        resp.set_cookie(
            SESSION_COOKIE_NAME, token, max_age=config.session_ttl_hours * 3600, secure=config.cookie_secure
        )
        return resp

    def login(req: Request) -> Response:
        d = req.json()
        user, token, csrf = auth.login(
            email=d.get("email", ""),
            password=d.get("password", ""),
            ip_address=req.client_ip,
            user_agent=req.header("user-agent"),
        )
        resp = Response.json({"user": user, "csrf_token": csrf})
        resp.set_cookie(
            SESSION_COOKIE_NAME, token, max_age=config.session_ttl_hours * 3600, secure=config.cookie_secure
        )
        return resp

    def logout(req: Request) -> Response:
        if req.session:
            require_csrf(req.session, req.header("x-csrf-token"))
        auth.logout(req.cookies.get(SESSION_COOKIE_NAME), req.user["id"] if req.user else None, req.client_ip)
        resp = Response.json({"ok": True})
        resp.set_cookie(SESSION_COOKIE_NAME, "", max_age=0, secure=config.cookie_secure)
        return resp

    def me(req: Request) -> Response:
        if not req.user or not req.session:
            return Response.json({"user": None, "csrf_token": None, "unread_notifications": 0})
        notif_row = db.query_one(
            "SELECT COUNT(*) AS c FROM notifications WHERE user_id = ? AND is_read = 0",
            (req.user["id"],),
        )
        return Response.json(
            {
                "user": req.user,
                "csrf_token": req.session["csrf_token"],
                "unread_notifications": int(notif_row["c"]) if notif_row else 0,
            }
        )

    r.post("/api/auth/register", register)
    r.post("/api/auth/login", login)
    r.post("/api/auth/logout", logout)
    r.get("/api/auth/me", me)

    # --- Incidents ---
    def list_incidents(req: Request) -> Response:
        scope = req.q("scope", "public")
        res = reports.list_incidents(
            user=req.user,
            scope=scope,
            status=req.q("status"),
            category=req.q("category"),
            severity=req.q("severity"),
            district=req.q("district"),
            q=req.q("q"),
            sort=req.q("sort", "priority"),
            bbox=req.q("bbox"),
            limit=int(req.q("limit", "100") or 100),
            offset=int(req.q("offset", "0") or 0),
        )
        return Response.json(res)

    def export_csv(req: Request) -> Response:
        require_role(req.user, {"admin"})
        csv_bytes = reports.export_csv()
        return Response.bytes(
            csv_bytes,
            "text/csv; charset=utf-8",
            headers=[("Content-Disposition", 'attachment; filename="civicpulse-incidents.csv"')],
            is_api=True,
        )

    def create_incident(req: Request) -> Response:
        user = require_auth(req.user)
        require_csrf(req.session, req.header("x-csrf-token"))
        ctype = req.header("content-type").lower()
        photo_file = None
        if "multipart/form-data" in ctype:
            fields, files = req.parse_multipart()
            data = fields
            photo_file = next((f for f in files if f["field"] == "photo"), None)
        else:
            data = req.json()
        inc = reports.create_incident(user=user, data=data, photo_file=photo_file, ip_address=req.client_ip)
        return Response.json(inc, status=201)

    def get_incident(req: Request) -> Response:
        inc_id = _parse_int(req.params["id"])
        return Response.json(reports.get_incident_detail(inc_id, req.user))

    def patch_incident(req: Request) -> Response:
        user = require_role(req.user, {"admin"})
        require_csrf(req.session, req.header("x-csrf-token"))
        inc_id = _parse_int(req.params["id"])
        return Response.json(reports.update_metadata(incident_id=inc_id, actor=user, data=req.json(), ip_address=req.client_ip))

    def assign_incident(req: Request) -> Response:
        user = require_role(req.user, {"admin"})
        require_csrf(req.session, req.header("x-csrf-token"))
        inc_id = _parse_int(req.params["id"])
        return Response.json(reports.assign_incident(incident_id=inc_id, actor=user, data=req.json(), ip_address=req.client_ip))

    def transition_incident(req: Request) -> Response:
        user = require_role(req.user, {"staff", "admin"})
        require_csrf(req.session, req.header("x-csrf-token"))
        inc_id = _parse_int(req.params["id"])
        d = req.json()
        return Response.json(
            reports.transition_status(
                incident_id=inc_id,
                actor=user,
                target_status=d.get("status", ""),
                note=d.get("note", ""),
                ip_address=req.client_ip,
            )
        )

    def verify_incident(req: Request) -> Response:
        user = require_role(req.user, {"admin"})
        require_csrf(req.session, req.header("x-csrf-token"))
        inc_id = _parse_int(req.params["id"])
        d = req.json()
        return Response.json(
            reports.verify_incident(
                incident_id=inc_id,
                actor=user,
                decision=d.get("decision", ""),
                note=d.get("note", ""),
                ip_address=req.client_ip,
            )
        )

    def upload_photo(req: Request) -> Response:
        user = require_auth(req.user)
        require_csrf(req.session, req.header("x-csrf-token"))
        inc_id = _parse_int(req.params["id"])
        fields, files = req.parse_multipart()
        photo_file = next((f for f in files if f["field"] == "photo"), None)
        if not photo_file:
            raise ValidationError("Please attach an image file in the 'photo' field.", field="photo")
        res = reports.add_photo(
            incident_id=inc_id,
            actor=user,
            photo_file=photo_file,
            photo_type=fields.get("photo_type", "report"),
            ip_address=req.client_ip,
        )
        return Response.json(res, status=201)

    def serve_photo(req: Request) -> Response:
        key = req.params["key"]
        if not STORAGE_KEY_RE.match(key):
            raise NotFoundError("Photo not found.")
        row = db.query_one(
            """
            SELECT p.mime_type, p.storage_key, i.is_public, i.reporter_id, i.assigned_to_id
            FROM incident_photos p
            JOIN incidents i ON i.id = p.incident_id
            WHERE p.storage_key = ?
            """,
            (key,),
        )
        if not row:
            raise NotFoundError("Photo not found.")
        if not row["is_public"]:
            u = require_auth(req.user)
            if u["role"] != "admin" and u["id"] not in (row["reporter_id"], row["assigned_to_id"]):
                raise NotFoundError("Photo not found.")
        fp = (config.upload_dir / key).resolve()
        if fp.parent != config.upload_dir.resolve() or not fp.is_file():
            raise NotFoundError("Photo file missing.")
        return Response.bytes(
            fp.read_bytes(),
            row["mime_type"],
            headers=[("Cache-Control", "public, max-age=86400")],
            is_api=False,
        )

    def add_comment(req: Request) -> Response:
        user = require_auth(req.user)
        require_csrf(req.session, req.header("x-csrf-token"))
        inc_id = _parse_int(req.params["id"])
        d = req.json()
        return Response.json(
            reports.add_comment(
                incident_id=inc_id,
                actor=user,
                body=d.get("body", ""),
                is_internal=bool(d.get("is_internal", False)),
            ),
            status=201,
        )

    def toggle_upvote(req: Request) -> Response:
        user = require_auth(req.user)
        require_csrf(req.session, req.header("x-csrf-token"))
        inc_id = _parse_int(req.params["id"])
        return Response.json(reports.toggle_upvote(inc_id, user))

    r.get("/api/incidents/export.csv", export_csv)
    r.get("/api/incidents", list_incidents)
    r.post("/api/incidents", create_incident)
    r.get("/api/incidents/:id", get_incident)
    r.patch("/api/incidents/:id", patch_incident)
    r.post("/api/incidents/:id/assign", assign_incident)
    r.post("/api/incidents/:id/transition", transition_incident)
    r.post("/api/incidents/:id/verify", verify_incident)
    r.post("/api/incidents/:id/photos", upload_photo)
    r.get("/api/photos/:key", serve_photo)
    r.post("/api/incidents/:id/comments", add_comment)
    r.post("/api/incidents/:id/upvote", toggle_upvote)

    # --- AI & Duplicates ---
    def ai_preview(req: Request) -> Response:
        user = require_auth(req.user)
        require_csrf(req.session, req.header("x-csrf-token"))
        d = req.json()
        lat = d.get("latitude")
        lng = d.get("longitude")
        try:
            lat_f = float(lat) if lat not in (None, "") else None
            lng_f = float(lng) if lng not in (None, "") else None
        except ValueError:
            lat_f, lng_f = None, None
        return Response.json(
            reports.preview_ai(
                title=d.get("title", ""),
                description=d.get("description", ""),
                latitude=lat_f,
                longitude=lng_f,
                district=d.get("district", "Central"),
                category=d.get("category"),
            )
        )

    def ai_reanalyze(req: Request) -> Response:
        user = require_role(req.user, {"admin"})
        require_csrf(req.session, req.header("x-csrf-token"))
        return Response.json(reports.reanalyze_incident(_parse_int(req.params["id"]), user))

    def hotspots(_req: Request) -> Response:
        rows = db.query_all(
            "SELECT id, latitude, longitude, severity, category, status, district FROM incidents WHERE is_public = 1 AND status NOT IN ('resolved', 'duplicate', 'rejected')"
        )
        return Response.json({"items": ai.hotspots(rows)})

    def list_duplicates(req: Request) -> Response:
        require_role(req.user, {"admin"})
        return Response.json({"items": reports.list_duplicates(req.q("status", "pending"))})

    def resolve_duplicate(req: Request) -> Response:
        user = require_role(req.user, {"admin"})
        require_csrf(req.session, req.header("x-csrf-token"))
        flag_id = _parse_int(req.params["id"])
        return Response.json(reports.resolve_duplicate(flag_id, user, req.json().get("decision", ""), req.client_ip))

    r.get("/api/ai/status", lambda _req: Response.json(ai.status()))
    r.post("/api/ai/preview", ai_preview)
    r.post("/api/ai/reanalyze/:id", ai_reanalyze)
    r.get("/api/ai/hotspots", hotspots)
    r.get("/api/duplicates", list_duplicates)
    r.post("/api/duplicates/:id/resolve", resolve_duplicate)

    # --- Users / Staff / Departments ---
    r.get("/api/departments", lambda _req: Response.json({"items": users.list_departments()}))

    def get_staff(req: Request) -> Response:
        require_role(req.user, {"admin"})
        return Response.json({"items": users.list_staff_with_workload()})

    def get_users(req: Request) -> Response:
        require_role(req.user, {"admin"})
        return Response.json({"items": users.list_users(req.q("role"), req.q("q"), req.q("is_active"))})

    def post_user(req: Request) -> Response:
        actor = require_role(req.user, {"admin"})
        require_csrf(req.session, req.header("x-csrf-token"))
        return Response.json(users.create_user(actor, req.json(), req.client_ip), status=201)

    def patch_user(req: Request) -> Response:
        actor = require_role(req.user, {"admin"})
        require_csrf(req.session, req.header("x-csrf-token"))
        return Response.json(users.update_user(actor, _parse_int(req.params["id"]), req.json(), req.client_ip))

    r.get("/api/staff", get_staff)
    r.get("/api/users", get_users)
    r.post("/api/users", post_user)
    r.patch("/api/users/:id", patch_user)

    # --- Notifications, Analytics, Audit ---
    def get_notifications(req: Request) -> Response:
        user = require_auth(req.user)
        return Response.json(notifications.list_for_user(user["id"]))

    def read_notifications(req: Request) -> Response:
        user = require_auth(req.user)
        require_csrf(req.session, req.header("x-csrf-token"))
        d = req.json()
        cnt = notifications.mark_read(
            user["id"],
            notif_id=(int(d["id"]) if d.get("id") not in (None, "") else None),
            mark_all=bool(d.get("all", False)),
        )
        return Response.json({"marked": cnt})

    def dash_analytics(req: Request) -> Response:
        require_role(req.user, {"admin"})
        return Response.json(analytics.dashboard())

    def get_audit(req: Request) -> Response:
        require_role(req.user, {"admin"})
        return Response.json(audit.list_logs(int(req.q("limit", "80") or 80), int(req.q("offset", "0") or 0)))

    r.get("/api/notifications", get_notifications)
    r.post("/api/notifications/read", read_notifications)
    r.get("/api/analytics/public", lambda _req: Response.json(analytics.public_summary()))
    r.get("/api/analytics/dashboard", dash_analytics)
    r.get("/api/audit-logs", get_audit)

    # --- Open311 GeoReport v2 Read-Only Compatibility ---
    r.get("/api/open311/v2/services.json", lambda _req: Response.json(reports.open311_services()))
    r.get("/api/open311/v2/requests.json", lambda _req: Response.json(reports.open311_requests()))

    return r
