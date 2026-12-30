"""Security primitives: PBKDF2-SHA256, sessions, CSRF, RBAC, TOTP MFA, EXIF stripper, Redis limiter (Agent 11)."""
from __future__ import annotations

import base64
import collections
import datetime as dt
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import socket
import struct
import threading
import time
import urllib.parse
import zlib
from pathlib import Path
from typing import Any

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


# --- Session, One-Time & CSRF Tokens ---

def generate_session_token() -> str:
    return secrets.token_urlsafe(32)


def hash_session_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_one_time_token() -> str:
    return secrets.token_urlsafe(32)


def generate_csrf_token() -> str:
    return secrets.token_hex(24)


def constant_time_equals(a: str, b: str) -> bool:
    if not a or not b:
        return False
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


# --- RFC 6238 TOTP MFA (Pure Stdlib) ---

def generate_totp_secret() -> str:
    """Return a 160-bit Base32 secret (no padding) compatible with Google Authenticator / Authy."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _b32_decode_padded(secret: str) -> bytes:
    cleaned = re.sub(r"[\s\-]", "", secret or "").upper()
    pad = (-len(cleaned)) % 8
    return base64.b32decode(cleaned + ("=" * pad), casefold=True)


def totp_code(secret: str, *, timestamp: float | None = None, step: int = 30, digits: int = 6) -> str:
    key = _b32_decode_padded(secret)
    counter = int((time.time() if timestamp is None else timestamp) // step)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(code_int).zfill(digits)


def verify_totp(secret: str, code: str, *, window: int = 1, step: int = 30, timestamp: float | None = None) -> bool:
    clean_code = re.sub(r"\s+", "", str(code or ""))
    if not secret or not clean_code.isdigit() or len(clean_code) != 6:
        return False
    now = time.time() if timestamp is None else timestamp
    for delta in range(-window, window + 1):
        try:
            expected = totp_code(secret, timestamp=now + delta * step, step=step)
            if hmac.compare_digest(expected, clean_code):
                return True
        except Exception:
            return False
    return False


def totp_provisioning_uri(secret: str, email: str, issuer: str = "CivicPulse") -> str:
    label = urllib.parse.quote(f"{issuer}:{email}")
    params = urllib.parse.urlencode({"secret": secret, "issuer": issuer, "algorithm": "SHA1", "digits": "6", "period": "30"})
    return f"otpauth://totp/{label}?{params}"


def generate_backup_codes(count: int = 8) -> list[str]:
    return [f"{secrets.token_hex(2)}-{secrets.token_hex(2)}".upper() for _ in range(count)]


def hash_backup_code(code: str) -> str:
    normalized = re.sub(r"[\s\-]", "", str(code or "")).upper()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def verify_and_consume_backup_code(codes_json: str, provided_code: str) -> tuple[bool, str]:
    try:
        hashes: list[str] = json.loads(codes_json or "[]")
    except Exception:
        hashes = []
    target = hash_backup_code(provided_code)
    for idx, stored in enumerate(hashes):
        if hmac.compare_digest(str(stored), target):
            remaining = hashes[:idx] + hashes[idx + 1 :]
            return True, json.dumps(remaining)
    return False, json.dumps(hashes)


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


# --- Pure-Python Redis RESP Client (Zero Dependencies) ---

class RedisClient:
    """Minimal thread-safe RESP2 client for rate limiting and response caching."""

    def __init__(self, redis_url: str, timeout: float = 1.5):
        self.redis_url = redis_url
        parsed = urllib.parse.urlsplit(redis_url)
        self.host = parsed.hostname or "127.0.0.1"
        self.port = parsed.port or 6379
        self.password = urllib.parse.unquote(parsed.password) if parsed.password else ""
        self.db = int((parsed.path or "/0").lstrip("/") or 0)
        self.use_ssl = parsed.scheme == "rediss"
        self.timeout = timeout

    def _encode_cmd(self, *args: object) -> bytes:
        out = [f"*{len(args)}\r\n".encode("ascii")]
        for a in args:
            b = str(a).encode("utf-8")
            out.append(f"${len(b)}\r\n".encode("ascii"))
            out.append(b + b"\r\n")
        return b"".join(out)

    def _read_line(self, sock: socket.socket) -> bytes:
        buf = bytearray()
        while True:
            ch = sock.recv(1)
            if not ch:
                raise ConnectionError("Redis connection closed")
            buf.extend(ch)
            if len(buf) >= 2 and buf[-2:] == b"\r\n":
                return bytes(buf[:-2])

    def _read_reply(self, sock: socket.socket) -> Any:
        line = self._read_line(sock)
        if not line:
            raise ConnectionError("Empty Redis reply")
        prefix = chr(line[0])
        payload = line[1:]
        if prefix == "+":
            return payload.decode("utf-8", errors="replace")
        if prefix == ":":
            return int(payload)
        if prefix == "$":
            n = int(payload)
            if n == -1:
                return None
            data = bytearray()
            while len(data) < n + 2:
                chunk = sock.recv(min(4096, n + 2 - len(data)))
                if not chunk:
                    raise ConnectionError("Truncated Redis bulk string")
                data.extend(chunk)
            return bytes(data[:n]).decode("utf-8", errors="replace")
        if prefix == "-":
            raise RuntimeError(f"Redis error: {payload.decode('utf-8', errors='replace')}")
        if prefix == "*":
            cnt = int(payload)
            if cnt == -1:
                return None
            return [self._read_reply(sock) for _ in range(cnt)]
        raise RuntimeError(f"Unsupported RESP prefix: {prefix}")

    def execute(self, *args: object) -> Any:
        raw_sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        sock: socket.socket = raw_sock
        try:
            sock.settimeout(self.timeout)
            if self.use_ssl:
                import ssl

                ctx = ssl.create_default_context()
                sock = ctx.wrap_socket(raw_sock, server_hostname=self.host)
            if self.password:
                sock.sendall(self._encode_cmd("AUTH", self.password))
                self._read_reply(sock)
            if self.db:
                sock.sendall(self._encode_cmd("SELECT", self.db))
                self._read_reply(sock)
            sock.sendall(self._encode_cmd(*args))
            return self._read_reply(sock)
        finally:
            try:
                sock.close()
            except Exception:
                pass

    def ping(self) -> bool:
        try:
            return self.execute("PING") == "PONG"
        except Exception:
            return False

    def get(self, key: str) -> str | None:
        return self.execute("GET", key)

    def setex(self, key: str, ttl_seconds: int, value: str) -> None:
        self.execute("SETEX", key, max(1, int(ttl_seconds)), value)

    def incr_window(self, key: str, window_seconds: int) -> int:
        # Execute atomic-ish INCR + EXPIRE on same connection
        raw_sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        sock: socket.socket = raw_sock
        try:
            sock.settimeout(self.timeout)
            if self.use_ssl:
                import ssl

                ctx = ssl.create_default_context()
                sock = ctx.wrap_socket(raw_sock, server_hostname=self.host)
            if self.password:
                sock.sendall(self._encode_cmd("AUTH", self.password))
                self._read_reply(sock)
            if self.db:
                sock.sendall(self._encode_cmd("SELECT", self.db))
                self._read_reply(sock)
            sock.sendall(self._encode_cmd("INCR", key))
            count = int(self._read_reply(sock))
            if count == 1:
                sock.sendall(self._encode_cmd("EXPIRE", key, max(1, int(window_seconds))))
                self._read_reply(sock)
            return count
        finally:
            try:
                sock.close()
            except Exception:
                pass


# --- Response Cache (Redis or in-process TTL) ---

class SimpleCache:
    def __init__(self, redis_client: RedisClient | None = None):
        self._redis = redis_client
        self._mem: dict[str, tuple[float, str]] = {}
        self._lock = threading.Lock()

    def get_json(self, key: str) -> Any | None:
        if self._redis:
            try:
                raw = self._redis.get(f"cp:cache:{key}")
                if raw is not None:
                    return json.loads(raw)
                return None
            except Exception:
                pass
        with self._lock:
            entry = self._mem.get(key)
            if not entry:
                return None
            exp, raw = entry
            if time.monotonic() > exp:
                self._mem.pop(key, None)
                return None
            return json.loads(raw)

    def set_json(self, key: str, value: Any, ttl_seconds: int = 15) -> None:
        raw = json.dumps(value, default=str, ensure_ascii=False)
        if self._redis:
            try:
                self._redis.setex(f"cp:cache:{key}", ttl_seconds, raw)
                return
            except Exception:
                pass
        with self._lock:
            if len(self._mem) > 512:
                self._mem.clear()
            self._mem[key] = (time.monotonic() + ttl_seconds, raw)

    def invalidate_prefix(self, prefix: str = "") -> None:
        with self._lock:
            if not prefix:
                self._mem.clear()
            else:
                for k in [k for k in self._mem if k.startswith(prefix)]:
                    self._mem.pop(k, None)


# --- Sliding Window Rate Limiter (with optional Redis distributed backend) ---

class RateLimiter:
    def __init__(self, redis_client: RedisClient | None = None) -> None:
        self._redis = redis_client
        self._buckets: dict[str, collections.deque[float]] = collections.defaultdict(collections.deque)
        self._lock = threading.Lock()

    @property
    def backend(self) -> str:
        return "redis" if self._redis else "memory"

    def check(self, key: str, limit: int, window_seconds: float = 60.0) -> None:
        if self._redis:
            try:
                bucket = int(time.time() // max(1.0, window_seconds))
                rkey = f"cp:rl:{key}:{bucket}"
                count = self._redis.incr_window(rkey, int(window_seconds) + 2)
                if count > limit:
                    raise RateLimitError()
                return
            except RateLimitError:
                raise
            except Exception:
                # Fail-open to in-process sliding window if Redis is transiently unreachable
                pass

        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            dq = self._buckets[key]
            while dq and dq[0] < cutoff:
                dq.popleft()
            if len(dq) >= limit:
                raise RateLimitError()
            dq.append(now)
            if len(self._buckets) > 4096:
                stale = [k for k, v in self._buckets.items() if not v or v[-1] < cutoff]
                for k in stale[:1024]:
                    self._buckets.pop(k, None)


# --- Safe Image Upload Validation & EXIF Metadata Stripping ---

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


def _strip_jpeg_metadata(data: bytes) -> bytes:
    """Strip JPEG EXIF/XMP/IPTC/Comment segments (APP1-APP15, COM) while preserving image data."""
    if not data.startswith(b"\xff\xd8"):
        return data
    out = bytearray(b"\xff\xd8")
    i = 2
    n = len(data)
    while i < n:
        if data[i] != 0xFF:
            out.extend(data[i:])
            break
        while i < n and data[i] == 0xFF:
            i += 1
        if i >= n:
            break
        marker = data[i]
        i += 1
        if marker == 0xD9:  # EOI
            out.extend(b"\xff\xd9")
            break
        if marker == 0xDA:  # SOS -> copy marker + rest of scan verbatim
            out.extend(bytes([0xFF, marker]))
            out.extend(data[i:])
            break
        if marker == 0x01 or (0xD0 <= marker <= 0xD7):  # standalone markers
            out.extend(bytes([0xFF, marker]))
            continue
        if i + 2 > n:
            break
        seg_len = struct.unpack(">H", data[i : i + 2])[0]
        if seg_len < 2 or i + seg_len > n:
            break
        # Drop APP1..APP15 (0xE1..0xEF, includes EXIF/GPS/XMP/ICC) and COM (0xFE)
        if not (0xE1 <= marker <= 0xEF or marker == 0xFE):
            out.extend(bytes([0xFF, marker]))
            out.extend(data[i : i + seg_len])
        i += seg_len
    return bytes(out) if len(out) > 4 else data


def _strip_png_metadata(data: bytes) -> bytes:
    """Strip PNG metadata chunks (eXIf, tEXt, iTXt, zTXt, tIME) while preserving image pixels."""
    sig = b"\x89PNG\r\n\x1a\n"
    if not data.startswith(sig):
        return data
    strip_types = {b"eXIf", b"tEXt", b"iTXt", b"zTXt", b"tIME"}
    out = bytearray(sig)
    i = 8
    n = len(data)
    while i + 8 <= n:
        length = struct.unpack(">I", data[i : i + 4])[0]
        ctype = data[i + 4 : i + 8]
        chunk_end = i + 12 + length
        if chunk_end > n:
            return data
        if ctype not in strip_types:
            out.extend(data[i:chunk_end])
        i = chunk_end
        if ctype == b"IEND":
            break
    return bytes(out)


def _strip_webp_metadata(data: bytes) -> bytes:
    """Strip EXIF/XMP chunks from WebP RIFF container."""
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return data
    out_chunks = bytearray()
    i = 12
    n = len(data)
    while i + 8 <= n:
        fourcc = data[i : i + 4]
        size = struct.unpack("<I", data[i + 4 : i + 8])[0]
        padded = size + (size & 1)
        end = i + 8 + padded
        if end > n:
            return data
        if fourcc not in (b"EXIF", b"XMP "):
            out_chunks.extend(data[i:end])
        i = end
    total = 4 + len(out_chunks)
    return b"RIFF" + struct.pack("<I", total) + b"WEBP" + bytes(out_chunks)


def strip_image_metadata(data: bytes, mime_type: str) -> bytes:
    """Remove EXIF/GPS/comment metadata. Uses Pillow re-encoding if installed, pure stdlib otherwise."""
    try:
        from PIL import Image  # type: ignore

        fmt_map = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP", "image/gif": "GIF"}
        fmt = fmt_map.get(mime_type)
        if fmt:
            with Image.open(io.BytesIO(data)) as img:
                clean = Image.new(img.mode, img.size)
                clean.putdata(list(img.getdata()))
                buf = io.BytesIO()
                save_kw = {"quality": 88} if fmt == "JPEG" else {}
                clean.save(buf, format=fmt, **save_kw)
                return buf.getvalue()
    except Exception:
        pass

    if mime_type == "image/jpeg":
        return _strip_jpeg_metadata(data)
    if mime_type == "image/png":
        return _strip_png_metadata(data)
    if mime_type == "image/webp":
        return _strip_webp_metadata(data)
    return data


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
    start = min(32, len(data) // 8)
    body = data[start:] if len(data) > 128 else data
    chunk_size = max(1, len(body) // 64)
    avgs: list[float] = []
    for i in range(64):
        s = i * chunk_size
        chunk = body[s : s + chunk_size]
        avgs.append((sum(chunk) / len(chunk)) if chunk else 0.0)
    mean_val = sum(avgs) / len(avgs)
    bits = 0
    for i, val in enumerate(avgs):
        if val >= mean_val:
            bits |= 1 << (63 - i)
    return f"{bits:016x}"


def validate_and_sanitize_image(
    raw_bytes: bytes,
    original_filename: str,
    max_bytes: int,
) -> tuple[dict[str, Any], bytes]:
    """Validate magic bytes, size, strip EXIF/metadata, and return (metadata, sanitized_bytes)."""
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
    clean_bytes = strip_image_metadata(raw_bytes, mime_type)
    # Double-check sanitized output still has valid magic bytes
    if sniff_image_type(clean_bytes) is None:
        clean_bytes = raw_bytes
    safe_orig = Path(original_filename or f"upload.{ext}").name
    safe_orig = re.sub(r"[^A-Za-z0-9._\- ]", "_", safe_orig)[:120] or f"upload.{ext}"
    storage_key = f"{secrets.token_hex(16)}.{ext}"
    w, h = parse_image_dimensions(clean_bytes, mime_type)
    meta = {
        "storage_key": storage_key,
        "original_name": safe_orig,
        "mime_type": mime_type,
        "size_bytes": len(clean_bytes),
        "sha256_hash": hashlib.sha256(clean_bytes).hexdigest(),
        "perceptual_hash": compute_perceptual_fingerprint(clean_bytes),
        "width": w,
        "height": h,
        "metadata_stripped": len(clean_bytes) != len(raw_bytes) or mime_type in ("image/jpeg", "image/png", "image/webp"),
    }
    return meta, clean_bytes


def save_validated_image(
    upload_dir: Path,
    raw_bytes: bytes,
    original_filename: str,
    max_bytes: int,
) -> dict[str, Any]:
    """Validate, sanitize (EXIF strip), and save image directly to local upload_dir."""
    meta, clean_bytes = validate_and_sanitize_image(raw_bytes, original_filename, max_bytes)
    upload_dir.mkdir(parents=True, exist_ok=True)
    target = (upload_dir / meta["storage_key"]).resolve()
    if not target.is_relative_to(upload_dir.resolve()):
        raise ValidationError("Invalid storage destination.")
    target.write_bytes(clean_bytes)
    return meta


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


def apply_security_headers(
    headers_list: list[tuple[str, str]],
    *,
    is_api: bool = False,
    is_https: bool = False,
    is_prod: bool = False,
) -> None:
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
    if is_https or is_prod:
        headers_list.append(("Strict-Transport-Security", "max-age=31536000; includeSubDomains"))
    if is_api and not any(k.lower() == "cache-control" for k, _ in headers_list):
        headers_list.append(("Cache-Control", "no-store"))
