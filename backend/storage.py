"""Object storage backends: Local filesystem and S3-compatible (AWS SigV4) (Agent 13 / Agent 14)."""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Protocol

from .config import Config
from .errors import ValidationError
from .security import STORAGE_KEY_RE


class ObjectStorage(Protocol):
    backend: str

    def put(self, key: str, data: bytes, content_type: str) -> None: ...
    def get(self, key: str) -> bytes | None: ...
    def delete(self, key: str) -> bool: ...


class LocalObjectStorage:
    backend = "local"

    def __init__(self, root_dir: Path):
        self.root_dir = Path(root_dir).resolve()
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def _safe_path(self, key: str) -> Path:
        if not STORAGE_KEY_RE.match(key):
            raise ValidationError("Invalid storage key.")
        target = (self.root_dir / key).resolve()
        if not target.is_relative_to(self.root_dir):
            raise ValidationError("Invalid storage path.")
        return target

    def put(self, key: str, data: bytes, content_type: str) -> None:
        self._safe_path(key).write_bytes(data)

    def get(self, key: str) -> bytes | None:
        try:
            fp = self._safe_path(key)
        except ValidationError:
            return None
        return fp.read_bytes() if fp.is_file() else None

    def delete(self, key: str) -> bool:
        try:
            fp = self._safe_path(key)
        except ValidationError:
            return False
        if fp.is_file():
            fp.unlink()
            return True
        return False


def _hmac_sha256(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


class S3ObjectStorage:
    """Zero-dependency S3-compatible storage (AWS S3, MinIO, Cloudflare R2) using SigV4."""

    backend = "s3"

    def __init__(
        self,
        *,
        endpoint_url: str,
        bucket: str,
        region: str,
        access_key: str,
        secret_key: str,
        force_path_style: bool = True,
        timeout: float = 15.0,
    ):
        self.endpoint_url = endpoint_url.rstrip("/")
        self.bucket = bucket
        self.region = region or "us-east-1"
        self.access_key = access_key
        self.secret_key = secret_key
        self.force_path_style = force_path_style
        self.timeout = timeout

    def _url_and_host(self, key: str) -> tuple[str, str, str]:
        if not STORAGE_KEY_RE.match(key):
            raise ValidationError("Invalid storage key.")
        base = self.endpoint_url or f"https://s3.{self.region}.amazonaws.com"
        parsed = urllib.parse.urlsplit(base)
        if self.force_path_style:
            path = f"/{self.bucket}/{key}"
            host = parsed.netloc
        else:
            path = f"/{key}"
            host = f"{self.bucket}.{parsed.netloc}"
        url = f"{parsed.scheme}://{host}{path}"
        return url, host, path

    def _signed_headers(self, method: str, host: str, path: str, payload: bytes, extra: dict[str, str] | None = None) -> dict[str, str]:
        now = dt.datetime.now(dt.timezone.utc)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now.strftime("%Y%m%d")
        payload_hash = hashlib.sha256(payload).hexdigest()

        hdrs = {
            "host": host,
            "x-amz-date": amz_date,
            "x-amz-content-sha256": payload_hash,
        }
        if extra:
            for k, v in extra.items():
                hdrs[k.lower()] = v.strip()

        sorted_keys = sorted(hdrs.keys())
        canonical_headers = "".join(f"{k}:{hdrs[k]}\n" for k in sorted_keys)
        signed_headers = ";".join(sorted_keys)
        canonical_request = "\n".join([method.upper(), path, "", canonical_headers, signed_headers, payload_hash])
        credential_scope = f"{date_stamp}/{self.region}/s3/aws4_request"
        string_to_sign = "\n".join([
            "AWS4-HMAC-SHA256",
            amz_date,
            credential_scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ])

        k_date = _hmac_sha256(("AWS4" + self.secret_key).encode("utf-8"), date_stamp)
        k_region = _hmac_sha256(k_date, self.region)
        k_service = _hmac_sha256(k_region, "s3")
        k_signing = _hmac_sha256(k_service, "aws4_request")
        signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

        out = {k: v for k, v in hdrs.items() if k != "host"}
        out["Authorization"] = (
            f"AWS4-HMAC-SHA256 Credential={self.access_key}/{credential_scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        )
        return out

    def put(self, key: str, data: bytes, content_type: str) -> None:
        url, host, path = self._url_and_host(key)
        headers = self._signed_headers("PUT", host, path, data, {"Content-Type": content_type})
        req = urllib.request.Request(url, data=data, headers=headers, method="PUT")
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            if resp.status not in (200, 201, 204):
                raise RuntimeError(f"S3 PUT failed with status {resp.status}")

    def get(self, key: str) -> bytes | None:
        try:
            url, host, path = self._url_and_host(key)
        except ValidationError:
            return None
        headers = self._signed_headers("GET", host, path, b"")
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            raise

    def delete(self, key: str) -> bool:
        url, host, path = self._url_and_host(key)
        headers = self._signed_headers("DELETE", host, path, b"")
        req = urllib.request.Request(url, headers=headers, method="DELETE")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return resp.status in (200, 204)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return False
            raise


def build_object_storage(config: Config) -> ObjectStorage:
    if config.storage_backend == "s3" and config.s3_bucket and config.s3_access_key and config.s3_secret_key:
        return S3ObjectStorage(
            endpoint_url=config.s3_endpoint_url,
            bucket=config.s3_bucket,
            region=config.s3_region,
            access_key=config.s3_access_key,
            secret_key=config.s3_secret_key,
            force_path_style=config.s3_force_path_style,
        )
    return LocalObjectStorage(config.upload_dir)
