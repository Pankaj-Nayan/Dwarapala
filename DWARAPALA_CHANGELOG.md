# Continuation changes

- Verified all existing v1.1 backend endpoints (`admin/backend.py`, `admin/analysis.py`, `admin/health.py`, `admin/trusted.py`, `admin/thresholds.py`, `admin/sanitize.py`, `admin/store.py`, `admin/router.py`, `admin/auth.py`).
- Removed duplicate `_gateway_revoke_mandate` helper definition in `demo_harness/router.py`.
- Added `web/blackbox.js` (`#blackbox/cases`, `#blackbox/learning`, and `window.DWARAPALA_REPORT_HOOK` in Watch drawer) and passed `record_hash`/`report_key` from `web/watch.js`.
- Added `web/limits.js` (`#limits/thresholds` and `#limits/trusted`).
- Added `web/settings.js` (`#settings/status` and `window.DWARAPALA_ADMIN_EXTRAS` Export JSON + Admin Reset inside `#settings/admin`), and updated Settings → About text in `web/app.js`.
- Loaded `blackbox.js`, `limits.js`, and `settings.js` in `web/index.html`.
- Fixed `GET /demo/feed/{index}` route matching in `web/mock.js` and added mock handlers for `/demo/overview`, `/demo/alerts`, `/demo/large`, `/demo/map`, `/demo/admin-audit`, and `/admin/*`.
- Updated `web/landing.html` deck within restricted bounds (`#modules` height `540vh`, `01 / 08` counters, `TAB` map, 8 factual cards). Kept `web/landing/` intact.
- Applied warm golden-yellow glassmorphism internal UI redesign in `web/styles.css`.
- Verified `216 passed, 1 skipped` in pytest, `node --check` on all 10 `web/*.js`, `git diff --check`, and live HTTP + headless Edge QA at `1440x900`, `390x844`, and `360x740`.
- No files deleted.
