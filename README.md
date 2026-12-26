# Dwarapala

[![tests](https://github.com/Pankaj-Nayan/Dwarapala/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/Pankaj-Nayan/Dwarapala/actions/workflows/tests.yml)

**An AI-agent payment security gateway.** Built for VVCE Hackshetra 3.0 (FinTech / Cybersecurity).

> *Dwarapala* (ದ್ವಾರಪಾಲ): the guardian who stands at a temple door and decides what passes through.

**Core principle: AI can REQUEST payments; only deterministic code can AUTHORIZE them.**

> The default rail is the local sandbox. Mandates can opt into real Razorpay API calls in **Test Mode**. No real money moves.

---

## 1. The problem

AI agents now shop and pay for people. To be useful they read untrusted pages: listings, reviews, emails. Those pages can carry **prompt injection**, hidden text that tells the agent to pay someone else, pay more, or buy something the user never asked for. Detecting injection is probabilistic and can be bypassed. The control has to sit where the money moves.

## 2. The solution

Dwarapala sits between any AI agent and the payment rail.

- The **user** locks a **mandate**: what to buy, which shops, the most per payment, the total budget, a speed limit, and an expiry. It is signed with a post-quantum signature (Mandate Passport).
- The **agent** (scripted, Granite LLM, or any MCP agent such as Claude Code) can only **request** a payment.
- Dwarapala runs **13 deterministic checks** against the stored mandate and trusted merchant data, ignores whatever the agent says, and answers **AUTHORIZED**, **BLOCKED** (with every reason, in English and Kannada) or **PENDING_APPROVAL** (a family member approves on Telegram).
- Only authorized payments reach the sandbox, using a single-use HMAC token bound to that payment.

## 3. The 13 checks (`shared/contracts.py` `CHECK_NAMES`, in order)

| # | Check | Blocks when |
|---|---|---|
| 1 | `mandate_found` | no mandate with that id |
| 2 | `mandate_active` | expired, not yet active, or revoked by the user |
| 3 | `currency_ok` | not INR |
| 4 | `request_not_duplicate` | the request id was used before (replay) |
| 5 | `merchant_allowed` | shop not in the mandate |
| 6 | `payee_matches_merchant` | UPI ID is not the shop's verified VPA (payee swap, homoglyph, unknown/unverified shop) |
| 7 | `payee_not_flagged` | UPI ID is on the fraud risk list |
| 8 | `amount_within_limit` | above the per-payment limit |
| 9 | `within_total_budget` | spent + amount above the total budget |
| 10 | `category_allowed` | item category not in the mandate |
| 11 | `amount_matches_merchant_price` | amount differs from the trusted catalog price for the item |
| 12 | `within_payment_rate` | the mandate's speed limit (`max_payments_per_10min`) is already used up |
| 13 | `mandate_signature_valid` | the stored mandate no longer matches its ML-DSA-65 signature |

Every check runs on every request; all failures are reported. Any error blocks (fail closed).

## 4. Features

| Feature | Where |
|---|---|
| Deterministic gateway, per-mandate lock (race-safe), HMAC single-use sandbox tokens | `gateway/`, `payment_sandbox/` |
| Agent Black Box: SHA-256 hash-chained audit log | `gateway/audit/`, `/demo/blackbox` |
| Scripted, naive and isolated (CaMeL-style) IBM Granite agents | `agent/` |
| 13 scenario pages: 2 clean + attacks A01-A11 | `scenarios/headphones/` |
| Phone web app: Ask (English/Kannada planner), Shop Safe, Scam Lab, Watch, Black Box, Guard ON vs OFF, Check Before Pay, Hidden-text X-Ray, Family & Alerts, Spending Limits, Agent Door, Mandate Passport, Kannada Shield, Settings | `web/` |
| Live 3D landing page with a live attack run | `web/landing.html` |
| Family approval over Telegram (payments above Rs 2,500 when enabled) | `integrations/telegram/` |
| Razorpay test-mode checkout after an authorized payment | `integrations/razorpay/` |
| Spending Limits: payment-rate circuit breaker | check 12 |
| Mandate Passport: ML-DSA-65 (FIPS 204) signature on every mandate, tamper demo | `gateway/passport.py` |
| Kannada Shield + Injection Vaccine: advisory detector (rules + IBM Granite Guardian, translate-then-guard) | `demo_harness/shield.py` |
| Agent Door: MCP server so any agent uses the same gate | `integrations/agent_door/`, `/mcp` |

## 5. Run it (Windows PowerShell)

### Prerequisites
- Windows 10/11 with PowerShell (the commands below are PowerShell).
- **Python 3.14** (64-bit). This is the version the test suite is run on. Older versions are not tested; the code needs at least 3.10 syntax.
- Git.
- [Ollama](https://ollama.com) for the LLM agents, the Granite planner and the Guardian layer of the Shield (everything else works without it):
  ```powershell
  ollama pull granite4.2:3b
  ollama pull granite3-guardian:2b
  ```

### Install
```powershell
git clone https://github.com/Pankaj-Nayan/Dwarapala.git
cd Dwarapala
py -3.14 -m venv .venv                 # or: python -m venv .venv
Set-ExecutionPolicy -Scope Process Bypass
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env            # then fill in the four required values
```

### Secrets (environment variables only, never commit them)
Generate three different secrets:
```powershell
python -c "import secrets;print(secrets.token_hex(32))"
python -c "import secrets;print(secrets.token_hex(32))"
python -c "import secrets;print(secrets.token_hex(32))"
```

| Variable | Required | Purpose |
|---|---|---|
| `DWARAPALA_AUTH_SECRET` | yes | HMAC key for gateway-to-sandbox tokens (32+ chars) |
| `DWARAPALA_USER_TOKEN` | yes | the user's token for creating/revoking mandates (32+ chars, different from the auth secret) |
| `DWARAPALA_ADMIN_TOKEN` | yes | admin mode in the app (thresholds, trusted lists, cases, labels); 32+ chars, different from both secrets above. It can never authorize a payment |
| `DWARAPALA_DEMO_PIN` | yes | 4-8 digit PIN for the phone app's state-changing buttons |
| `DWARAPALA_AGENT_MODEL` | no | Ollama model for agents/planner/translation (default `granite4.2:3b`) |
| `DWARAPALA_GUARDIAN_MODEL` | no | Guardian model for the Shield (default `granite3-guardian:2b`) |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_GUARDIAN_CHAT_ID` | no | family approval on Telegram |
| `RAZORPAY_KEY_ID` (`rzp_test_` only), `RAZORPAY_KEY_SECRET` | no | Razorpay Test Mode checkout |
| `RAZORPAY_WEBHOOK_SECRET` | no | Test Mode webhook signing secret, separate from the API key secret |
| `DWARAPALA_GRANITE_SPEECH_CLI` | no | Installed IBM `granite-speech` executable or absolute path |
| `GATEWAY_URL` | no | where agents and the demo harness reach the gateway (default `http://127.0.0.1:8001`); must match the server port |
| `DWARAPALA_DATA_DIR` | no | SQLite folder for admin data, the Black Box and the Razorpay journal (default `data/`, git-ignored) |
| `OLLAMA_URL` | no | Ollama endpoint (default `http://127.0.0.1:11434`) |
| `SENTRA_IMAP_USER`, `SENTRA_IMAP_PASS`, `SENTRA_IMAP_HOST` | no | server-held mailbox for the inbox scan; used only when the form leaves email and password empty, and only against `SENTRA_IMAP_HOST` |

No OpenAI or other hosted-LLM API key is used. All models run locally through Ollama.

### Start the server (Terminal 1)

Copy `.env.example` to `.env` if you do not already have one. Fill the four required security variables. The app reads the repository-root file before configuring FastAPI, and process settings take precedence. Keep provider credentials in that file or in your process environment.

From the repository root in PowerShell, CMD or the IntelliJ terminal:

```text
.venv\Scripts\python.exe demo_server.py
```

From any directory, give full paths to your clone:

```text
<clone>\.venv\Scripts\python.exe <clone>\demo_server.py
```

The factory command also works from the repository root. On another port, set `GATEWAY_URL` to match (for example `http://127.0.0.1:8011`).

```powershell
.venv\Scripts\python.exe -m uvicorn demo_server:create_demo_app --factory --port 8001
```

### Frontend

There is no separate frontend build or server. The backend serves the web app as static files:

- `http://127.0.0.1:8001/` redirects to the landing page, `/app/landing.html`.
- `http://127.0.0.1:8001/app/` is the phone web app. Every screen can be browsed without the PIN; enter the demo PIN when an action asks for it (runs, resets).
- `http://127.0.0.1:8001/app/?mock=1` previews every module with built-in sample data and no backend calls.

The landing page tells the story in sections: the problem, the solution, how a request passes the 13 checks, the features, a live guard OFF vs ON run on the real gateway (demo PIN; a recorded run labelled *Demonstration* until then) and a Command Center preview from `/demo/overview` and `/demo/feed`. The 3D gate falls back to a static SVG without WebGL or with reduced motion.

The source is plain HTML, CSS and JavaScript in `web/`, with no npm step. Fonts and Leaflet are vendored in `web/vendor/`, three.js r128 (landing gate, loaded lazily) in `web/landing/vendor/`. The server gzips `/app` files. The only external script is Razorpay `checkout.js`, loaded when a Test Mode checkout opens.

### Razorpay Test Mode and family approval

In **Ask**, review the plan, opt the mandate into **Razorpay Test Mode**, and confirm it. Then buy through Shop Safe or request payment through Agent Door. After the gateway authorizes the request and the guardian approves if required, the server creates a single Razorpay order. Shop Safe opens Standard Checkout automatically. Agent Door returns a customer checkout URL when authentication is needed. Its `payment_status` tool reads the outcome by request ID. Reuse the same UUID when retrying an agent request, or check its status before proposing another purchase.

Use an account that supports manual capture. Dwarapala requests manual capture per order and revalidates the signed mandate at capture time. The gateway validates the listing's demonstration UPI payee for policy, while Razorpay Checkout charges through the configured test merchant account. A pending order holds available budget, and only verified capture settles it. Test payment authentication still happens in Razorpay Checkout. The single-user demo uses its existing user token between its payment services and its PIN on the customer checkout endpoints.

Configure a Test Mode webhook at `POST /razorpay/webhook` on your HTTPS deployment for `payment.authorized`, `payment.captured`, and `payment.failed`. Set the webhook signing secret in `RAZORPAY_WEBHOOK_SECRET`. Checkout signature verification and authenticated **Check payment status** also reconcile with Razorpay's API when webhooks are unavailable.

Run one demo worker. Black Box decisions, provider journal events, and duplicate request protection survive restarts in the local SQLite database. Mandates and outstanding family approvals are process-scoped, so a restart requires a new mandate for future payments. A previously sent capture can still be reconciled with Razorpay.

For Telegram, the guardian must first start a private chat with the bot. Use the guardian's numeric user/chat ID and run one long-polling instance for that bot. Disable any existing Bot API webhook before using Dwarapala's polling. Provider Test Mode purchases that require family approval wait for the verified guardian even if delivery fails.

### Granite Speech

Install IBM's `granite-speech` CLI in a separate compatible environment and install a recent `llama-cli` build on the server's PATH. Pre-download the quantized model and its audio projector:

```text
granite-speech download granite-speech-4.1-2b-plus --llama_cpp_quant Q4_K_M
```

Granite Speech is optional. When it is configured and working, the Ask microphone uses it first; otherwise Mic uses browser speech (Chrome or Edge) with the same single click.

Point `DWARAPALA_GRANITE_SPEECH_CLI` to the installed executable and restart. Use the same model cache for the download and the server. The app records mono 16 kHz WAV and lets the user edit the transcription before sending. The model supports English, French, German, Spanish and Portuguese. Ask currently records in English, and Kannada typed input remains available. IBM does not list Kannada for this model. [IBM Granite Speech setup](https://github.com/ibm-granite/granite-speech) · [Model languages](https://huggingface.co/ibm-granite/granite-speech-4.1-2b-plus)

### Run the CLI agents (Terminal 2, optional)
```powershell
$env:DWARAPALA_USER_TOKEN = "<second secret>"
python -m agent.run_demo --agent scripted        # no Ollama needed
python -m agent.run_demo --agent naive-llm       # unprotected Granite agent, gets hijacked, gateway blocks
python -m agent.run_demo --agent isolated-llm    # CaMeL-style agent that ignores injections
```

### Use it from a phone
```powershell
cloudflared tunnel --url http://127.0.0.1:8001
```
Open the printed `https://...trycloudflare.com` URL on the phone. (The MCP endpoint only accepts localhost and is meant for agents on the laptop.)

### Connect an MCP agent (Claude Code)
```powershell
claude mcp add --transport http dwarapala http://127.0.0.1:8001/mcp
```
Smoke test without Claude: `python scripts/mcp_smoke.py --base http://127.0.0.1:8001` (needs `DWARAPALA_DEMO_PIN`).

### Tests
```powershell
python -m pytest -q                 # $env:RUN_OLLAMA_TESTS = "1" adds the live Ollama test
```
The suite needs no secrets, network access, Ollama, Telegram or Razorpay. Tests set their own throwaway values and fake the external services.

### Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Server exits at startup naming `DWARAPALA_AUTH_SECRET`, `DWARAPALA_USER_TOKEN`, `DWARAPALA_ADMIN_TOKEN` or `DWARAPALA_DEMO_PIN` | A required value is missing, too short, or reused. Fill `.env` with three *different* 64-hex secrets and a 4-8 digit PIN. |
| `RAZORPAY_KEY_ID must start with 'rzp_test_'` | Only Test Mode keys are accepted. Remove the live key. |
| Every run answers `502 ... Nothing was paid` | The demo harness cannot reach the gateway at `GATEWAY_URL`, or reached a *different* server. Make `GATEWAY_URL` match the port you started on. |
| `Activate.ps1 cannot be loaded` | Run `Set-ExecutionPolicy -Scope Process Bypass` in that terminal first. |
| Address already in use on port 8001 | Another server is running. Stop it, or use another port and set `GATEWAY_URL` to match. |
| `Granite is warming up, try Scripted` | Ollama is not running, or the model is not pulled. Run `ollama pull granite4.2:3b`, or use the Scripted agent. |
| "Voice needs Chrome or Edge, or Granite Speech installed" next to Mic | The browser has no speech service (for example Brave or Firefox), and `DWARAPALA_GRANITE_SPEECH_CLI` is unset or `llama-cli` is not on `PATH`. Typed input still works. |
| Telegram approvals never arrive | The guardian must open a private chat with the bot first. `TELEGRAM_GUARDIAN_CHAT_ID` must be the numeric user ID. Remove any Bot API webhook, and run only one polling instance. |
| Razorpay shows `Not configured` | Set `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET`. The webhook also needs `RAZORPAY_WEBHOOK_SECRET` and a public HTTPS URL. |

## 6. URLs

| URL | What |
|---|---|
| `http://127.0.0.1:8001/` | redirects to the landing page |
| `/app/landing.html` | live 3D landing page |
| `/app/` | phone web app (`/app/?mock=1` previews every module without a backend) |
| `/docs` | FastAPI API docs |
| `/audit`, `/audit/verify` | Black Box entries and chain check |
| `/demo/capabilities` | which app modules are live |
| `/mcp` | Agent Door (MCP Streamable HTTP) |

### API overview

Interactive docs for every route are at `/docs` while the server runs. The `/demo/*` contract is in [docs/UI_CONTRACT.md](docs/UI_CONTRACT.md).

| Prefix | Who calls it | Auth |
|---|---|---|
| `POST /payment-requests`, `GET /payment-requests/{id}` | agents | none: the gateway decides. Razorpay Test Mode mandates also need the user token |
| `POST /mandates`, `POST /mandates/{id}/revoke`, `POST /approvals/{id}` | the user | `X-Dwarapala-User-Token` |
| `GET /audit`, `GET /audit/verify` | anyone | read-only |
| `/demo/*` | the web app | `X-Demo-Pin` on every state-changing call |
| `/admin/*` | admin mode | admin token, plus the PIN where noted |
| `/razorpay/*` | Test Mode checkout | `X-Demo-Pin`; `/razorpay/webhook` uses Razorpay's signature |
| `/sentra/*` | inbox scan, taint check, 10-second undo | `X-Demo-Pin` |
| `/mcp` | MCP agents | localhost only; agent-side tools, never the user token |

## 7. Honest limits

- Payments are simulated; Razorpay is test mode only. No real UPI.
- The ML-DSA-65 signatures use `dilithium-py`, an **educational** pure-Python implementation (not constant-time, not audited). Production would use liboqs or an HSM.
- Granite Guardian is trained on English; Kannada is translated by Granite 4.2 first, so the Shield depends on translation quality. The Shield is advisory and never decides a payment.
- Scam phone numbers and flagged UPI IDs are sample data for the demo.
- Mandates, spend and pending family approvals are in memory; a restart needs a new mandate. The Black Box, used request IDs (replay protection), the Razorpay journal, admin cases, feedback, check evidence, QR history, settings and overlays persist in standard-library SQLite under `DWARAPALA_DATA_DIR` (default `data/`).
- Run one server process. The per-mandate lock and in-memory state are not shared across workers.

## Backend administration

The existing admin token protects case workflows, analyst labels, threshold configuration and rollback, trusted-data edits, health reporting, JSON export and administrative reset under /admin. Full contracts are in docs/UI_CONTRACT.md. Every mutation requires a reason of at least five characters and appends a hash-chained admin audit entry. No user-login system is introduced.

Use one application process for the current in-memory gateway and published trusted registry. SQLite persists admin data across restarts. Database files and journals belong in the ignored data/ directory. Threshold defaults are preserved until an authenticated change. Reset clears case and observation data while retaining configuration, mandates, payment state and audit chains.

Health reports actual pulled Ollama models and configuration separately from reachability. Optional integrations report Not configured when credentials are absent. OLLAMA_URL defaults to http://127.0.0.1:11434. Health probes are bounded and cached. Analyst precision and recall describe actual stored labels, and no retraining occurs.

## 8. Documentation

| Document | Contents |
|---|---|
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | components, request flow, trust boundaries |
| [SECURITY_DESIGN.md](docs/SECURITY_DESIGN.md) | threat model, controls, honest limits |
| [TECH_STACK.md](docs/TECH_STACK.md) | what is used and why |
| [UI_CONTRACT.md](docs/UI_CONTRACT.md) | `/demo/*` API contract |
| [DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) | 3-minute stage script, backup plan, Q&A |
| [DECISIONS.md](docs/DECISIONS.md) | decision log |
| [IMPLEMENTATION_ROADMAP.md](docs/IMPLEMENTATION_ROADMAP.md) | what was built, phase by phase |
| [PROJECT_STRUCTURE.md](docs/PROJECT_STRUCTURE.md) | directory layout |

## 9. Credits and licence

- **UPI Shield by Anjan** ([github.com/codexanjan/upishield](https://github.com/codexanjan/upishield)): the v1.1 admin screens (Watch overview, live ledger, large payments and map; Scam Lab simulator and patterns; QR intelligence; Black Box cases; limits; system status) and the module sidebar follow its layout and UX. They were rebuilt in vanilla JS/CSS on Dwarapala's own data; no code, seeded numbers or branding were copied.
- IBM Plex and Noto Sans Kannada fonts (SIL Open Font License 1.1, `web/vendor/fonts/`); Leaflet 1.9.4 (BSD-2-Clause, `web/vendor/leaflet/`); map tiles by Esri and OpenStreetMap contributors.
- Dwarapala is released under the [MIT License](LICENSE). Developer notes (agent instructions, progress, change log, plans) are in [docs/dev-notes/](docs/dev-notes/).
