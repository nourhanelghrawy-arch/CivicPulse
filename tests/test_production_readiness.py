"""Comprehensive Production-Readiness, Regression, MFA, AI Doubles, Notifications, Storage & PG-Adapter Tests."""
from __future__ import annotations

import concurrent.futures
import json
import sqlite3
import struct
import sys
import tempfile
import threading
import unittest
import zlib
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from backend.ai.providers import AIProviderError, validate_and_normalize_response
from backend.ai.service import AIService
from backend.config import Config
from backend.db import _adapt_sql_for_postgres
from backend.logger import JsonLogger
from backend.security import strip_image_metadata, totp_code
from backend.storage import LocalObjectStorage, S3ObjectStorage
from db.seed import _make_png
from helpers import APIClient, build_multipart, start_temp_server
from scripts.backup import backup_sqlite
from scripts.restore import restore_sqlite
from server import create_app


def _make_jpeg_with_exif() -> bytes:
    # Minimal valid JPEG header + fake APP1 EXIF GPS segment + SOF0 + SOS + EOI
    exif_payload = b"Exif\x00\x00GPS_SECRET_COORDS_40.7128"
    app1 = b"\xff\xe1" + struct.pack(">H", len(exif_payload) + 2) + exif_payload
    app0_data = b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    app0 = b"\xff\xe0" + struct.pack(">H", len(app0_data) + 2) + app0_data
    sof0_data = b"\x08" + struct.pack(">HH", 16, 16) + b"\x01\x01\x11\x00"
    sof0 = b"\xff\xc0" + struct.pack(">H", len(sof0_data) + 2) + sof0_data
    sos = b"\xff\xda\x00\x08\x01\x01\x00\x00?\x00\x00\x00"
    return b"\xff\xd8" + app0 + app1 + sof0 + sos + b"\xff\xd9"


def _make_png_with_text_chunk() -> bytes:
    base = _make_png(16, 16, (10, 20, 30), (40, 50, 60), (70, 80, 90))
    txt_data = b"Comment\x00SECRET_GPS_META"
    txt_chunk = struct.pack(">I", len(txt_data)) + b"tEXt" + txt_data + struct.pack(">I", zlib.crc32(b"tEXt" + txt_data) & 0xFFFFFFFF)
    # Insert before IEND (last 12 bytes)
    return base[:-12] + txt_chunk + base[-12:]


