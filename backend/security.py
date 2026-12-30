"""Security primitives: password hashing, sessions, CSRF, RBAC, upload sanitizer, rate limiter (Agent 11)."""
from __future__ import annotations

import base64
import collections
import datetime as dt
import hashlib
import hmac
import os
import re
import secrets
import struct
import threading
import time
from pathlib import Path

from .errors import ForbiddenError, RateLimitError, UnauthorizedError, ValidationError

PBKDF2_ITERATIONS = 210_000
SESSION_COOKIE_NAME = "cp_session"

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
STORAGE_KEY_RE = re.compile(r"^[a-f0-9]{32}\.(jpg|png|webp|gif)$")


def utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def utc_iso(ts: dt.datetime | None = None) -> str:
    return (ts or utc_now()).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- Password Hashing (PBKDF2-HMAC-SHA256) ---

def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algo, iters_s, salt_b64, hash_b64 = encoded.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        iters = int(iters_s)
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(hash_b64)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iters)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def validate_password_strength(password: str) -> None:
    if not isinstance(password, str) or len(password) < 8:
        raise ValidationError("Password must be at least 8 characters long.", field="password")
    if len(password) > 128:
        raise ValidationError("Password must be at most 128 characters.", field="password")
    has_letter = any(c.isalpha() for c in password)
    has_digit = any(c.isdigit() for c in password)
    if not (has_letter and has_digit):
        raise ValidationError("Password must contain at least one letter and one number.", field="password")


def validate_email(email: str) -> str:
    cleaned = (email or "").strip().lower()
    if not EMAIL_RE.match(cleaned) or len(cleaned) > 180:
        raise ValidationError("Please enter a valid email address.", field="email")
    return cleaned


# --- Session & CSRF Tokens ---

def generate_session_token() -> str:
    return secrets.token_urlsafe(32)


def hash_session_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_csrf_token() -> str:
    return secrets.token_hex(24)


def constant_time_equals(a: str, b: str) -> bool:
    if not a or not b:
        return False
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


# --- RBAC Guards ---

def require_auth(user: dict | None) -> dict:
    if not user:
        raise UnauthorizedError("Please sign in to continue.")
    if not user.get("is_active", 1):
        raise ForbiddenError("Your account has been deactivated.")
    return user


def require_role(user: dict | None, allowed_roles: tuple[str, ...] | set[str]) -> dict:
    u = require_auth(user)
    if u.get("role") not in allowed_roles:
        raise ForbiddenError("Insufficient permissions for this operation.")
    return u


def require_csrf(session: dict | None, provided_token: str) -> None:
    if not session:
        raise UnauthorizedError()
    expected = session.get("csrf_token", "")
    if not constant_time_equals(expected, (provided_token or "").strip()):
        raise ForbiddenError("Invalid or missing CSRF token. Refresh the page and try again.")


# --- Sliding Window Rate Limiter ---

class RateLimiter:
    def __init__(self) -> None:
        self._buckets: dict[str, collections.deque[float]] = collections.defaultdict(collections.deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_seconds: float = 60.0) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            dq = self._buckets[key]
            while dq and dq[0] < cutoff:
                dq.popleft()
            if len(dq) >= limit:
                raise RateLimitError()
            dq.append(now)
            # Periodic cleanup to prevent unbounded growth
            if len(self._buckets) > 4096:
                stale = [k for k, v in self._buckets.items() if not v or v[-1] < cutoff]
                for k in stale[:1024]:
                    self._buckets.pop(k, None)


# --- Safe Image Upload Validation (Magic Bytes + Dimensions + Hash) ---

def sniff_image_type(data: bytes) -> tuple[str, str] | None:
    """Return (mime_type, extension) based strictly on file magic bytes."""
    if len(data) < 12:
        return None
    if data.startswith(b"\xff\xd8\xff"):
        return ("image/jpeg", "jpg")
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ("image/png", "png")
    if data.startswith((b"GIF87a", b"GIF89a")):
        return ("image/gif", "gif")
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ("image/webp", "webp")
    return None


