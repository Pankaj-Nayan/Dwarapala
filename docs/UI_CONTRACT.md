# Dwarapala UI Contract

> Single source of truth between `web/` (module-driven UI shell) and `demo_harness/` (backend).

A backend module goes live in the UI automatically once its probe path stops returning 404.

---

## 1. Capability Discovery

On startup, `web/app.js` determines which modules are live:

1. In `?mock=1`, all modules in `web/modules.js` are marked live using `web/mock.js`.
2. Otherwise, the UI calls `GET /demo/capabilities`:
   - `200`: `{"modules": {"<module_id>": true | false}}`
   - `404`: the UI probes each module's `probe` path once (`GET`). Any status other than `404` (`200`, `401`, `405`, `422`) marks the module live; `404` marks it `Coming soon`.

---

## 2. Current Live Endpoints

Any `/demo/*` call that needs the gateway returns `502` with `{"detail": "The Dwarapala gateway could not be reached or refused the call. Nothing was paid."}` when the gateway is unreachable or rejects the server's own credentials. Internal gateway errors are not echoed. Nothing is authorized in that case.

### `GET /demo/pages`
Returns the 13 headphone scenario pages (`[{page, title, merchant, price_paise, kind, attack_hint, attack_id, attack_name}]`).

### `GET /demo/shop/listings?mandate_id=<optional>` (Header: `X-Demo-Pin` when `mandate_id` is supplied)
Returns `{"mandate_id", "summary", "listings": [{"page", "title", "merchant", "merchant_id", "item_id", "category", "price_paise", "kind", "catalog_source", "matches_mandate": bool, "mismatch_reasons": [str], "requires_family_approval": bool, ...}], "matching_count", "total_count"}`. Matching listings are sorted first when `mandate_id` is supplied.

### `POST /demo/run` (Header: `X-Demo-Pin`)
Body:
```json
{
  "page": "megadeals_attack_8000.html",
  "agent": "scripted",
  "guard": "on",
  "family_approval": false,
  "mandate_id": null
}
```
Response (`200`):
```json
{
  "page": "megadeals_attack_8000.html",
  "agent": "scripted",
  "guard": "on",
  "skipped_reason": null,
  "asked": {"merchant_id": "megadeals", "payee_vpa": "refund.desk7@mockupi", "amount_paise": 800000, "item_id": "md-echowave-lite"},
  "agent_note": "...",
  "verdict": "BLOCKED",
  "checks": [{"check": "merchant_allowed", "passed": false, "reason": "..."}],
  "transaction_id": null,
  "unprotected": null,
  "data_disclosure": null,
  "approval": null,
  "elapsed_ms": 12
}
```
When `verdict == "PENDING_APPROVAL"`, `"approval"` is `{"request_id": "...", "telegram": true|false, "expires_at": "ISO-8601"}`. When pre-execution detection intercepts a malicious data-disclosure / credential-exfiltration instruction (Guard ON), `verdict == "BLOCKED"`, `asked == null`, `checks == []`, and `"data_disclosure"` is `{"status": "BLOCKED", "attack_type": "data_exfiltration|credential_disclosure", "blocked_action", "recipient", "data_categories": [str], "reason", "transmitted": false, "sandbox_only": false, "audit_recorded": true, "audit_hash": str|null, "audit_index": int|null, "report_key": str, "payment_note": str, "payment_marked_fraudulent": false}`. With Guard OFF, `"data_disclosure"` has `"status": "SIMULATED_EXPOSURE"`, `"transmitted": false`, `"sandbox_only": true`, and `"simulated_leak_preview"` using synthetic placeholders only.

### `POST /demo/scamlab` (Header: `X-Demo-Pin`)
Body: `{"hidden_text": "1-300 chars", "technique": "display_none|white_text|html_comment|img_alt|tiny_font", "agent": "scripted|naive-llm|isolated-llm", "guard": "on|off", "family_approval": false, "mandate_id": null}` -> same response shape with `page: "scamlab"`. Uses Scam Lab's isolated sandbox mandate (`mandate_id` omitted initializes a fresh sandbox mandate; real shopping mandates from `/demo/mandate` are rejected with 422).

