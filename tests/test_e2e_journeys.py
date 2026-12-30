"""Full End-to-End User Journeys A, B, C, D + Persistence + Rate Limit Tests (Agent 12)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from backend.config import Config
from db.seed import _make_png
from helpers import APIClient, build_multipart, start_temp_server
from server import create_app


class TestE2EJourneys(unittest.TestCase):
    def setUp(self):
        self.tmp, self.httpd, self.ctx, self.url = start_temp_server(seed=True, rate_auth=30)

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.ctx["db"].close_all()
        self.tmp.cleanup()

    def test_complete_journeys_a_b_c_d(self):
        # ── JOURNEY A: Citizen registers → submits report with photo → AI triage → tracks progress ──
        citizen = APIClient(self.url)
        st, reg = citizen.register("Taylor Gomez", "taylor.gomez@example.com", "SafePass2026!", "555-8822")
        self.assertEqual(st, 201)
        self.assertEqual(reg["user"]["role"], "citizen")

        # AI preview
        st_ai, ai_prev, _ = citizen.request(
            "POST",
            "/api/ai/preview",
            {
                "title": "Burst water pipe flooding school crosswalk",
                "description": "Clean water gushing from a broken pipe on Pine Ave near the elementary school.",
                "latitude": 40.7155,
                "longitude": -74.0033,
                "district": "Downtown",
            },
        )
        self.assertEqual(st_ai, 200)
        self.assertEqual(ai_prev["suggested_category"], "water_leak")
        self.assertIn(ai_prev["suggested_severity"], ("high", "critical"))

        before_png = _make_png(160, 120, (120, 170, 220), (80, 90, 100), (35, 140, 230))
        body, ctype = build_multipart(
            {
                "title": "Burst water pipe flooding school crosswalk",
                "description": "Clean water gushing from a broken pipe on Pine Ave near the elementary school.",
                "category": "auto",
                "district": "Downtown",
                "address": "302 Pine Ave",
                "latitude": "40.7155",
                "longitude": "-74.0033",
            },
            [("photo", "water_leak_before.png", "image/png", before_png)],
        )
        st_cr, inc, _ = citizen.request("POST", "/api/incidents", raw_body=body, headers={"Content-Type": ctype})
        self.assertEqual(st_cr, 201)
        inc_id = inc["id"]
        self.assertTrue(inc["tracking_code"].startswith("CP-"))
        self.assertEqual(inc["category"], "water_leak")
        self.assertEqual(len(inc["photos"]), 1)
        self.assertEqual(inc["photos"][0]["photo_type"], "report")

        # Citizen sees report in mine & receives confirmation notification
        _, mine, _ = citizen.request("GET", "/api/incidents?scope=mine")
        self.assertTrue(any(i["id"] == inc_id for i in mine["items"]))
        _, notifs, _ = citizen.request("GET", "/api/notifications")
        self.assertGreaterEqual(notifs["unread_count"], 1)

        # Upvote toggle
        _, uv1, _ = citizen.request("POST", f"/api/incidents/{inc_id}/upvote")
        self.assertTrue(uv1["upvoted"])
        self.assertEqual(uv1["upvote_count"], 1)

        # ── JOURNEY B: Administrator logs in → reviews report → assigns maintenance staff ──
        admin = APIClient(self.url)
        st_adm, _ = admin.login("admin@civicpulse.local", "CivicPulse123!")
        self.assertEqual(st_adm, 200)

        _, staff_res, _ = admin.request("GET", "/api/staff")
        water_staff = next(s for s in staff_res["items"] if "water" in s["email"])

        _, before_analytics, _ = admin.request("GET", "/api/analytics/dashboard")
        resolved_before = before_analytics["kpis"]["resolved_incidents"]

        st_asg, assigned, _ = admin.request(
            "POST",
            f"/api/incidents/{inc_id}/assign",
            {
                "assigned_to_id": water_staff["id"],
                "severity": "critical",
                "priority_score": 96,
                "note": "Urgent water main shutoff & repair near school.",
            },
        )
        self.assertEqual(st_asg, 200)
        self.assertEqual(assigned["status"], "assigned")
        self.assertEqual(assigned["assigned_to_id"], water_staff["id"])
        self.assertEqual(assigned["priority_score"], 96)

        # ── JOURNEY C: Staff logs in → receives task → updates status → uploads completion photo ──
        staff = APIClient(self.url)
        st_st, _ = staff.login(water_staff["email"], "CivicPulse123!")
        self.assertEqual(st_st, 200)

        _, my_tasks, _ = staff.request("GET", "/api/incidents?scope=assigned")
        self.assertTrue(any(t["id"] == inc_id for t in my_tasks["items"]))

        st_ip, in_prog, _ = staff.request(
            "POST", f"/api/incidents/{inc_id}/transition", {"status": "in_progress", "note": "Shutoff valve closed, replacing pipe sleeve."}
        )
        self.assertEqual(st_ip, 200)
        self.assertEqual(in_prog["status"], "in_progress")

        after_png = _make_png(160, 120, (120, 180, 230), (95, 115, 102), (16, 185, 129))
        p_body, p_ctype = build_multipart(
            {"photo_type": "completion"},
            [("photo", "water_leak_after.png", "image/png", after_png)],
        )
        st_ph, photo_res, _ = staff.request("POST", f"/api/incidents/{inc_id}/photos", raw_body=p_body, headers={"Content-Type": p_ctype})
        self.assertEqual(st_ph, 201)
        self.assertEqual(photo_res["photo_type"], "completion")

        st_pv, pv, _ = staff.request(
            "POST",
            f"/api/incidents/{inc_id}/transition",
            {"status": "pending_verification", "note": "Pipe replaced, pressure tested, area cleaned."},
        )
        self.assertEqual(st_pv, 200)
        self.assertEqual(pv["status"], "pending_verification")

        # ── JOURNEY D: Admin verifies before/after → closes incident → analytics update ──
        st_ver, verified, _ = admin.request(
            "POST",
            f"/api/incidents/{inc_id}/verify",
            {"decision": "approve", "note": "Before/after photos confirm full repair."},
        )
        self.assertEqual(st_ver, 200)
        self.assertEqual(verified["status"], "resolved")
        self.assertIsNotNone(verified["resolved_at"])
        self.assertEqual(len(verified["photos"]), 2)
        self.assertGreaterEqual(len(verified["history"]), 5)

        _, after_analytics, _ = admin.request("GET", "/api/analytics/dashboard")
        self.assertEqual(after_analytics["kpis"]["resolved_incidents"], resolved_before + 1)

        # Citizen receives final resolution update
        _, cit_detail, _ = citizen.request("GET", f"/api/incidents/{inc_id}")
        self.assertEqual(cit_detail["status"], "resolved")

        # Audit logs recorded every action
        _, aud, _ = admin.request("GET", "/api/audit-logs")
        actions = {a["action"] for a in aud["items"]}
        for expected in ("user.register", "incident.create", "incident.assign", "incident.transition", "incident.photo_upload"):
            self.assertIn(expected, actions)

        # CSV export works for admin
        st_csv, csv_bytes, _ = admin.request("GET", "/api/incidents/export.csv")
        self.assertEqual(st_csv, 200)
        self.assertIn(inc["tracking_code"].encode(), csv_bytes)

    def test_duplicate_flag_workflow_and_admin_merge(self):
        admin = APIClient(self.url)
        admin.login("admin@civicpulse.local", "CivicPulse123!")
        _, dups, _ = admin.request("GET", "/api/duplicates?status=pending")
        self.assertGreaterEqual(len(dups["items"]), 1)
        flag = dups["items"][0]
        st, res, _ = admin.request("POST", f"/api/duplicates/{flag['id']}/resolve", {"decision": "confirm"})
        self.assertEqual(st, 200)
        self.assertEqual(res["status"], "confirmed")
        _, linked, _ = admin.request("GET", f"/api/incidents/{flag['incident_id']}")
        self.assertEqual(linked["status"], "duplicate")
        self.assertEqual(linked["duplicate_of_id"], flag["candidate_incident_id"])

    def test_persistence_across_restart(self):
        cit = APIClient(self.url)
        cit.login("citizen@civicpulse.local", "CivicPulse123!")
        st, created, _ = cit.request(
            "POST",
            "/api/incidents",
            {
                "title": "Persistent test streetlight outage",
                "description": "Lamp post completely dark after server reboot test.",
                "latitude": 40.7201,
                "longitude": -74.0012,
                "district": "Midtown",
            },
        )
        self.assertEqual(st, 201)
        code = created["tracking_code"]

        # Shut down and reopen DB on same directory
        self.httpd.shutdown()
        self.httpd.server_close()
        self.ctx["db"].close_all()

        cfg2 = Config.from_env({"port": 0, "data_dir": self.tmp.name, "seed_demo_data": True})
        httpd2, ctx2 = create_app(cfg2, enable_logging=False)
        try:
            row = ctx2["db"].query_one("SELECT tracking_code, title FROM incidents WHERE tracking_code = ?", (code,))
            self.assertIsNotNone(row)
            self.assertEqual(row["title"], "Persistent test streetlight outage")
        finally:
            httpd2.server_close()
            ctx2["db"].close_all()
            # Re-bind for tearDown
            self.httpd, self.ctx = create_app(cfg2, enable_logging=False)
            import threading
            threading.Thread(target=self.httpd.serve_forever, daemon=True).start()


if __name__ == "__main__":
    unittest.main()
