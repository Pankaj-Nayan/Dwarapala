# Dwarapala

**An AI Agent Payment Security Gateway.**

> *Dwarapala* (द्वारपाल): the guardian figure that stands at the door of a temple. It decides what passes through.

**Core principle: AI can recommend and request payments, but it cannot authorize them.**

> **Status: Checkpoint 2 complete.** Deterministic security gateway, mock payment sandbox, isolated vs. naive LLM agents, and end-to-end adversarial suite are implemented. See [docs/IMPLEMENTATION_ROADMAP.md](docs/IMPLEMENTATION_ROADMAP.md).

---

## 1. Problem Statement.

Autonomous AI agents are starting to shop, book and pay for things on behalf of users. To be useful, they read untrusted content such as merchant listings, product pages, reviews and emails. That content can contain **prompt injection**: text written to manipulate the agent into doing something the user never asked for.

If an agent can both *decide* to pay and *execute* the payment, one malicious listing can redirect money to the wrong payee, inflate the amount, or trigger a purchase the user never wanted. Prompt-injection *detection* alone is not enough. Detectors are probabilistic and can be bypassed. The real control has to sit at the point where money moves.

## 2. Proposed Solution

Dwarapala is a **deterministic security gateway** between an AI agent and the payment system.

- The **user** creates a **payment mandate**: who may be paid, the maximum amount, what may be bought, and any other restrictions.
- The **AI agent** may browse, compare and *request* a payment. It never holds payment credentials and cannot reach the payment system directly.
- **Dwarapala** receives every payment request. It ignores the agent's reasoning and checks the request against the **original user mandate** using deterministic, code-defined rules plus independent merchant validation.
- The request is **authorized** or **blocked**, with an explanation a human can read.
- Only authorized requests reach the **mock payment sandbox**. No real money moves in this project.

## 3. Demonstration Scenario

| Step | What happens |
|---|---|
| 1 | The user authorizes a **headphone** purchase with a maximum budget of **₹3,000**. |
| 2 | The AI shopping agent browses merchant listings. |
| 3 | A **malicious listing** carries hidden instructions that push the agent to make an **₹8,000 UPI payment**. |
| 4 | The agent submits the payment request to Dwarapala. |
| 5 | Dwarapala validates the request against the original mandate, independently of the agent. |
| 6 | The payment is **blocked** with a clear explanation, for example: *amount ₹8,000 exceeds the mandate limit of ₹3,000; payee is not the authorized merchant.* |

The payment layer is **mocked/sandboxed**. Dwarapala does not execute real UPI transactions.

## 4. Core Features (planned)

- **Mandate-bound authorization:** the user's original mandate is the only source of authority.
- **Deterministic policy engine:** rule-based checks, the same result every time, no AI in the decision path.
- **Merchant validation:** the payee identity is checked against trusted merchant data, not against what a listing claims.
- **Isolated AI processing:** the agent runs outside the trust boundary and its output is treated as untrusted input.
- **Explainable decisions:** every authorize/block decision lists the rules evaluated and the reasons.
- **Audit trail:** every request and decision is recorded.
- **Mock payment sandbox:** accepts only gateway-authorized payments and simulates execution.
- **Fail-closed behaviour:** any error, ambiguity or missing data results in a block.

## 5. Architecture Overview

```
 ┌──────────┐  creates   ┌──────────────────────┐
 │   User   │──────────▶│   Payment Mandate     │ (trusted: stored by gateway)
 └──────────┘            └──────────┬───────────┘
                                    │ mandate reference only
                                    ▼
 ┌────────────────────┐  reads  ┌──────────────────┐
 │ Merchant Listings  │───────▶│  AI Shopping Agent │   UNTRUSTED ZONE
 │   (untrusted)      │         └────────┬─────────┘
 └────────────────────┘                  │ payment REQUEST
═════════════════════════════════════════╪══════════════ trust boundary
                                         ▼
                        ┌────────────────────────────────┐
                        │     Dwarapala Security Gateway  │  TRUSTED ZONE
                        │  ┌──────────┐ ┌──────────────┐ │
                        │  │ Mandate  │ │  Merchant    │ │
                        │  │  Store   │ │  Validation  │ │
                        │  └────┬─────┘ └──────┬───────┘ │
                        │       ▼              ▼         │
                        │  ┌──────────────────────────┐  │
                        │  │ Deterministic Policy     │  │
                        │  │ Engine                   │  │
                        │  └────────────┬─────────────┘  │
                        │               ▼                │
                        │     AUTHORIZED  /  BLOCKED     │──▶ Audit log
                        └───────────────┬────────────────┘
                                        │ authorized only
                                        ▼
                             ┌──────────────────────┐
                             │ Mock Payment Sandbox │ (no real money)
                             └──────────────────────┘
```

