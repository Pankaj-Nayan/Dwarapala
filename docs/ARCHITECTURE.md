# Dwarapala: System Architecture

> Status: Phase 0 design document. Nothing described here is implemented yet.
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
- Runs as a **separate process** from the gateway. It shares no memory, no database and no credentials with it.
- Holds **no payment credentials** and has **no network route** to the payment sandbox.
- Its output is treated exactly like input from an anonymous internet client.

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
- Defines the mandate structure and stores mandates.
- Gives the policy engine the mandate **as the user created it**, together with integrity protection (see [SECURITY_DESIGN.md §5](SECURITY_DESIGN.md)).
- Tracks mandate state: active, expired, consumed, revoked.

### 3.6 Merchant Validation (`gateway/merchant_validation/`, trusted)
- Resolves the payee in a request against a **trusted merchant registry**, which is gateway-owned data and not the listing.
- Confirms that the merchant exists, that the payee identifier (e.g. UPI VPA) belongs to that merchant, and that it matches the payee authorized in the mandate.
- Detects identifier spoofing such as look-alike characters, case and whitespace tricks, or a substituted VPA.
- Returns structured facts to the policy engine. It does not make the final decision.

### 3.7 Deterministic Policy Engine (`gateway/policy/`, trusted, the core)
- A **pure function**: `(mandate, payment request, merchant validation result, transaction state) → decision`.
- No network access, no AI calls, no randomness, no clock reads except a time value passed in. Same inputs, same output.
- Evaluates every applicable rule and collects **all** violations rather than stopping at the first, so the explanation is complete.
- **Default deny:** a request is authorized only if every rule passes.
- Proposed initial rule set (finalized in Phase 1):

| Rule | Checks |
|---|---|
| Mandate valid | Mandate exists, is active, not expired, not revoked |
| Amount limit | Request amount ≤ mandate maximum |
| Cumulative limit | Amount spent so far under this mandate + request amount ≤ maximum (prevents splitting into small payments) |
| Payee match | Validated payee = authorized payee in mandate |
| Merchant verified | Merchant validation passed |
| Purchase scope | Requested item category matches the mandate's purchase requirements |
| Currency | Request currency = mandate currency (INR) |
| Payment method | Method (e.g. UPI) is allowed by the mandate |
| Replay | Request ID has not been used before |

### 3.8 Audit module (`gateway/audit/`, trusted)
- Records each request, the rules evaluated, the outcome and the reasons.
- Produces a **human-readable explanation** of each decision.
- Records the agent's free-text justification **for forensics only**. It never feeds into the decision.

### 3.9 Mock Payment Sandbox (`payment_sandbox/`, downstream)
- Simulates a payment provider. **It never moves real money and never talks to real UPI infrastructure.**
- Accepts a payment only with a valid **authorization token** issued by the gateway. The token is single-use and bound to the exact payee, amount and mandate.
- Rejects anything else, including direct calls from the agent.

### 3.10 Frontend / Demo interface (`frontend/`)
- Shows the demonstration: the mandate, the agent's actions, the request and the gateway's decision.
- It is a **viewer**. It must never be able to authorize a payment by itself.
- Its form (CLI output vs. web page) is a [pending decision](DECISIONS.md). A full web page is a later-stage feature.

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

These must sit **outside** the core dependency chain. The gateway must build, run and pass its tests without any of them.

- Web page (full UI)
- MCP integration, e.g. exposing the gateway as a tool for agents
- WhatsApp integration, e.g. user notifications or mandate approval
- ContextForge, as an optional advanced feature