class TestProductionReadiness(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="civicpulse_prod_")
        cfg = Config.from_env(
            {
                "port": 0,
                "data_dir": self.tmp.name,
                "seed_demo_data": True,
                "expose_dev_tokens": True,
                "rate_limit_auth_per_min": 60,
                "rate_limit_api_per_min": 600,
            }
        )
        self.httpd, self.ctx = create_app(cfg, enable_logging=False)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.ctx["db"].close_all()
        self.tmp.cleanup()

    def test_totp_mfa_full_flow_and_backup_code(self):
        admin = APIClient(self.url)
        st, _ = admin.login("admin@civicpulse.local", "CivicPulse123!")
        self.assertEqual(st, 200)

        st_s, setup, _ = admin.request("POST", "/api/auth/mfa/setup", {})
        self.assertEqual(st_s, 200)
        secret = setup["secret"]
        self.assertIn("otpauth://totp/", setup["otpauth_uri"])

        # Enable with valid TOTP code
        code = totp_code(secret)
        st_e, en, _ = admin.request("POST", "/api/auth/mfa/enable", {"code": code})
        self.assertEqual(st_e, 200)
        self.assertTrue(en["mfa_enabled"])
        backup_codes = en["backup_codes"]
        self.assertEqual(len(backup_codes), 8)

        # Logout and login again -> must require MFA challenge
        admin.request("POST", "/api/auth/logout", {})
        st_l, login_body, _ = admin.request(
            "POST", "/api/auth/login", {"email": "admin@civicpulse.local", "password": "CivicPulse123!"}
        )
        self.assertEqual(st_l, 200)
        self.assertTrue(login_body["mfa_required"])
        mfa_token = login_body["mfa_token"]

        # Reject invalid code
        st_bad, _, _ = admin.request("POST", "/api/auth/login/mfa", {"mfa_token": mfa_token, "code": "000000"})
        self.assertEqual(st_bad, 401)

        # Accept valid TOTP code
        st_ok, ok_body, _ = admin.request(
            "POST", "/api/auth/login/mfa", {"mfa_token": mfa_token, "code": totp_code(secret)}
        )
        self.assertEqual(st_ok, 200)
        self.assertEqual(ok_body["user"]["role"], "admin")

        # Backup code login works once
        admin2 = APIClient(self.url)
        _, lb2, _ = admin2.request(
            "POST", "/api/auth/login", {"email": "admin@civicpulse.local", "password": "CivicPulse123!"}
        )
        st_bc, _, _ = admin2.request(
            "POST", "/api/auth/login/mfa", {"mfa_token": lb2["mfa_token"], "code": backup_codes[0]}
        )
        self.assertEqual(st_bc, 200)

        # Reusing same backup code fails
        admin3 = APIClient(self.url)
        _, lb3, _ = admin3.request(
            "POST", "/api/auth/login", {"email": "admin@civicpulse.local", "password": "CivicPulse123!"}
        )
        st_reuse, _, _ = admin3.request(
            "POST", "/api/auth/login/mfa", {"mfa_token": lb3["mfa_token"], "code": backup_codes[0]}
        )
        self.assertEqual(st_reuse, 401)

        # Disable MFA with password
        admin2.csrf_token = admin2.request("GET", "/api/auth/me")[1]["csrf_token"]
        st_dis, dis, _ = admin2.request("POST", "/api/auth/mfa/disable", {"password": "CivicPulse123!"})
        self.assertEqual(st_dis, 200)
        self.assertFalse(dis["mfa_enabled"])

    def test_password_reset_email_verify_and_session_revocation(self):
        c1 = APIClient(self.url)
        st, reg = c1.register("Sam Reset", "sam.reset@example.com", "InitPass123!")
        self.assertEqual(st, 201)

        # Email verification flow
        st_v, vres, _ = c1.request("POST", "/api/auth/send-verification", {})
        self.assertEqual(st_v, 200)
        vtok = vres["dev_token"]
        st_cv, cv, _ = c1.request("POST", "/api/auth/verify-email", {"token": vtok})
        self.assertEqual(st_cv, 200)
        self.assertTrue(cv["email_verified"])
        # Reusing verification token rejected
        self.assertEqual(c1.request("POST", "/api/auth/verify-email", {"token": vtok})[0], 400)

        # Profile update
        st_p, prof, _ = c1.request("PATCH", "/api/auth/me", {"full_name": "Sam Updated", "phone": "555-7777"})
        self.assertEqual(st_p, 200)
        self.assertEqual(prof["user"]["full_name"], "Sam Updated")
        self.assertEqual(prof["user"]["phone"], "555-7777")

        # Second session
        c2 = APIClient(self.url)
        c2.login("sam.reset@example.com", "InitPass123!")
        _, sess, _ = c1.request("GET", "/api/auth/sessions")
        self.assertGreaterEqual(len(sess["items"]), 2)

        # Change password revokes other session
        st_cp, cp, _ = c1.request(
            "POST", "/api/auth/change-password", {"current_password": "InitPass123!", "new_password": "NewPass456!"}
        )
        self.assertEqual(st_cp, 200)
        self.assertGreaterEqual(cp["revoked_other_sessions"], 1)
        self.assertIsNone(c2.request("GET", "/api/auth/me")[1]["user"])

        # Forgot & reset password revokes all sessions
        st_fp, fp, _ = c1.request("POST", "/api/auth/forgot-password", {"email": "sam.reset@example.com"})
        self.assertEqual(st_fp, 200)
        rtok = fp["dev_token"]
        st_rp, _, _ = c1.request("POST", "/api/auth/reset-password", {"token": rtok, "password": "FinalPass789!"})
        self.assertEqual(st_rp, 200)
        # Old session revoked
        self.assertIsNone(c1.request("GET", "/api/auth/me")[1]["user"])
        # New password works
        c3 = APIClient(self.url)
        self.assertEqual(c3.login("sam.reset@example.com", "FinalPass789!")[0], 200)

    def test_account_lockout_after_repeated_failures(self):
        c = APIClient(self.url)
        for _ in range(5):
            st, _ = c.login("jordan@civicpulse.local", "WrongPassword1!")
            self.assertEqual(st, 401)
        # Even valid password blocked during lockout window
        st_lock, _ = c.login("jordan@civicpulse.local", "CivicPulse123!")
        self.assertEqual(st_lock, 403)

    def test_exif_and_png_metadata_stripping(self):
        jpg_in = _make_jpeg_with_exif()
        self.assertIn(b"GPS_SECRET_COORDS", jpg_in)
        jpg_out = strip_image_metadata(jpg_in, "image/jpeg")
        self.assertNotIn(b"GPS_SECRET_COORDS", jpg_out)
        self.assertTrue(jpg_out.startswith(b"\xff\xd8"))

        png_in = _make_png_with_text_chunk()
        self.assertIn(b"SECRET_GPS_META", png_in)
        png_out = strip_image_metadata(png_in, "image/png")
        self.assertNotIn(b"SECRET_GPS_META", png_out)
        self.assertTrue(png_out.startswith(b"\x89PNG"))

    def test_private_photo_cache_control_and_access_control(self):
        cit = APIClient(self.url)
        cit.login("citizen@civicpulse.local", "CivicPulse123!")
        png = _make_png(24, 24, (10, 10, 10), (20, 20, 20), (30, 30, 30))
        body, ctype = build_multipart(
            {
                "title": "Private report photo test",
                "description": "Testing private photo access control and cache policy.",
                "latitude": "40.715",
                "longitude": "-74.006",
                "is_public": "false",
            },
            [("photo", "priv.png", "image/png", png)],
        )
        st, created, _ = cit.request("POST", "/api/incidents", raw_body=body, headers={"Content-Type": ctype})
        self.assertEqual(st, 201)
        key = created["photos"][0]["storage_key"]

        # Unauthenticated cannot fetch private photo
        anon = APIClient(self.url)
        self.assertEqual(anon.request("GET", f"/api/photos/{key}")[0], 401)

        # Owner can fetch and receives private, no-store header
        st_own, _, hdrs = cit.request("GET", f"/api/photos/{key}")
        self.assertEqual(st_own, 200)
        low = {k.lower(): v for k, v in hdrs.items()}
        self.assertIn("private", low.get("cache-control", ""))
        self.assertIn("no-store", low.get("cache-control", ""))

    def test_audit_log_immutability_trigger(self):
        db = self.ctx["db"]
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("UPDATE audit_logs SET action = 'tampered' WHERE id = 1")
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("DELETE FROM audit_logs WHERE id = 1")

    def test_resolve_duplicate_records_real_previous_status(self):
        admin = APIClient(self.url)
        admin.login("admin@civicpulse.local", "CivicPulse123!")
        _, dups, _ = admin.request("GET", "/api/duplicates?status=pending")
        flag = dups["items"][0]
        _, before, _ = admin.request("GET", f"/api/incidents/{flag['incident_id']}")
        prev_status = before["status"]
        self.assertNotEqual(prev_status, "duplicate")

        admin.request("POST", f"/api/duplicates/{flag['id']}/resolve", {"decision": "confirm"})
        _, after, _ = admin.request("GET", f"/api/incidents/{flag['incident_id']}")
        dup_entry = [h for h in after["history"] if h["to_status"] == "duplicate"][-1]
        self.assertEqual(dup_entry["from_status"], prev_status)

    def test_concurrent_incident_submissions_unique_tracking_codes(self):
        cit = APIClient(self.url)
        cit.login("citizen@civicpulse.local", "CivicPulse123!")

        def submit(idx: int):
            c = APIClient(self.url)
            cookie_hdr = "; ".join(f"{ck.name}={ck.value}" for ck in cit.jar)
            c.csrf_token = cit.csrf_token
            return c.request(
                "POST",
                "/api/incidents",
                {
                    "title": f"Concurrent report #{idx}",
                    "description": f"Testing concurrent database write safety for submission {idx}.",
                    "latitude": 40.71 + idx * 0.002,
                    "longitude": -74.00 - idx * 0.002,
                    "district": "Midtown",
                },
                headers={"Cookie": cookie_hdr},
            )

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            results = list(ex.map(submit, range(8)))
        codes = []
        for st, body, _ in results:
            self.assertEqual(st, 201, f"Unexpected failure: {body}")
            codes.append(body["tracking_code"])
        self.assertEqual(len(set(codes)), 8)

    def test_bad_query_params_and_metadata_return_400(self):
        admin = APIClient(self.url)
        admin.login("admin@civicpulse.local", "CivicPulse123!")
        self.assertEqual(admin.request("GET", "/api/incidents?limit=abc")[0], 400)
        self.assertEqual(admin.request("GET", "/api/audit-logs?offset=xyz")[0], 400)
        self.assertEqual(admin.request("PATCH", "/api/incidents/1", {"priority_score": "notanint"})[0], 400)

    def test_notifications_preferences_delivery_and_retry(self):
        cfg = Config.from_env(
            {
                "data_dir": self.tmp.name,
                "smtp_host": "smtp.test.local",
                "smtp_from": "alerts@civicpulse.test",
                "sms_provider": "twilio",
                "twilio_account_sid": "AC_TEST",
                "twilio_auth_token": "tok_test",
                "twilio_from_number": "+15550000000",
            }
        )
        notif_svc = self.ctx["notifications"]
        notif_svc.config = cfg
        from backend.services.notification_service import EmailProvider, SmsProvider
        notif_svc.email = EmailProvider(cfg)
        notif_svc.sms = SmsProvider(cfg)

        uid = self.ctx["db"].query_one("SELECT id FROM users WHERE email = 'citizen@civicpulse.local'")["id"]
        notif_svc.update_preferences(uid, {"email_enabled": True, "sms_enabled": True})

        with mock.patch.object(EmailProvider, "send", side_effect=RuntimeError("SMTP temp error")), \
             mock.patch.object(SmsProvider, "send", return_value=None):
            notif_svc.notify(uid, "status_update", "Test Update", "Testing delivery queue", 1)

        delivs = notif_svc.list_deliveries(uid)
        statuses = {d["channel"]: d["status"] for d in delivs}
        self.assertEqual(statuses.get("sms"), "sent")
        self.assertEqual(statuses.get("email"), "pending")

        # Force retry window due & recover SMTP
        self.ctx["db"].execute("UPDATE notification_deliveries SET next_retry_at = '2000-01-01T00:00:00Z' WHERE channel = 'email'")
        with mock.patch.object(EmailProvider, "send", return_value=None):
            res = notif_svc.process_pending_deliveries()
        self.assertEqual(res["sent"], 1)

    def test_ai_provider_chain_and_validation_doubles(self):
        cfg = Config.from_env({"gemini_api_key": "g-key", "openai_api_key": "o-key"})
        svc = AIService(cfg, JsonLogger(enabled=False))

        # 1) Gemini fails -> automatically fails over to OpenAI
        with mock.patch("backend.ai.service.classify_with_gemini", side_effect=AIProviderError("503")), \
             mock.patch(
                 "backend.ai.service.classify_with_openai",
                 return_value=validate_and_normalize_response(
                     {
                         "suggested_category": "pothole",
                         "suggested_severity": "high",
                         "urgency_score": 82,
                         "confidence": 0.91,
                         "explanation": ["OpenAI double detected asphalt crater"],
                     },
                     "openai:gpt-4o-mini",
                     used_image=True,
                 ),
             ):
            r = svc.analyze_report(title="Crater", description="Big pothole", image_bytes=b"img")
        self.assertEqual(r["provider"], "openai:gpt-4o-mini")
        self.assertTrue(r["external"])
        self.assertTrue(r["fallback_used"])
        self.assertTrue(r["used_image"])

        # 2) Both fail -> transparent local-xai fallback
        with mock.patch("backend.ai.service.classify_with_gemini", side_effect=AIProviderError("timeout")), \
             mock.patch("backend.ai.service.classify_with_openai", side_effect=AIProviderError("429")):
            r2 = svc.analyze_report(title="Burst pipe", description="Water main gushing")
        self.assertEqual(r2["provider"], "local-xai")
        self.assertFalse(r2["external"])
        self.assertTrue(r2["fallback_used"])

        # 3) Strict validation rejects unknown category
        with self.assertRaises(AIProviderError):
            validate_and_normalize_response({"suggested_category": "aliens", "suggested_severity": "high"}, "test")

        # 4) Multipart image AI preview endpoint accepts real PNG
        cit = APIClient(self.url)
        cit.login("citizen@civicpulse.local", "CivicPulse123!")
        png = _make_png(32, 32, (80, 100, 120), (60, 60, 60), (20, 20, 20))
        body, ctype = build_multipart(
            {"title": "Deep pothole near school", "description": "Crater damaging tires", "latitude": "40.713", "longitude": "-74.005"},
            [("photo", "pothole_test.png", "image/png", png)],
        )
        st, prev, _ = cit.request("POST", "/api/ai/preview", raw_body=body, headers={"Content-Type": ctype})
        self.assertEqual(st, 200)
        self.assertTrue(prev["used_image"])

    def test_postgres_sql_adapter_and_s3_sigv4(self):
        sql = "INSERT OR IGNORE INTO duplicate_flags (incident_id, candidate_incident_id) VALUES (?, ?)"
        pg = _adapt_sql_for_postgres(sql)
        self.assertIn("%s", pg)
        self.assertIn("ON CONFLICT DO NOTHING", pg)
        self.assertNotIn("OR IGNORE", pg)

        pg_ins = _adapt_sql_for_postgres("INSERT INTO users (email) VALUES (?)", expect_lastrowid=True)
        self.assertTrue(pg_ins.endswith("RETURNING id"))

        pg_sel = _adapt_sql_for_postgres("SELECT * FROM incidents WHERE is_public = 1 AND is_internal = 0")
        self.assertIn("is_public = TRUE", pg_sel)
        self.assertIn("is_internal = FALSE", pg_sel)

        # S3 SigV4 signing sanity
        s3 = S3ObjectStorage(
            endpoint_url="http://minio:9000",
            bucket="civicpulse-photos",
            region="us-east-1",
            access_key="AKTEST",
            secret_key="SKTEST",
        )
        key = "a" * 32 + ".png"
        url, host, path = s3._url_and_host(key)
        self.assertEqual(url, f"http://minio:9000/civicpulse-photos/{key}")
        hdrs = s3._signed_headers("PUT", host, path, b"data", {"Content-Type": "image/png"})
        self.assertTrue(hdrs["Authorization"].startswith("AWS4-HMAC-SHA256 Credential=AKTEST/"))

        # Local storage traversal rejection
        ls = LocalObjectStorage(Path(self.tmp.name) / "store_test")
        self.assertIsNone(ls.get("../../server.py"))

    def test_prometheus_metrics_and_prod_config_defaults(self):
        c = APIClient(self.url)
        st, body, _ = c.request("GET", "/api/metrics")
        self.assertEqual(st, 200)
        text = body.decode("utf-8") if isinstance(body, bytes) else str(body)
        self.assertIn("civicpulse_db_up 1", text)
        self.assertIn("civicpulse_http_requests_total", text)

        prod_cfg = Config.from_env({"env": "production"})
        self.assertFalse(prod_cfg.seed_demo_data)
        self.assertTrue(prod_cfg.cookie_secure)

    def test_backup_and_restore_roundtrip(self):
        db_path = Path(self.tmp.name) / "civicpulse.db"
        bdir = Path(self.tmp.name) / "backups"
        backup_file = backup_sqlite(db_path, bdir)
        self.assertTrue(backup_file.exists())
        self.assertTrue(Path(str(backup_file) + ".manifest.json").exists())

        restored_path = Path(self.tmp.name) / "restored.db"
        restore_sqlite(backup_file, restored_path)
        conn = sqlite3.connect(str(restored_path))
        try:
            chk = conn.execute("PRAGMA integrity_check;").fetchone()
            self.assertEqual(chk[0], "ok")
            cnt = conn.execute("SELECT COUNT(*) FROM incidents").fetchone()[0]
            self.assertGreaterEqual(cnt, 12)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
