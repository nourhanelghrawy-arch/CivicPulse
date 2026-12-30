"""AI Intelligence Engine unit & fallback tests (Agent 10)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.ai.local_engine import classify_and_score, compute_hotspots, detect_duplicates, haversine_meters
from backend.ai.service import AIService
from backend.config import Config
from backend.logger import JsonLogger


class TestAIEngine(unittest.TestCase):
    def test_classification_across_categories(self):
        cases = [
            ("Deep pothole on Main St", "Huge asphalt crater damaging car tires in eastbound lane", "pothole"),
            ("Streetlights completely dark", "Three lamp posts out along Oakridge Ave night visibility hazard", "streetlight"),
            ("Burst water main pipe", "Clean water gushing from broken pipe flooding the street", "water_leak"),
            ("Illegal dumping in alley", "Old mattress, garbage bags, and construction waste dumped", "waste_dumping"),
            ("Cracked sidewalk slab", "Uneven concrete footpath creates wheelchair trip hazard", "sidewalk_damage"),
            ("Traffic signal stuck red", "Intersection stoplight blinking red causing backups", "traffic_signal"),
            ("Clogged storm drain flooding", "Blocked drain grate leaving standing rainwater at crosswalk", "drainage"),
            ("Graffiti on park wall", "Fresh spray paint vandalism tagged on brick facade", "graffiti"),
            ("Fallen tree branch", "Dead leaning tree limb blocking bike lane", "tree_hazard"),
            ("Broken playground swing", "Park swing chain snapped with sharp metal link", "park_facility"),
        ]
        correct = 0
        for title, desc, expected in cases:
            res = classify_and_score(title, desc)
            if res["suggested_category"] == expected:
                correct += 1
            self.assertEqual(res["suggested_category"], expected, f"Expected {expected}, got {res}")
            self.assertGreaterEqual(res["confidence"], 0.45)
            self.assertTrue(res["explanation"])
        self.assertEqual(correct, len(cases))

    def test_severity_and_equity_boost(self):
        crit = classify_and_score("Sinkhole burst pipe", "Emergency water main collapse near school crosswalk")
        low = classify_and_score("Minor faded graffiti", "Slight cosmetic paint mark on side alley wall")
        self.assertEqual(crit["suggested_severity"], "critical")
        self.assertEqual(low["suggested_severity"], "low")
        self.assertGreater(crit["priority_score"], low["priority_score"] + 35)

        base = classify_and_score("Pothole on 4th", "Large pothole in traffic lane", district_open_count=0, nearby_cluster_count=0)
        boosted = classify_and_score("Pothole on 4th", "Large pothole in traffic lane", district_open_count=6, nearby_cluster_count=3)
        self.assertGreater(boosted["urgency_score"], base["urgency_score"])
        self.assertTrue(any("equity" in r.lower() for r in boosted["explanation"]))
        self.assertTrue(any("hotspot" in r.lower() for r in boosted["explanation"]))

    def test_vague_text_conservative_fallback(self):
        res = classify_and_score("Help needed", "Something looks wrong over here please check")
        self.assertEqual(res["suggested_category"], "other")
        self.assertLess(res["confidence"], 0.5)

    def test_duplicate_detection_precision(self):
        candidates = [
            {
                "id": 1,
                "tracking_code": "CP-2026-0001",
                "title": "Deep pothole near Market & 5th",
                "description": "Large crater pothole in eastbound lane damaging tires",
                "category": "pothole",
                "status": "triaged",
                "latitude": 40.7138,
                "longitude": -74.0048,
                "perceptual_hash": "0f0f0f0f0f0f0f0f",
            },
            {
                "id": 2,
                "tracking_code": "CP-2026-0002",
                "title": "Graffiti across town",
                "description": "Spray paint on brick wall",
                "category": "graffiti",
                "status": "triaged",
                "latitude": 40.7500,
                "longitude": -73.9800,
                "perceptual_hash": "ffffffffffffffff",
            },
        ]
        dups = detect_duplicates(
            title="Large pothole Market Street 5th Ave",
            description="Deep pothole damaging car tires eastbound lane",
            category="pothole",
            latitude=40.71395,
            longitude=-74.0047,
            perceptual_hash="0f0f0f0f0f0f0f0e",
            candidates=candidates,
        )
        self.assertEqual(len(dups), 1)
        self.assertEqual(dups[0]["candidate_incident_id"], 1)
        self.assertGreaterEqual(dups[0]["similarity_score"], 0.65)
        self.assertLess(dups[0]["distance_meters"], 50.0)

    def test_hotspot_clustering(self):
        incs = [
            {"id": 1, "latitude": 40.7140, "longitude": -74.0050, "severity": "high", "category": "pothole", "status": "triaged", "district": "Downtown"},
            {"id": 2, "latitude": 40.7142, "longitude": -74.0049, "severity": "critical", "category": "pothole", "status": "assigned", "district": "Downtown"},
            {"id": 3, "latitude": 40.7220, "longitude": -74.0090, "severity": "low", "category": "graffiti", "status": "resolved", "district": "Northpark"},
        ]
        hs = compute_hotspots(incs)
        self.assertEqual(len(hs), 1)
        self.assertEqual(hs[0]["incident_count"], 2)
        self.assertEqual(hs[0]["dominant_category"], "pothole")

    def test_haversine_known_distance(self):
        d = haversine_meters(40.7128, -74.0060, 40.7138, -74.0060)
        self.assertGreater(d, 100)
        self.assertLess(d, 125)

    def test_external_ai_fallback_transparent(self):
        cfg = Config.from_env({"gemini_api_key": "fake-invalid-key", "openai_api_key": ""})
        svc = AIService(cfg, JsonLogger(enabled=False))
        self.assertTrue(svc.status()["external_configured"])
        with mock.patch("backend.ai.service.classify_with_gemini", side_effect=RuntimeError("network unreachable")):
            res = svc.analyze_report(title="Burst water pipe", description="Water gushing across street")
        self.assertEqual(res["provider"], "local-xai")
        self.assertEqual(res["suggested_category"], "water_leak")


if __name__ == "__main__":
    unittest.main()
