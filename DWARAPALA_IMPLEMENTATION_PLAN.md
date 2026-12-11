# v1.1 completion matrix

Baseline inspected on `cc/v11-scamlab-check` at HEAD `5de1631` with uncommitted v1.1 backend/docs/UI work preserved (`v1.0` tag intact).

| Requirement | Existing implementation and evidence | Status | Notes |
|---|---|---|---|
| Core 13 gateway checks & mandates | `shared/contracts.py`, `gateway/`, `payment_sandbox/`, `agent/` | COMPLETE | Unchanged; 13 checks preserved |
| Admin foundation | `admin/auth.py`, `admin/store.py`, `admin/router.py`, `web/sections.js`, `test_admin_foundation.py` | COMPLETE | Constant-time token, 5-char reason, hash-chained audit |
| A Overview (Command Center) | `demo_harness/insights.py`, `/demo/overview`, `web/watch.js` | COMPLETE | Verified live & mock |
| B Live Monitor & Alerts | `/demo/feed/{index}`, `/demo/alerts`, `web/watch.js` + `DWARAPALA_REPORT_HOOK` | COMPLETE | Fixed mock `/demo/feed/{index}` routing |
| C Large Payments | `/demo/large`, `web/watch.js` | COMPLETE | Verified live & mock |
| D Payment Map | `/demo/map`, `web/watch.js` (SIMULATED) | COMPLETE | Verified live & mock |
| E Traffic Simulator | `/demo/simulate`, `web/scamlab.js`, `test_scamlab_insights.py` | COMPLETE | Uses sandbox gateway path |
| F Fraud Patterns | `/demo/patterns`, `web/scamlab.js`, `test_scamlab_insights.py` | COMPLETE | Real aggregation + SVG bars |
| G Risk Thresholds | `admin/thresholds.py`, `admin/backend.py`, `web/limits.js`, `test_backend.py` | COMPLETE | Bounds, suggestions, rollback, audited writes |
| H Trusted Lists & Rules | `admin/trusted.py`, `admin/backend.py`, `web/limits.js`, `gateway/`, `test_backend.py` | COMPLETE | Read-only 13 checks + merchants; flagged VPA/catalog overlays |
| I QR Intelligence | `demo_harness/check.py`, `demo_harness/router.py`, `web/qr.js`, `test_qr_history.py` | COMPLETE | Parsed fields, scam types, SQLite history |
| J Cases | `admin/backend.py`, `admin/analysis.py`, `admin/store.py`, `web/blackbox.js`, `test_backend.py` | COMPLETE | Case lifecycle, notes, duplicate prevention, Watch hook |
| K Learning | `admin/backend.py`, `admin/analysis.py`, `web/blackbox.js`, `test_backend.py` | COMPLETE | Precision/recall, actual model status, `retraining=false` |
| L System Status | `admin/health.py`, `admin/backend.py`, `web/settings.js`, `test_backend.py` | COMPLETE | Health probes, ML-DSA self-test, sanitized errors |
| M Settings (Export, Reset, About) | `admin/backend.py`, `admin/sanitize.py`, `web/settings.js`, `web/app.js` | COMPLETE | Secret-redacted JSON export, scoped reset, About |
| Cards Simulator / Payments | `integrations/razorpay/router.py`, `web/app.js`, `web/scamlab.js` | COMPLETE | Preserved Razorpay test mode & Traffic Simulator |
| Landing deck | `web/landing.html` (8 cards, `TAB`, counters, `#modules` height) | COMPLETE | `web/landing/` untouched |
| Internal UI redesign | `web/styles.css` | COMPLETE | Warm golden-yellow glassmorphism, desktop + mobile |
| Documentation and QA | `DWARAPALA_*.md`, `docs/IMPLEMENTATION_ROADMAP.md`, pytest + live Edge QA | COMPLETE | 216 passed, 1 skipped (live Ollama opt-in) |
