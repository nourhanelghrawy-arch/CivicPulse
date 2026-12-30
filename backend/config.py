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


@dataclass(frozen=True)
class Config:
    env: str
    host: str
    port: int
    db_path: Path
    upload_dir: Path
    static_dir: Path
    migrations_dir: Path
    session_ttl_hours: int
    max_upload_bytes: int
    cookie_secure: bool
    rate_limit_auth_per_min: int
    rate_limit_api_per_min: int
    gemini_api_key: str
    gemini_model: str
    openai_api_key: str
    openai_model: str
    seed_demo_data: bool
    log_level: str
    map_center_lat: float
    map_center_lng: float
    allowed_origins: tuple[str, ...]

    @classmethod
    def from_env(cls, overrides: dict | None = None) -> "Config":
        ov = overrides or {}
        env = str(ov.get("env", os.environ.get("CIVICPULSE_ENV", "development"))).lower()
        data_dir = Path(ov.get("data_dir", os.environ.get("CIVICPULSE_DATA_DIR", BASE_DIR / "data")))
        db_path = Path(ov.get("db_path", os.environ.get("CIVICPULSE_DB_PATH", data_dir / "civicpulse.db")))
        upload_dir = Path(ov.get("upload_dir", os.environ.get("CIVICPULSE_UPLOAD_DIR", data_dir / "uploads")))
        origins_raw = os.environ.get("CIVICPULSE_ALLOWED_ORIGINS", "")
        origins = tuple(o.strip() for o in origins_raw.split(",") if o.strip())
        cookie_secure_raw = os.environ.get("CIVICPULSE_COOKIE_SECURE", "")
        cookie_secure = (
            cookie_secure_raw.lower() in ("1", "true", "yes")
            if cookie_secure_raw
            else (env == "production")
        )
        return cls(
            env=env,
            host=str(ov.get("host", os.environ.get("CIVICPULSE_HOST", "127.0.0.1"))),
            port=int(ov.get("port", os.environ.get("CIVICPULSE_PORT", "8080"))),
            db_path=db_path,
            upload_dir=upload_dir,
            static_dir=BASE_DIR / "static",
            migrations_dir=BASE_DIR / "db" / "migrations",
            session_ttl_hours=int(os.environ.get("CIVICPULSE_SESSION_TTL_HOURS", "24")),
            max_upload_bytes=int(os.environ.get("CIVICPULSE_MAX_UPLOAD_BYTES", str(8 * 1024 * 1024))),
            cookie_secure=bool(ov.get("cookie_secure", cookie_secure)),
            rate_limit_auth_per_min=int(ov.get("rate_limit_auth_per_min", os.environ.get("CIVICPULSE_RL_AUTH", "25"))),
            rate_limit_api_per_min=int(ov.get("rate_limit_api_per_min", os.environ.get("CIVICPULSE_RL_API", "300"))),
            gemini_api_key=str(ov.get("gemini_api_key", os.environ.get("GEMINI_API_KEY", ""))).strip(),
            gemini_model=os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip(),
            openai_api_key=str(ov.get("openai_api_key", os.environ.get("OPENAI_API_KEY", ""))).strip(),
            openai_model=os.environ.get("OPENAI_MODEL", "gpt-4o-mini").strip(),
            seed_demo_data=str(ov.get("seed_demo_data", os.environ.get("CIVICPULSE_SEED_DEMO", "true"))).lower() in ("1", "true", "yes"),
            log_level=os.environ.get("CIVICPULSE_LOG_LEVEL", "INFO").upper(),
            map_center_lat=float(os.environ.get("CIVICPULSE_MAP_LAT", "40.7128")),
            map_center_lng=float(os.environ.get("CIVICPULSE_MAP_LNG", "-74.0060")),
            allowed_origins=origins,
        )