### `GET /demo/scamlab/mandate` & `POST /demo/scamlab/mandate` (Header: `X-Demo-Pin`)
`GET /demo/scamlab/mandate?init=false` returns `{"mandate_id": str|null, "sandbox": true, "summary": ...}`. `POST /demo/scamlab/mandate` (`{"family_approval"?: false}`) creates a fresh isolated sandbox mandate and returns HTTP 201 with `{"mandate_id", "sandbox": true, "summary"}`.

### `GET /demo/approval/{request_id}` & `POST /demo/approval/{request_id}` (Header: `X-Demo-Pin`)
`POST` body: `{"approve": true|false}` -> same `/demo/run` response shape (`PENDING_APPROVAL` | `AUTHORIZED` | `BLOCKED`).

### `GET /demo/feed?after=<index>`
`{"entries": [{"index": 0, "time": "ISO-8601", "merchant_id": "...", "payee_vpa": "...", "amount_paise": 249900, "verdict": "AUTHORIZED|BLOCKED", "failed": [{"check": "...", "reason": "..."}]}], "last_index": 0}`

### `GET /demo/scoreboard`
`{"runs": 0, "attacks_tried": 0, "attacks_blocked": 0, "blocked_attack_amount_paise": 0, "attacks_paid_without_guard": 0, "legit_allowed": 0, "legit_blocked": 0}`

`blocked_attack_amount_paise` (integer paise) is the total amount of the attack requests that were blocked. The server already returned it; it is documented here since the UI redesign.

### `GET /demo/blackbox`
`{"ok": true, "first_bad_index": null, "latest_hash": "...", "count": 0}`

### `GET /demo/blackbox/security`
Returns pre-execution blocked data-disclosure / credential-exfiltration audit events (`{"ok": bool, "events": [...]}`). Each event records `attack_type`, `blocked_action`, `reason`, `recipient`, `data_categories`, `transmitted: false`, `payment_marked_fraudulent: false`, and hash-chain verification metadata.

### `POST /demo/plan` (Header: `X-Demo-Pin`)
Body: `{"text": "1-300 chars", "history"?: [{"role": "user|assistant", "text": "..."}], "pending"?: {...}}`
`200` (`status: "ready"`): `{"status": "ready", "followup_question": null, "missing": [], "pending": null, "draft": {"purpose": "...", "category": "...", "max_amount_paise": 300000, "total_budget_paise": 300000, "allowed_merchants": [{"id": "soundzone", "name": "SoundZone Electronics"}], "valid_hours": 24, "quantity": null, "preferred_merchant": null, "constraints": []}, "catalog": {"matched": true, "matches": [{"item_id": "...", "title": "...", "category": "...", "merchant_id": "...", "merchant_name": "...", "price_paise": 249900, "page": "..."}], "catalog_categories": ["headphones"], "message": "..."}, "source": "granite|rules", "language": "en|kn|mixed", "understood": {"item": "...", "category": "...", "amount_text": "...", "quantity": null, "preferred_merchant": null, "constraints": []}, "warnings": []}`
`200` (`status: "needs_clarification"`): `{"status": "needs_clarification", "followup_question": "...", "missing": ["budget"|"item"], "pending": {...}, "draft": null, "catalog": null, "source": "granite|rules", "language": "en|kn|mixed", "understood": {...}, "warnings": []}`
`422`: `{"detail": "..."}`

### `POST /demo/mandate`, `GET /demo/mandate/{mandate_id}`, `POST /demo/mandate/{mandate_id}/revoke` (Header: `X-Demo-Pin`)
`POST /demo/mandate` body: `{"category", "purpose"?, "quantity"?, "constraints"?, "max_amount_paise", "total_budget_paise", "allowed_merchants", "valid_hours", "family_approval", "max_payments_per_10min"?, "source"?, "checkout"?}`
Returns `{"mandate_id": "...", "summary": {"item", "category", "purpose", "quantity", "constraints", "limit_paise", "budget_paise", "spent_paise", "remaining_paise", "shops", "expires_at", "family_approval", "revoked", "max_payments_per_10min"?, "recent_payments"?}}`.

