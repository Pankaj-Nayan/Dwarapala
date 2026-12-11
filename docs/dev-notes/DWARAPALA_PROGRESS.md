# Progress

## 2026-12-12 — warm glass theme + step 2 (Scam Lab, QR)

- Warm glass theme merged (`cc/v11-warm-glass`, AD-18): CSS tokens on shared components, AA contrast audited, phone/no-blur/reduced-transparency fallbacks.
- Step 2 (`cc/v11-step2`): Traffic simulator, Fraud patterns, QR intelligence rebuilt to the reference layouts. Tests 219 passed, 1 skipped.
- Next: step 3 (Black Box Cases + Learning, Limits Risk thresholds + Trusted lists) on the same components.

## 2026-12-12 — step 1 (Watch UI + real map), branch `cc/v11-watch-ui`

- PR #7 (Phases 4–6 WIP) is on main. Re-checked live on an isolated server: every sub-tab loads without errors; the functional work is in place, the UPI Shield reference layouts are not yet applied outside Watch.
- Done: Watch Live, Overview (own sub-tab), Large payments and Map rebuilt to the reference layouts; Leaflet vendored with offline SVG fallback. See `docs/IMPLEMENTATION_ROADMAP.md` (v1.1 step 1) and AD-16/AD-17.
- Tests: 219 passed, 1 skipped.
- Next: step 2 (Scam Lab Simulate/Patterns, Check Before Pay QR to reference layouts), then steps 3–6.

## Earlier notes (before PR #7 merge)


Active branch: `cc/v11-scamlab-check` at HEAD `5de1631` (uncommitted v1.1 work preserved; `v1.0` tag intact; `web/landing/` untouched).

## Completed in this continuation

1. **Repository & backend audit**:
   - Verified all backend admin APIs in `admin/backend.py`, `admin/analysis.py`, `admin/health.py`, `admin/trusted.py`, `admin/thresholds.py`, `admin/sanitize.py`, `admin/store.py`, `admin/router.py`, `admin/auth.py` and gateway/demo consumers (`gateway/api/routes.py`, `gateway/app.py`, `demo_server.py`, `demo_harness/router.py`, `integrations/agent_door/server.py`, `integrations/telegram/notifier.py`).
   - Removed duplicate `_gateway_revoke_mandate` definition in `demo_harness/router.py`.
2. **Frontend integration for Black Box, Spending Limits & Settings**:
   - Added `web/blackbox.js` (`#blackbox/cases`, `#blackbox/learning`, and `window.DWARAPALA_REPORT_HOOK` inside the Watch decision drawer).
   - Added `web/limits.js` (`#limits/thresholds` with bounds, stricter suggestions, save & revision rollback; `#limits/trusted` with read-only 13 gateway checks, read-only verified merchants, flagged VPA add/remove, and catalog add/remove).
   - Added `web/settings.js` (`#settings/status` System Status view and `window.DWARAPALA_ADMIN_EXTRAS` Export JSON download & Admin Reset inside `#settings/admin`).
   - Enriched Settings → About copy in `web/app.js` and updated `web/watch.js` to pass `record_hash` and `report_key` to `DWARAPALA_REPORT_HOOK`.
   - Wired `blackbox.js`, `limits.js`, and `settings.js` in `web/index.html`.
3. **Mock preview parity & landing deck**:
   - Extended `web/mock.js` with `/demo/feed/{index}`, `/demo/overview`, `/demo/alerts`, `/demo/large`, `/demo/map`, `/demo/admin-audit`, and all `/admin/*` endpoints for `?mock=1` preview parity.
   - Updated `web/landing.html` within the restricted boundary (`#modules` min-height `540vh`, `01 / 08` counters, `TAB` map, and 8 factual cards). `web/landing/` remains untouched.
4. **Internal UI redesign**:
   - Applied warm golden-yellow glassmorphism (frosted translucent surfaces with `backdrop-filter`, rounded cards, soft shadows, responsive desktop/mobile layout) in `web/styles.css` without altering the 14-module navigation or `web/landing/`.

## Verification & test results

- Full pytest suite (`.\.venv\Scripts\python.exe -m pytest -ra`, outside sandbox due to Windows `asyncio` socketpair restriction): **216 passed, 1 skipped** (`tests/agent/test_agent_llm_and_isolation.py:185`, live Ollama opt-in `RUN_OLLAMA_TESTS=1`).
- JS syntax check (`node --check` on all 10 `web/*.js` files): **10/10 passed** (`app.js`, `blackbox.js`, `limits.js`, `mock.js`, `modules.js`, `qr.js`, `scamlab.js`, `sections.js`, `settings.js`, `watch.js`).
- `Select-String` on `web/*.js` for `innerHTML` / `outerHTML` / `insertAdjacentHTML`: **0 code usages** (comments only).
- `git diff --check`: passed (0 whitespace/conflict errors).
- Live HTTP & headless Edge QA (`scratch/live_qa.py` against an isolated ephemeral `uvicorn` server + temp `DWARAPALA_DATA_DIR`):
  - Verified `/demo/capabilities`, `/demo/run` (attack blocked across 13 checks, clean authorized), `/demo/check` + `/demo/qr/history`, `/demo/simulate` + `/demo/patterns`, and `/admin/*` (`session`, `reports`, `cases`, `notes`, `labels`, `learning`, `thresholds`, `thresholds/rollback`, `trusted`, `system-status`, `export`, `reset`).
  - Verified headless Edge at `1440x900`, `390x844`, and `360x740` across `landing.html` (8 cards), all 19 `#module/subtab` routes, interactive Watch detail drawer + `Case & analyst review` hook, and 4 `?mock=1` preview routes: **0 console errors, 0 page errors, 0 horizontal overflow**.

## Remaining work / known limitations

- Live Ollama tests (`RUN_OLLAMA_TESTS=1`) were not executed in this environment (skipped in pytest; Ollama not exercised live).
- Changes remain uncommitted on `cc/v11-scamlab-check` per handover git-safety rules until reviewed/committed by the user.
- See `docs/IMPLEMENTATION_ROADMAP.md` and `docs/dev-notes/DWARAPALA_IMPLEMENTATION_PLAN.md` for full completion matrix.