def parse_image_dimensions(data: bytes, mime_type: str) -> tuple[int | None, int | None]:
    """Extract basic width/height from PNG/GIF/JPEG headers without external libraries."""
    try:
        if mime_type == "image/png" and len(data) >= 24:
            w, h = struct.unpack(">II", data[16:24])
            return int(w), int(h)
        if mime_type == "image/gif" and len(data) >= 10:
            w, h = struct.unpack("<HH", data[6:10])
            return int(w), int(h)
        if mime_type == "image/jpeg":
            i = 2
            while i < len(data) - 9:
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xC0, 0xC1, 0xC2):
                    h, w = struct.unpack(">HH", data[i + 5 : i + 9])
                    return int(w), int(h)
                if marker in (0xD8, 0xD9, 0x01) or (0xD0 <= marker <= 0xD7):
                    i += 2
                    continue
                seg_len = struct.unpack(">H", data[i + 2 : i + 4])[0]
                i += 2 + seg_len
    except Exception:
        pass
    return (None, None)


def compute_perceptual_fingerprint(data: bytes) -> str:
    """Compute a lightweight 64-bit byte-distribution perceptual hash for duplicate matching."""
    if not data:
        return "0" * 16
    # Sample 64 evenly spaced chunks across payload body (skipping fixed headers)
    start = min(32, len(data) // 8)
    body = data[start:] if len(data) > 128 else data
    chunk_size = max(1, len(body) // 64)
    avgs: list[float] = []
    for i in range(64):
        s = i * chunk_size
        chunk = body[s : s + chunk_size]
        if not chunk:
            avgs.append(0.0)
        else:
            avgs.append(sum(chunk) / len(chunk))
    mean_val = sum(avgs) / len(avgs)
    bits = 0
    for i, val in enumerate(avgs):
        if val >= mean_val:
            bits |= 1 << (63 - i)
    return f"{bits:016x}"


def save_validated_image(
    upload_dir: Path,
    raw_bytes: bytes,
    original_filename: str,
    max_bytes: int,
) -> dict:
    if not raw_bytes:
        raise ValidationError("Uploaded file is empty.", field="photo")
    if len(raw_bytes) > max_bytes:
        mb = max_bytes // (1024 * 1024)
        raise ValidationError(f"Image exceeds maximum allowed size of {mb} MB.", field="photo")
    sniffed = sniff_image_type(raw_bytes)
    if not sniffed:
        raise ValidationError(
            "Unsupported file type. Upload a valid JPEG, PNG, WebP, or GIF image.",
            field="photo",
        )
    mime_type, ext = sniffed
    # Neutralize path traversal or weird chars in display filename
    safe_orig = Path(original_filename or f"upload.{ext}").name
    safe_orig = re.sub(r"[^A-Za-z0-9._\- ]", "_", safe_orig)[:120] or f"upload.{ext}"
    storage_key = f"{secrets.token_hex(16)}.{ext}"
    upload_dir.mkdir(parents=True, exist_ok=True)
    target = (upload_dir / storage_key).resolve()
    if target.parent != upload_dir.resolve():
        raise ValidationError("Invalid storage destination.")
    target.write_bytes(raw_bytes)
    w, h = parse_image_dimensions(raw_bytes, mime_type)
    return {
        "storage_key": storage_key,
        "original_name": safe_orig,
        "mime_type": mime_type,
        "size_bytes": len(raw_bytes),
        "sha256_hash": hashlib.sha256(raw_bytes).hexdigest(),
        "perceptual_hash": compute_perceptual_fingerprint(raw_bytes),
        "width": w,
        "height": h,
    }


def sanitize_csv_cell(value: object) -> str:
    """Prevent CSV formula injection in spreadsheet tools."""
    s = "" if value is None else str(value)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        s = "'" + s
    return s


def make_initials(full_name: str) -> str:
    parts = [p for p in (full_name or "").strip().split() if p]
    if not parts:
        return "CP"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def apply_security_headers(headers_list: list[tuple[str, str]], is_api: bool = False) -> None:
    headers_list.extend(
        [
            ("X-Content-Type-Options", "nosniff"),
            ("X-Frame-Options", "DENY"),
            ("Referrer-Policy", "strict-origin-when-cross-origin"),
            ("Permissions-Policy", "geolocation=(self), camera=(self), microphone=()"),
            ("Cross-Origin-Opener-Policy", "same-origin"),
            (
                "Content-Security-Policy",
                "default-src 'self'; "
                "img-src 'self' data: blob: https://tile.openstreetmap.org https://*.tile.openstreetmap.org; "
                "style-src 'self' 'unsafe-inline'; "
                "script-src 'self'; "
                "connect-src 'self'; "
                "font-src 'self' data:; "
                "frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
            ),
        ]
    )
    if is_api:
        headers_list.append(("Cache-Control", "no-store"))