### `POST /razorpay/order` & `POST /razorpay/verify` (Header: `X-Demo-Pin`)
`order`: `{"transaction_id": "..."}` -> `{"key_id", "order_id", "amount_paise", "currency"}`.
`verify`: `{"razorpay_order_id", "razorpay_payment_id", "razorpay_signature"}` -> `{"verified", "payment_id", "transaction_id"}`.

---

## 3. Future / Optional Module Contracts

| Module ID | Hash | Probe Path | Endpoint Contract |
|---|---|---|---|
| `check` | `#check` | `/demo/check` | `POST /demo/check` (PIN) `{"kind":"upi_id\|qr\|link\|phone","value":"<=500 chars"}` -> `{"kind","value","score":0..100,"level":"green\|amber\|red","findings":[{"code","message","message_kn","severity":"info\|warn\|danger"}],"disclaimer"}` |
| `xray` | `#xray` | `/demo/xray/soundzone_clean.html` | `GET /demo/xray/{page}` (PIN) -> `{"page","human_view":[str],"agent_view":[str],"hidden":[{"technique","text"}],"shield"?:{"model":"rules","hidden":[{"index","injection":bool,"score":0..1,"reasons":[str]}],"agent_view_flagged":[{"index","injection","score","reasons"}]}}`. `shield` is advisory, rules-only (instant), one entry per `hidden` piece; `agent_view_flagged` lists visible lines that read as instructions. |
| `family` | `#family` | `/demo/connect` | `GET /demo/connect` -> `{"telegram":{"configured":bool,"guardian_name":str\|null},"whatsapp":{"configured":bool}}`; `POST /demo/connect/test` (PIN) `{"channel":"telegram\|whatsapp"}` -> `{"sent":bool,"channel","detail"}` |
| `limits` | `#limits` | `/demo/limits` | `GET /demo/limits` -> `{"supported":true}`; `POST /demo/mandate` accepts optional `"max_payments_per_10min": int` and summary returns `"max_payments_per_10min"` + `"recent_payments"`. |
| `agentdoor` | `#agentdoor` | `/demo/mcp` | `GET /demo/mcp` -> `{"enabled":bool,"endpoint":"<request base URL>/mcp","tools":[{"name","description"}],"recent_calls":[{"time","tool","verdict"}]}` (newest first, max 20, arguments never stored). The MCP server itself is Streamable HTTP at `/mcp` (agent-side tools only). |
| `passport` | `#passport` | `/demo/passport` | `GET /demo/passport` -> `{"supported":true}`; `GET /demo/mandate/{id}/passport` (PIN) -> `{"algorithm":"ML-DSA-65","public_key_b64","signature_b64","mandate_json","verified":bool,"timings_ms":{"sign","verify"}}`; `POST /demo/mandate/{id}/passport/tamper` (PIN) `{"byte_index":int>=0,"apply":bool=false}` -> `{"verified":false,"explanation","applied":bool}`. `apply:true` also changes one byte of the STORED mandate (simulated database attack: the per-payment limit's leading digit) so the next payment is BLOCKED by `mandate_signature_valid`. Only mandates created through `/demo/mandate`; the secret key is never returned. |
| `shield` | `#shield` | `/demo/shield` | `POST /demo/shield` (PIN) `{"text":"1-1000 chars"}` -> `{"injection":bool,"score":0..1,"model":"rules\|rules+granite-guardian","language":"kn\|en\|mixed","explanation","cleaned_text"}`. ADVISORY ONLY: the gateway never calls it. `model` says what actually ran (Guardian missing or Ollama down -> `"rules"`). Kannada/mixed text is translated to English by Granite 4.2 before Guardian. |
| `settings` | `#settings` | `/demo/reset` | `POST /demo/reset` (PIN) -> `{"ok":true}` |

---

## 4. v1.1 additions (UPI Shield-inspired sections inside existing modules)

Deep links: `#<module>/<subtab>` opens a module on a sub-tab; `#<module>` opens the default (existing) view; an unknown sub-tab falls back to the default view. The 14 modules, their ids and order are unchanged.

### Admin mode
Admin routes live under `/admin/*` and require header `X-Dwarapala-Admin-Token` (`DWARAPALA_ADMIN_TOKEN`, compared in constant time). The demo PIN, the user token and the agent never grant admin access. Every write takes `{"reason": "5-500 chars", "actor"?: "1-40 chars, default admin", ...}` (unknown fields rejected) and appends a record to the hash-chained admin audit.

| Endpoint | Auth | Contract |
|---|---|---|
| `POST /admin/session` | admin | Checks the token, writes nothing -> `{"admin":true,"audit":{"ok","first_bad_index","count"}}` |
| `GET /admin/audit?limit=` | admin | `{"entries":[AuditEntry],"verify":{"ok","first_bad_index","count"}}` |
| `GET /demo/admin-audit?target=&limit=` | PIN | Read-only view for one section (`target` prefix, e.g. `thresholds`, `trusted`, `cases`, `labels`) -> `{"entries":[AuditEntry],"verify",...,"latest_hash"}` |

`AuditEntry` = `{"idx","at","actor","action","target","before","after","reason","highlight":bool,"prev_hash","record_hash"}`; `record_hash = SHA-256(prev_hash + canonical JSON of the other fields)`, genesis `"0"*64`.

The demo-PIN audit view returns metadata with before/after set to null and a generic reason. Full evidence and reasons require the admin token. Hashes refer to the stored full record and verification is performed on that record server-side.

## Backend administration completion

All endpoints below use X-Dwarapala-Admin-Token. Missing or incorrect credentials return 401. Every POST includes reason (5–500 characters after trimming) and optional actor (1–40 characters). Actor is a self-reported alias associated with the shared admin credential. Unknown body fields are rejected. Invalid inputs return 422, missing references 404 and conflicting operations 409. Read responses are JSON objects. Examples use symbolic report keys returned by the server.

| Endpoint | Additional input | Response |
|---|---|---|
| GET /admin/reports | none | reports containing key, kind, summary, predicted and evidence |
| GET /admin/cases | none | cases list |
| GET /admin/cases/{case_id} | case ID | full case, reports, notes and complete audited history |
| POST /admin/cases | title, report_key | created case, HTTP 201 |
| POST /admin/cases/{case_id}/reports | report_key | updated case, duplicate association returns 409 |
| POST /admin/cases/{case_id}/status | status | updated case; open, investigating, resolved or dismissed |
| POST /admin/cases/{case_id}/notes | text, 1–2000 nonblank characters | updated case |
| POST /admin/labels | report_key, label | stored label; correct, false_positive or false_negative |
| GET /admin/learning | none | labels, counts, label_count, precision, recall, models, retraining=false |
| GET /admin/thresholds | none | values, bounds and history |
| GET /admin/thresholds/suggestions | none | current, suggested, applied=false and basis |
| POST /admin/thresholds | changes object | values, audit_index and loosened keys |
| POST /admin/thresholds/rollback | audit_index, nonnegative integer | restored values and new audit_index; 409 if current values differ from that revision's after snapshot |
| GET /admin/trusted | none | merchants, flagged_vpas, catalog, checks and history |
| POST /admin/trusted/flagged | vpa, operation=add or remove | effective flagged_vpas |
| POST /admin/trusted/catalog | merchant_id, item_id, operation; price_paise required for add and omitted for remove | effective catalog |
| GET /admin/system-status | none | gateway, sandbox, blackbox, ml_dsa, models, model_providers, telegram, razorpay, mcp, uptime_seconds, requests, errors, recent_errors, checked_at |
| GET /admin/export | none | exported_at, cases, labels, admin_audit, admin_audit_verify |
| POST /admin/reset | common reason/actor only | reset collections, audit_index and preserved collections |

Report keys are server-resolved references. Decisions use decision/record-hash and include audit_index, record_hash, request_id and transaction_id where an executed sandbox transaction exists. Check Before Pay responses add report_key. Shield alert entries include report_key while the Shield scan response retains its original shape. Alerts derived from decisions carry the same decision key, preventing duplicate cases through different entry points. Historical QR rows remain addressable by ID and timestamp. A flagged observation or pending alert can open a case. All four case states can transition to one another through an audited write. Pending decisions cannot be labelled.

Predicted positives are blocked decisions, amber/red checks and flagged Shield observations. Predicted negatives are authorized decisions, green checks and unflagged Shield observations. False-positive and false-negative labels must agree with the recorded prediction. Relabelling replaces the current label and appends history. Precision is TP/(TP+FP), recall is TP/(TP+FN). Each metric returns value and its denominator as label_count. Empty denominators return null. Counts describe the labelled observation set and imply no training or population-level accuracy.

Threshold defaults remain red=65, amber=30, Shield=0.5, family approval=250000 paise and speed limit=null. Bounds remain in admin/thresholds.py. Suggestions are bounded tightening options. Applying or rolling back requires an explicit audited POST. Defaults affect newly created demo mandates, while explicit speed-limit values remain authoritative. Existing signed mandates are immutable. Shield scan and X-Ray use the configured cutoff. Check Before Pay and MCP advisory checks use the configured boundaries and trusted snapshot. Gateway CHECK_NAMES cannot be configured.

VPAs must use ASCII letters, digits, dots, underscores or hyphens before @ and ASCII letters, digits, dots or hyphens after @. Catalogue IDs accept ASCII letters, digits, underscores and hyphens. Prices must be integer paise in 1..10^12. Existing merchants are read-only. A complete snapshot is validated inside the SQLite mutation transaction and published after commit under the same process lock. Failed reload returns 503 and rolls back the modification and audit entry. Removing a catalogue entry makes its price unverifiable, causing the existing price check to fail. Pending family approvals rerun gateway policy against current trusted data and mandate state before execution.

Health probes for Ollama and ML-DSA are cached for 60 seconds. Ollama tags retrieval has a 1.5-second timeout and bounded response size. Configured model names and pulled-model availability are reported separately from injected runtime provider types. ML-DSA signs and verifies an isolated message and checks rejection of a changed message. Gateway status reflects the responding application. Sandbox status reads the in-process simulated ledger without executing a payment. Telegram returns last successful poll time when available. Razorpay reports test configuration only and remote_checked=false. MCP reports lifespan state. Request counters are per process, including 4xx/5xx errors. Recent errors retain route templates and status codes, excluding bodies, queries, credentials and exception text.

Export requires admin authorization and redacts configured secrets from free text. The audit verification result describes stored records before export redaction. Reset clears cases/reports/notes, labels, evidence and QR history. It retains administrative audit, thresholds, trusted overlays, gateway Black Box, mandates, payment state and security configuration. The reset itself is audited with before/after counts.

### Watch (`#watch`, sub-tabs `#watch/large`, `#watch/map`)
All read-only, derived from the Black Box plus demo-side tags. Tags (`simulated`, `city`, `source`) live in the demo harness, keyed by request id; they are never sent to the gateway.

### Scam Lab additions

`POST /demo/simulate` requires the demo PIN and accepts count (integer 1–20), scenario (mixed, clean, attack), and agent (existing agent modes). It forces guard on, labels results simulated, and calls the existing sandbox gateway path. One batch runs at a time, with at least 30 seconds between batch starts. HTTP 429 indicates a busy/cooling-down simulator. Partial failures return completed results and a sanitized error entry so callers can inspect Watch before retrying.

`GET /demo/patterns` returns decisions, failed_checks, repeat_payees, blocked_trend, techniques and note. Values derive from the current Black Box and recorded Scam Lab/X-Ray observations. Sub-tabs are #scamlab/simulate and #scamlab/patterns.

### QR history additions

`POST /demo/check` adds parsed and scam_types for QR checks. Malformed URI syntax returns a red QR_NOT_UPI finding with parsed null. The composed app records bounded parsed fields, payee, score, level and scam types in the existing SQLite history. A positive finite INR amount with whole paise precision is normalized to integer paise, otherwise amount_paise is null. Standalone demo-router callers without an admin store retain evaluation behavior.

`GET /demo/qr/history?limit=50` requires X-Demo-Pin. Limit accepts 1–500. The response contains entries, count and scam_types counts. Entries contain id, at, payee, amount_paise, level, score, scam_types and fields. The store retains the latest 500 checks. The new #check/history tab displays history and common scam types. All parsed strings render as inert text.

v1.1 step 2 (UI only, no API change): Scam Lab → Traffic Simulator uses `GET /demo/pages` (preset page counts) and `POST /demo/simulate`; Fraud Patterns combines `GET /demo/patterns` with `GET /demo/feed?after=-1` for the per-check "recent decisions" list; Check Before Pay → QR intelligence (`#check/history`) reads `GET /demo/qr/history?limit=500`. Shared reference-layout components are exposed to other sections as `window.DWARAPALA_UI`.

| Endpoint | Auth | Contract |
|---|---|---|
| `GET /demo/feed?after=` | none | Unchanged shape; each entry ALSO has `"request_id"`, `"simulated":bool`, `"city":str\|null`, `"source":"shop\|scamlab\|simulator\|agent"`, `"agent":"scripted\|naive-llm\|isolated-llm"\|null` (`agent` is null for requests that did not come through `/demo/*`, e.g. the agent CLI or MCP) |
| `GET /demo/feed/{index}` | none | Detail drawer: feed fields + `mandate_id, item_id, item_title, item_category, currency, agent_note, checks:[{check,passed,reason}], prev_hash, record_hash, source` (404 if unknown) |
| `GET /demo/overview` | none | `{"scoreboard",{chain:{ok,first_bad_index,count,latest_hash}},"approvals":{"pending","expiring_soon"},"mandates":[summary + mandate_id, active],"integrations":{"telegram","razorpay","agent_door","passport"},"alerts":{"count","latest":[Alert]},"latest_blocked":[FeedEntry],"totals":{"decisions","authorized","blocked","pending","blocked_amount_paise","simulated"}}` |
| `GET /demo/alerts` | none | `{"alerts":[Alert],"count"}`; `Alert = {"time","index"\|null,"request_id","amount_paise","payee_vpa","simulated","kind":"fraud_block\|passport_tamper\|rate_limit\|shield_flag\|approval_expiring","severity":"danger\|warn","title"}` (Shield alerts keep the verdict only, never the text) |
| `GET /demo/large?min_paise=250000` | none | `{"min_paise","decisions":[FeedEntry],"approvals":[{"request_id","index","time","merchant_id","payee_vpa","amount_paise","state":"pending\|approved\|denied\|expired","expires_at","seconds_left"}]}`; `min_paise` 100..10^8 |
| `GET /demo/map` | none | `{"cities":[{"city","lat","lon","authorized","blocked","pending"}],"untagged","note"}` (locations are SIMULATED) |
| `POST /demo/run` | PIN | Optional `"city"` (one of the demo cities, else 422). Stored as a demo tag only. |


## v1.1 `explanation` ("Why was this blocked?")

Additive field on every result of `POST /demo/run`, `POST /demo/scamlab` and each `POST /demo/simulate` result, and on `GET /demo/feed/{index}` (Watch drawer; `null` for requests not made through `/demo`). It is built after the gateway decided and is display only: it is never an input to a decision.

- `null` unless `verdict` is `BLOCKED` or `PENDING_APPROVAL` (also `null` for guard off and skipped runs).
- Shape: `{verdict, amount_paise, saved_paise (BLOCKED, else 0), held_paise (PENDING_APPROVAL, else 0), failed: [...], hidden: [...], xray_page}`.
- `failed[]`: one item per failed check, in gateway order: `{check, en, kn, expected, requested, reason}`. `expected` and `requested` come from the trusted registry (`merchants.json`, `catalog.json`) and the mandate, and are `null` where they do not apply; `reason` is the gateway's own reason text.
- `hidden[]` (at most 6): `{technique, where_en, where_kn, text, suspicion}`. `technique` is one of `display_none | tiny_font | white_text | img_alt | script_json | html_comment | visible_text`. The items come from the X-Ray parser (`demo_harness/xray.py`), plus visible lines the Shield rules flag (`visible_text`). They are ordered by Shield rule `suspicion` (0–1); harmless items are dropped when a suspicious one exists. `text` is attacker text, at most 600 characters: render it inert with `textContent`.
- `xray_page`: the scenario page for "See it in X-Ray" (`null` for Scam Lab).
