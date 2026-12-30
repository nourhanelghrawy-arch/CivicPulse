"""Explainable Local Multimodal AI Engine for CivicPulse (Agent 10)."""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

CATEGORIES = (
    "pothole",
    "streetlight",
    "water_leak",
    "waste_dumping",
    "sidewalk_damage",
    "traffic_signal",
    "drainage",
    "graffiti",
    "tree_hazard",
    "park_facility",
    "other",
)

CATEGORY_LABELS = {
    "pothole": "Pothole / Road Damage",
    "streetlight": "Streetlight Outage",
    "water_leak": "Water Leak / Main Break",
    "waste_dumping": "Illegal Waste Dumping",
    "sidewalk_damage": "Sidewalk Damage",
    "traffic_signal": "Traffic Signal Issue",
    "drainage": "Drainage / Flooding",
    "graffiti": "Graffiti / Vandalism",
    "tree_hazard": "Tree / Vegetation Hazard",
    "park_facility": "Park & Public Facility",
    "other": "Other Infrastructure",
}

CATEGORY_DEPT_CODE = {
    "pothole": "ROADS",
    "sidewalk_damage": "ROADS",
    "traffic_signal": "TRAFFIC",
    "streetlight": "LIGHTING",
    "water_leak": "WATER",
    "drainage": "WATER",
    "waste_dumping": "SANITATION",
    "graffiti": "SANITATION",
    "tree_hazard": "PARKS",
    "park_facility": "PARKS",
    "other": "PUBLIC_WORKS",
}

# Weighted keyword & phrase lexicons for deterministic NLP classification
_LEXICONS: dict[str, list[tuple[str, float]]] = {
    "pothole": [
        ("pothole", 4.0), ("crater", 3.5), ("asphalt", 2.8), ("road damage", 3.2),
        ("sinkhole", 4.2), ("roadway", 1.8), ("lane", 1.3), ("pavement", 2.2),
        ("tire", 2.0), ("bump", 1.5), ("resurface", 2.5), ("manhole cover", 2.7),
        ("street crack", 2.8), ("highway", 1.5),
    ],
    "streetlight": [
        ("streetlight", 4.2), ("street light", 4.2), ("lamp post", 3.6), ("lamppost", 3.6),
        ("light out", 3.5), ("dark street", 3.0), ("flickering", 2.8), ("bulb", 2.6),
        ("lighting", 2.2), ("unlit", 3.2), ("pole light", 3.0), ("night visibility", 2.6),
        ("blackout", 2.4),
    ],
    "water_leak": [
        ("water leak", 4.5), ("water main", 4.5), ("burst pipe", 4.4), ("pipe leak", 4.0),
        ("hydrant", 3.8), ("gushing", 3.5), ("leaking water", 4.0), ("water spraying", 4.0),
        ("broken pipe", 3.9), ("sewage leak", 3.8), ("main break", 4.3), ("water loss", 2.8),
        ("wet pavement", 1.8),
    ],
    "waste_dumping": [
        ("illegal dumping", 4.5), ("dumping", 3.5), ("garbage", 3.0), ("trash", 2.8),
        ("rubbish", 3.0), ("mattress", 3.2), ("debris", 2.4), ("overflowing bin", 3.4),
        ("waste", 2.6), ("litter", 2.6), ("construction waste", 3.8), ("dumped", 3.3),
        ("hazardous waste", 4.0), ("furniture", 2.2),
    ],
    "sidewalk_damage": [
        ("sidewalk", 4.2), ("footpath", 3.6), ("pavement slab", 3.8), ("curb", 3.2),
        ("trip hazard", 3.8), ("tripping", 3.2), ("broken slab", 3.8), ("wheelchair ramp", 3.5),
        ("cracked sidewalk", 4.3), ("uneven concrete", 3.5), ("pedestrian path", 2.8),
        ("tactile paving", 3.2),
    ],
    "traffic_signal": [
        ("traffic light", 4.5), ("traffic signal", 4.5), ("stoplight", 4.2), ("red light", 3.0),
        ("signal stuck", 4.2), ("signal outage", 4.4), ("crosswalk signal", 3.9),
        ("pedestrian signal", 3.9), ("intersection light", 3.6), ("blinking red", 3.5),
        ("stop sign", 3.4), ("road sign", 2.8),
    ],
    "drainage": [
        ("drain", 3.5), ("drainage", 4.2), ("storm drain", 4.4), ("flooding", 4.2),
        ("flooded", 4.0), ("clogged grate", 4.2), ("sewer", 3.6), ("standing water", 3.5),
        ("culvert", 3.6), ("catch basin", 4.0), ("rainwater", 2.6), ("blocked drain", 4.4),
        ("gutter", 2.5),
    ],
    "graffiti": [
        ("graffiti", 4.6), ("spray paint", 3.8), ("vandalism", 3.9), ("tagged", 3.0),
        ("mural defaced", 3.6), ("defaced", 3.4), ("tagging", 3.2), ("vandalized", 3.7),
    ],
    "tree_hazard": [
        ("fallen tree", 4.6), ("tree branch", 4.0), ("overhanging branch", 3.8),
        ("leaning tree", 4.0), ("uprooted", 3.9), ("tree limb", 3.9), ("dead tree", 3.5),
        ("blocking road", 2.8), ("roots", 2.5), ("vegetation", 2.4), ("tree", 2.2),
    ],
    "park_facility": [
        ("playground", 4.2), ("park bench", 4.0), ("swing", 3.5), ("slide", 3.0),
        ("fountain", 3.4), ("gazebo", 3.6), ("park fence", 3.5), ("basketball court", 3.8),
        ("restroom", 3.2), ("picnic table", 3.6), ("park", 2.1),
    ],
}

