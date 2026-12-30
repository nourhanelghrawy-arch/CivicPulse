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
from backend.metrics import MetricsRegistry
from backend.routes import build_router
from backend.security import RateLimiter, RedisClient, SimpleCache
from backend.services.analytics_service import AnalyticsService
from backend.services.auth_service import AuthService
from backend.services.notification_service import AuditService, NotificationService
from backend.services.report_service import ReportService
from backend.services.user_service import UserService
from backend.storage import build_object_storage
from db.seed import seed_database


def create_app(config: Config | None = None, *, enable_logging: bool = True) -> tuple[CivicPulseHTTPServer, dict]:
    cfg = config or Config.from_env()
    logger = JsonLogger(level=cfg.log_level, enabled=enable_logging)
    metrics = MetricsRegistry()

    db = Database(
        cfg.db_path,
        cfg.migrations_dir,
        database_url=cfg.database_url,
        pg_migrations_dir=cfg.pg_migrations_dir,
    )
    applied = db.migrate()
    if applied:
        logger.info("db_migrated", dialect=db.dialect, applied=applied)

    if cfg.seed_demo_data:
        if cfg.env == "production":
            logger.warn(
                "demo_seed_enabled_in_production",
                message="CIVICPULSE_SEED_DEMO=true in production; disable for live municipal deployments!",
            )
        seed_database(db, cfg)

    storage = build_object_storage(cfg)
    if storage.backend == "local":
        cfg.upload_dir.mkdir(parents=True, exist_ok=True)

    redis_client: RedisClient | None = None
    redis_ok: bool | None = None
    if cfg.redis_url:
        rc = RedisClient(cfg.redis_url)
        redis_ok = rc.ping()
        if redis_ok:
            redis_client = rc
            logger.info("redis_connected", url=cfg.redis_url.split("@")[-1])
        else:
            logger.warn("redis_unreachable_fallback_memory", message="Using in-process rate limiter & cache.")

    cache = SimpleCache(redis_client)
    limiter = RateLimiter(redis_client)
    audit = AuditService(db)
    notifications = NotificationService(db, config=cfg, logger=logger, metrics=metrics)
    ai = AIService(cfg, logger, metrics=metrics)
    auth = AuthService(db, cfg, audit, notifications=notifications)
    users = UserService(db, audit)
    analytics = AnalyticsService(db, ai, cache=cache, cache_ttl=cfg.cache_ttl_seconds)
    reports = ReportService(db, cfg, ai, notifications, audit, storage=storage, on_change=analytics.invalidate)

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
        metrics=metrics,
        rate_limiter_backend=limiter.backend,
        storage_backend=storage.backend,
        redis_ok=redis_ok,
    )

    def rate_limit_check(req: Request) -> None:
        is_auth = req.path in (
            "/api/auth/login",
            "/api/auth/login/mfa",
            "/api/auth/register",
            "/api/auth/forgot-password",
            "/api/auth/reset-password",
        )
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
        metrics=metrics,
    )
    ctx = {
        "config": cfg,
        "db": db,
        "logger": logger,
        "metrics": metrics,
        "storage": storage,
        "cache": cache,
        "limiter": limiter,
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
        env=cfg.env,
        db_engine=db.dialect,
        storage=ctx["storage"].backend,
        rate_limiter=ctx["limiter"].backend,
        ai_provider=ctx["ai"].status()["active_provider"],
        notifications=ctx["notifications"].provider_status(),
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