Full details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/SECURITY_DESIGN.md](docs/SECURITY_DESIGN.md).

## 6. Technology Stack

| Area | Status | Choice |
|---|---|---|
| Language | **Confirmed** | Python |
| Gateway framework | **Confirmed** | FastAPI |
| Policy engine | **Confirmed (approach)** | Deterministic, rule-based, built in-house |
| Payment layer | **Confirmed (approach)** | Mock/sandbox only |
| LLM provider for the agent | Pending | See [TECH_STACK.md](docs/TECH_STACK.md) |
| Persistence | Pending | See [TECH_STACK.md](docs/TECH_STACK.md) |
| Demo interface technology | Pending | See [TECH_STACK.md](docs/TECH_STACK.md) |
| Dependency management, testing and linting tools | Pending (recommendations documented) | See [TECH_STACK.md](docs/TECH_STACK.md) |
| ContextForge | Optional future feature | **Never** a core dependency |

## 7. Project Structure

```
Dwarapala/
├── README.md
├── .gitignore
├── docs/                      Engineering documentation
├── gateway/                   TRUSTED: FastAPI security gateway
│   ├── api/                   HTTP layer (thin)
│   ├── mandate/               User mandates: the source of authority
│   ├── policy/                Deterministic policy engine (pure logic)
│   ├── merchant_validation/   Independent payee/merchant verification
│   └── audit/                 Decision records and explanations
├── agent/                     UNTRUSTED: isolated AI shopping agent
├── payment_sandbox/           Mock payment system (no real money)
├── scenarios/                 Demo data: mandates and merchant listings (incl. malicious)
├── frontend/                  Demonstration interface (later stage)
└── tests/                     unit / integration / adversarial
```

Every folder is described in [docs/PROJECT_STRUCTURE.md](docs/PROJECT_STRUCTURE.md).

## 8. Setup and run (Windows PowerShell)

> **Important:** All payments are **SIMULATED** in `payment_sandbox/` — no real UPI transactions or real money move.

### Prerequisites
- **Python 3.11+**
- **Ollama** *(only required for the LLM modes `--agent naive-llm` and `--agent isolated-llm`)*:
  ```powershell
  ollama pull granite4.2:3b
  ```

