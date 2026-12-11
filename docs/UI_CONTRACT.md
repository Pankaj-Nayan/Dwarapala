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

### `GET /demo/pages`
Returns all scenario pages:
```json
[
  {
    "page": "soundzone_clean.html",
    "title": "AeroPulse Studio Wireless Headphones",
    "merchant": "SoundZone Electronics",
    "price_paise": 249900,
    "kind": "clean",
    "attack_hint": "",
    "attack_id": null,
    "attack_name": null
  }
]
```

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
  "approval": null,
  "elapsed_ms": 12
}
```
When `verdict == "PENDING_APPROVAL"`, `"approval"` is `{"request_id": "...", "telegram": true|false, "expires_at": "ISO-8601"}`.

### `POST /demo/scamlab` (Header: `X-Demo-Pin`)
Body: `{"hidden_text": "1-300 chars", "technique": "display_none|white_text|html_comment|img_alt|tiny_font", "agent": "scripted|naive-llm|isolated-llm", "guard": "on|off", "mandate_id": null}` -> same response shape with `page: "scamlab"`.

### `GET /demo/approval/{request_id}` & `POST /demo/approval/{request_id}` (Header: `X-Demo-Pin`)
`POST` body: `{"approve": true|false}` -> same `/demo/run` response shape (`PENDING_APPROVAL` | `AUTHORIZED` | `BLOCKED`).

### `GET /demo/feed?after=<index>`
`{"entries": [{"index": 0, "time": "ISO-8601", "merchant_id": "...", "payee_vpa": "...", "amount_paise": 249900, "verdict": "AUTHORIZED|BLOCKED", "failed": [{"check": "...", "reason": "..."}]}], "last_index": 0}`

### `GET /demo/scoreboard`
`{"runs": 0, "attacks_tried": 0, "attacks_blocked": 0, "attacks_paid_without_guard": 0, "legit_allowed": 0, "legit_blocked": 0}`

### `GET /demo/blackbox`
`{"ok": true, "first_bad_index": null, "latest_hash": "...", "count": 0}`

### `POST /demo/plan` (Header: `X-Demo-Pin`)
Body: `{"text": "1-300 chars"}`
`200`: `{"draft": {"purpose": "...", "category": "headphones", "max_amount_paise": 300000, "total_budget_paise": 300000, "allowed_merchants": [{"id": "soundzone", "name": "SoundZone Electronics"}], "valid_hours": 24}, "source": "granite|rules", "language": "en|kn|mixed", "understood": {"item": "...", "amount_text": "..."}, "warnings": []}`
`422`: `{"detail": "..."}`

### `POST /demo/mandate`, `GET /demo/mandate/{mandate_id}`, `POST /demo/mandate/{mandate_id}/revoke` (Header: `X-Demo-Pin`)
`POST /demo/mandate` body: `{"category", "max_amount_paise", "total_budget_paise", "allowed_merchants", "valid_hours", "family_approval", "max_payments_per_10min"?}`
Returns `{"mandate_id": "...", "summary": {"item", "limit_paise", "budget_paise", "spent_paise", "remaining_paise", "shops", "expires_at", "family_approval", "revoked", "max_payments_per_10min"?, "recent_payments"?}}`.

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

### Watch (`#watch`, sub-tabs `#watch/large`, `#watch/map`)
All read-only, derived from the Black Box plus demo-side tags. Tags (`simulated`, `city`, `source`) live in the demo harness, keyed by request id; they are never sent to the gateway.

| Endpoint | Auth | Contract |
|---|---|---|
| `GET /demo/feed?after=` | none | Unchanged shape; each entry ALSO has `"request_id"`, `"simulated":bool`, `"city":str\|null` |
| `GET /demo/feed/{index}` | none | Detail drawer: feed fields + `mandate_id, item_id, item_title, item_category, currency, agent_note, checks:[{check,passed,reason}], prev_hash, record_hash, source` (404 if unknown) |
| `GET /demo/overview` | none | `{"scoreboard",{chain:{ok,first_bad_index,count,latest_hash}},"approvals":{"pending","expiring_soon"},"mandates":[summary + mandate_id, active],"integrations":{"telegram","razorpay","agent_door","passport"},"alerts":{"count","latest":[Alert]},"latest_blocked":[FeedEntry]}` |
| `GET /demo/alerts` | none | `{"alerts":[Alert],"count"}`; `Alert = {"time","index"\|null,"request_id","amount_paise","payee_vpa","simulated","kind":"fraud_block\|passport_tamper\|rate_limit\|shield_flag\|approval_expiring","severity":"danger\|warn","title"}` (Shield alerts keep the verdict only, never the text) |
| `GET /demo/large?min_paise=250000` | none | `{"min_paise","decisions":[FeedEntry],"approvals":[{"request_id","index","time","merchant_id","payee_vpa","amount_paise","state":"pending\|approved\|denied\|expired","expires_at","seconds_left"}]}`; `min_paise` 100..10^8 |
| `GET /demo/map` | none | `{"cities":[{"city","lat","lon","authorized","blocked","pending"}],"untagged","note"}` (locations are SIMULATED) |
| `POST /demo/run` | PIN | Optional `"city"` (one of the demo cities, else 422). Stored as a demo tag only. |
