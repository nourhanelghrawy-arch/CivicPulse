"""Shared HTTP test client & server fixture helper for CivicPulse tests."""
from __future__ import annotations

import http.cookiejar
import json
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.config import Config
from server import create_app


class APIClient:
    def __init__(self, base_url: str):
        self.base_url = base_url
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.csrf_token: str | None = None

    def request(
        self,
        method: str,
        path: str,
        json_body: dict | None = None,
        raw_body: bytes | None = None,
        headers: dict[str, str] | None = None,
        include_csrf: bool = True,
    ) -> tuple[int, Any, dict[str, str]]:
        hdrs = dict(headers or {})
        data = raw_body
        if json_body is not None:
            data = json.dumps(json_body).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        if include_csrf and self.csrf_token and method.upper() not in ("GET", "HEAD"):
            hdrs.setdefault("X-CSRF-Token", self.csrf_token)
        req = urllib.request.Request(self.base_url + path, data=data, headers=hdrs, method=method.upper())
        try:
            with self.opener.open(req, timeout=10) as resp:
                raw = resp.read()
                ctype = resp.headers.get("Content-Type", "")
                parsed = json.loads(raw.decode("utf-8")) if "application/json" in ctype else raw
                return resp.status, parsed, dict(resp.headers.items())
        except urllib.error.HTTPError as err:
            raw = err.read()
            ctype = err.headers.get("Content-Type", "")
            parsed = json.loads(raw.decode("utf-8")) if "application/json" in ctype else raw
            return err.code, parsed, dict(err.headers.items())

    def login(self, email: str, password: str) -> tuple[int, Any]:
        status, body, _ = self.request("POST", "/api/auth/login", {"email": email, "password": password}, include_csrf=False)
        if status == 200 and isinstance(body, dict):
            self.csrf_token = body.get("csrf_token")
        return status, body

    def register(self, full_name: str, email: str, password: str, phone: str = "") -> tuple[int, Any]:
        status, body, _ = self.request(
            "POST",
            "/api/auth/register",
            {"full_name": full_name, "email": email, "password": password, "phone": phone},
            include_csrf=False,
        )
        if status == 201 and isinstance(body, dict):
            self.csrf_token = body.get("csrf_token")
        return status, body


def build_multipart(fields: dict[str, str], files: list[tuple[str, str, str, bytes]]) -> tuple[bytes, str]:
    boundary = "----CivicPulseTestBoundary7MA4YWxkTrZu0gW"
    out = bytearray()
    for k, v in fields.items():
        out.extend(f"--{boundary}\r\n".encode())
        out.extend(f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode())
        out.extend(f"{v}\r\n".encode("utf-8"))
    for field_name, filename, ctype, data in files:
        out.extend(f"--{boundary}\r\n".encode())
        out.extend(f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'.encode())
        out.extend(f"Content-Type: {ctype}\r\n\r\n".encode())
        out.extend(data)
        out.extend(b"\r\n")
    out.extend(f"--{boundary}--\r\n".encode())
    return bytes(out), f"multipart/form-data; boundary={boundary}"


def start_temp_server(seed: bool = True, rate_auth: int = 100):
    tmp = tempfile.TemporaryDirectory(prefix="civicpulse_test_")
    cfg = Config.from_env(
        {
            "port": 0,
            "data_dir": tmp.name,
            "seed_demo_data": seed,
            "rate_limit_auth_per_min": rate_auth,
            "rate_limit_api_per_min": 500,
        }
    )
    httpd, ctx = create_app(cfg, enable_logging=False)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}"
    return tmp, httpd, ctx, url
