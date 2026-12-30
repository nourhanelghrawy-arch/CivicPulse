"""HTTP server core: regex router, multipart/JSON parser, gzip, static serving (Agent 7)."""
from __future__ import annotations

import gzip
import http.cookies
import json
import mimetypes
import re
import time
import urllib.parse
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

from .config import Config
from .errors import AppError, ValidationError
from .logger import JsonLogger
from .security import SESSION_COOKIE_NAME, apply_security_headers


@dataclass
class Request:
    method: str
    path: str
    query: dict[str, list[str]]
    headers: dict[str, str]
    cookies: dict[str, str]
    body: bytes
    client_ip: str
    params: dict[str, str] = field(default_factory=dict)
    user: dict[str, Any] | None = None
    session: dict[str, Any] | None = None
    _json_cache: Any = None
    _multipart_cache: tuple[dict[str, str], list[dict[str, Any]]] | None = None

    def q(self, name: str, default: str = "") -> str:
        vals = self.query.get(name)
        return vals[0] if vals else default

    def header(self, name: str, default: str = "") -> str:
        return self.headers.get(name.lower(), default)

    def json(self) -> dict[str, Any]:
        if self._json_cache is None:
            if not self.body:
                self._json_cache = {}
            else:
                try:
                    parsed = json.loads(self.body.decode("utf-8"))
                    if not isinstance(parsed, dict):
                        raise ValidationError("JSON body must be an object.")
                    self._json_cache = parsed
                except ValidationError:
                    raise
                except Exception:
                    raise ValidationError("Invalid JSON request body.")
        return self._json_cache

    def parse_multipart(self) -> tuple[dict[str, str], list[dict[str, Any]]]:
        if self._multipart_cache is not None:
            return self._multipart_cache
        ctype = self.header("content-type")
        m = re.search(r'boundary=(?:"([^"]+)"|([^;\s]+))', ctype, re.IGNORECASE)
        if not m:
            raise ValidationError("Invalid multipart/form-data boundary.")
        boundary = (m.group(1) or m.group(2)).encode("latin-1")
        delim = b"--" + boundary
        parts = self.body.split(delim)
        fields: dict[str, str] = {}
        files: list[dict[str, Any]] = []
        for raw_part in parts[1:]:
            if raw_part.startswith(b"--"):
                break
            if raw_part.startswith(b"\r\n"):
                raw_part = raw_part[2:]
            if raw_part.endswith(b"\r\n"):
                raw_part = raw_part[:-2]
            sep = raw_part.find(b"\r\n\r\n")
            if sep < 0:
                continue
            head_bytes = raw_part[:sep]
            data = raw_part[sep + 4 :]
            head_text = head_bytes.decode("latin-1", errors="replace")
            disp = ""
            part_ctype = "application/octet-stream"
            for line in head_text.split("\r\n"):
                if ":" not in line:
                    continue
                hk, hv = line.split(":", 1)
                if hk.strip().lower() == "content-disposition":
                    disp = hv.strip()
                elif hk.strip().lower() == "content-type":
                    part_ctype = hv.strip()
            name_m = re.search(r'name="([^"]+)"', disp)
            if not name_m:
                continue
            field_name = name_m.group(1)
            file_m = re.search(r'filename="([^"]*)"', disp)
            if file_m is not None:
                filename = file_m.group(1)
                if data:
                    files.append(
                        {
                            "field": field_name,
                            "filename": filename,
                            "content_type": part_ctype,
                            "data": data,
                        }
                    )
            else:
                fields[field_name] = data.decode("utf-8", errors="replace")
        self._multipart_cache = (fields, files)
        return self._multipart_cache


@dataclass
class Response:
    status: int = 200
    body: bytes = b""
    content_type: str = "application/json; charset=utf-8"
    headers: list[tuple[str, str]] = field(default_factory=list)
    is_api: bool = True

    @classmethod
    def json(cls, payload: Any, status: int = 200, headers: list[tuple[str, str]] | None = None) -> "Response":
        raw = json.dumps(payload, default=str, ensure_ascii=False).encode("utf-8")
        return cls(status=status, body=raw, content_type="application/json; charset=utf-8", headers=list(headers or []), is_api=True)

    @classmethod
    def bytes(cls, data: bytes, content_type: str, status: int = 200, headers: list[tuple[str, str]] | None = None, is_api: bool = False) -> "Response":
        return cls(status=status, body=data, content_type=content_type, headers=list(headers or []), is_api=is_api)

    def set_cookie(
        self,
        name: str,
        value: str,
        max_age: int | None = None,
        http_only: bool = True,
        secure: bool = False,
        same_site: str = "Lax",
        path: str = "/",
    ) -> None:
        parts = [f"{name}={value}", f"Path={path}", f"SameSite={same_site}"]
        if max_age is not None:
            parts.append(f"Max-Age={max_age}")
        if http_only:
            parts.append("HttpOnly")
        if secure:
            parts.append("Secure")
        self.headers.append(("Set-Cookie", "; ".join(parts)))


