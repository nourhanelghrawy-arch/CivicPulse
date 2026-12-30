# CivicPulse — Automated QA & Test Report

**Owner:** Agent 12 — QA and Testing Engineer  
**Phase:** 8 (Security & Testing)  
**Date:** 2026-12-30  
**Command Executed:** `python -m unittest discover -s tests -p "test_*.py" -v`  
**Result:** **19 / 19 PASSED (0 failures, 0 errors, 17.999s)**

## Test Matrix Summary

| Suite | Test | Result |
|---|---|---|
| `test_ai.py` | `test_classification_across_categories` (10/10 categories) | PASS |
| `test_ai.py` | `test_duplicate_detection_precision` | PASS |
| `test_ai.py` | `test_external_ai_fallback_transparent` | PASS |
| `test_ai.py` | `test_haversine_known_distance` | PASS |
| `test_ai.py` | `test_hotspot_clustering` | PASS |
| `test_ai.py` | `test_severity_and_equity_boost` | PASS |
| `test_ai.py` | `test_vague_text_conservative_fallback` | PASS |
| `test_security.py` | `test_csrf_enforced_on_mutations` | PASS |
| `test_security.py` | `test_csv_formula_injection_neutralized` | PASS |
| `test_security.py` | `test_password_hashing_and_constant_verify` | PASS |
| `test_security.py` | `test_path_traversal_blocked` | PASS |
| `test_security.py` | `test_public_endpoint_hides_pii_and_internal_notes` | PASS |
| `test_security.py` | `test_rbac_enforcement_matrix` | PASS |
| `test_security.py` | `test_security_headers_present` | PASS |
| `test_security.py` | `test_sql_injection_neutralized` | PASS |
| `test_security.py` | `test_upload_rejects_disguised_executable` | PASS |
| `test_e2e_journeys.py` | `test_complete_journeys_a_b_c_d` | PASS |
| `test_e2e_journeys.py` | `test_duplicate_flag_workflow_and_admin_merge` | PASS |
| `test_e2e_journeys.py` | `test_persistence_across_restart` | PASS |

## Defects Caught & Resolved During Testing
1. **Database migration transaction conflict (Phase 6):** `conn.executescript()` implicitly commits in Python `sqlite3`, causing `COMMIT` error in `backend/db.py`. Fixed by running `executescript()` directly under `_write_lock`.
2. **CSP inline event handler (Phase 5 review):** Removed `onmouseover`/`onmouseout` inline JS in `static/js/views/public.js` in favor of `.recent-item-link:hover` CSS rule.
3. **Test harness corrections (Phase 8):** Updated `test_security.py` expectation for unauthenticated `/api/analytics/dashboard` from `403` to the stricter `401 Unauthorized`; fixed 3-tuple unpacking in `test_e2e_journeys.py`.

## Known Testing Limitations
- Browser-based Playwright cross-browser tests could not run because Node.js/Playwright are not installed in this environment. Visual/interactive browser verification is performed separately in Phase 11 via headless Chrome / live verification.
- Load testing is executed in Phase 9 via `scripts/load_test.py`.
