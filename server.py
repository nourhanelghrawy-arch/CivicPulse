#!/usr/bin/env python3
"""CivicPulse Application Server entry point."""
from __future__ import annotations

import argparse
import signal
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.ai.service import AIService
from backend.config import Config
from backend.db import Database
from backend.http_core import CivicPulseHTTPServer, Request
from backend.logger import JsonLogger
from backend.routes import build_router
from backend.security import RateLimiter
from backend.services.analytics_service import AnalyticsService
from backend.services.auth_service import AuthService
from backend.services.notification_service import AuditService, NotificationService
from backend.services.report_service import ReportService
from backend.services.user_service import UserService
from db.seed import seed_database


def create_app(config: Config | None = None, *, enable_logging: bool = True) -> tuple[CivicPulseHTTPServer, dict]:
    cfg = config or Config.from_env()
    logger = JsonLogger(level=cfg.log_level, enabled=enable_logging)
    db = Database(cfg.db_path, cfg.migrations_dir)
    applied = db.migrate()
    if applied:
        logger.info("db_migrated", applied=applied)
    if cfg.seed_demo_data:
        seed_database(db, cfg)

    cfg.upload_dir.mkdir(parents=True, exist_ok=True)
    audit = AuditService(db)
    notifications = NotificationService(db)
    ai = AIService(cfg, logger)
    auth = AuthService(db, cfg, audit)
    users = UserService(db, audit)
    reports = ReportService(db, cfg, ai, notifications, audit)
    analytics = AnalyticsService(db, ai)
    limiter = RateLimiter()

    router = build_router(
        db=db,
        config=cfg,
        ai=ai,
        auth=auth,
        users=users,
        reports=reports,
        notifications=notifications,
        audit=audit,
        analytics=analytics,
    )

    def rate_limit_check(req: Request) -> None:
        is_auth = req.path in ("/api/auth/login", "/api/auth/register")
        if is_auth:
            limiter.check(f"auth:{req.client_ip}", cfg.rate_limit_auth_per_min, 60.0)
        else:
            limiter.check(f"api:{req.client_ip}", cfg.rate_limit_api_per_min, 60.0)

    httpd = CivicPulseHTTPServer(
        (cfg.host, cfg.port),
        router=router,
        config=cfg,
        logger=logger,
        auth_loader=auth.resolve_session,
        rate_limit_check=rate_limit_check,
    )
    ctx = {
        "config": cfg,
        "db": db,
        "logger": logger,
        "ai": ai,
        "auth": auth,
        "users": users,
        "reports": reports,
        "notifications": notifications,
        "audit": audit,
        "analytics": analytics,
    }
    return httpd, ctx


def main() -> int:
    parser = argparse.ArgumentParser(description="CivicPulse Infrastructure Management Platform")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--no-seed", action="store_true")
    args = parser.parse_args()

    overrides: dict = {}
    if args.host:
        overrides["host"] = args.host
    if args.port:
        overrides["port"] = args.port
    if args.no_seed:
        overrides["seed_demo_data"] = False

    cfg = Config.from_env(overrides)
    httpd, ctx = create_app(cfg)
    logger: JsonLogger = ctx["logger"]
    db: Database = ctx["db"]

    def _shutdown(_sig, _frame):
        logger.info("server_shutdown_requested")
        httpd.shutdown()

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    logger.info(
        "server_started",
        url=f"http://{cfg.host}:{cfg.port}",
        ai_provider=ctx["ai"].status()["active_provider"],
        db=str(cfg.db_path),
    )
    try:
        httpd.serve_forever()
    finally:
        httpd.server_close()
        db.close_all()
        logger.info("server_stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
