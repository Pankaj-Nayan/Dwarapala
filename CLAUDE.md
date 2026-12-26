# CLAUDE.md: working on Dwarapala

## Git workflow (mandatory)

- Never push to `main` and never merge into it, locally or on GitHub.
- For every change:
  1. Create a feature branch from the latest `main`.
  2. Run the tests (`python -m pytest -q`).
  3. Push only that branch.
  4. Open a Pull Request that states what, why, files, tests and risks.
  5. Wait for the owner's approval.
- Never merge your own PRs.
- Never force-push.

Dwarapala is an AI-agent payment security gateway (VVCE Hackshetra 3.0, FinTech/Cybersecurity, IBM sponsor).

**Core principle: AI can REQUEST payments; only deterministic code in `gateway/` can AUTHORIZE them.**
An LLM output never decides, skips or weakens a check. Every error fails closed (BLOCKED).

## Architecture (where things live)

| Path | Zone | Role |
|---|---|---|
| `shared/contracts.py` | shared | Pydantic models (`Mandate`, `PaymentRequest`, `Decision`, ...) and `CHECK_NAMES`, the ordered list of gateway checks. Money is always integer paise. |
| `gateway/` | TRUSTED | FastAPI gateway. `api/routes.py` orchestrates the flow; `policy/engine.py` is the pure, deterministic check engine; `mandate/store.py` is the in-memory mandate/spend store with a per-mandate lock; `merchant_validation/` is the trusted registry, catalog and flagged VPAs; `audit/recorder.py` is the hash-chained Agent Black Box. |
| `payment_sandbox/` | downstream | Simulated rail. Accepts only single-use HMAC tokens signed by the gateway. No real money. |
| `agent/` | UNTRUSTED | Scripted (`hijacked_agent.py`), naive LLM, and isolated CaMeL-style agents (Ollama Granite `granite4.2:3b`). Talks to the gateway only over HTTP via `agent/gateway_client.py`. Must never import `gateway`. |
| `demo_harness/` | demo | `/demo/*` backend for the phone web app (run, scamlab, plan, mandate, check, xray, feed, blackbox, scoreboard, approval, connect, capabilities, reset). PIN-protected (`X-Demo-Pin`) for state-changing calls. Calls the gateway over HTTP like an agent would. |
| `integrations/` | optional | Telegram family approval, Razorpay test mode. |
| `demo_server.py` | composition root | Gateway + sandbox rail + `/demo` + `/app` static web + `/razorpay` + Telegram poller lifespan. |
| `web/` | UI | Module-driven app (`modules.js`, `app.js`, `mock.js`, `index.html`, `landing.html`). Modules light up via `/demo/capabilities` or their probe path. |
| `scenarios/headphones/` | data | 13 scenario pages (2 clean + attacks A01-A11) and `scenario.json` with expected verdicts and checks. |
| `docs/` | docs | `UI_CONTRACT.md` is the API source of truth for `/demo/*`. Also ARCHITECTURE, SECURITY_DESIGN, DEMO_SCRIPT, DECISIONS, IMPLEMENTATION_ROADMAP, TECH_STACK. |

## Ground rules

- Read `docs/UI_CONTRACT.md` before touching `/demo/*`, and implement endpoints exactly as it says. Any new field must also be added to UI_CONTRACT.md.
- Adding a check means appending it to `CHECK_NAMES` (keep the order), implementing it in `gateway/policy/engine.py`, adding a Kannada line to `KN_CHECKS` in `web/app.js` (unknown checks fall back to the English reason), and never hard-coding the check count: use `len(CHECK_NAMES)`.
- Mandate create/revoke need the user token (`X-Dwarapala-User-Token`). Agents and MCP tools never hold it.
- Web: render API and attacker text with `textContent`, never `innerHTML`. No new CDNs (Razorpay checkout.js is the only one).
- Secrets come only from environment variables. Never commit or print them.
- Add new Python dependencies only when a phase calls for one, and pin it in `requirements.txt`.
- Workflow: one branch per phase (`cc/<name>`) from an up-to-date main. Keep commits small. Before opening the PR, `python -m pytest -q` must be all green and the feature must be tested live (server + curl.exe / Invoke-RestMethod + a browser check at 390px and desktop). Then push the branch and open a PR (see "Git workflow (mandatory)").
- After each phase, append to `docs/IMPLEMENTATION_ROADMAP.md`, and to `docs/DECISIONS.md` if a decision was made.

## How to run (Windows PowerShell)

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\.venv\Scripts\Activate.ps1
python -m pytest -q                      # RUN_OLLAMA_TESTS=1 adds live Ollama tests

$env:DWARAPALA_AUTH_SECRET = "<64 hex>"  # python -c "import secrets;print(secrets.token_hex(32))"
$env:DWARAPALA_USER_TOKEN  = "<different 64 hex>"
$env:DWARAPALA_ADMIN_TOKEN = "<third 64 hex>"   # v1.1 admin mode
$env:DWARAPALA_DEMO_PIN    = "4826"      # 4-8 digits
uvicorn demo_server:create_demo_app --factory --port 8001
# Web app: http://127.0.0.1:8001/app/   Agent CLI: python -m agent.run_demo --agent scripted|naive-llm|isolated-llm
```

Optional env vars: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_GUARDIAN_CHAT_ID`, `RAZORPAY_KEY_ID` (`rzp_test_` only), `RAZORPAY_KEY_SECRET`, `DWARAPALA_AGENT_MODEL` (default `granite4.2:3b`), `DWARAPALA_GUARDIAN_MODEL` (default `granite3-guardian:2b`), `GATEWAY_URL` (default `http://127.0.0.1:8001`).

Tests reach the gateway through `TestClient`: `tests/demo_harness/test_demo_harness.py::_wire_fake_gateway_client` monkeypatches `agent.gateway_client`.

## Phase plan (finishing work)

| Phase | Branch | Scope |
|---|---|---|
| 0 | `cc/claude-md` | Orientation + this file |
| 1 | `cc/landing-live` | Live 3D landing page from the zip; `/` redirects to `/app/landing.html` |
| 2 | `cc/ui-polish` | Compare language, Coming-soon copy, Check results, Passport empty state, Reset fallback, Telegram check count, 1930 box rules |
| 3 | `cc/limits` | `max_payments_per_10min` + `within_payment_rate` check (F19) |
| 4 | `cc/passport` | ML-DSA-65 Mandate Passport (dilithium-py, EDUCATIONAL) + `mandate_signature_valid` check |
| 5 | `cc/shield` | Kannada Shield + Injection Vaccine (rules + Granite Guardian, ADVISORY ONLY) |
| 6 | `cc/mcp` | Agent Door: MCP server at `/mcp` (FastMCP, agent-side tools only) |
| 7 | `cc/a12` | Mentor's attack A12, only once it has been described |
| 8 | `cc/docs` | README, ARCHITECTURE, SECURITY_DESIGN, TECH_STACK, DECISIONS, UI_CONTRACT, DEMO_SCRIPT |
| 9 | `cc/release` | Full QA, security sweep, tag v1.0 |
