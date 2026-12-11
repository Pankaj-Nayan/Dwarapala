# Dwarapala: Project Structure

> Status: Phase 0. Directories hold placeholder READMEs only.

## 1. Directory Tree

```
Dwarapala/
├── README.md                       Project overview and entry point
├── .gitignore                      Python, environment and IDE ignores
│
├── docs/                           Engineering documentation
│   ├── ARCHITECTURE.md
│   ├── DECISIONS.md
│   ├── IMPLEMENTATION_ROADMAP.md
│   ├── PROJECT_STRUCTURE.md
│   ├── SECURITY_DESIGN.md
│   └── TECH_STACK.md
│
├── gateway/                        TRUSTED ZONE: Dwarapala security gateway (FastAPI)
│   ├── README.md
│   ├── api/                        HTTP layer: routes, request/response schemas, orchestration
│   │   └── README.md
│   ├── mandate/                    User payment mandates: model, storage, integrity, lifecycle
│   │   └── README.md
│   ├── policy/                     Deterministic policy engine: pure authorization rules
│   │   └── README.md
│   ├── merchant_validation/        Payee/merchant verification against a trusted registry
│   │   └── README.md
│   └── audit/                      Decision records and human-readable explanations
│       └── README.md
│
├── agent/                          UNTRUSTED ZONE: isolated AI shopping agent
│   └── README.md
│
├── payment_sandbox/                DOWNSTREAM: mock payment system (no real money)
│   └── README.md
│
├── scenarios/                      Demo data: user mandates and merchant listings (incl. malicious)
│   └── README.md
│
├── frontend/                       Demonstration interface (form pending; full web page is later stage)
│   └── README.md
│
└── tests/                          Test suite
    ├── README.md
    ├── unit/                       Isolated component tests (policy rules first)
    ├── integration/                Gateway end-to-end flows
    └── adversarial/                Attack scenarios: injection, payee swap, splitting, replay
```

## 2. Responsibilities of Each Major Folder

| Folder | Trust zone | Responsibility | Must **not** |
|---|---|---|---|
| `docs/` | n/a | Architecture, security, decisions, roadmap | Fall out of sync with the code |
| `gateway/` | Trusted | The security gateway application as a whole | Import from `agent/` or use any LLM library |
| `gateway/api/` | Trusted | FastAPI routes, strict request schemas, normalization, orchestrating the components below | Contain authorization rules |
| `gateway/mandate/` | Trusted | Mandate data model, storage, integrity checks, lifecycle (active/expired/consumed/revoked) | Accept mandate changes from the agent |
| `gateway/policy/` | Trusted | **Deterministic policy engine.** Pure functions that turn inputs into a decision with reasons. | Do I/O, network calls, AI calls, or depend on FastAPI |
| `gateway/merchant_validation/` | Trusted | Resolve and verify payee identity against the trusted merchant registry. Detect spoofing. | Trust any data that came from listings |
| `gateway/audit/` | Trusted | Record requests and decisions. Generate explanations. | Influence decisions |
| `agent/` | **Untrusted** | LLM-driven shopping agent. Reads listings and submits payment requests over HTTP. | Import gateway internals, hold payment credentials, or reach the sandbox |
| `payment_sandbox/` | Downstream | Simulate payment execution for gateway-authorized, token-bearing requests | Execute real payments or accept requests without a valid token |
| `scenarios/` | Data | Demo mandates, trusted merchant registry fixture, untrusted merchant listings (including the malicious ₹8,000 listing) | Be treated as code or instructions |
| `frontend/` | Viewer | Show the demo flow and decisions | Hold any authorization capability |
| `tests/` | n/a | Verify correctness **and** security properties | Depend on a live LLM for core security tests |

## 3. Explanation of Module Separation

### 3.1 Separation by trust zone
The top-level layout mirrors the trust boundaries in [ARCHITECTURE.md §5](ARCHITECTURE.md):

- `gateway/` is the **only** trusted decision-maker.
- `agent/` sits on the untrusted side. It is a sibling of `gateway/`, not a child, to make clear that it is a separate program and is not part of the gateway.
- `payment_sandbox/` is a separate downstream system, so it can only be reached through the gateway's authorization tokens.

### 3.2 The policy engine is isolated inside the gateway
`gateway/policy/` is deliberately the most restricted module:

- No web framework, no database, no network, no AI.
- Inputs are passed in, including the current time. A decision with reasons is returned.
- This makes it deterministic, easy to unit test fully, and easy to audit. It is the heart of the security claim.

### 3.3 Merchant validation is separate from policy
Merchant validation answers a factual question: *is this payee really the merchant it claims to be, and is that the payee the user authorized?* The policy engine answers the decision question: *given all the facts, is this payment within the mandate?* Keeping them apart lets each be tested independently, and lets the registry change without touching rules.

### 3.4 The API layer is thin
`gateway/api/` translates HTTP into typed objects and calls the components in order. Keeping it free of business rules means the security logic cannot be bypassed by adding a new endpoint, and can be tested without HTTP.

### 3.5 Dependency direction (allowed imports)

```
gateway/api ──▶ gateway/mandate
            ──▶ gateway/merchant_validation
            ──▶ gateway/policy          (policy imports nothing from other gateway modules
            ──▶ gateway/audit            except shared data types)

agent/            ──▶ (HTTP only) gateway/api       never imports gateway code
payment_sandbox/  ◀── (HTTP/token) gateway/api       never trusts the agent
frontend/         ──▶ (HTTP, read-only) gateway/api
```

Whether shared data types live in their own module (e.g. `gateway/models/`) will be decided in Phase 1. It is only needed if duplication appears.

### 3.6 Tests mirror risk
- `tests/unit/`: policy rules first, because they carry the security guarantee.
- `tests/integration/`: the full request path through the gateway and into the sandbox.
- `tests/adversarial/`: every failure scenario in [ARCHITECTURE.md §8](ARCHITECTURE.md) as an executable test. Core security tests use a **scripted** agent, so no live LLM is needed.

## 4. Deliberately Not Created Yet

These are added only when a phase needs them, to avoid empty scaffolding:

- `pyproject.toml` / `requirements.txt`: waits on decision P4 (dependency management)
- `__init__.py` files and source modules: Phase 1
- `scripts/` (demo runner): created with the demo in a later phase
- `.github/workflows/`: waits on decision P10 (CI)
- Integration folders (`mcp/`, `whatsapp/`): later stage only

shared/ — data contracts used by both gateway and agent. Changed only by agreement of both developers.

