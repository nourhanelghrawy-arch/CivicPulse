"""Security, RBAC, CSRF, Upload Validation & Injection Test Suite (Agent 11)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from backend.security import hash_password, sanitize_csv_cell, sniff_image_type, verify_password
from db.seed import _make_png
from helpers import APIClient, build_multipart, start_temp_server


class TestSecurity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.httpd, cls.ctx, cls.url = start_temp_server(seed=True, rate_auth=40)

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.ctx["db"].close_all()
        cls.tmp.cleanup()

    def test_password_hashing_and_constant_verify(self):
        h1 = hash_password("StrongPass123")
        h2 = hash_password("StrongPass123")
        self.assertNotEqual(h1, h2)  # unique random salt
        self.assertTrue(verify_password("StrongPass123", h1))
        self.assertFalse(verify_password("WrongPass123", h1))
        self.assertFalse(verify_password("StrongPass123", "malformed"))

    def test_security_headers_present(self):
        c = APIClient(self.url)
        st, _, hdrs = c.request("GET", "/api/health")
        self.assertEqual(st, 200)
        low = {k.lower(): v for k, v in hdrs.items()}
        self.assertEqual(low.get("x-content-type-options"), "nosniff")
        self.assertEqual(low.get("x-frame-options"), "DENY")
        self.assertIn("default-src 'self'", low.get("content-security-policy", ""))
        self.assertEqual(low.get("cache-control"), "no-store")

    def test_csrf_enforced_on_mutations(self):
        c = APIClient(self.url)
        st, _ = c.login("citizen@civicpulse.local", "CivicPulse123!")
        self.assertEqual(st, 200)
        st2, body, _ = c.request(
            "POST",
            "/api/incidents",
            {"title": "No CSRF test issue", "description": "Testing CSRF rejection", "latitude": 40.71, "longitude": -74.0},
            include_csrf=False,
        )
        self.assertEqual(st2, 403)
        self.assertEqual(body["error"]["code"], "FORBIDDEN")

    def test_rbac_enforcement_matrix(self):
        anon = APIClient(self.url)
        cit = APIClient(self.url)
        staff = APIClient(self.url)
        cit.login("citizen@civicpulse.local", "CivicPulse123!")
        staff.login("staff.roads@civicpulse.local", "CivicPulse123!")

        # Unauthenticated cannot create or access admin routes
        self.assertEqual(anon.request("POST", "/api/incidents", {"title": "x", "description": "y" * 12, "latitude": 40.7, "longitude": -74})[0], 401)
        self.assertEqual(anon.request("GET", "/api/analytics/dashboard")[0], 401)

        # Citizen cannot access admin/staff endpoints
        self.assertEqual(cit.request("GET", "/api/users")[0], 403)
        self.assertEqual(cit.request("GET", "/api/staff")[0], 403)
        self.assertEqual(cit.request("GET", "/api/duplicates")[0], 403)
        self.assertEqual(cit.request("GET", "/api/audit-logs")[0], 403)
        self.assertEqual(cit.request("GET", "/api/incidents?scope=all")[0], 403)
        self.assertEqual(cit.request("GET", "/api/incidents/export.csv")[0], 403)
        self.assertEqual(cit.request("POST", "/api/incidents/1/assign", {"assigned_to_id": 2})[0], 403)
        self.assertEqual(cit.request("POST", "/api/incidents/1/verify", {"decision": "approve"})[0], 403)

        # Staff cannot access admin-only routes or verify/assign
        self.assertEqual(staff.request("GET", "/api/users")[0], 403)
        self.assertEqual(staff.request("POST", "/api/incidents/1/verify", {"decision": "approve"})[0], 403)
        self.assertEqual(staff.request("POST", "/api/incidents/1/assign", {"assigned_to_id": 2})[0], 403)
        # Staff cannot post unassigned incident to resolved
        self.assertEqual(staff.request("POST", "/api/incidents/1/transition", {"status": "resolved"})[0], 403)

    def test_upload_rejects_disguised_executable(self):
        self.assertIsNone(sniff_image_type(b"MZ\x90\x00fake-exe-content"))
        self.assertIsNone(sniff_image_type(b"<script>alert(1)</script>"))
        self.assertEqual(sniff_image_type(_make_png(16, 16, (10, 20, 30), (40, 50, 60), (70, 80, 90))), ("image/png", "png"))

        c = APIClient(self.url)
        c.login("citizen@civicpulse.local", "CivicPulse123!")
        body, ctype = build_multipart(
            {
                "title": "Fake PNG upload test",
                "description": "Trying to upload HTML disguised as image file",
                "latitude": "40.713",
                "longitude": "-74.005",
            },
            [("photo", "evil.png", "image/png", b"<script>alert(1)</script>0123456789")],
        )
        st, resp, _ = c.request("POST", "/api/incidents", raw_body=body, headers={"Content-Type": ctype})
        self.assertEqual(st, 400)
        self.assertIn("Unsupported file type", resp["error"]["message"])

    def test_path_traversal_blocked(self):
        c = APIClient(self.url)
        for bad in ("/api/photos/../../server.py", "/../../etc/passwd", "/css/../../server.py"):
            st, _, _ = c.request("GET", bad)
            self.assertIn(st, (403, 404), f"Expected block for {bad}, got {st}")

    def test_sql_injection_neutralized(self):
        c = APIClient(self.url)
        st, body, _ = c.request("GET", "/api/incidents?scope=public&q=%27%20OR%201%3D1%20--")
        self.assertEqual(st, 200)
        self.assertEqual(body["total"], 0)

    def test_csv_formula_injection_neutralized(self):
        self.assertEqual(sanitize_csv_cell("=CMD|' /C calc'!A0"), "'=CMD|' /C calc'!A0")
        self.assertEqual(sanitize_csv_cell("+1+1"), "'+1+1")
        self.assertEqual(sanitize_csv_cell("@SUM(A1:A2)"), "'@SUM(A1:A2)")
        self.assertEqual(sanitize_csv_cell("Safe text"), "Safe text")

    def test_public_endpoint_hides_pii_and_internal_notes(self):
        staff = APIClient(self.url)
        staff.login("staff.water@civicpulse.local", "CivicPulse123!")
        st, _, _ = staff.request("POST", "/api/incidents/3/comments", {"body": "SECRET_INTERNAL_CREW_NOTE", "is_internal": True})
        self.assertEqual(st, 201)

        anon = APIClient(self.url)
        st_l, pub_list, _ = anon.request("GET", "/api/incidents?scope=public")
        self.assertEqual(st_l, 200)
        for item in pub_list["items"]:
            self.assertNotIn("reporter_email", item)
            self.assertNotIn("assigned_to_email", item)

        st_d, detail, _ = anon.request("GET", "/api/incidents/3")
        self.assertEqual(st_d, 200)
        comment_texts = [cm["body"] for cm in detail["comments"]]
        self.assertNotIn("SECRET_INTERNAL_CREW_NOTE", comment_texts)


if __name__ == "__main__":
    unittest.main()
