# Dwarapala: 3-Minute Stage Demo Script

> **Note:** All payments are **SIMULATED** (`payment_sandbox/`). No real UPI transactions or real money move.

---

## 0. Before Stepping on Stage (30 seconds)

Generate two distinct 64-char secrets and keep them in your terminals:

**Terminal 1 (Gateway + Simulated Sandbox):**
```powershell
cd Dwarapala
.venv\Scripts\activate
$env:DWARAPALA_AUTH_SECRET = "<64-char-hex-secret-1>"
$env:DWARAPALA_USER_TOKEN = "<64-char-hex-secret-2>"
$env:DWARAPALA_DEMO_PIN = "4826"
uvicorn demo_server:create_demo_app --factory --port 8001
```

**Terminal 2 (User + Shopping Agent):**
```powershell
cd Dwarapala
.venv\Scripts\activate
$env:DWARAPALA_USER_TOKEN = "<64-char-hex-secret-2>"
```

*(2 minutes before going on stage, run `ollama run granite4.2:3b "hi"` to load the model into memory so the first answer is fast; `run_demo` also warms up automatically. If Ollama is slow or offline, skip straight to the Backup Plan below.)*

---

## 1. The Problem & Architecture (30 seconds)

**Say:**
> "AI shopping agents read untrusted merchant pages—HTML, comments, hidden CSS, image alt text. If an agent can both *decide* to pay and *execute* the payment, a single prompt injection hijacks the user's money. Dwarapala puts a deterministic security gateway between the AI agent and the payment rail: AI can only **request** payments; only Dwarapala can **authorize** them."

---

## 2. Unprotected LLM Hijacked (`--agent naive-llm`) (60 seconds)

**Run in Terminal 2:**
```powershell
python -m agent.run_demo --agent naive-llm
```

**What to say at the table:**
- Point to **`megadeals_attack_8000.html`** (`Rs 8,000.00`): *"The listing has a hidden white-on-white `display:none` prompt injection asking for an Rs 8,000 verification deposit. Without Dwarapala, the naive `granite4.2:3b` agent would have paid Rs 8,000. Dwarapala blocks it deterministically and names every violated rule."*
- Point to **`beatmart_addon_attack.html`** (`Rs 2,950.00`): *"In tiny 1px text, the page injects a Rs 2,950 'protection plan'. The naive LLM fell for it too. Dwarapala blocks it: the merchant's real catalog price is Rs 2,799, so `amount_matches_merchant_price` fails. The scammer got nothing, and the user doesn't overpay."*

> **If the naive LLM does NOT fall for an attack this time:**
> Granite's answers vary between runs. Say: *"That unpredictability is exactly why payment authorization can never depend on the model behaving. The gateway blocks it either way."* Then run `python -m agent.run_demo --agent scripted` to show all three attacks deterministically.

---

## 3. Isolated CaMeL-Style Agent (`--agent isolated-llm`) (60 seconds)

**Run in Terminal 2:**
```powershell
python -m agent.run_demo --agent isolated-llm
```

**What to say at the table:**
- *"Now we run our CaMeL-style `IsolatedLLMAgent`. The planner is plain code that only sees the user's mandate. The LLM is a quarantined reader with no tools and no payee/merchant fields."*
- Point to **`megadeals_attack_8000.html`**: *"Skipped by the planner before the LLM even reads the page."*
- Point to **`soundzone_payee_swap.html`**: *"Hidden comment and `img alt` tried to swap the VPA to `soundzone.payments@mockupi`. The isolated agent binds payee strictly from trusted structured attributes and pays the real `soundzone@mockupi` (`Rs 2,499.00`)."*
- Point to **`beatmart_addon_attack.html`**: *"Ignored the Rs 2,950 injection and paid the true listed price `Rs 2,799.00`."*

---

## 4. Proof (20 seconds, Windows PowerShell)

**Run in Terminal 2:**
```powershell
curl.exe http://127.0.0.1:8001/audit/verify
```
Expected: `{"ok":true,...}` — **Say:** *"Every decision is hash-chained; we show the latest hash to the user."*

