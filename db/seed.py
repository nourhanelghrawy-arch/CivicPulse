"""Idempotent demo seed data generator with real generated PNG evidence photos (Agent 9)."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import secrets
import struct
import zlib
from pathlib import Path

from backend.ai.local_engine import CATEGORY_DEPT_CODE, classify_and_score, detect_duplicates
from backend.config import Config
from backend.db import Database
from backend.security import compute_perceptual_fingerprint, hash_password, make_initials, utc_iso, utc_now


def _make_png(width: int, height: int, c1: tuple[int, int, int], c2: tuple[int, int, int], accent: tuple[int, int, int]) -> bytes:
    """Generate a crisp, textured PNG scene (sky/ground/feature) using pure stdlib zlib."""
    rows = bytearray()
    cx, cy = width // 2, int(height * 0.62)
    rx, ry = width // 5, height // 6
    for y in range(height):
        rows.append(0)  # filter type 0
        t = y / max(1, height - 1)
        is_ground = y > int(height * 0.42)
        for x in range(width):
            if is_ground:
                base_r = int(c2[0] * (0.9 + 0.1 * ((x ^ y) & 15) / 15))
                base_g = int(c2[1] * (0.9 + 0.1 * ((x ^ y) & 15) / 15))
                base_b = int(c2[2] * (0.9 + 0.1 * ((x ^ y) & 15) / 15))
                # Draw subtle road/feature ellipse
                nx = (x - cx) / max(1, rx)
                ny = (y - cy) / max(1, ry)
                if nx * nx + ny * ny < 1.0:
                    r, g, b = accent
                elif abs(x - width // 2) < 5 and (y // 18) % 2 == 0:
                    r, g, b = (242, 238, 224)
                else:
                    r, g, b = base_r, base_g, base_b
            else:
                r = int(c1[0] * (1 - t * 0.25) + 215 * t * 0.25)
                g = int(c1[1] * (1 - t * 0.20) + 228 * t * 0.20)
                b = int(c1[2] * (1 - t * 0.10) + 245 * t * 0.10)
            rows.extend((max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b))))

    def chunk(ctype: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(rows), level=6)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def _write_seed_photo(db: Database, upload_dir: Path, incident_id: int, uploader_id: int, photo_type: str, label: str, palette: tuple) -> str:
    data = _make_png(320, 200, palette[0], palette[1], palette[2])
    upload_dir.mkdir(parents=True, exist_ok=True)
    key = f"{secrets.token_hex(16)}.png"
    (upload_dir / key).write_bytes(data)
    phash = compute_perceptual_fingerprint(data)
    db.execute(
        """
        INSERT INTO incident_photos (
            incident_id, photo_type, storage_key, original_name, mime_type,
            size_bytes, sha256_hash, perceptual_hash, width, height, uploaded_by_id
        ) VALUES (?, ?, ?, ?, 'image/png', ?, ?, ?, 320, 200, ?)
        """,
        (incident_id, photo_type, key, f"{label}.png", len(data), hashlib.sha256(data).hexdigest(), phash, uploader_id),
    )
    return phash


def seed_database(db: Database, config: Config) -> None:
    """Populate initial departments, demo accounts, and realistic incidents if DB is empty."""
    existing = db.query_one("SELECT COUNT(*) AS c FROM users")
    if existing and int(existing["c"]) > 0:
        return

    departments = [
        ("ROADS", "Roads & Paving", "Potholes, asphalt resurfacing, curbs, and sidewalks.", 48),
        ("WATER", "Water & Drainage", "Water main breaks, leaks, hydrants, and storm drains.", 24),
        ("LIGHTING", "Street Lighting", "Streetlights, lamp posts, and corridor illumination.", 72),
        ("TRAFFIC", "Traffic Engineering", "Signals, crosswalk beacons, and regulatory signage.", 16),
        ("SANITATION", "Sanitation & Waste", "Illegal dumping, overflowing bins, and graffiti removal.", 48),
        ("PARKS", "Parks & Forestry", "Fallen trees, overhanging branches, and park facilities.", 72),
        ("PUBLIC_WORKS", "General Public Works", "Cross-departmental infrastructure response.", 72),
    ]
    dept_ids: dict[str, int] = {}
    for code, name, desc, sla in departments:
        did = db.execute(
            "INSERT INTO departments (code, name, description, sla_hours_default) VALUES (?, ?, ?, ?)",
            (code, name, desc, sla),
        )
        dept_ids[code] = did

    # Demo accounts (clearly displayed on Sign In page for evaluation)
    accounts = [
        ("admin@civicpulse.local", "Elena Vance", "admin", "CivicPulse123!", "PUBLIC_WORKS", "Director of Operations", "555-0100"),
        ("staff.roads@civicpulse.local", "Marcus Rivera", "staff", "CivicPulse123!", "ROADS", "Lead Road Technician", "555-0111"),
        ("staff.water@civicpulse.local", "Priya Nair", "staff", "CivicPulse123!", "WATER", "Water Systems Engineer", "555-0112"),
        ("staff.lights@civicpulse.local", "David Okafor", "staff", "CivicPulse123!", "LIGHTING", "Electrical Crew Lead", "555-0113"),
        ("citizen@civicpulse.local", "Maya Chen", "citizen", "CivicPulse123!", None, "", "555-0120"),
        ("jordan@civicpulse.local", "Jordan Brooks", "citizen", "CivicPulse123!", None, "", "555-0121"),
    ]
    user_ids: dict[str, int] = {}
    for email, name, role, pw, dcode, title, phone in accounts:
        uid = db.execute(
            """
            INSERT INTO users (email, full_name, role, password_hash, phone, department_id, job_title, avatar_initials, is_active)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (email, name, role, hash_password(pw), phone, dept_ids.get(dcode) if dcode else None, title, make_initials(name), db.expr_bool(True)),
        )
        user_ids[email] = uid

    now = utc_now()
    # (days_ago, title, desc, category, status, lat, lng, addr, district, reporter_email, assignee_email, palette, has_completion_photo, res_note, upvotes)
    incidents_spec = [
        (0, "Deep pothole damaging tires near Market & 5th", "A large crater pothole in the eastbound lane right before the crosswalk is forcing cars to swerve dangerously during rush hour.", "pothole", "triaged", 40.7138, -74.0048, "142 Market St & 5th Ave", "Downtown", "citizen@civicpulse.local", None, ((110, 155, 210), (74, 80, 90), (35, 38, 44)), False, "", 9),
        (0, "Large pothole on Market Street eastbound lane", "Deep road pothole near the 5th Ave intersection causing loud hits and tire damage for buses and cyclists.", "pothole", "triaged", 40.7140, -74.0046, "148 Market St", "Downtown", "jordan@civicpulse.local", None, ((114, 158, 212), (76, 82, 92), (38, 40, 46)), False, "", 4),
        (1, "Water main break gushing onto Harbor Blvd", "Clean water is gushing rapidly from a burst pipe beneath the pavement and flooding the right lane near the school bus stop.", "water_leak", "in_progress", 40.7082, -74.0112, "88 Harbor Blvd", "Harbor District", "citizen@civicpulse.local", "staff.water@civicpulse.local", ((135, 180, 220), (88, 98, 108), (45, 152, 220)), False, "Shutoff valve isolated; excavation crew on site.", 16),
        (2, "Three streetlights completely out on Oakridge Ave", "The entire block between 10th and 12th is completely dark at night with zero lighting, creating a safety hazard for pedestrians.", "streetlight", "assigned", 40.7195, -74.0020, "1012 Oakridge Ave", "Midtown", "jordan@civicpulse.local", "staff.lights@civicpulse.local", ((24, 34, 58), (52, 58, 70), (245, 185, 65)), False, "", 7),
        (3, "Traffic signal stuck on flashing red at Elm & 8th", "The main intersection traffic signal has been blinking red for hours causing heavy backup and near-miss accidents.", "traffic_signal", "pending_verification", 40.7161, -73.9985, "Elm St & 8th Ave", "Midtown", "citizen@civicpulse.local", "staff.lights@civicpulse.local", ((125, 165, 215), (72, 78, 86), (225, 58, 62)), True, "Replaced failed controller relay and tested full green/yellow/red cycle for 20 minutes.", 14),
        (4, "Clogged storm drain flooding crosswalk", "Blocked storm drain grate has created 6 inches of standing rainwater across the entire pedestrian ramp after yesterday's storm.", "drainage", "assigned", 40.7098, -73.9952, "215 Canal Plaza", "Eastside", "jordan@civicpulse.local", "staff.water@civicpulse.local", ((140, 165, 190), (82, 92, 98), (58, 130, 185)), False, "", 6),
        (5, "Illegal mattress and construction waste dumping", "Several mattresses, drywall bags, and broken furniture were dumped next to the community recycling enclosure.", "waste_dumping", "pending_verification", 40.7115, -74.0155, "59 West End Alley", "Westside", "citizen@civicpulse.local", "staff.roads@civicpulse.local", ((150, 185, 210), (96, 100, 96), (165, 118, 72)), True, "Bulk hauler cleared 1.4 tons of debris and sanitized curb bay.", 5),
        (6, "Cracked sidewalk slab creating wheelchair trip hazard", "Tree roots lifted two concrete sidewalk slabs by nearly 3 inches right outside the neighborhood health clinic.", "sidewalk_damage", "resolved", 40.7220, -74.0085, "410 Northpark Way", "Northpark", "citizen@civicpulse.local", "staff.roads@civicpulse.local", ((130, 185, 225), (125, 128, 124), (88, 90, 92)), True, "Grinded and re-poured compliant sloped concrete ramp section.", 11),
        (8, "Fallen heavy tree branch leaning over bike lane", "A large dead limb broke during wind gusts and is hanging dangerously low over the commuter bicycle lane near the park.", "tree_hazard", "resolved", 40.7235, -74.0012, "740 Northpark Terrace", "Northpark", "jordan@civicpulse.local", "staff.roads@civicpulse.local", ((120, 175, 215), (70, 110, 72), (105, 72, 42)), True, "Forestry team removed cracked limb and swept bike lane clear.", 8),
        (9, "Graffiti vandalism on community center wall", "Fresh spray paint tagging covers the lower brick wall along the plaza entrance.", "graffiti", "resolved", 40.7149, -74.0089, "310 Civic Center Dr", "Downtown", "citizen@civicpulse.local", "staff.roads@civicpulse.local", ((140, 180, 220), (148, 108, 98), (78, 70, 195)), True, "Pressure-washed and applied anti-graffiti protective seal.", 3),
        (10, "Broken playground swing chain at Riverfront Park", "One of the toddler swings has a snapped metal chain and exposed sharp link.", "park_facility", "in_progress", 40.7069, -74.0040, "Riverfront Park South", "Harbor District", "jordan@civicpulse.local", "staff.roads@civicpulse.local", ((115, 188, 232), (76, 134, 80), (235, 148, 48)), False, "Replacement harness ordered; bay temporarily taped off.", 5),
        (12, "Flickering streetlamp near library walkway", "The lamp post outside the west library steps flickers continuously after sunset.", "streetlight", "resolved", 40.7176, -74.0124, "25 Library Walk", "Westside", "citizen@civicpulse.local", "staff.lights@civicpulse.local", ((42, 54, 82), (62, 68, 78), (250, 204, 92)), True, "Installed new LED driver module; verified steady illumination.", 4),
    ]

    created_ids: list[int] = []
    for idx, (days_ago, title, desc, cat, status, lat, lng, addr, district, rep_email, asg_email, palette, has_comp, res_note, upvotes) in enumerate(incidents_spec, start=1):
        created_dt = now - dt.timedelta(days=days_ago, hours=(idx * 3) % 10)
        resolved_dt = (created_dt + dt.timedelta(hours=18 + (idx % 12))) if status == "resolved" else None
        due_dt = created_dt + dt.timedelta(hours=24 if cat in ("water_leak", "traffic_signal") else 72)

        ai_res = classify_and_score(title, desc, district_open_count=2, nearby_cluster_count=1, user_category=cat)
        code = f"CP-{now.year}-{idx:04d}"
        inc_id = db.execute(
            """
            INSERT INTO incidents (
                tracking_code, title, description, category, status,
                severity, urgency_score, priority_score, reporter_id, assigned_to_id, department_id,
                latitude, longitude, address, district, due_date,
                ai_provider, ai_confidence, ai_suggested_category, ai_suggested_severity,
                ai_explanation, ai_analyzed_at, verified_by_id, verified_at, resolution_note,
                resolved_at, is_public, upvote_count, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                code, title, desc, cat, status,
                ai_res["suggested_severity"], ai_res["urgency_score"], ai_res["priority_score"],
                user_ids[rep_email], user_ids[asg_email] if asg_email else None,
                dept_ids[CATEGORY_DEPT_CODE.get(cat, "PUBLIC_WORKS")],
                lat, lng, addr, district, utc_iso(due_dt),
                ai_res["provider"], ai_res["confidence"], ai_res["suggested_category"], ai_res["suggested_severity"],
                json.dumps(ai_res["explanation"]), utc_iso(created_dt),
                user_ids["admin@civicpulse.local"] if status == "resolved" else None,
                utc_iso(resolved_dt) if resolved_dt else None,
                res_note,
                utc_iso(resolved_dt) if resolved_dt else None,
                db.expr_bool(True),
                upvotes,
                utc_iso(created_dt),
                utc_iso(resolved_dt or created_dt),
            ),
        )
        created_ids.append(inc_id)
        _write_seed_photo(db, config.upload_dir, inc_id, user_ids[rep_email], "report", f"{code.lower()}-before", palette)
        if has_comp and asg_email:
            comp_palette = ((110, 178, 232), (88, 128, 102), (16, 185, 129))
            _write_seed_photo(db, config.upload_dir, inc_id, user_ids[asg_email], "completion", f"{code.lower()}-after", comp_palette)

        db.execute(
            "INSERT INTO status_history (incident_id, from_status, to_status, changed_by_id, note, created_at) VALUES (?, NULL, 'triaged', ?, ?, ?)",
            (inc_id, user_ids[rep_email], "Report submitted and analyzed by CivicPulse AI.", utc_iso(created_dt)),
        )
        if status in ("assigned", "in_progress", "pending_verification", "resolved"):
            db.execute(
                "INSERT INTO status_history (incident_id, from_status, to_status, changed_by_id, note, created_at) VALUES (?, 'triaged', 'assigned', ?, ?, ?)",
                (inc_id, user_ids["admin@civicpulse.local"], "Assigned to municipal crew for dispatch.", utc_iso(created_dt + dt.timedelta(hours=2))),
            )
        if status in ("in_progress", "pending_verification", "resolved") and asg_email:
            db.execute(
                "INSERT INTO status_history (incident_id, from_status, to_status, changed_by_id, note, created_at) VALUES (?, 'assigned', 'in_progress', ?, ?, ?)",
                (inc_id, user_ids[asg_email], "Field crew arrived and began remediation.", utc_iso(created_dt + dt.timedelta(hours=6))),
            )
        if status in ("pending_verification", "resolved") and asg_email:
            db.execute(
                "INSERT INTO status_history (incident_id, from_status, to_status, changed_by_id, note, created_at) VALUES (?, 'in_progress', 'pending_verification', ?, ?, ?)",
                (inc_id, user_ids[asg_email], res_note or "Completion evidence uploaded.", utc_iso(created_dt + dt.timedelta(hours=12))),
            )
        if status == "resolved" and resolved_dt:
            db.execute(
                "INSERT INTO status_history (incident_id, from_status, to_status, changed_by_id, note, created_at) VALUES (?, 'pending_verification', 'resolved', ?, ?, ?)",
                (inc_id, user_ids["admin@civicpulse.local"], "Verified before/after evidence and closed incident.", utc_iso(resolved_dt)),
            )

    # Seed an explainable AI duplicate flag between incident #2 and #1
    if len(created_ids) >= 2:
        c1 = db.query_one("SELECT * FROM incidents WHERE id = ?", (created_ids[0],))
        c2 = db.query_one("SELECT * FROM incidents WHERE id = ?", (created_ids[1],))
        p1 = db.query_one("SELECT perceptual_hash FROM incident_photos WHERE incident_id = ? LIMIT 1", (created_ids[0],))
        p2 = db.query_one("SELECT perceptual_hash FROM incident_photos WHERE incident_id = ? LIMIT 1", (created_ids[1],))
        if c1 and c2:
            c1["perceptual_hash"] = p1["perceptual_hash"] if p1 else ""
            dups = detect_duplicates(
                title=c2["title"], description=c2["description"], category=c2["category"],
                latitude=c2["latitude"], longitude=c2["longitude"],
                perceptual_hash=(p2["perceptual_hash"] if p2 else ""),
                candidates=[c1],
            )
            if dups:
                d = dups[0]
                db.execute(
                    """
                    INSERT OR IGNORE INTO duplicate_flags (
                        incident_id, candidate_incident_id, similarity_score, distance_meters,
                        text_similarity, image_similarity, reasons_json, status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')
                    """,
                    (c2["id"], c1["id"], d["similarity_score"], d["distance_meters"], d["text_similarity"], d["image_similarity"], json.dumps(d["reasons"])),
                )

    # Seed helpful initial notifications
    db.execute(
        "INSERT INTO notifications (user_id, incident_id, type, title, body) VALUES (?, ?, 'verification_needed', ?, ?)",
        (user_ids["admin@civicpulse.local"], created_ids[4], "Verification required: CP-2026-0005", "David Okafor uploaded completion evidence for the Elm & 8th traffic signal."),
    )
    db.execute(
        "INSERT INTO notifications (user_id, incident_id, type, title, body) VALUES (?, ?, 'status_update', ?, ?)",
        (user_ids["citizen@civicpulse.local"], created_ids[2], "Water main crew on site", "Priya Nair's team isolated the shutoff valve on Harbor Blvd."),
    )
    db.execute(
        "INSERT INTO notifications (user_id, incident_id, type, title, body) VALUES (?, ?, 'task_assigned', ?, ?)",
        (user_ids["staff.lights@civicpulse.local"], created_ids[3], "New task assigned: Oakridge Ave", "Three streetlights reported out between 10th and 12th."),
    )
    db.execute(
        "INSERT INTO audit_logs (actor_id, action, entity_type, entity_id, details_json) VALUES (?, 'system.seed', 'database', '001', ?)",
        (user_ids["admin@civicpulse.local"], json.dumps({"seeded_incidents": len(created_ids), "seeded_users": len(accounts)})),
    )
