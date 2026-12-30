"""Environment-driven configuration for CivicPulse (Agent 13 / Agent 7)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        key = k.strip()
        val = v.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


_load_dotenv(BASE_DIR / ".env")


def _as_bool(val: object, default: bool = False) -> bool:
    if val is None or val == "":
        return default
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Config:
    env: str
    host: str
    port: int
    app_base_url: str
    db_path: Path
    database_url: str
    upload_dir: Path
    static_dir: Path
    migrations_dir: Path
    pg_migrations_dir: Path
    session_ttl_hours: int
    max_upload_bytes: int
    cookie_secure: bool
    trust_proxy: bool
    rate_limit_auth_per_min: int
    rate_limit_api_per_min: int
    redis_url: str
    cache_ttl_seconds: int
    storage_backend: str
    s3_endpoint_url: str
    s3_bucket: str
    s3_region: str
    s3_access_key: str
    s3_secret_key: str
    s3_force_path_style: bool
    gemini_api_key: str
    gemini_model: str
    openai_api_key: str
    openai_model: str
    ai_timeout_seconds: float
    ai_max_retries: int
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    smtp_from: str
    smtp_use_tls: bool
    smtp_use_ssl: bool
    sms_provider: str
    twilio_account_sid: str
    twilio_auth_token: str
    twilio_from_number: str
    require_admin_mfa: bool
    expose_dev_tokens: bool
    metrics_token: str
    seed_demo_data: bool
    log_level: str
    map_center_lat: float
    map_center_lng: float
    allowed_origins: tuple[str, ...]

    @classmethod
    def from_env(cls, overrides: dict | None = None) -> "Config":
        ov = overrides or {}
        env = str(ov.get("env", os.environ.get("CIVICPULSE_ENV", "development"))).lower()
        is_prod = env == "production"
        data_dir = Path(ov.get("data_dir", os.environ.get("CIVICPULSE_DATA_DIR", BASE_DIR / "data")))
        db_path = Path(ov.get("db_path", os.environ.get("CIVICPULSE_DB_PATH", data_dir / "civicpulse.db")))
        database_url = str(ov.get("database_url", os.environ.get("DATABASE_URL", ""))).strip()
        upload_dir = Path(ov.get("upload_dir", os.environ.get("CIVICPULSE_UPLOAD_DIR", data_dir / "uploads")))
        origins_raw = ov.get("allowed_origins", os.environ.get("CIVICPULSE_ALLOWED_ORIGINS", ""))
        origins = tuple(o.strip() for o in str(origins_raw).split(",") if o.strip()) if isinstance(origins_raw, str) else tuple(origins_raw)

        cookie_secure_raw = ov.get("cookie_secure", os.environ.get("CIVICPULSE_COOKIE_SECURE", ""))
        cookie_secure = _as_bool(cookie_secure_raw, default=is_prod)

        # Demo seed defaults to FALSE in production for security
        seed_raw = ov.get("seed_demo_data", os.environ.get("CIVICPULSE_SEED_DEMO", ""))
        seed_demo = _as_bool(seed_raw, default=(not is_prod))

        host = str(ov.get("host", os.environ.get("CIVICPULSE_HOST", "127.0.0.1")))
        port = int(ov.get("port", os.environ.get("CIVICPULSE_PORT", "8080")))
        default_base = f"http://{host}:{port}" if host not in ("0.0.0.0", "::") else f"http://localhost:{port}"

        return cls(
            env=env,
            host=host,
            port=port,
            app_base_url=str(ov.get("app_base_url", os.environ.get("CIVICPULSE_BASE_URL", default_base))).rstrip("/"),
            db_path=db_path,
            database_url=database_url,
            upload_dir=upload_dir,
            static_dir=BASE_DIR / "static",
            migrations_dir=BASE_DIR / "db" / "migrations",
            pg_migrations_dir=BASE_DIR / "db" / "postgres",
            session_ttl_hours=int(ov.get("session_ttl_hours", os.environ.get("CIVICPULSE_SESSION_TTL_HOURS", "24"))),
            max_upload_bytes=int(ov.get("max_upload_bytes", os.environ.get("CIVICPULSE_MAX_UPLOAD_BYTES", str(8 * 1024 * 1024)))),
            cookie_secure=cookie_secure,
            trust_proxy=_as_bool(ov.get("trust_proxy", os.environ.get("CIVICPULSE_TRUST_PROXY", "false"))),
            rate_limit_auth_per_min=int(ov.get("rate_limit_auth_per_min", os.environ.get("CIVICPULSE_RL_AUTH", "25"))),
            rate_limit_api_per_min=int(ov.get("rate_limit_api_per_min", os.environ.get("CIVICPULSE_RL_API", "300"))),
            redis_url=str(ov.get("redis_url", os.environ.get("REDIS_URL", ""))).strip(),
            cache_ttl_seconds=int(ov.get("cache_ttl_seconds", os.environ.get("CIVICPULSE_CACHE_TTL", "15"))),
            storage_backend=str(ov.get("storage_backend", os.environ.get("CIVICPULSE_STORAGE_BACKEND", "local"))).strip().lower(),
            s3_endpoint_url=str(ov.get("s3_endpoint_url", os.environ.get("S3_ENDPOINT_URL", ""))).strip().rstrip("/"),
            s3_bucket=str(ov.get("s3_bucket", os.environ.get("S3_BUCKET", ""))).strip(),
            s3_region=str(ov.get("s3_region", os.environ.get("S3_REGION", "us-east-1"))).strip(),
            s3_access_key=str(ov.get("s3_access_key", os.environ.get("S3_ACCESS_KEY_ID", ""))).strip(),
            s3_secret_key=str(ov.get("s3_secret_key", os.environ.get("S3_SECRET_ACCESS_KEY", ""))).strip(),
            s3_force_path_style=_as_bool(ov.get("s3_force_path_style", os.environ.get("S3_FORCE_PATH_STYLE", "true")), default=True),
            gemini_api_key=str(ov.get("gemini_api_key", os.environ.get("GEMINI_API_KEY", ""))).strip(),
            gemini_model=str(ov.get("gemini_model", os.environ.get("GEMINI_MODEL", "gemini-2.5-flash"))).strip(),
            openai_api_key=str(ov.get("openai_api_key", os.environ.get("OPENAI_API_KEY", ""))).strip(),
            openai_model=str(ov.get("openai_model", os.environ.get("OPENAI_MODEL", "gpt-4o-mini"))).strip(),
            ai_timeout_seconds=float(ov.get("ai_timeout_seconds", os.environ.get("AI_TIMEOUT_SECONDS", "12"))),
            ai_max_retries=int(ov.get("ai_max_retries", os.environ.get("AI_MAX_RETRIES", "2"))),
            smtp_host=str(ov.get("smtp_host", os.environ.get("SMTP_HOST", ""))).strip(),
            smtp_port=int(ov.get("smtp_port", os.environ.get("SMTP_PORT", "587"))),
            smtp_user=str(ov.get("smtp_user", os.environ.get("SMTP_USER", ""))).strip(),
            smtp_password=str(ov.get("smtp_password", os.environ.get("SMTP_PASSWORD", ""))).strip(),
            smtp_from=str(ov.get("smtp_from", os.environ.get("SMTP_FROM", "noreply@civicpulse.local"))).strip(),
            smtp_use_tls=_as_bool(ov.get("smtp_use_tls", os.environ.get("SMTP_USE_TLS", "true")), default=True),
            smtp_use_ssl=_as_bool(ov.get("smtp_use_ssl", os.environ.get("SMTP_USE_SSL", "false")), default=False),
            sms_provider=str(ov.get("sms_provider", os.environ.get("SMS_PROVIDER", ""))).strip().lower(),
            twilio_account_sid=str(ov.get("twilio_account_sid", os.environ.get("TWILIO_ACCOUNT_SID", ""))).strip(),
            twilio_auth_token=str(ov.get("twilio_auth_token", os.environ.get("TWILIO_AUTH_TOKEN", ""))).strip(),
            twilio_from_number=str(ov.get("twilio_from_number", os.environ.get("TWILIO_FROM_NUMBER", ""))).strip(),
            require_admin_mfa=_as_bool(ov.get("require_admin_mfa", os.environ.get("CIVICPULSE_REQUIRE_ADMIN_MFA", "false"))),
            expose_dev_tokens=_as_bool(ov.get("expose_dev_tokens", os.environ.get("CIVICPULSE_EXPOSE_DEV_TOKENS", "false")), default=(not is_prod)),
            metrics_token=str(ov.get("metrics_token", os.environ.get("CIVICPULSE_METRICS_TOKEN", ""))).strip(),
            seed_demo_data=seed_demo,
            log_level=str(ov.get("log_level", os.environ.get("CIVICPULSE_LOG_LEVEL", "INFO"))).upper(),
            map_center_lat=float(ov.get("map_center_lat", os.environ.get("CIVICPULSE_MAP_LAT", "40.7128"))),
            map_center_lng=float(ov.get("map_center_lng", os.environ.get("CIVICPULSE_MAP_LNG", "-74.0060"))),
            allowed_origins=origins,
        )
