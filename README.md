# Dwarapala

**An AI Agent Payment Security Gateway.**

> *Dwarapala* (द्वारपाल): the guardian figure that stands at the door of a temple. It decides what passes through.

**Core principle: AI can recommend and request payments, but it cannot authorize them.**

> **Status: Phase 0 (project foundation).** This repository holds only the directory structure and the engineering documentation. No application code has been written yet. See [docs/IMPLEMENTATION_ROADMAP.md](docs/IMPLEMENTATION_ROADMAP.md).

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

## 8. Setup Instructions

> **⚠ Pending implementation.** There is nothing to install or run yet.

Setup steps will be added once these items are decided and implemented (see [docs/DECISIONS.md](docs/DECISIONS.md)):

1. Python version
2. Dependency management tool
3. How to run the gateway, the agent and the sandbox
4. How to run the demonstration scenario
5. How to run the test suite

## Run the Checkpoint 1 demo (Windows PowerShell)

> **Important:** All payments are **SIMULATED** in `payment_sandbox/` — no real UPI transactions or real money move. The shopping agent (`agent/hijacked_agent.py`) is a **deterministic stand-in** for a prompt-injected AI agent until the real isolated AI agent is built at Checkpoint 2.

Terminal 1 (start the gateway + sandbox composition root):

```powershell
.venv\Scripts\activate ; $env:DWARAPALA_AUTH_SECRET="<your 64-character secret>" ; $env:DWARAPALA_USER_TOKEN="<your distinct 64-character user token>" ; uvicorn demo_server:create_demo_app --factory --port 8001
```

Terminal 2 (run the demo against the live gateway; `run_demo` acts as the user when creating mandates):

```powershell
.venv\Scripts\activate ; $env:DWARAPALA_USER_TOKEN="<same 64-character user token>" ; python -m agent.run_demo
```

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
