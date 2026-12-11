# Dependencies

demo_server.py composes gateway, sandbox, demo routes, admin SQLite, MCP, monitoring middleware (`admin/health.py`) and integrations.
demo_harness/router.py runs agents through agent/gateway_client.py and derives views from gateway/audit records. Simulator work calls that same runner.
demo_harness/check.py is shared by Check Before Pay and Agent Door, consuming trusted registry snapshots and threshold bounds.
admin/store.py owns settings, trusted overlays, QR history, evidence, cases, labels and the hash-chained admin audit.
admin/backend.py, admin/analysis.py, admin/trusted.py, admin/thresholds.py, admin/health.py, admin/sanitize.py, admin/router.py and admin/auth.py expose the X-Dwarapala-Admin-Token protected admin APIs.
gateway/api/routes.py and gateway/app.py read the active published `app.state.registry` snapshot for payment evaluation and pending family-approval revalidation while preserving all 13 deterministic checks in `shared/contracts.py`.
web/modules.js owns the fixed 14-module navigation. web/sections.js owns the sub-tab registry and Settings → Admin unlock.
web/watch.js, web/scamlab.js, web/qr.js, web/blackbox.js, web/limits.js and web/settings.js register sub-tabs and Watch drawer hooks against `window.DWARAPALA_SECTIONS`, `window.DWARAPALA_REPORT_HOOK` and `window.DWARAPALA_ADMIN_EXTRAS`.
web/app.js supplies section context (`adminCall`, `apiCall`, `el`) and default module views. web/mock.js provides `?mock=1` preview parity across Watch, Check, Scam Lab, Black Box, Limits and Settings.
web/landing.html consumes module links (`TAB`) and web/landing/live.js capability badges (`data-mod`). Landing assets in `web/landing/` are untouched.
Tests use isolated SQLite directories (`DWARAPALA_DATA_DIR` / `:memory:`) and a TestClient gateway transport. Live validation uses an isolated temporary server and data directory.

No files have been deleted.
