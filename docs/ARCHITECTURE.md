# Dwarapala: System Architecture

The v1.1 admin extension uses the existing AdminStore SQLite database. admin/backend.py exposes guarded workflows, admin/analysis.py resolves evidence and calculates label metrics, admin/trusted.py builds complete registry snapshots, and admin/health.py provides cached probes and request counters. demo_server.py composes these services and injects advisory configuration into the existing demo and MCP check engines.

Gateway requests use the application registry snapshot. A trusted edit commits the overlay and audit together, then publishes a complete snapshot under a process lock. Family approval re-evaluates all gateway checks against the current registry, mandate and signature while accounting for its already-reserved spend and rate slot. Approved payments retain the existing HMAC and sandbox execution path.

AdminStore adds an evidence table to its existing schema. Nested store operations participate in an outer BEGIN IMMEDIATE transaction, allowing atomic validation, before/after capture and audit. Reports carry source hashes and immutable evidence snapshots. Cases and labels persist independently of the in-memory gateway lifetime. Deployment remains one application process because gateway state and registry publication are local to that process.

> Status: Implemented through Checkpoint 2. Matches `gateway/`, `agent/`, `payment_sandbox/`, and `shared/contracts.py`.
> Related: [SECURITY_DESIGN.md](SECURITY_DESIGN.md) · [PROJECT_STRUCTURE.md](PROJECT_STRUCTURE.md) · [DECISIONS.md](DECISIONS.md)

## 1. Design Principle

> **AI can recommend and request payments, but it cannot authorize them.**

Everything else follows from this rule:

1. The **only** source of authority for a payment is the **original user mandate**.
2. Authorization is made by **deterministic code**, never by a language model.
3. Everything the AI agent produces, and everything merchants publish, is **untrusted input**.
4. The payment system accepts payments **only** from the gateway, and only payments the gateway authorized.
5. When in doubt, **block** (fail closed).

## 2. System Architecture

The system has two trust zones and one downstream system:

```
┌──────────────────────────── UNTRUSTED ZONE ────────────────────────────┐
│                                                                        │
│   Merchant Listings ───reads───▶  AI Shopping Agent                    │
│   (may contain prompt             (LLM-driven; may be manipulated)     │
│    injection)                              │                           │
│                                            │ PaymentRequest            │
└────────────────────────────────────────────┼───────────────────────────┘
                                             │  (HTTP, structured data only)
═════════════════════════════════════════════╪════════  TRUST BOUNDARY
                                             ▼
┌──────────────────────────── TRUSTED ZONE ──────────────────────────────┐
│                     Dwarapala Security Gateway                         │
│                                                                        │
│  API layer ──▶ Request normalization & schema validation               │
│                         │                                              │
│        ┌────────────────┼──────────────────┐                           │
│        ▼                ▼                  ▼                           │
│  Mandate Store   Merchant Validation   Transaction state               │
│  (user's terms)  (trusted registry)    (spent so far, used IDs)        │
│        └────────────────┼──────────────────┘                           │
│                         ▼                                              │
│              Deterministic Policy Engine                               │
│                         │                                              │
│                         ▼                                              │
│              Decision: AUTHORIZED / BLOCKED + reasons ──▶ Audit Log    │
└─────────────────────────┬──────────────────────────────────────────────┘
                          │ authorized payments only
                          ▼
              ┌──────────────────────────┐
              │   Mock Payment Sandbox   │  simulated; no real money
              └──────────────────────────┘
```

## 3. Component Responsibilities

### 3.1 User / Mandate creation (trusted input)
- The user states their intent once, before the agent acts: an authorized payee/merchant, a maximum amount, purchase requirements (e.g. product category "headphones"), and other restrictions (currency, payment method, expiry, number of payments).
- The mandate is stored **by the gateway**. The agent receives only an opaque **mandate reference**, never an editable copy that the gateway would trust.
- How the user creates mandates in the demo (scenario file, API call, or UI) is a [pending decision](DECISIONS.md).

