# Dwarapala: Technology Stack

> Status: Phase 0. Only items marked **Confirmed** are decided. Everything else is a **recommendation awaiting approval**, and nothing has been installed.
> Decision log: [DECISIONS.md](DECISIONS.md)

## 1. Confirmed Technologies

| Area | Technology | Notes |
|---|---|---|
| Language | **Python** | Used for the gateway and its components |
| Gateway web framework | **FastAPI** | Exposes the gateway API |
| Authorization approach | **Deterministic, rule-based policy engine** built in-house | No LLM in the decision path |
| AI processing | **Isolated**: separate process outside the trust boundary | The specific LLM/provider is pending |
| Merchant validation | **In-house component** of the gateway | Backed by a trusted merchant registry |
| Payment layer | **Mock / sandbox** | No real UPI or payment execution |

## 2. Recommended Technologies (pending approval)

These are recommendations only. Each needs explicit approval before Phase 1 uses it.

| Area | Recommendation | Reasoning |
|---|---|---|
| Python version | **3.11 or 3.12** | Current, well supported by FastAPI, good typing features. Avoids bleeding-edge compatibility issues. |
| Data validation / schemas | **Pydantic v2** | Already a FastAPI dependency, so no new third-party package. Strict schemas (`extra="forbid"`) support the "reject unknown fields" rule. |
| ASGI server | **Uvicorn** | The standard server used with FastAPI. Small and widely used. |
| Money representation | **Integer minor units (paise)**, using Python `int` / `decimal` from the standard library | Avoids floating-point rounding. Makes amount comparisons exact. No dependency needed. |
| Mandate integrity | **HMAC-SHA256** via Python's standard library (`hmac`, `hashlib`) | Detects mandate tampering with no third-party crypto dependency. |
| Authorization token (gateway → sandbox) | **HMAC-signed, single-use token** (standard library) | Binds the token to payee, amount, mandate and request ID. No JWT library needed. |
| Testing | **pytest** | De facto Python standard. Supports the unit/integration/adversarial split. |
| HTTP testing client | **httpx** (via FastAPI's `TestClient`) | Required by FastAPI's test client. |
| Linting / formatting | **Ruff** | One fast tool for linting and formatting. |
| Type checking | **mypy** (optional) | Useful for strict typing of the policy engine. |
| Logging / audit output | **Python `logging`** with structured (JSON-lines) output | Standard library. Enough for a demo audit trail. |
| Agent ↔ gateway transport | **HTTP/JSON** to the FastAPI endpoint | Enforces process isolation and a typed interface. |

### Why so few dependencies?
This is a security component. Every dependency adds attack surface and review effort. The policy engine in particular should depend only on the Python standard library and the schema library, so that it is easy to audit and to test deterministically.

## 3. Technologies Awaiting Decisions

| # | Decision | Options | Recommendation | Considerations |
|---|---|---|---|---|
| P1 | **LLM provider / model** for the shopping agent | Anthropic Claude, OpenAI, Google Gemini, a local model (e.g. via Ollama), or a **scripted/simulated agent** | Build against a small provider-agnostic interface. Support a **scripted agent** first so the demo is reproducible, then add one real LLM provider. | API keys, cost, demo reliability (live LLMs are non-deterministic), offline demo requirement |
| P2 | **Agent framework** | Plain provider SDK, LangChain/LangGraph, other agent frameworks | **Plain SDK, no framework** | Frameworks add dependencies and hide control flow. The agent is simple. |
| P3 | **Persistence** for mandates, merchant registry, transaction state and audit | In-memory, JSON files, SQLite, PostgreSQL | **In-memory + JSON fixture files** for the checkpoints. SQLite later if persistence is needed. | No database is required to show the security property. A real DB adds setup time. |
| P4 | **Dependency management** | pip + `requirements.txt`, uv, Poetry | **uv** or **pip + requirements.txt** | Team familiarity. Reproducible lock files. |
| P5 | **Demonstration interface** | CLI/terminal output, FastAPI's auto-generated `/docs` page, minimal static HTML page, React/Vue SPA | **CLI demo script + FastAPI `/docs`** for the checkpoints. A web page is a later-stage feature. | The full web page is explicitly later-stage. |
| P6 | **Code layout / packaging** | Top-level packages (current structure), `src/` layout, single `pyproject.toml` vs. one per component | **Single `pyproject.toml`, top-level packages** | Simplicity vs. enforced separation between components |
| P7 | **Mandate creation channel** for the demo | Scenario/fixture file, gateway admin endpoint, UI form | **Scenario file** loaded by the gateway at start-up | Must not be reachable by the agent |
| P8 | **Process topology** | Gateway + sandbox in one process (separate modules) vs. separate processes | **Separate processes** if time allows, otherwise separate modules with token enforcement | Stronger isolation vs. demo simplicity |
| P9 | **Containerization** | None, Docker / Docker Compose | **None for checkpoints** | Not needed to show the core property |
| P10 | **CI** | None, GitHub Actions | **GitHub Actions running pytest** (later) | The repo is on GitHub; low cost |

## 4. Explicitly Not in the Core Stack

| Technology | Status |
|---|---|
| **ContextForge** | Optional advanced feature in the future. **Never** a dependency of the gateway. |
| Real UPI / payment gateway SDKs | Excluded. Payments are mocked. |
| MCP SDK | Later-stage integration only |
| WhatsApp Business API / messaging SDKs | Later-stage integration only |
| Any LLM library inside `gateway/` | Excluded by design. The gateway must not depend on AI. |
