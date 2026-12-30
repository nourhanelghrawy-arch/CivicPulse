# CivicPulse — Market Research & Competitive Discovery

**Owner:** Agent 3 — Market Research Specialist  
**Phase:** 1 (Research & Discovery)  
**Date:** 2026-12-30  
**Sources:** Live web research conducted on 2026-12-30 (`search_web` summaries citing Mark-a-Spot, CivicPlus/SeeClickFix, FixMyStreet/mySociety, SocietyWorks, Open311, IRE Journals, MDPI, IJRPR). No findings fabricated.

## 1. Existing Civic Reporting Landscape

| Platform | Model | Strengths | Documented Limitations |
|---|---|---|---|
| **SeeClickFix (CivicPlus)** | Proprietary SaaS CRM | End-to-end 311 CRM, built-in AI photo classification/routing, native asset-management integrations (e.g., Accela), Open311 public read endpoint | Vendor lock-in and high SaaS licensing costs for smaller municipalities; data migration complexity |
| **FixMyStreet (mySociety)** | Open-source (AGPL) & Pro SaaS | Public mapping transparency, low friction citizen reporting, native Open311 GeoReport v2 support | Minimal built-in AI in core open-source code; heavy lift integrating with legacy municipal back-ends without webhooks/Open311 |
| **Traditional 311 Systems** | Legacy telephony / enterprise suites | Familiar phone intake | Bureaucratic friction, closed data silos, poor spatial visualization |
| **Open311 (GeoReport v2)** | Open interoperability protocol | Standardizes REST GET/POST for XML/JSON across front-ends and back-ends | Not standalone software; weak native support for granular multi-step work-order states; polling inefficiencies; adoption gaps in smaller cities |

## 2. Documented Stakeholder Pain Points

### Citizens
1. **Reporting Fatigue / "Notification Black Hole":** Reports stall digitally or close without explanation when handoffs between departments fail or work finishes offline.
2. **Account Wall Friction:** Heavy registration barriers deter casual reporting. *(Design decision: keep signup fast and clear while preserving authenticated ownership for tracking & notifications.)*
3. **Duplicate Clutter:** Multiple residents report the same pothole or leak, cluttering maps and splitting updates.

### Municipal Staff & Field Crews
4. **Data Silos:** Reporting tools sit disconnected from work-order assignment, status history, and verification evidence.
5. **Low-Quality / Spam Submissions:** Vague text and blurry/invalid photos waste manual triage time.
6. **Black-Box AI Distrust:** Field supervisors distrust automated merges or downgrades without confidence scores, reasoning, and human override controls.

### Administrators & Policy Makers
7. **Equity & Reporting Bias:** Wealthier, smartphone-heavy neighborhoods generate disproportionate report volume, risking skewed resource allocation unless priority scoring accounts for historical neglect and geographic clusters.
8. **Lack of Closed-Loop Proof:** Without before/after photo verification, KPIs measure ticket closures rather than verified repairs.

## 3. Identified Market Gaps & CivicPulse Differentiation

1. **Explainable Multimodal Duplicate Detection (XAI):** Combine Haversine geospatial proximity + temporal window + text similarity + perceptual photo hashing, showing **exact match reasons and percentage score** with one-click admin confirm/dismiss/merge — never silent black-box deletion.
2. **Transparent AI Provider Boundary:** Plug-and-play Vision/LLM provider (`GEMINI_API_KEY` / `OPENAI_API_KEY`) with a **first-class deterministic local fallback** that explicitly reports provider mode, confidence, and contributing signals.
3. **Closed-Loop Photo Verification:** Field crews upload completion evidence photos; administrators inspect **before vs. after** side-by-side before closing incidents and updating analytics.
4. **Equity- & Hotspot-Aware Prioritization:** Spatial grid clustering surfaces chronic geographic concentrations alongside severity/urgency scores and SLA tracking.
5. **Granular Multi-Stage Status Lifecycle:** Strict state machine (`submitted` → `triaged` → `assigned` → `in_progress` → `pending_verification` → `resolved` / `duplicate` / `rejected` / `reopened`) with immutable audit trail and instant citizen notifications — overcoming Open311's basic state-tracking limit.
6. **Open311-Ready Architecture:** Standardized REST JSON API with an optional `/api/open311/v2/requests` interoperability endpoint for future municipal integrations.

## 4. Known Research Limitations
- Web search returned secondary summaries of vendor and academic literature; no primary interviews with municipal staff were performed in this autonomous build session.
- Equity weighting defaults use configurable geographic/repeat-incident heuristics rather than real census shapefiles (documented as a production extension).