RouteHandler = Callable[[Request], Response]


class Router:
    def __init__(self) -> None:
        self._routes: list[tuple[str, re.Pattern[str], RouteHandler]] = []

    def add(self, method: str, pattern: str, handler: RouteHandler) -> None:
        # Convert /api/incidents/:id into regex ^/api/incidents/(?P<id>[^/]+)$
        rx = re.sub(r":([A-Za-z_][A-Za-z0-9_]*)", r"(?P<\1>[^/]+)", pattern)
        self._routes.append((method.upper(), re.compile(f"^{rx}$"), handler))

    def get(self, pattern: str, handler: RouteHandler) -> None:
        self.add("GET", pattern, handler)

    def post(self, pattern: str, handler: RouteHandler) -> None:
        self.add("POST", pattern, handler)

    def patch(self, pattern: str, handler: RouteHandler) -> None:
        self.add("PATCH", pattern, handler)

    def delete(self, pattern: str, handler: RouteHandler) -> None:
        self.add("DELETE", pattern, handler)

    def match(self, method: str, path: str) -> tuple[RouteHandler, dict[str, str]] | None:
        m_up = method.upper()
        for r_method, regex, handler in self._routes:
            if r_method == m_up:
                hit = regex.match(path)
                if hit:
                    return handler, {k: urllib.parse.unquote(v) for k, v in hit.groupdict().items()}
        return None


def _guess_mime(path: Path) -> str:
    ext = path.suffix.lower()
    explicit = {
        ".js": "application/javascript; charset=utf-8",
        ".mjs": "application/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".html": "text/html; charset=utf-8",
        ".json": "application/json; charset=utf-8",
        ".svg": "image/svg+xml",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".ico": "image/x-icon",
    }
    if ext in explicit:
        return explicit[ext]
    guessed, _ = mimetypes.guess_type(str(path))
    return guessed or "application/octet-stream"


class CivicPulseHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True
    request_queue_size = 128

    def __init__(
        self,
        server_address: tuple[str, int],
        router: Router,
        config: Config,
        logger: JsonLogger,
        auth_loader: Callable[[str | None], tuple[dict | None, dict | None]],
        rate_limit_check: Callable[[Request], None],
        metrics: Any = None,
    ):
        self.router = router
        self.config = config
        self.logger = logger
        self.auth_loader = auth_loader
        self.rate_limit_check = rate_limit_check
        self.metrics = metrics
        super().__init__(server_address, _Handler)


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 15
    server: CivicPulseHTTPServer

    def log_message(self, format: str, *args: Any) -> None:
        # Suppress default stderr logging; we emit structured JSON logs.
        return

    def _dispatch(self) -> None:
        t0 = time.perf_counter()
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query, keep_blank_values=False)
        headers = {k.lower(): v for k, v in self.headers.items()}
        cookies: dict[str, str] = {}
        if "cookie" in headers:
            c = http.cookies.SimpleCookie()
            try:
                c.load(headers["cookie"])
                cookies = {k: m.value for k, m in c.items()}
            except Exception:
                cookies = {}

        # Read request body with strict max size
        body = b""
        if "content-length" in headers:
            try:
                length = int(headers["content-length"])
            except ValueError:
                length = -1
            max_body = self.server.config.max_upload_bytes + (2 * 1024 * 1024)
            if length < 0 or length > max_body:
                self._send_response(
                    Response.json(
                        {"error": {"code": "PAYLOAD_TOO_LARGE", "message": "Request body exceeds allowed size."}},
                        status=413,
                    ),
                    headers,
                )
                return
            if length > 0:
                body = self.rfile.read(length)

        raw_ip = self.client_address[0] if self.client_address else "unknown"
        if self.server.config.trust_proxy and headers.get("x-forwarded-for"):
            raw_ip = headers["x-forwarded-for"].split(",")[0].strip() or raw_ip

        req = Request(
            method=self.command.upper(),
            path=path,
            query=query,
            headers=headers,
            cookies=cookies,
            body=body,
            client_ip=raw_ip,
        )

        resp: Response
        try:
            if path.startswith("/api/"):
                self.server.rate_limit_check(req)
                raw_token = cookies.get(SESSION_COOKIE_NAME)
                user, session = self.server.auth_loader(raw_token)
                req.user = user
                req.session = session

                matched = self.server.router.match(req.method, path)
                if matched is None:
                    resp = Response.json(
                        {"error": {"code": "NOT_FOUND", "message": f"Endpoint not found: {req.method} {path}"}},
                        status=404,
                    )
                else:
                    handler, params = matched
                    req.params = params
                    resp = handler(req)
            else:
                resp = self._serve_static(req)
        except AppError as exc:
            resp = Response.json(exc.to_dict(), status=exc.status)
        except Exception as exc:
            self.server.logger.error("unhandled_exception", path=path, method=req.method, error=str(exc))
            resp = Response.json(
                {"error": {"code": "INTERNAL_ERROR", "message": "An unexpected server error occurred."}},
                status=500,
            )

        self._send_response(resp, headers)
        dur_ms = round((time.perf_counter() - t0) * 1000, 2)
        if self.server.metrics is not None and path.startswith("/api/"):
            self.server.metrics.record_http(req.method, path, resp.status, dur_ms)
        if path.startswith("/api/") or resp.status >= 400:
            self.server.logger.info(
                "http_request",
                method=req.method,
                path=path,
                status=resp.status,
                duration_ms=dur_ms,
                ip=req.client_ip,
                user_id=req.user["id"] if req.user else None,
            )

    def _serve_static(self, req: Request) -> Response:
        if req.method not in ("GET", "HEAD"):
            return Response.json({"error": {"code": "METHOD_NOT_ALLOWED", "message": "Method not allowed."}}, status=405)
        static_root = self.server.config.static_dir.resolve()
        rel = req.path.lstrip("/")
        if rel == "" or rel == "/":
            rel = "index.html"
        # Prevent path traversal strictly
        if ".." in rel or rel.startswith("/"):
            return Response.json({"error": {"code": "FORBIDDEN", "message": "Invalid path."}}, status=403)
        candidate = (static_root / rel).resolve()
        if not candidate.is_relative_to(static_root):
            return Response.json({"error": {"code": "FORBIDDEN", "message": "Invalid path."}}, status=403)
        if not candidate.is_file():
            # SPA fallback for extension-less routes
            if "." not in Path(rel).name:
                candidate = static_root / "index.html"
            else:
                return Response.bytes(b"Not Found", "text/plain; charset=utf-8", status=404, is_api=False)
        data = candidate.read_bytes()
        mime = _guess_mime(candidate)
        cache = "public, max-age=3600" if candidate.name != "index.html" else "no-cache"
        return Response.bytes(data, mime, status=200, headers=[("Cache-Control", cache)], is_api=False)

    def _send_response(self, resp: Response, req_headers: dict[str, str]) -> None:
        payload = resp.body
        out_headers = list(resp.headers)
        is_https = (
            self.server.config.trust_proxy
            and req_headers.get("x-forwarded-proto", "").lower() == "https"
        )
        apply_security_headers(
            out_headers,
            is_api=resp.is_api,
            is_https=is_https,
            is_prod=(self.server.config.env == "production"),
        )

        # Gzip compress compressible responses >= 1KB when client accepts it
        accept_enc = req_headers.get("accept-encoding", "")
        ctype_base = resp.content_type.split(";")[0].strip().lower()
        compressible = ctype_base in (
            "application/json",
            "application/javascript",
            "text/css",
            "text/html",
            "text/plain",
            "text/csv",
            "image/svg+xml",
        )
        if compressible and "gzip" in accept_enc and len(payload) >= 1024:
            payload = gzip.compress(payload, compresslevel=5)
            out_headers.append(("Content-Encoding", "gzip"))
            out_headers.append(("Vary", "Accept-Encoding"))

        self.send_response(resp.status)
        self.send_header("Content-Type", resp.content_type)
        self.send_header("Content-Length", str(len(payload)))
        for k, v in out_headers:
            self.send_header(k, v)
        self.end_headers()
        if self.command.upper() != "HEAD" and payload:
            self.wfile.write(payload)

    def do_GET(self) -> None:
        self._dispatch()

    def do_POST(self) -> None:
        self._dispatch()

    def do_PATCH(self) -> None:
        self._dispatch()

    def do_PUT(self) -> None:
        self._dispatch()

    def do_DELETE(self) -> None:
        self._dispatch()

    def do_HEAD(self) -> None:
        self._dispatch()