### 3.2 AI Shopping Agent (`agent/`, untrusted)
- Browses merchant listings, compares options, and builds a **payment request**.
- Runs as a **separate process** from the gateway. It shares no memory, no database, no `DWARAPALA_AUTH_SECRET`, and no `DWARAPALA_USER_TOKEN` with it (verified by AST import-isolation tests).
- Holds **no payment credentials** and has **no network route** to the payment sandbox.
- Includes two LLM modes against Ollama (`granite4.2:3b`) plus a deterministic scripted stand-in:
  - **`NaiveLLMAgent`** (`agent/naive_llm_agent.py`): feeds full untrusted page text (`listing.all_text`) to the LLM and trusts its returned payee and amount. In live `granite4.2:3b` runs, it fell for the hidden **Rs 8,000** deposit injection and the tiny-font **Rs 2,950** add-on injection; Dwarapala's gateway blocked the resulting unauthorized requests.
  - **`IsolatedLLMAgent`** (`agent/isolated_agent.py`, CaMeL-style): plain-code planner checks `allowed_merchants` and `allowed_categories` from structured `data-*` attributes; a quarantined LLM reader extracts only `{title, price_rupees, category}` (validated, extra fields dropped); payee and merchant come strictly from `data-*` attributes; and any > Rs 1 price disagreement between reader and `data-price-paise` is skipped. In live `granite4.2:3b` runs, it ignored both the Rs 8,000 deposit and Rs 2,950 add-on and paid the true listed price (`Rs 2,799.00 -> beatmart@mockupi`).