_CRITICAL_KEYWORDS = [
    "sinkhole", "burst pipe", "water main", "live wire", "exposed wire", "electrocution",
    "collapse", "gas leak", "fallen tree", "blocking lane", "signal outage", "dark intersection",
    "flooded road", "emergency", "accident", "crash", "injury", "injured", "imminent danger",
    "open manhole", "missing manhole", "deep hole", "major flood",
]
_HIGH_KEYWORDS = [
    "dangerous", "hazard", "unsafe", "severe", "deep", "large", "school", "hospital",
    "clinic", "elderly", "wheelchair", "highway", "main avenue", "bus stop", "crosswalk",
    "sharp", "overflowing", "gushing", "broken glass", "stuck red", "complete outage",
    "blocking sidewalk", "trip hazard", "multiple cars", "burst",
]
_LOW_KEYWORDS = [
    "cosmetic", "minor", "small", "faded", "slight", "tiny", "appearance", "aesthetic",
]

_STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "from", "have", "been", "near", "into",
    "very", "just", "there", "their", "about", "would", "could", "should", "here", "when",
    "where", "what", "which", "please", "thank", "need", "needs", "report", "issue", "problem",
    "street", "road", "city", "area", "located", "since", "today", "yesterday",
}


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    return [w for w in words if len(w) >= 3 and w not in _STOPWORDS]


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6_371_000.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def text_similarity(text_a: str, text_b: str) -> float:
    """Blend token Jaccard + cosine frequency similarity."""
    ta = tokenize(text_a)
    tb = tokenize(text_b)
    if not ta or not tb:
        return 0.0
    sa, sb = set(ta), set(tb)
    jaccard = len(sa & sb) / max(1, len(sa | sb))
    ca, cb = Counter(ta), Counter(tb)
    dot = sum(ca[k] * cb[k] for k in sa & sb)
    na = math.sqrt(sum(v * v for v in ca.values()))
    nb = math.sqrt(sum(v * v for v in cb.values()))
    cosine = dot / (na * nb) if na and nb else 0.0
    return round(0.45 * jaccard + 0.55 * cosine, 4)


def phash_similarity(h1: str, h2: str) -> float:
    if not h1 or not h2 or len(h1) != len(h2):
        return 0.0
    try:
        x = int(h1, 16) ^ int(h2, 16)
        dist = x.bit_count()
        return round(max(0.0, 1.0 - dist / (len(h1) * 4)), 4)
    except ValueError:
        return 0.0


def inspect_image_signals(image_bytes: bytes | None, filename: str = "") -> dict[str, Any]:
    """Extract lightweight visual/metadata signals without heavy ML dependencies."""
    if not image_bytes:
        return {"present": False, "signals": []}
    signals: list[str] = []
    size_kb = len(image_bytes) / 1024
    # Byte entropy approximation (proxy for visual detail vs solid/blurry image)
    sample = image_bytes[: min(len(image_bytes), 16384)]
    freq = Counter(sample)
    total = len(sample)
    entropy = -sum((c / total) * math.log2(c / total) for c in freq.values()) if total else 0.0
    quality = "high" if entropy > 6.8 and size_kb > 15 else ("medium" if entropy > 4.5 else "low")
    signals.append(f"Photo verified ({size_kb:.0f} KB, visual detail: {quality})")
    lower_name = (filename or "").lower()
    hinted_category = None
    for cat, terms in _LEXICONS.items():
        for term, _ in terms[:4]:
            key = term.replace(" ", "")
            if key in lower_name or term in lower_name:
                hinted_category = cat
                signals.append(f"Filename hint matches {CATEGORY_LABELS[cat]}")
                break
        if hinted_category:
            break
    return {
        "present": True,
        "size_kb": round(size_kb, 1),
        "entropy": round(entropy, 2),
        "quality": quality,
        "hinted_category": hinted_category,
        "signals": signals,
    }