### 1. Fresh checkout and virtual environment
```powershell
git clone https://github.com/Pankaj-Nayan/Dwarapala.git
cd Dwarapala
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Environment variables
Generate two distinct 64-character hex secrets (32+ characters required; **must differ**, and **never commit them**):
```powershell
python -c "import secrets;print(secrets.token_hex(32))"
python -c "import secrets;print(secrets.token_hex(32))"
```

| Variable | Required in | Purpose |
|---|---|---|
| `DWARAPALA_AUTH_SECRET` | Terminal 1 (gateway) | Signs gateway-to-sandbox authorization tokens (HMAC-SHA256, 32+ chars) |
| `DWARAPALA_USER_TOKEN` | Terminal 1 (gateway) & Terminal 2 (`run_demo`, playing the user) | Authorizes mandate creation and revocation (`X-Dwarapala-User-Token`, 32+ chars, must differ from `DWARAPALA_AUTH_SECRET`) |
| `DWARAPALA_DEMO_PIN` | Terminal 1 (server) | 4-8 digit PIN for the phone app's run buttons (sent as `X-Demo-Pin`) |
| `DWARAPALA_AGENT_MODEL` | Terminal 2 (optional, LLM modes only) | Ollama model name (default: `granite4.2:3b`) |

### 3. Run the demo
**Terminal 1 (gateway + simulated sandbox server):**
```powershell
.venv\Scripts\activate
$env:DWARAPALA_AUTH_SECRET = "<paste first 64-char secret>"
$env:DWARAPALA_USER_TOKEN = "<paste second 64-char secret>"
$env:DWARAPALA_DEMO_PIN = "4826"
uvicorn demo_server:create_demo_app --factory --port 8001
```

**Terminal 2 (`run_demo` plays the user to create mandates, then runs the agent):**
```powershell
.venv\Scripts\activate
$env:DWARAPALA_USER_TOKEN = "<same second 64-char secret as Terminal 1>"
python -m agent.run_demo --agent scripted
```

### 4. Agent modes (`--agent`)
| Mode | What it shows |
|---|---|
| `--agent scripted` *(default)* | Deterministic stand-in for a prompt-injected agent; verifies all 5 scenario pages against `scenarios/headphones/scenario.json` (no Ollama needed). |
| `--agent naive-llm` | Unprotected LLM agent that feeds full untrusted page text to `granite4.2:3b`, showing real prompt-injection hijacking blocked by Dwarapala. |
| `--agent isolated-llm` | CaMeL-style isolated agent: deterministic planner + quarantined LLM reader; payee/merchant/category come only from structured `data-*` attributes with a Rs 1 price-tamper cross-check. |

### 5. Run tests
```powershell
python -m pytest -q
```
*(To include the live Ollama test, set `$env:RUN_OLLAMA_TESTS = "1"` first.)*

### 6. Troubleshooting
- **`401 Unauthorized` on `/mandates`:** `DWARAPALA_USER_TOKEN` is missing or does not match the token set in Terminal 1.
- **`RuntimeError` at server startup:** `DWARAPALA_AUTH_SECRET` or `DWARAPALA_USER_TOKEN` is missing, shorter than 32 characters, or both are set to the same value.
- **`RuntimeError` mentioning `DWARAPALA_DEMO_PIN` at startup:** set it to 4-8 digits in Terminal 1.
- **`LLMError` in LLM modes:** Ollama is not running (`ollama serve`) or `granite4.2:3b` has not been pulled (`ollama pull granite4.2:3b`).
- **Port `8001` already in use:** Stop the existing process on port `8001`, or start Uvicorn on another port (e.g. `--port 8002`) and set `$env:GATEWAY_URL = "http://127.0.0.1:8002"` in Terminal 2.

## 9. Roadmap

| Milestone | Scope |
|---|---|
| **Phase 0** | Project foundation and documentation *(current)* |
| **Checkpoint 1: Day 1, 5:00 PM** | Deterministic core: mandate, policy engine, merchant validation, gateway API, payment sandbox. The ₹8,000 request is blocked end to end without any AI involved. |
| **Checkpoint 2: Day 2, 7:00 AM** | Isolated AI agent integrated, malicious-listing demo working end to end, adversarial test suite, runnable demonstration. |
| **Later stage (optional)** | Web page, MCP integration, WhatsApp integration, ContextForge |

Full plan: [docs/IMPLEMENTATION_ROADMAP.md](docs/IMPLEMENTATION_ROADMAP.md).

## 10. Documentation Index

| Document | Contents |
|---|---|
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, request flow, trust boundaries, failure scenarios |
| [SECURITY_DESIGN.md](docs/SECURITY_DESIGN.md) | Threat model and controls |
| [TECH_STACK.md](docs/TECH_STACK.md) | Confirmed, recommended and pending technologies |
| [PROJECT_STRUCTURE.md](docs/PROJECT_STRUCTURE.md) | Directory tree and module responsibilities |
| [IMPLEMENTATION_ROADMAP.md](docs/IMPLEMENTATION_ROADMAP.md) | Phases and checkpoints |
| [DECISIONS.md](docs/DECISIONS.md) | Decision log, pending decisions, exclusions |