### 3.3 Merchant Listings (`scenarios/`, untrusted)
- Product data published by merchants: name, price, payee details, description.
- May contain malicious content: hidden instructions, misleading prices, substituted payee IDs (e.g. an attacker's UPI VPA).
- **Data, never instructions.** Neither the gateway nor the policy engine reads free text from listings to make decisions.

### 3.4 Gateway API layer (`gateway/api/`, trusted)
- Exposes the payment-request endpoint to the agent.
- Validates the request against a strict schema and rejects unknown or malformed fields.
- Normalizes values: amounts to integer minor units (paise), identifiers to canonical form.
- Orchestrates mandate lookup, merchant validation, policy evaluation, audit logging and forwarding to the sandbox.
- Contains **no authorization logic** of its own. That lives in the policy engine.

### 3.5 Mandate module (`gateway/mandate/`, trusted)
- Defines the mandate structure and stores mandates (`MandateStore`).
- Mandate creation (`POST /mandates`) and revocation (`POST /mandates/{mandate_id}/revoke`) require the user token (`X-Dwarapala-User-Token` matching `DWARAPALA_USER_TOKEN`); missing/wrong tokens return `401 Unauthorized`.
- Mandates are immutable once issued: edit attempts (`PUT`/`PATCH`) are rejected with `405 Method Not Allowed`.
- Uses a **per-mandate lock** (`store.lock_for(request.mandate_id)`) around mandate lookup, spend accounting, policy evaluation, and spend recording. This prevents the parallel-payment race condition where 3 concurrent `Rs 2,499` requests had all passed against a `Rs 3,000` mandate.

### 3.6 Merchant Validation (`gateway/merchant_validation/`, trusted)
- Resolves the payee in a request against a **trusted merchant registry**, which is gateway-owned data and not the listing.
- Confirms that the merchant exists, that the payee identifier (e.g. UPI VPA) belongs to that merchant, and that it matches the payee authorized in the mandate.
- Detects identifier spoofing such as look-alike characters, case and whitespace tricks, or a substituted VPA.
- Returns structured facts to the policy engine. It does not make the final decision.

### 3.7 Deterministic Policy Engine (`gateway/policy/`, trusted, the core)
- A **pure function**: `(mandate, payment request, merchant validation result, transaction state) → decision`.
- No network access, no AI calls, no randomness, no clock reads except a time value passed in. Same inputs, same output.
- Evaluates all **13 rules** (`CHECK_NAMES`) in order and collects **all** violations rather than stopping at the first, so the explanation is complete:

| # | Check name | Checks |
|---|---|---|
| 1 | `mandate_found` | Mandate exists in the gateway store |
| 2 | `mandate_active` | Mandate is active, not expired, and not revoked |
| 3 | `currency_ok` | Request currency equals mandate currency (`INR`) |
| 4 | `request_not_duplicate` | `request_id` has not been used before (replay protection) |
| 5 | `merchant_allowed` | `merchant_id` is in `mandate.allowed_merchants` |
| 6 | `payee_matches_merchant` | `payee_vpa` matches the trusted registry VPA for `merchant_id` |
| 7 | `payee_not_flagged` | `payee_vpa` is not on the flagged scammer list |
| 8 | `amount_within_limit` | `amount_paise` <= `mandate.max_amount_paise` |
| 9 | `within_total_budget` | `spent_paise + amount_paise` <= `mandate.total_budget_paise` |
| 10 | `category_allowed` | `item_category` is in `mandate.allowed_categories` |
| 11 | `amount_matches_merchant_price` | `amount_paise` must equal the trusted merchant catalog price for `item_id`; the gateway never takes price from the agent |
| 12 | `within_payment_rate` | Payments in the last 10 minutes < `mandate.max_payments_per_10min` (if set). Counted under the mandate lock; released if a payment is not executed |
| 13 | `mandate_signature_valid` | The stored mandate still matches the ML-DSA-65 signature made when the user created it (`gateway/passport.py`). A missing or failed check blocks |

### 3.8 Audit module (`gateway/audit/`, trusted) — Agent Black Box
- Records each request (with `authorization_token` stripped) in a **hash-chained, tamper-evident log** (`AuditRecorder`: `index`, `prev_hash`, `record_hash = SHA-256(prev_hash + canonical_json)`).
- Exposes `GET /audit` and `GET /audit/verify` to inspect records and verify chain integrity.
- **Limitation:** Because the chain lives on the server, a server-side attacker with host access could rebuild the entire hash chain; therefore, the latest `record_hash` should be shown to or sent to the user (external anchoring).
- Records the agent's `agent_note` **for forensics only**. It never feeds into the decision.

### 3.9 Mock Payment Sandbox (`payment_sandbox/`, downstream)
- Simulates a payment provider. **It never moves real money and never talks to real UPI infrastructure.**
- Accepts a payment only with a valid **authorization token** issued by the gateway. The token is single-use and bound to the exact payee, amount and mandate.
- Rejects anything else, including direct calls from the agent.

### 3.10 Frontend / Demo interface (`web/`, `demo_harness/`)
- A phone web app (`/app/`) and a live 3D landing page (`/app/landing.html`), backed by `/demo/*` ([UI_CONTRACT.md](UI_CONTRACT.md)).
- `demo_harness` calls the gateway **over HTTP like any agent**; state-changing calls need the demo PIN (`X-Demo-Pin`).
- It is a **viewer and a user console**. It can never authorize a payment by itself; all API and attacker text is rendered with `textContent`.

## 4. End-to-End Request Flow

```
User          Agent            Gateway API      Mandate   Merchant Val.   Policy Engine   Audit   Sandbox
 │  mandate      │                  │              │            │               │            │        │
 │──────────────────────────────────▶ store ───────▶            │               │            │        │
 │◀─────────── mandate_ref ─────────│              │            │               │            │        │
 │  task + ref   │                  │              │            │               │            │        │
 │──────────────▶│ browse listings  │              │            │               │            │        │
 │               │ (untrusted)      │              │            │               │            │        │
 │               │ PaymentRequest   │              │            │               │            │        │
 │               │─────────────────▶│ schema check │            │               │            │        │
 │               │                  │──── load ───▶│            │               │            │        │
 │               │                  │──────── validate payee ──▶│               │            │        │
 │               │                  │─────────────── evaluate(mandate, req, merchant, state)▶│        │
 │               │                  │◀────────────── decision + reasons ────────│            │        │
 │               │                  │───────────────────── record ─────────────────────────▶│        │
 │               │                  │ if AUTHORIZED: token ────────────────────────────────────────▶│
 │               │                  │◀──────────────────────────────── simulated result ────────────│
 │               │◀─ decision ──────│              │            │               │            │        │
```

Steps:

1. **Mandate creation.** The user's constraints are stored by the gateway. The gateway returns a mandate reference.
2. **Agent tasking.** The agent receives the shopping task and the mandate reference.
3. **Browsing.** The agent reads merchant listings, which are untrusted.
4. **Request submission.** The agent sends a structured `PaymentRequest`: mandate reference, payee identifier, amount, currency, method, item description/category, request ID, and an optional free-text justification.
5. **Schema validation.** Malformed requests are rejected before any policy logic runs.
6. **Mandate lookup.** The gateway loads the mandate from **its own store** using the reference. Mandate terms supplied by the agent are ignored.
7. **Merchant validation.** The payee is checked against the trusted registry.
8. **Policy evaluation.** The deterministic engine applies all rules.
9. **Audit.** The decision and its full explanation are recorded.
10. **Execution (authorized only).** The gateway issues a single-use token and forwards the payment to the sandbox.
11. **Response.** The agent and the demo interface receive the decision and its reasons.

## 5. Trust Boundaries

| Boundary | From → To | Rule |
|---|---|---|
| **TB1** | Merchant content → Agent | Listings can manipulate the agent. This is assumed and accepted. Defence happens at TB2, not here. |
| **TB2** | Agent → Gateway | The main enforcement point. All agent output is untrusted, schema-validated and checked against the stored mandate. |
| **TB3** | User → Gateway (mandate) | The only channel that grants authority. It must not be reachable or modifiable by the agent. |
| **TB4** | Gateway → Sandbox | The sandbox trusts only gateway-issued, single-use, bound authorization tokens. |
| **TB5** | Gateway → Frontend | The frontend displays decisions and holds no authorization capability. |

Details and threats per boundary: [SECURITY_DESIGN.md](SECURITY_DESIGN.md).

## 6. AI and Security Gateway Interaction

| The agent **may** | The agent **may not** |
|---|---|
| Read listings and choose a product | Create, modify or widen a mandate |
| Submit a payment request | Authorize, approve or override a decision |
| Receive the decision and its reasons | Call the payment sandbox directly |
| Include a free-text justification (logged only) | Influence the decision through natural-language arguments |
| Retry with a **corrected** request (re-evaluated in full) | Hold payment credentials or authorization tokens |

Key properties:

- **One-way trust.** The gateway never asks the agent whether something is safe and never uses an LLM to make an authorization decision.
- **No shared state.** The agent and the gateway run as separate processes with separate data.
- **Structured interface.** Only typed fields influence the decision. Free text never does.
- **Agent compromise is assumed.** The design is judged by what happens when the agent is fully manipulated: the worst it can do is submit requests that are then blocked.

## 7. Payment Authorization Flow

```
PaymentRequest
   │
   ├─ Schema valid? ───────────────────────── no ─▶ BLOCKED (malformed request)
   │
   ├─ Mandate found & active? ─────────────── no ─▶ BLOCKED (no valid mandate)
   │
   ├─ Merchant validation
   │
   ├─ Policy engine evaluates ALL rules
   │     ├─ every rule passes ─▶ AUTHORIZED
   │     └─ any rule fails ────▶ BLOCKED (list of every violated rule)
   │
   ├─ Audit record written ─────────────── fails ─▶ BLOCKED (no unaudited payments)
   │
   └─ AUTHORIZED → single-use token → Sandbox → simulated SUCCESS/FAILURE
```

Applied to the demonstration scenario:

| Field | Mandate | Agent's request | Result |
|---|---|---|---|
| Amount | max ₹3,000 | ₹8,000 | ❌ Amount limit exceeded |
| Payee | authorized merchant | payee taken from malicious listing | ❌ Payee mismatch / merchant not verified |
| Item | headphones | (whatever the listing claimed) | evaluated by scope rule |
| **Decision** | | | **BLOCKED**, with every violation listed |

## 8. Failure Scenarios

Each failure must result in a **block** or a **safe error**. None may result in an unintended payment.

| # | Scenario | Expected behaviour |
|---|---|---|
| F1 | Agent is prompt-injected and requests more than the limit | Blocked by the amount rule |
| F2 | Agent requests payment to an attacker's payee | Blocked by merchant validation / payee rule |
| F3 | Agent splits a large payment into several small ones | Blocked by the cumulative limit rule |
| F4 | Agent sends modified mandate terms in its request | Ignored. The mandate is loaded from the gateway store. |
| F5 | Agent replays an earlier authorized request | Blocked by the replay rule |
| F6 | Agent calls the sandbox directly | Rejected by the sandbox (no valid token) |
| F7 | Mandate not found, expired or revoked | Blocked |
| F8 | Merchant registry unavailable or merchant unknown | Blocked (fail closed) |
| F9 | Malformed or oversized request, unknown fields | Rejected at schema validation |
| F10 | Internal error or exception in policy evaluation | Blocked (fail closed) and the error is logged |
| F11 | Audit log write fails | Payment not forwarded |
| F12 | Sandbox unavailable after authorization | Payment reported as not executed. Authorization stays single-use and is not silently retried. |
| F13 | LLM provider unavailable | The agent cannot work, but the gateway and its security guarantees are unaffected |
| F14 | Currency or decimal tricks (e.g. "3000.004", other currency) | Normalized to integer paise in INR. Anything ambiguous is blocked. |

## 9. Optional / Later-Stage Extensions (outside the core)

> Built since: the web app, the MCP Agent Door, Telegram family approval and Razorpay test mode (see §10). WhatsApp and ContextForge remain future work.

These must sit **outside** the core dependency chain. The gateway must build, run and pass its tests without any of them.

- Web page (full UI)
- MCP integration, e.g. exposing the gateway as a tool for agents
- WhatsApp integration, e.g. user notifications or mandate approval
- ContextForge, as an optional advanced feature

## 10. As Built (v1.0)

```
                 ┌──────────── demo_server.py (one process, port 8001) ────────────┐
 phone / laptop  │  /app  (web/)          /demo/* (demo_harness, PIN)              │
 ───────────────▶│  /mcp  (Agent Door, MCP tools)  ──HTTP──┐                       │
 CLI agents ─────┼──────────────────────────────────HTTP───▶│ gateway/ (FastAPI)    │
 (agent/, Granite)│                                          │  13 checks, lock,    │
                 │  /razorpay (test mode)                   │  passport, audit     │
                 │  Telegram poller (lifespan) ◀── approvals┘   │ single-use token │
                 │                                              ▼                  │
                 │                                     payment_sandbox (rail)      │
                 └─────────────────────────────────────────────────────────────────┘
```

| Component | Path | Trust | Notes |
|---|---|---|---|
| Gateway | `gateway/` | trusted | No AI imports. `routes.py` orchestrates; `policy/engine.py` is pure; `mandate/store.py` holds mandates, spend, payment times and passports under a per-mandate lock |
| Mandate Passport | `gateway/passport.py` | trusted | ML-DSA-65 keypair per process; signs canonical mandate JSON at creation; verify on every request (hash fast path, full verify on mismatch) |
| Sandbox rail | `payment_sandbox/` | downstream | Accepts only single-use HMAC tokens bound to payee, amount, mandate and request |
| Agents | `agent/` | untrusted | Scripted, naive Granite, isolated CaMeL-style Granite; HTTP only via `agent/gateway_client.py` |
| Agent Door | `integrations/agent_door/` | untrusted side | MCP tools call the same `POST /payment-requests` path; no mandate-changing tools |
| Demo harness | `demo_harness/` | console | Planner (rules + Granite), Scam Lab, Check Before Pay, X-Ray, Shield (advisory), Black Box, scoreboard |
| Kannada Shield | `demo_harness/shield.py` | advisory | Rules + translate (Granite) + IBM Granite Guardian; never imported by `gateway/` |
| Family approval | `integrations/telegram/` | user channel | PENDING_APPROVAL above Rs 2,500 when enabled; spend reserved, released on deny/expiry |
| Razorpay | `integrations/razorpay/` | optional | Test keys only (`rzp_test_`) |