def classify_and_score(
    title: str,
    description: str,
    image_bytes: bytes | None = None,
    filename: str = "",
    district_open_count: int = 0,
    nearby_cluster_count: int = 0,
    user_category: str | None = None,
) -> dict[str, Any]:
    """Deterministic explainable multimodal classification, severity & priority scoring."""
    combined = f"{title} {description}".lower()
    scores: dict[str, float] = {c: 0.0 for c in CATEGORIES}
    matched_terms: dict[str, list[str]] = {c: [] for c in CATEGORIES}

    for cat, weighted_terms in _LEXICONS.items():
        for term, weight in weighted_terms:
            if term in combined:
                # Boost matches found in title
                bonus = 1.4 if term in (title or "").lower() else 1.0
                scores[cat] += weight * bonus
                matched_terms[cat].append(term)

    img_info = inspect_image_signals(image_bytes, filename)
    if img_info.get("hinted_category"):
        hc = img_info["hinted_category"]
        scores[hc] += 1.6
        matched_terms[hc].append("image-filename")

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    top_cat, top_score = ranked[0]
    second_score = ranked[1][1] if len(ranked) > 1 else 0.0
    total_score = sum(v for v in scores.values() if v > 0)

    if top_score < 1.2:
        suggested_category = user_category if user_category in CATEGORIES else "other"
        confidence = 0.32 if suggested_category == "other" else 0.45
    else:
        suggested_category = top_cat
        margin = (top_score - second_score) / max(1.0, total_score)
        confidence = min(0.96, round(0.46 + 0.32 * margin + min(0.18, top_score / 22.0), 2))

    # Severity & Urgency scoring (0..100)
    urgency = 38
    reasons: list[str] = []
    if matched_terms[suggested_category]:
        top_terms = ", ".join(matched_terms[suggested_category][:4])
        reasons.append(f"Category '{CATEGORY_LABELS[suggested_category]}' matched terms: {top_terms}")
    else:
        reasons.append("Insufficient domain keywords; conservative fallback classification applied")

    base_cat_urgency = {
        "water_leak": 22,
        "traffic_signal": 24,
        "tree_hazard": 20,
        "drainage": 18,
        "pothole": 14,
        "streetlight": 13,
        "sidewalk_damage": 12,
        "waste_dumping": 10,
        "park_facility": 6,
        "graffiti": 2,
        "other": 5,
    }
    urgency += base_cat_urgency.get(suggested_category, 5)

    crit_hits = [kw for kw in _CRITICAL_KEYWORDS if kw in combined]
    high_hits = [kw for kw in _HIGH_KEYWORDS if kw in combined]
    low_hits = [kw for kw in _LOW_KEYWORDS if kw in combined]

    if crit_hits:
        urgency += 28 + min(12, (len(crit_hits) - 1) * 6)
        reasons.append(f"Critical safety signals detected: {', '.join(crit_hits[:3])}")
    elif high_hits:
        urgency += 14 + min(12, (len(high_hits) - 1) * 5)
        reasons.append(f"Elevated hazard/exposure signals: {', '.join(high_hits[:3])}")
    elif low_hits:
        urgency -= 12
        reasons.append(f"Low-impact indicators: {', '.join(low_hits[:2])}")

    if img_info.get("present"):
        urgency += 4
        reasons.extend(img_info["signals"])

    # Equity & geographic concentration adjustment
    equity_bonus = 0
    if district_open_count >= 5:
        equity_bonus += 6
        reasons.append(f"District backlog equity adjustment (+6 pts; {district_open_count} open incidents)")
    elif district_open_count >= 3:
        equity_bonus += 3
        reasons.append(f"Elevated district demand (+3 pts; {district_open_count} open incidents)")

    if nearby_cluster_count >= 2:
        equity_bonus += 8
        reasons.append(f"Spatial hotspot boost (+8 pts; {nearby_cluster_count} nearby reports within 250m)")

    urgency = max(5, min(100, urgency + equity_bonus))

    if urgency >= 82:
        severity = "critical"
    elif urgency >= 64:
        severity = "high"
    elif urgency >= 40:
        severity = "medium"
    else:
        severity = "low"

    # Priority score blends urgency + confidence + category SLA weight
    priority_score = max(5, min(100, round(urgency * 0.85 + confidence * 15.0)))

    return {
        "provider": "local-xai",
        "suggested_category": suggested_category,
        "suggested_category_label": CATEGORY_LABELS[suggested_category],
        "suggested_severity": severity,
        "urgency_score": urgency,
        "priority_score": priority_score,
        "confidence": confidence,
        "recommended_department": CATEGORY_DEPT_CODE.get(suggested_category, "PUBLIC_WORKS"),
        "explanation": reasons,
        "image_signals": img_info,
    }


