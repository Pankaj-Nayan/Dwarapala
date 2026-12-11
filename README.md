# Dwarapala

**An AI-agent payment security gateway.** Built for VVCE Hackshetra 3.0 (FinTech / Cybersecurity).

> *Dwarapala* (ದ್ವಾರಪಾಲ): the guardian who stands at a temple door and decides what passes through.

**Core principle: AI can REQUEST payments; only deterministic code can AUTHORIZE them.**

> All payments are **simulated** (`payment_sandbox/`). Razorpay is used in **test mode** only. No real money moves.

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
- Python 3.11+
- [Ollama](https://ollama.com) for the LLM agents, the Granite planner and the Guardian layer of the Shield (everything else works without it):
  ```powershell
  ollama pull granite4.2:3b
  ollama pull granite3-guardian:2b
  ```

### Install
```powershell
git clone https://github.com/Pankaj-Nayan/Dwarapala.git
cd Dwarapala
python -m venv .venv
Set-ExecutionPolicy -Scope Process Bypass
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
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
| `RAZORPAY_KEY_ID` (`rzp_test_` only), `RAZORPAY_KEY_SECRET` | no | Razorpay test-mode checkout |
| `GATEWAY_URL` | no | where agents reach the gateway (default `http://127.0.0.1:8001`) |

### Start the server (Terminal 1)
```powershell
$env:DWARAPALA_AUTH_SECRET = "<first secret>"
$env:DWARAPALA_USER_TOKEN  = "<second secret>"
$env:DWARAPALA_ADMIN_TOKEN = "<third secret>"
$env:DWARAPALA_DEMO_PIN    = "4826"
uvicorn demo_server:create_demo_app --factory --port 8001
```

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

## 7. Honest limits

- Payments are simulated; Razorpay is test mode only. No real UPI.
- The ML-DSA-65 signatures use `dilithium-py`, an **educational** pure-Python implementation (not constant-time, not audited). Production would use liboqs or an HSM.
- Granite Guardian is trained on English; Kannada is translated by Granite 4.2 first, so the Shield depends on translation quality. The Shield is advisory and never decides a payment.
- Scam phone numbers and flagged UPI IDs are sample data for the demo.
- Gateway state is in memory; restarting clears mandates, spend and the Black Box. Admin cases, feedback, check evidence, QR history, settings and overlays persist in standard-library SQLite under DWARAPALA_DATA_DIR (default data/).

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