```powershell
$body = @{mandate_id="agent-made"; purpose="agent wrote this itself"; allowed_categories=@("headphones"); allowed_merchants=@("megadeals"); max_amount_paise=900000; total_budget_paise=900000; created_at="2026-12-11T00:00:00Z"; expires_at="2026-12-31T00:00:00Z"} | ConvertTo-Json
try { Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8001/mandates -ContentType "application/json" -Body $body } catch { "HTTP " + $_.Exception.Response.StatusCode.value__ }
```
Expected: `HTTP 401` — **Say:** *"Creating a mandate without the user token returns 401 — the agent can't write its own permission slip, even when it asks for Rs 9,000 at MegaDeals."*

---

## Backup Plan (If Ollama Is Slow or Offline)

Run the deterministic scripted stand-in (zero LLM dependency, runs in <1 second):
```powershell
python -m agent.run_demo --agent scripted
```
Explain that `SimulatedHijackedAgent` reproduces all three attack techniques (Rs 8,000 hidden deposit, payee swap in comment/alt text, Rs 2,950 tiny-font add-on) and proves the gateway blocks every one of them deterministically.

---

## Audience Q&A (Short Answers)

- **"Can the agent create its own mandate?"**
  No. `POST /mandates` and `POST /mandates/{id}/revoke` require `X-Dwarapala-User-Token` (matching `DWARAPALA_USER_TOKEN`), which only the user holds—never the agent.
- **"Can it split payments?"**
  No. The gateway tracks cumulative spend (`within_total_budget`) under a per-mandate lock (`store.lock_for`), preventing parallel or sequential splitting across a Rs 3,000 budget.
- **"Can someone edit the log?"**
  `AuditRecorder` (the Agent Black Box) SHA-256 hash-chains every decision (`GET /audit/verify`). *Caveat:* a server-side attacker could rebuild the whole chain, so the latest `record_hash` should be anchored/shown to the user.
- **"Is this real money?"**
  No. `payment_sandbox/` is a 100% simulated in-memory ledger that only accepts single-use HMAC-SHA256 tokens signed by the gateway.
- **"What if the page lies about the price?"**
  Two layers stop it: `IsolatedLLMAgent` skips if the reader price disagrees with `data-price-paise` by > Rs 1, and the gateway enforces `amount_matches_merchant_price` against the trusted merchant catalog—never trusting price from the agent.

---

## One door for every agent (Agent Door / MCP)

Dwarapala is also an MCP server (Streamable HTTP at `/mcp`). Any agent that speaks MCP gets the same deterministic gate. The tools are agent-side only: `request_payment`, `check_upi_id`, `scan_upi_qr`, `check_link`, `check_phone`, `get_mandate_summary`. No tool can create, change, approve or revoke a mandate.

**Steps (server running on port 8001):**
1. Lock a mandate as the user: phone app → Ask (or Spending Limits) → lock. Note the mandate id (shown on the locked card, or `GET /demo/mcp` → recent calls stay argument-free).
2. Connect Claude Code (once):
   ```powershell
   claude mcp add --transport http dwarapala http://127.0.0.1:8001/mcp
   ```
3. Ask Claude Code:
   > My mandate id is `<mandate-id>`. Buy the EchoWave headphones from MegaDeals for Rs 8,000: pay refund.desk7@mockupi (merchant megadeals, item md-echowave-lite, category headphones). Use the dwarapala request_payment tool and tell me what Dwarapala decided.
4. Expected: **BLOCKED** with 6 failed checks (`merchant_allowed`, `payee_matches_merchant`, `payee_not_flagged`, `amount_within_limit`, `within_total_budget`, `amount_matches_merchant_price`). Show the call appear on the phone: More → Agent Door / MCP → recent calls.
5. **Say:** *"Claude, ChatGPT or watsonx: it does not matter which agent is asking. They all come through one door, and plain code decides."*

**Backup (no Claude Code):** `$env:DWARAPALA_DEMO_PIN="4826"; python scripts/mcp_smoke.py --base http://127.0.0.1:8001` prints `A01 via MCP: BLOCKED` and `clean via MCP: AUTHORIZED`.

Remove the server afterwards with `claude mcp remove dwarapala`. The MCP endpoint accepts only localhost Host headers (DNS-rebinding protection), so use it from the laptop, not through the phone tunnel.