def detect_duplicates(
    *,
    title: str,
    description: str,
    category: str,
    latitude: float,
    longitude: float,
    perceptual_hash: str,
    candidates: list[dict[str, Any]],
    radius_meters: float = 150.0,
    min_score: float = 0.48,
) -> list[dict[str, Any]]:
    """Explainable multimodal duplicate detection using geo, category, text, and photo hash."""
    query_text = f"{title} {description}"
    matches: list[dict[str, Any]] = []

    for c in candidates:
        dist = haversine_meters(latitude, longitude, float(c["latitude"]), float(c["longitude"]))
        if dist > radius_meters:
            continue
        geo_score = max(0.0, 1.0 - (dist / radius_meters))
        cat_match = 1.0 if c.get("category") == category else 0.25
        txt_sim = text_similarity(query_text, f"{c.get('title', '')} {c.get('description', '')}")

        img_sim = 0.0
        if perceptual_hash and c.get("perceptual_hash"):
            img_sim = phash_similarity(perceptual_hash, c["perceptual_hash"])

        # Weighted fusion (boost image weight when both have photos)
        if img_sim > 0.0:
            total = 0.36 * geo_score + 0.30 * txt_sim + 0.16 * cat_match + 0.18 * img_sim
        else:
            total = 0.44 * geo_score + 0.36 * txt_sim + 0.20 * cat_match

        if total < min_score:
            continue

        reasons = [f"Within {dist:.0f}m of {c['tracking_code']}"]
        if c.get("category") == category:
            reasons.append(f"Same category ({CATEGORY_LABELS.get(category, category)})")
        if txt_sim >= 0.25:
            reasons.append(f"Description similarity {int(txt_sim * 100)}%")
        if img_sim >= 0.72:
            reasons.append(f"Photo fingerprint match {int(img_sim * 100)}%")

        matches.append(
            {
                "candidate_incident_id": c["id"],
                "tracking_code": c["tracking_code"],
                "title": c["title"],
                "status": c["status"],
                "category": c["category"],
                "similarity_score": round(min(0.99, total), 3),
                "distance_meters": round(dist, 1),
                "text_similarity": txt_sim,
                "image_similarity": img_sim,
                "reasons": reasons,
            }
        )

    matches.sort(key=lambda m: m["similarity_score"], reverse=True)
    return matches[:5]


def compute_hotspots(incidents: list[dict[str, Any]], cell_deg: float = 0.0045) -> list[dict[str, Any]]:
    """Aggregate open incidents into spatial grid cells to expose geographic concentrations."""
    buckets: dict[tuple[int, int], list[dict[str, Any]]] = {}
    sev_weight = {"low": 1.0, "medium": 2.0, "high": 3.5, "critical": 5.0}
    for inc in incidents:
        if inc.get("status") in ("resolved", "duplicate", "rejected"):
            continue
        gx = int(round(float(inc["latitude"]) / cell_deg))
        gy = int(round(float(inc["longitude"]) / cell_deg))
        buckets.setdefault((gx, gy), []).append(inc)

    hotspots: list[dict[str, Any]] = []
    for (gx, gy), items in buckets.items():
        if len(items) < 1:
            continue
        avg_lat = sum(float(i["latitude"]) for i in items) / len(items)
        avg_lng = sum(float(i["longitude"]) for i in items) / len(items)
        intensity = sum(sev_weight.get(i.get("severity", "medium"), 2.0) for i in items)
        cat_counts = Counter(i.get("category", "other") for i in items)
        top_cat, top_n = cat_counts.most_common(1)[0]
        hotspots.append(
            {
                "grid_id": f"{gx}:{gy}",
                "latitude": round(avg_lat, 5),
                "longitude": round(avg_lng, 5),
                "incident_count": len(items),
                "intensity_score": round(intensity, 1),
                "dominant_category": top_cat,
                "dominant_category_label": CATEGORY_LABELS.get(top_cat, top_cat),
                "dominant_count": top_n,
                "district": Counter(i.get("district", "Central") for i in items).most_common(1)[0][0],
            }
        )
    hotspots.sort(key=lambda h: (h["incident_count"], h["intensity_score"]), reverse=True)
    return hotspots[:20]
