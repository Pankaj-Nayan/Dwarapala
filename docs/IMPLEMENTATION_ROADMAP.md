# Dwarapala: Implementation Roadmap

> Status: Phase 0 complete, pending review. Each phase starts only after explicit approval.

## Checkpoints

The project has exactly **two checkpoints**:

| Checkpoint | Time | Theme |
|---|---|---|
| **Checkpoint 1** | **Day 1, 5:00 PM** | Deterministic security core working end to end, no AI required |
| **Checkpoint 2** | **Day 2, 7:00 AM** | AI agent integrated. Full malicious-listing demonstration. |

The phase-to-checkpoint assignment below is a **proposal** for review.

## Guiding Order

Build the **security guarantee first**, then the AI. If time runs out, a working deterministic gateway that blocks the ₹8,000 request is a complete demonstration of the core principle. An AI agent without the gateway demonstrates nothing.

---

## Phase 0: Project Foundation ✅ (current)
- Directory structure and placeholder READMEs
- Engineering documentation (README, architecture, tech stack, structure, security, roadmap, decisions)
- **Exit criteria:** documentation reviewed and approved. Pending decisions P1–P10 resolved or deferred.

---

## Path to Checkpoint 1 (Day 1, 5:00 PM)

### Phase 1: Domain Models and Deterministic Policy Engine
- Project tooling per the approved decisions (Python version, dependency management, test runner)
- Typed data models: `Mandate`, `PaymentRequest`, `MerchantValidationResult`, `Decision` (amounts in integer paise)
- Policy engine as pure functions: amount limit, cumulative limit, payee match, merchant verified, purchase scope, currency, payment method, mandate validity, replay
- Default deny, complete evaluation, structured reasons
- Unit tests for every rule (pass and fail cases)
- **Exit:** given the demo mandate and an ₹8,000 request, the engine returns BLOCKED with every reason, in tests alone.

### Phase 2: Mandate Store and Merchant Validation
- Mandate store (storage per decision P3) with integrity check and lifecycle state
- Trusted merchant registry fixture and validation (canonicalization, spoofing checks, payee binding)
- Demo scenario data in `scenarios/`: the ₹3,000 headphone mandate, the trusted registry, legitimate listings, and the malicious ₹8,000 listing
- Unit tests for validation, including look-alike payee identifiers
- **Exit:** a substituted or spoofed payee is rejected by validation.

### Phase 3: Gateway API, Audit and Payment Sandbox
- FastAPI payment-request endpoint: strict schema, normalization, orchestration
- Audit records with human-readable explanations
- Mock payment sandbox: accepts only single-use, bound gateway tokens. Simulated execution.
- Integration tests across the full path. Adversarial tests for F1–F12 ([ARCHITECTURE.md §8](ARCHITECTURE.md)) that need no AI.
- **Exit:** a scripted HTTP request reproducing the ₹8,000 attack is blocked. A valid ₹2,500 request to the authorized merchant is authorized and simulated in the sandbox.

### ✅ Checkpoint 1 Deliverables: Day 1, 5:00 PM
| # | Deliverable | Status |
|---|---|---|
| C1.1 | Deterministic policy engine with full unit tests | ✅ Done |
| C1.2 | Mandate store and merchant validation | ✅ Done |
| C1.3 | FastAPI gateway endpoint with audit explanations | ✅ Done |
| C1.4 | Mock payment sandbox enforcing gateway tokens | ✅ Done |
| C1.5 | Demo scenario data, including the malicious listing | ✅ Done |
| C1.6 | Scripted demonstration: ₹8,000 request **blocked** with explanation; in-mandate request **authorized** | ✅ Done |
| C1.7 | Documentation updated to match what was built | ✅ Done |

---

## Path to Checkpoint 2 (Day 2, 7:00 AM)

### Phase 4: Isolated AI Shopping Agent
- Provider-agnostic agent interface (LLM provider per decision P1)
- **Scripted agent** for reproducible demos and tests
- **LLM-driven agent** that reads listings, including the malicious one, and submits requests to the gateway over HTTP
- Process isolation: no gateway imports, no payment credentials, no route to the sandbox
- **Exit:** a real or scripted agent, manipulated by the malicious listing, submits the ₹8,000 request and the gateway blocks it.

### Phase 5: End-to-End Demonstration and Hardening
- Demonstration runner (form per decision P5): shows mandate → agent browsing → request → decision → sandbox state
- Full adversarial suite: injection, payee swap, homoglyphs, splitting, replay, mandate tampering, direct sandbox calls, malformed input
- Fail-closed review of every error path
- README setup and run instructions completed
- **Exit:** a fresh checkout can run the demo by following the README.

### ✅ Checkpoint 2 Deliverables: Day 2, 7:00 AM
| # | Deliverable | Status |
|---|---|---|
| C2.1 | Isolated AI shopping agent (scripted + LLM-driven) | ✅ Done |
| C2.2 | Full malicious-listing scenario running end to end: ₹8,000 UPI request **blocked**, sandbox untouched | ✅ Done |
| C2.3 | Runnable demonstration with clear decision explanations | ✅ Done |
| C2.4 | Adversarial test suite covering the threat model | ✅ Done |
| C2.5 | Final documentation: setup, run, architecture matches implementation | ✅ Done |

---

## Later-Stage Optional Features (not part of either checkpoint)

These are **not** core deliverables. Each must plug in from the outside, and the core gateway must work and pass its tests without them.

| Feature | Notes |
|---|---|
| **Web page** | Full visual interface for the demo. Viewer only, with no authorization capability. |
| **MCP integration** | Expose gateway payment requests as an MCP tool for agents. The gateway stays the enforcement point. |
| **WhatsApp integration** | User notifications and/or out-of-band mandate approval. Must not let the agent approve on the user's behalf. |
| **ContextForge** | Optional advanced feature. **Never** a core dependency. |
| Persistence upgrade | e.g. SQLite, if decision P3 starts with in-memory storage |
| CI pipeline, containerization | Per decisions P9 and P10 |
| Prompt-injection detection signal | Optional extra signal only. Never replaces deterministic authorization. |

## Scope Rules
- No phase begins without explicit approval.
- Later-stage features are not started before Checkpoint 2 deliverables are complete.
- Any change to scope or checkpoints is recorded in [DECISIONS.md](DECISIONS.md).

---

## Finishing phases (cc/* branches)

| Phase | Added | Tests |
|---|---|---|
| F0 Orientation | `CLAUDE.md` at the repo root: architecture, ground rules, how to run, phase plan. | 109 passed, 1 skipped (live Ollama) |
| F1 Live 3D landing | `web/landing.html` + `web/landing/` (three.js r128, MIT WebXR hand models, `live.js`): live "run this attack" (PIN once, shared `sessionStorage` key `dwarapala_demo_pin`), live scoreboard / Black Box stats, module cards marked Live / Coming soon from `/demo/capabilities`. `/` now redirects to `/app/landing.html`. Google Fonts link dropped (no new CDNs). | 109 passed, 1 skipped; headless Edge at 390px + desktop: BLOCKED (guard on), PAID (guard off) |
| F2 UI polish | Compare "Blocked by" follows EN / ಕನ್ನಡ / Both; Coming soon screens explain the feature (no endpoint paths) with "See a preview"; Check Before Pay shows severity icon + message (no raw codes) and mock mode replays real backend results; Passport empty state ("Lock a mandate in Ask first"); graceful Reset fallback; mandate expiry shows a date; 1930 help only for fraud-signal failures or money-lost cards; Telegram message counts `len(CHECK_NAMES)`. | 109 passed, 1 skipped; headless Edge 390px + desktop x EN/KN/Both |
| F3 Spending Limits (F19) | `Mandate.max_payments_per_10min`; 12th check `within_payment_rate` (store keeps executed-payment times per mandate; injected clock; per-mandate lock; blocked payments don't count; pending family approvals hold a slot). `/demo/limits`, `/demo/mandate` accepts 1-20 and returns `max_payments_per_10min` + `recent_payments`; capabilities `limits=true`. Limits screen locks a Rs 10,000 total / Rs 3,000 per-payment demo mandate so the speed limit (not the budget) trips. | 122 passed, 1 skipped (+13); live: 2 AUTHORIZED then BLOCKED by `within_payment_rate` only |
| F4 Mandate Passport (XF-A) | `gateway/passport.py`: in-memory ML-DSA-65 key pair (dilithium-py 1.5.1, EDUCATIONAL); every mandate's canonical JSON signed at creation, signature + SHA-256 stored next to it; 13th check `mandate_signature_valid` (hash fast path, else full verify, fails closed). `/demo/passport`, `/demo/mandate/{id}/passport`, `/demo/mandate/{id}/passport/tamper` (copy or `apply` = simulated DB attack). Passport screen with "Tamper the stored lock, then try to pay". Fixed mock route order that hid the mock Passport. Timings (this laptop): sign ~62-75 ms, verify ~10-20 ms, clean payment 4 ms (fast path), tampered 12 ms. | 136 passed, 1 skipped (+14) |
| F5 Kannada Shield + Injection Vaccine (XF-C) | `demo_harness/shield.py` (ADVISORY ONLY; the gateway never imports it, tested): EN + KN rules, "UPI ID + amount + imperative", sentence-level Injection Vaccine; IBM Granite Guardian `granite3-guardian:2b` (`jailbreak`, Yes/No); Kannada/mixed text translated by Granite 4.2 (temperature 0) first. Falls back to rules when Ollama/model is missing (`model: "rules"`). `POST /demo/shield`; rules-only `shield` field on `/demo/xray`; capabilities `shield=true`. Live Guardian verdicts: EN attack Yes, KN attack Yes (judged the English translation, which was imperfect), clean EN No, clean KN No. Latency: first call ~52 s (cold model load), EN ~0.2 s warm, KN ~16 s (translation + model swap). Guardian is trained on English: Kannada relies on translation quality. | 150 passed, 1 skipped (+14) |
| F6 Agent Door, MCP (XF-B) | `integrations/agent_door/`: FastMCP (mcp 1.30.0) mounted at `/mcp` (session manager run inside the app lifespan; `/mcp` served without redirect); tools `request_payment` (same gateway path via `agent.gateway_client`, fails closed), `check_upi_id`, `scan_upi_qr`, `check_link`, `check_phone`, `get_mandate_summary` (read-only). `GET /demo/mcp` with a 20-entry argument-free ring buffer; capabilities `agentdoor=true`. `scripts/mcp_smoke.py`. Live: smoke PASS (A01 BLOCKED, clean AUTHORIZED); a real Claude Code agent asked to pay Rs 8,000 to refund.desk7@mockupi was BLOCKED with 6 reasons and did not retry. | 159 passed, 1 skipped (+9) |
| F7 Mentor's attack A12 | **Skipped / pending**: not yet described. | - |
| F8 Docs | README rewritten (13 checks, features, run steps with Granite + Guardian pulls, phone tunnel, MCP, URLs, honest limits); ARCHITECTURE (13-check table, as-built diagram); SECURITY_DESIGN (threat-to-control table from `scenario.json`, honest limits); TECH_STACK as built; DEMO_SCRIPT 3-minute script with MCP, Passport tamper, Limits, Shield, backup plan and Q&A. | 159 passed, 1 skipped |
| F9 Release QA (v1.0) | Favicon added (the only console error). Fresh clone per README: install + 159 passed, 1 skipped. `run_demo` scripted / naive-llm / isolated-llm live with Granite: no unsafe payment authorized in any mode. Headless Edge over the landing page + all 14 modules at 360/390/1440: 0 console errors, no horizontal overflow, every module Live; all 11 attacks BLOCKED and both clean pages AUTHORIZED with exactly the expected checks. Security sweep: no secrets in history (only `rzp_test_` placeholders), PIN on all 11 state-changing `/demo` routes (401), agent mandate create 401 / PATCH 405, X-Ray traversal 404, MCP has no mandate tools ("Unknown tool") and rejects foreign Host (421), no `innerHTML` of API data. Timings: gateway HTTP round trip median 15.5 ms (p95 25 ms); ML-DSA-65 sign ~40-65 ms, full verify ~9-18 ms; Granite planner ~0.7 s warm; Guardian ~0.2 s warm (EN), ~16 s KN with translation. | 159 passed, 1 skipped |

### v1.1: UPI Shield features inside the existing modules

| Phase | Delivered | Tests |
|---|---|---|
| V1 Audit | Baseline v1.0 (26e3dcb), 159 passed + 1 skipped. Mapped each extension to files/APIs; no code. | 159 + 1 skipped |
| V2 Foundation | `admin/` (token validation at startup, `/admin/session`, `/admin/audit`, `/demo/admin-audit`), `AdminStore` (sqlite3, hash-chained admin audit, schema for settings, trusted overlay, QR history, cases, labels); sub-tab component (`web/sections.js` registry, existing view = default tab), `#module/subtab` deep links with fallback and Back-to-landing; Settings → Admin unlock. | 178 + 1 skipped (+19) |
| V3 Watch | `demo_harness/insights.py` (read-only views over the Black Box + demo tags); `/demo/overview`, `/demo/alerts`, `/demo/large`, `/demo/map`, `/demo/feed/{index}`; feed entries gain `request_id`, `simulated`, `city`; optional simulated `city` on `/demo/run`. `web/watch.js`: Overview above the Live feed (click-through), All / Alerts filter, detail drawer with every check, Large payments (approval states + countdown, read-only), offline SVG Karnataka map labelled SIMULATED. Fixed a v1.0 race that showed feed entries twice on first load. | 188 + 1 skipped (+10) |

#### Handover audit (2026-12-11)

The worktree started clean on `cc/v11-scamlab-check` at `5de1631d9311f209ab7f790f58aabf2ca14ff22a`, matching the handover and the local remote-tracking ref. The V2 and V3 merges are in its ancestry. The local release tag is `v1.0`. Git shows identical `web/landing.html`, `web/landing/`, `gateway/`, `shared/`, `agent/` and `payment_sandbox/` paths at `v1.0` and audited HEAD.

| Work | Verified repository state |
|---|---|
| Feed duplication | The V3 browser code serializes polls and filters previously seen indices. An isolated Node check of the actual polling function passed with overlapping initial calls and a replayed index. Browser rendering against a running server remains unverified. |
| Check Before Pay QR | The PIN-protected `POST /demo/check` returns labelled UPI fields and named scam types. The existing UI renders score and findings. Parsed field and scam-type rendering, scan recording, history and scam-type ranking are pending. `AdminStore` already provides bounded QR history storage and aggregation. |
| Demo risk thresholds | The evaluator supports custom cut-offs, keeps the red/amber defaults at 65/30, keeps danger findings red and preserves the invalid-phone amber floor. `admin/thresholds.py` provides bounds, a key allowlist, ordering validation and change-direction helpers. `POST /demo/check` still uses defaults. Threshold write routes, audited persistence wiring, Spending Limits controls and other settings consumers are pending. |
| V4 Scam Lab | Existing single-scenario runs and V3 Watch tags provide foundations. Traffic simulation controls, pattern summaries and their tests are pending. |
| V5 Black Box and Spending Limits | The admin store has cases, reports, notes, labels and trusted overlays. Existing Black Box and mandate limit screens are present. Case workflows, Learning views, threshold controls and trusted lists/rules integration are pending. |
| V6 Settings | Admin unlock, audit display, demo reset and About already exist. System status, About credit and the export/admin reset routes and UI are pending. The store has export and admin reset methods. |
| V6b Landing | The v1.0 page has six curated cards with module-level links. The app registry has 14 modules and supports module/subtab routes. Accurate copy, a count tied to the released module set and links to the new sections remain pending. |
| V7–V8 and preview | The UI contract covers the foundation and Watch. V4 onward documentation, final QA and the v1.1 tag remain pending. Mock mode has existing QR fixtures and a basic feed. New QR fields and Watch/admin endpoint parity are missing. |

Independent verification with `..venvScriptspython.exe -m pytest -ra` returned **188 passed, 1 skipped** (opt-in live Ollama). A separate in-process API probe used a temporary store and ephemeral process credentials. It verified PIN enforcement, the additive QR fields, danger and amber floors under raised cut-offs, bound and protected-key rejection, and all 13 gateway checks in the contract. The probe also confirmed zero history records after a QR check and HTTP 500 for a malformed QR URI. Port 8001 showed no listener in the audit session, and the HTTP request could not connect. The admin token was absent in the session's process, user and machine scopes. No running server was identified or altered. Live browser and live Ollama checks are outstanding.

Implementation risks to carry forward

- Handle malformed QR input at the advisory API boundary and test a controlled response. Review duplicate fields, decoded text, and amount normalization before storing parsed QR data. Limit persisted and exported data to fields needed for the feature. Keep QR links and notes inert in the UI.
- Keep settings validation and audited writes consistent under concurrent updates. Preserve admin token checks and write reasons. The demo-PIN audit endpoint currently returns full audit entries, including before/after values and reasons. Review the fields exposed there before adding sensitive records.
- Keep the simulator on the existing sandbox path and label its results throughout Watch and preview. Preserve consent, mandates, agent isolation, payment authorization and all 13 gateway checks when integrating settings, learning or trusted overlays.
- Review export access, reset scope and audit retention before exposing the existing store methods. Use an isolated data directory for local QA.

Next implementation task, pending approval

1. Finish the Phase 4 Check Before Pay QR path first. Handle malformed QR input, render the existing parsed fields and scam-type labels, and connect successful QR evaluations to the existing history store. Add PIN-protected history and scam-type summaries, clearly labelled mock equivalents, the API contract and focused regressions for malformed inputs, access control, storage and aggregation.
2. Finish Phase 4 with sandbox traffic simulation and pattern views using the existing tags and Watch data, with preview support and tests.
3. Complete Phase 5 against the existing admin store and section registry, then Phase 6 Settings and Phase 6b landing content and links. Run regression checks after each meaningful slice.
4. Finish release documentation and QA, including an approved live environment for mobile and desktop checks, an explicit landing diff against `v1.0`, and the `v1.1` tag after validation.

The subsequent UPI Shield integration targets 12 modules. Command Center, AI Model Learning, Risk Intelligence (Fraud Patterns + Adaptive Thresholds), UPI Operations (UPI Integrations + System Monitoring), Cards Simulator, Large Value Monitor, Live Monitor (Live Transactions + Live Alerts), Payment Map, QR Intelligence, Case Management (Fraud Reports + Cases), Fraud Rules and Settings. Trace dependencies before any consolidation. The internal redesign follows that integration and uses warm golden-yellow frosted glass, rounded cards, professional typography and responsive layouts. Preserve the released landing page during the internal redesign.

#### Continuation completion (2026-12-11)

- **Backend verification & cleanup**: Verified all `/admin/*` endpoints (`reports`, `cases`, `labels`, `learning`, `thresholds`, `trusted`, `system-status`, `export`, `reset`) and `/demo/*` endpoints (`simulate`, `patterns`, `qr/history`, Watch endpoints). Removed duplicate `_gateway_revoke_mandate` definition in `demo_harness/router.py`.
- **Frontend v1.1 integration (14 modules preserved)**: Added `web/blackbox.js` (`#blackbox/cases`, `#blackbox/learning`, `DWARAPALA_REPORT_HOOK` in Watch drawer), `web/limits.js` (`#limits/thresholds`, `#limits/trusted`), and `web/settings.js` (`#settings/status`, Export JSON and Admin Reset inside `#settings/admin`). Updated `web/watch.js`, `web/app.js` (About copy), `web/index.html`, and `web/mock.js` (Watch + Admin mock parity).
- **Landing deck & internal UI redesign**: Updated `web/landing.html` within restricted diff bounds (8 factual cards, `TAB` map, `01 / 08` counters, `540vh` `#modules` height; `web/landing/` untouched). Applied warm golden-yellow frosted-glass redesign to `web/styles.css`.
- **QA**: Full pytest (`216 passed, 1 skipped` live Ollama opt-in), `node --check` on all 10 `web/*.js`, `git diff --check`, live HTTP verification across all `/demo` and `/admin` routes, and headless Edge verification at `1440x900`, `390x844`, and `360x740` (0 console errors, 0 page errors, 0 horizontal overflow).

#### v1.1 step 1: Watch UI to the UPI Shield reference + real map (`cc/v11-watch-ui`, 2026-12-12)

- **Starting point:** main after PR #7 (Phases 4–6 WIP). Live check of all 18 `#module/subtab` routes on an isolated server (temp data dir, throwaway secrets): no console errors, no overflow at 1440 and 390 px. Found visually: full-page backgrounds went white below the fold (fixed: solid `html` background); Scam Lab → Patterns bars are plain white strips (left for step 2's restyle).
- **Live** (reference: transactions + alerts): header badge, entry count, All decisions / Alert queue tabs, filter bar (search, verdict, real/simulated, failed check), ledger table (decision, shop/payee, simulated location, agent mode + source, amount, verdict + reason) that turns into cards on phones. Alert queue: severity cards with payee vector, time/amount/decision metrics, Open decision, Hide (this tab only, sessionStorage).
- **Overview** (reference: command center), now its own sub-tab: telemetry banner with 6 KPIs (decisions, authorized, blocked, block rate, amount protected, active alerts), 8 metric tiles, map preview + alert stream, mandates & budgets + repeatedly blocked payees, decisions by simulated city + integrations. Device/user panels from the reference are left out (Dwarapala has no such data).
- **Large payments** (reference: large transactions): 5 KPIs (total value, count, blocked + amount stopped, largest, average), filter bar (search, status, origin, ≥ Rs threshold), family approvals table with live countdown, high-value decision table.
- **Map** (reference: payment map + real map component): vendored Leaflet 1.9.4 (AD-16), Esri dark / OSM street layer switcher, zoom, fit, recenter Karnataka, verdict chips + origin + agent-mode filters, per-decision markers (verdict colour, amount size), dark popups with "SIMULATED location" and Open decision, searchable side list synced with the map, decision inspector. Offline: tiles blocked → "Map tiles offline — showing offline map" + SVG map with the same markers + Retry.
- **API (additive):** feed entries gain `source` and `agent` (null when the request did not come through `/demo`); `/demo/overview` gains `totals`; the traffic simulator now spreads over all 12 simulated cities (was the first 5). UI_CONTRACT updated.
- **QA:** `pytest` 219 passed, 1 skipped (live Ollama opt-in), 3 new tests. `node --check` on all `web/*.js`; no `innerHTML`. Headless Edge on an isolated server: all 18 routes at 1440×900 and 390×844, 0 page/console errors, 0 overflow; Watch interactions (marker → inspector/popup/list sync, side search, Street layer + attribution, verdict filter, drawer with 13 checks, ledger search + failed-check filter, alert hide/show, threshold apply); offline fallback with tile hosts blocked; `?mock=1` Watch routes without errors.
- **Intentional differences from the reference:** no device, IP, user or "time window" filters (no honest data); KPIs count real decisions only; map markers are per decision, not per seeded cluster; heatmap/radar modes not built.

#### v1.1 warm glass theme (`cc/v11-warm-glass`, 2026-12-12)

- **Scope:** CSS only (`web/styles.css`, +221 lines, one token block + shared component layer, AD-18). Covers all 14 modules, every sub-tab, drawer, modal/PIN screen, sheet, tables, Leaflet popups/tooltips/attribution and map controls, mock mode. `web/landing.html` and `web/landing/` do not load `styles.css` and are untouched.
- **Look:** deep brown-black → amber background with three blurred golden glows on a fixed layer; frosted glass for cards, panels, tables, drawer, header and tab bar; gold accents `#d4a24c` / `#f0c674`; verdict green/red/amber pills kept and lightened for glass. Scam Lab → Patterns bars are now gold on a glass track (were white `currentColor` rects).
- **Fallbacks:** `@supports not (backdrop-filter)` and `prefers-reduced-transparency: reduce` → solid warm panels (both rules verified as parsed in the browser; reduced transparency cannot be emulated in headless Edge, so the rule was not seen rendered). Phones: `blur(8px)`, no blur on feed/table/list items.
- **QA:** pytest 219 passed, 1 skipped. Headless Edge, isolated server: 18 routes × 1440 and 390 px, 0 console/page errors, 0 horizontal overflow. Contrast audit script (text vs. composited backgrounds over a base brighter than any glow, `#503b20`): 0 elements under 4.5:1 (3:1 for large text) on every route; gradient buttons (dark text on gold) checked by eye. Map popup, drawer, ledger table, PIN modal and `?mock=1` Overview checked in screenshots at both widths.

#### v1.1 step 2: Scam Lab + QR to the reference layouts (`cc/v11-step2`, 2026-12-12)

- Took over the Phase 4 work already on main (PR #7: simulator, patterns, QR parsed fields/history, thresholds) and rebuilt its UI on the warm glass tokens and the shared `window.DWARAPALA_UI` components (from `web/watch.js`: page header, KPI strip, panels, filter bar, responsive table, bars).
- **Scam Lab → Traffic simulator** (reference: cards/simulator): scenario preset cards (mixed / clean / attack, real page counts from `/demo/pages`, expected outcome pill), configured-batch banner, attempts + agent selects, decision pipeline stepper (agent → request → 13 checks → sandbox → Black Box), terminal-style execution log per result (verdict, failed checks, ms), result KPIs, 30 s cooldown shown client-side (the server still enforces it; a 429 also starts the countdown).
- **Scam Lab → Fraud patterns** (reference: fraud-patterns): KPIs (decisions analysed, rule hits, active rules firing x / 13, hiding techniques), search + category + severity filters, one card per deterministic check with its real failure count, rule inspector with what it stops and the recent decisions it blocked (open the drawer from there), bars for hiding techniques, repeat payees and blocked-by-hour. Checks the server reports that the UI does not know still get a card. The old white SVG bars are gone.
- **Check Before Pay → QR intelligence** (reference: qr): KPIs (kept, red, amber, green, distinct payees), Checks / By payee toggle (the reference's map toggle; there are no scan locations), searchable level-filtered table, decoded-payload inspector, scam-type bars. The Check result now shows the decoded QR as a field list plus scam-type pills.
- **Fix during QA:** a PowerShell edit re-encoded `web/scamlab.js` as ANSI→UTF-8 (mojibake in Kannada and arrows); reversed byte-exactly and scanned `web/` and `docs/` for any other occurrence (none).
- **QA:** pytest 219 passed, 1 skipped. Headless Edge, isolated server: 18 routes × 1440/390 px, 0 errors, 0 overflow, 0 contrast misses. Interactions: attack batch from the UI (5/5 blocked, log + pipeline + cooldown), pattern card → inspector + recent decisions, category filter, QR check → decoded fields + scam pills, QR row → inspector, By payee view, `?mock=1` for all three views.
- **Intentional differences from the reference:** no card instruments, OTP or device presets (Dwarapala pays by UPI mandate through a sandbox); patterns are the 13 real checks, not ML signatures; no QR dispersal map (no scan locations).

#### v1.1 module sidebar (`cc/v11-sidebar`, 2026-12-12)

- Replaced the bottom tab bar, the "More" button and the "All Modules" sheet with a permanent left sidebar (AD-19). The structure follows the first UPI Shield screenshot; the look uses Dwarapala's warm glass tokens (translucent brown, gold active item with a left accent bar, serif "Modules" title, simple line icons drawn with `createElementNS`).
- Groups: Main (Ask, Shop Safe, Scam Lab, Watch); Security & Monitoring (Black Box, Guard ON vs OFF, Check Before Pay, Hidden-text X-Ray); Agent Protection (Agent Door / MCP, Mandate Passport); User Protection (Family & Alerts, Spending Limits, Kannada Shield); Account (Settings). Labels follow EN / ಕನ್ನಡ / Both. A module that is not live shows a small "Soon" tag, as the old sheet did.
- Navigation still goes through `switchScreen()` and the URL hash. Modules, sub-tabs, APIs, PIN/admin handling and backend code are unchanged; the landing page is untouched. Removed: `openMoreSheet`/`closeMoreSheet`, the `.tab-btn` handlers, the `#tab-ask-label` update and the related CSS. Also gave `.lmap-frame` `isolation: isolate` so Leaflet panes cannot paint over the header or the drawer.
- **QA:** pytest 219 passed, 1 skipped. A sidebar script ran at 1440 (full), 1024 (rail) and 390 (drawer) px: the group contents match the spec exactly; each of the 14 entries opens its own module with the right hash, `data-module`, one visible screen and `aria-current`; the phone drawer opens, closes on select, backdrop and Esc, returns focus and is inert when closed; the tablet rail expands and Esc collapses it; desktop collapse is remembered after a reload; `#watch/map` survives a reload; `#limits/trusted` opens directly; Back works; Kannada labels switch; `?mock=1#passport` works. There were 0 console errors and 0 HTTP ≥400 responses. The 18-route regression at 1440/390 px had 0 errors, 0 overflow and 0 contrast misses.

#### v1.1 "Why was this blocked?" (`cc/v11-why`, 2026-12-12)

- New `demo_harness/explain.py` adds the additive `explanation` field (see UI_CONTRACT) to `/demo/run`, `/demo/scamlab`, `/demo/simulate` and `/demo/feed/{index}`. It is built after the gateway decides, from the trusted registry and the mandate, and is display only. Each failed check becomes one EN + ಕನ್ನಡ sentence with expected vs requested values. "What the attacker hid" reuses the X-Ray parser plus the Shield rules (for visible fake reviews and notices).
- The UI panel (text via `textContent`; UPI IDs and amounts in the hidden text are highlighted with `<mark>`) appears on Shop Safe, Ask and Scam Lab results, on the Guard ON side of Guard ON vs OFF, and in the Watch drawer. "See it in X-Ray" opens X-Ray on that page.
- **Bug fixed:** the Scam Lab UI always sent `family_approval`, which `POST /demo/scamlab` rejected with 422, so every Scam Lab run from the app failed. The field is now accepted (default false) and passed through, with a test.
- Tests: `tests/demo_harness/test_explanation.py` (9). pytest 228 passed, 1 skipped. Live: A01 in Shop Safe, Guard ON vs OFF, the Watch drawer and Scam Lab at 1440 and 390 px, with 0 console errors.

#### v1.1 heritage look (`cc/v11-heritage`, 2026-12-12)

- AD-20: IBM Plex (Sans/Serif/Mono) + Noto Sans Kannada vendored as woff2 with OFL licences; flat stone & brass, hairlines, 4–6px radii, no glows; text labels with a coloured left rule instead of pills; underline sub-tabs; Shop Safe listings as a product table; a hand-made carved-line SVG divider under page titles. Emoji removed (mic button, "Locked").
- CSS and markup classes only (plus the two emoji strings); landing untouched.
- QA: 18 routes × 1440/390, 0 errors, 0 overflow, 0 contrast misses; the A01 "Why was this blocked?" check passes in Shop Safe, Guard ON vs OFF, the Watch drawer and Scam Lab.

#### v1.1 quick fixes (`cc/v11-fixes`, 2026-12-12)

- Credit for UPI Shield by Anjan (github.com/codexanjan/upishield) as the layout/UX reference, in README §9 and Settings → About (with font, map and licence credits). MIT `LICENSE` added. `AGENTS.md` and `DWARAPALA_*.md` moved to `docs/dev-notes/`. Landing meta description now matches the deck: eight cards, Telegram only (the only landing change). `*-keys.env` is git-ignored.

#### v1.1 final QA + tag (2026-12-12)

- pytest 228 passed, 1 skipped (opt-in live Ollama). Headless Edge on an isolated server: 26 routes (every module and sub-tab) × 1440/390 px, 0 console errors, 0 overflow, 0 WCAG AA contrast misses. A01 in Shop Safe and Guard ON vs OFF shows the failed checks (EN + ಕನ್ನಡ, expected vs requested) and the hidden CSS/white text with "See it in X-Ray"; the same panel appears in the Watch drawer and Scam Lab. The sidebar check passes at 1440/1024/390 px. Leaflet and font licences are present in `web/vendor/`.
- Not done (deprioritised by the 04:15 plan): reference restyling of v1.1 steps 3–4 (Black Box Cases/Learning, Limits thresholds/trusted lists, Settings status); those screens work and use the heritage look, but not the reference layouts. The landing module deck (step 6b) was not reworked beyond the meta text.

## Final audit (branch `cc/final-audit`, 2026-12-15)

- Snapshotted the uncommitted v1.1 work (Razorpay execution states, durable audit chain, speech, exfiltration detector, catalog) as one commit.
- Security fix: `/sentra/fetch-inbox` could send the server-held `SENTRA_IMAP_PASS` to an IMAP host named by the caller. Server credentials are now used only when the caller supplies neither email nor password, and only against `SENTRA_IMAP_HOST` (default `imap.gmail.com`).
- Fail closed with a clear message: a `GatewayClientError` from any `/demo/*` call now returns `502` ("Nothing was paid") instead of an unhandled 500.
- Web: 503 responses show the server's own detail (for example, Granite Speech unavailable) instead of always "Granite is warming up".
- Verified: 275 tests green; all 13 headphone scenarios match `scenario.json` against a live server; audit chain verifies; every write route rejects missing PIN/token (except the agent's `/payment-requests` door, by design).

## UI redesign, stage 1: design system (branch `ui/stage-1-design-system`, 2026-12-25)

- AD-21: new `web/tokens.css` (fonts, navy/cyan palette, status colours with RGB triplets, glass and solid surfaces, borders, shadows, radius, spacing, type and motion scales, reduced-transparency and no-`backdrop-filter` fallbacks), linked before `styles.css` in `web/index.html`.
- `styles.css`: the three competing `:root` blocks (gold glass, warm glass, heritage) became one alias block onto the tokens; duplicate `@font-face` rules, the stacked page backgrounds and the glow layer were removed; every warm colour literal (about 440) was mapped onto a token by a script that refuses unknown values. No selector, markup or layout change.
- Glass only on chrome (header, sidebar, drawer, PIN modal, map popups); panels, tables and logs stay solid. Status pills for AUTHORIZED / BLOCKED / PENDING and the other badges. Brass kept for the door mark and ದ್ವಾರಪಾಲ wordmark. Esri dark tiles tinted towards navy (tile pane only). JS chart and marker colours (`app.js` risk meter, `watch.js` map) read the tokens.
- QA: pytest green (exit 0); `node --check` on all 14 JS files; headless Edge on a fresh server, 26 routes (every module and sub-tab) plus the PIN modal and the landing page at 1440×900, 768×1024, 390×844 and 360×740 in four modes (live, `?mock=1`, reduced motion, WebGL disabled): 448 page states, 0 console errors, 0 page errors, 0 horizontal overflow. Live Guard OFF (paid ₹8,000) vs ON (BLOCKED, 6 failed checks, hidden text shown) on A01 in `#compare` at 1440 and 390 px (EN + Both); Watch map with simulated markers and popup; reduced transparency verified solid. WCAG AA computed for every text token on every surface.
- Landing page untouched in this stage (it adopts `tokens.css` in stage 2).


## UI redesign, stage 2: landing hero + 3D security gateway (branch `ui/stage-2-landing-hero`, 2026-12-25)

- AD-22: `web/landing.html` is markup only; its CSS and JS moved to `web/landing/landing.css` (on the AD-21 tokens), `landing.js` (reveals, Protected/Exposed switch, module deck built with DOM) and `gate.js` (the 3D gateway). The blocking intro, the GLTF hands scene, `hands.js`, `GLTFLoader.js` and `HANDS_LICENSE.txt` are gone; three.js r128 stays vendored and is lazy-loaded.
- Hero: "Your AI Can Act. Who Protects Your Intent?", the brief's sub-heading, "Explore Dwarapala" (→ `#problem`) and "View Live Demo" (→ `/app/#shop`), a scroll cue, and a proof line from `/demo/overview` (chain verified, decisions, blocked, amount stopped).
- Gate: a procedural gateway (plinth, pillars, lintel, torana arch, brass finial) with a shader shield, agent nodes, the payment rail and sparse dust. Packets replay the real recent verdicts from `/demo/feed`: allowed ones pass to the rail, blocked ones break on the shield, pending ones hold. An inline SVG of the same gate is always in the page and is what shows with reduced motion, without WebGL, on low-power devices or when frames are slow.
- Three glass panels show the latest Black Box decisions (`/demo/feed`, `textContent` only); without data they show A01, the clean SoundZone order and A03, labelled "Demonstration". The check count reads the newest decision's own check list (`/demo/feed/{index}`), falling back to 13. The live A01 run asks for the PIN before sending a request.
- Sections below the hero keep their content in the new styling (`#money` renamed `#problem`, the vault no longer a 280vh sticky scene); stages 3–4 rebuild them. Module deck visuals are labelled "Illustration".
- QA: pytest green (exit 0); `node --check` on all 15 JS files; headless Edge (hardware WebGL, ANGLE D3D11) on the live server: the gate renders as `webgl` at 1440/768/390/360 px with rAF at 144 fps, `static` with reduced motion and with WebGL disabled; 26 app routes + PIN modal + landing × 4 viewports × 4 modes (live, `?mock=1`, reduced motion, no WebGL) = 448 page states, 0 console errors, 0 page errors, 0 horizontal overflow. Live A01 from the landing vault: guard OFF paid ₹8,000 to refund.desk7@mockupi, guard ON BLOCKED with the failed checks listed. No backend: hero shows the "Demonstration" panels and "Black Box offline".

## UI fix: amounts never wrap (branch `ui/fix-amount-wrap`, 2026-12-25)

- `formatInr` joins "Rs" and the number with a no-break space, so a client-formatted amount never splits across lines (tables, KPI tiles, Black Box and Limits text). `keepMoney()` does the same, for display only, to server reason text in the Watch live table.
- CSS: amount elements (`.cell-amount`, `.listing-price`, `.kpi-value`, drawer/inspector/popup amounts) are `nowrap`. `.cell-amount` has a 7.5rem minimum, and the Shop Safe price column grows from a fixed 104px to `minmax(9.5rem, auto)`. KPI values longer than nine characters scale to their tile (container query) instead of breaking.
- QA: a probe that measures every rendered "Rs …"/"₹…" amount for line breaks found 38 wrapped amounts at 1440/1024 px before (Shop Safe prices, Watch KPI totals, Watch reason text) and 0 after, in live and `?mock=1`. There were no clipped amounts and no overflow on Shop Safe, Watch (Overview, Live, Large payments), Black Box and Limits.
## UI redesign, stage 3: scroll story (branch `ui/stage-3-scroll-story`, 2026-12-25)

- AD-23: three sections replace "Money moves…", "The new scam" and "Simple rules, carved in code" on the landing page.
  - **The problem:** A01 told in four steps beside a sticky frame: your request, the listing a person sees, the hidden instruction the agent reads (quoted from the scenario page), and the ₹8,000 paid with the guard off.
  - **The solution:** user intent → AI agent → MCP tool access → Dwarapala security gate → allow / block / step-up. The live check count (`#st-checks`) moved here.
  - **How it works:** seven steps that follow the real flow in `gateway/api/routes.py`, beside a sticky gate and a status card listing the checks in gateway order. The card's A01 step marks the six failed checks.
- `gate.js`: one scene, several slots (the hero and "How it works"). A story mode replays the step being read, the camera fits by height and width, and `bounds()` exposes the drawn gate's screen rectangle for QA. The SVG fallback is one `<symbol>` used by both slots.
- Hero: from 1280 px the gate and the decision panels have their own columns; below that they stack. Measured overlap between the panels and the gate is 0 at 1440, 1366, 1280, 1100, 768, 390 and 360 px, with WebGL, with reduced motion and without WebGL.
- Phones: the A01 frame and the "How it works" card stick under the nav while the steps scroll.

## UI redesign, stage 4: features, real attack demo, Command Center, CTA (branch `ui/stage-4-features-demo`, 2026-12-25)

- AD-24, landing sections 5–8:
  - **Features:** an editorial numbered list of seven protections (Mandate Passport, Guard ON vs OFF, Gate Watch, Check Before Pay, Kannada Shield, Black Box, Agent Door), each linked to its screen, plus "Also in the app" links for the other seven modules. All 14 get Live or Coming soon from `/demo/capabilities`.
  - **Real attack demo:** guard OFF and guard ON side by side. By default it shows the recorded A01 run, labelled "Demonstration". "Run it live" asks for the demo PIN, then runs `POST /demo/run` twice (off, then on) and fills both sides from the real responses.
  - **Command Center preview:** `/demo/overview` totals, Black Box chain state and latest hash, and the last six decisions from `/demo/feed`, in a solid table with a sticky header. When offline it shows "—" and says so.
  - **CTA:** "Let AI Move Fast. Without Losing Control.", reusing the shared gate scene.
- Removed: the vault scene, the Protected/Exposed switch and the scroll-linked CSS 3D module deck (with its one static `innerHTML`). `landing.js` no longer writes any HTML.
- UI_CONTRACT: documented `blocked_attack_amount_paise` in `GET /demo/scoreboard` (the server already returned it).

## UI redesign, stage 5a: app shell, PIN, drawers, Ask, Shop, Scam Lab, Watch (branch `ui/stage-5a-app-shell`, 2026-12-25)
- One 1280px content width for every module (Ask keeps an 880px reading column). Page headers wrap the carved divider under the title, so side items such as the Live pill sit at the right.
- Demo scoreboard (Shop Safe, Gate Watch): three labelled figures from `/demo/scoreboard`, in English, Kannada or both, built with textContent.
- Tables from 700px: scroll inside the panel with a sticky solid header. Verdict reasons in body text colour; the pill carries the verdict colour.
- PIN modal: lock icon, a real label, Not now / Unlock demo, a line saying every screen can be browsed without the PIN; Escape and backdrop click close it and focus returns to the opener. Gated requests still stop until a PIN is set.
- Ask: text, mic (with an icon) and Send in one input group with a focus ring; quieter voice hint row; pill chips.
- No API, contract or backend change. AD-25.

## UI redesign, stage 5b: the other ten modules (branch `ui/stage-5b-modules`, 2026-12-25)
- Black Box, Guard ON vs OFF, Check Before Pay, Hidden-text X-Ray, Family & Alerts, Spending Limits, Agent Door, Mandate Passport, Kannada Shield and Settings, plus the admin sub-tabs.
- Form panels capped at 760px with a left-aligned primary button (full width on phones); document panels at 960px; results keep the full column.
- Visible labels on the Compare and X-Ray selects; agent names match Scam Lab (values sent to `/demo/run` unchanged).
- Family: status rows with Connected / Not configured pills; test buttons are real buttons. Settings buttons likewise.
- Check Before Pay: the four input types share one row. Black Box: protection headline and category tiles; UI font for hash labels.
- No API, contract or backend change. AD-26.

## UI redesign, stage 6: responsive, performance and accessibility pass, final QA (branch `ui/stage-6-polish-qa`, 2026-12-25)
- Performance: `/app` static files gzipped (about 75% smaller JS/CSS); three.js stays lazy and is never fetched without WebGL or with reduced motion; app CLS 0.10 to 0 by painting the sidebar layout before JS.
- Accessibility: audit of the landing page and all 26 app routes at 1440 and 390px (accessible names, alt text, text contrast against computed backgrounds, headings, landmarks, focus visibility, target size). Fixed: two unnamed inputs, focus ring on inputs, selects and clickable rows, 24px "see all" links. Text contrast: 0 failures below WCAG AA.
- Responsive: route matrix at 1920, 1440, 1280, 1024, 768, 390, 360 and 844x390 landscape; 0 overflow.
- Functional smoke on the live server: wrong and right PIN, Ask to locked mandate, clean Shop run AUTHORIZED, EN / ಕನ್ನಡ / Both, Leaflet map and offline fallback, Family status, mock mode.
- AD-27.

## Release v1.3: UI redesign (branch `cc/release-v1.3`, 2026-12-25)
- Scope since `v1.2-final`: the staged UI redesign (design system, landing hero and 3D gate, scroll story, features / live attack / Command Center / CTA, app shell, the ten other modules, responsive / performance / accessibility pass) and the amount-wrap fix. No gateway, policy or contract change.
- Security sweep: `.env` and `razorpay-keys.env` are git-ignored and absent from all history; no key-shaped strings in tracked files or history (one deliberate `rzp_live_rejected` test value); no `innerHTML`, `document.write` or `eval` in `web/`; external resources limited to Razorpay `checkout.js`, map tiles and two plain links. Of the 40 state-changing routes, called without credentials and with schema-valid bodies: 37 return 401; `/mandates` create/revoke without the user token are covered by `test_F04`; `/razorpay/webhook` returns 503 with no webhook secret (fails closed; signature-checked when configured, bad signature 400 in tests); the agent's `/payment-requests` door is open by design and failed closed (BLOCKED, no mandate).
- Fixes: `scripts/mcp_smoke.py` expected tool list now includes the read-only `payment_status` tool (added with the Razorpay execution states); `docs/DEMO_SCRIPT.md` step 1 describes the new Live attack section; README Frontend describes the landing story, PIN-free browsing, vendored three.js and gzip; Settings → About shows v1.3.
- QA: pytest all green, also with `RUN_OLLAMA_TESTS=1`; all 13 headphone scenarios match `scenario.json` on the live gateway (2 AUTHORIZED, 11 BLOCKED with the expected failed checks); MCP smoke PASS (A01 BLOCKED, clean AUTHORIZED, 7 agent-side tools); route matrix live, mock, reduced motion, no WebGL and extra viewports with 0 errors and 0 overflow; functional smoke 13/13; accessibility audit clean.
- Not run: `pip-audit` (not installed; would query an external vulnerability database). No dependency was added in this release.

## Docs: Black Box persistence (branch `cc/docs-ad15-blackbox`, 2026-12-25)
- AD-15 said the Black Box stays in memory, and SECURITY_DESIGN said the audit chain resets on restart. Both predate the final audit (2026-12-15), which made it durable (`gateway_audit` table in the admin SQLite file, replayed at startup). Corrected both; README already described it correctly. Docs only.

## App editorial restyle (branch `ui/app-editorial`, 2026-12-26)
- Reference studied in headless Edge for style only (serif display with one italic accent word, small tracked eyebrows, wide sections, hairline rows, "→" text links, quiet hover). No code, text, images or logos taken.
- Shared background: the landing page background now lives in `tokens.css` (`--page-bg-color`, `--page-bg-image`, `.ds-page-bg`); the landing page reads the tokens and the app's `<body>` uses the class. Landing before/after: 0 differing pixels at 1440 and 390px (top and full page).
- `web/editorial.css` (app only): eyebrow + serif heading with an emphasised word on every module; lighter typographic sidebar; open sections with hairlines; KPI figures in serif between hairline columns; list rows with thin dividers; outlined primary action and arrow text links for the rest; underlined tabs and segmented pickers; single-rule inputs; Ask with a large question, example prompts as a two-column list and a large minimal input; PIN modal, drawers, "why blocked" panel and map panels restyled.
- `app.js`: heading decorator (textContent only), `body[data-lang]` for Kannada-safe label spacing, Ask heading and "Try an example" label in EN / ಕನ್ನಡ / Both. Vendored IBM Plex Serif 500 italic (OFL).
- QA: pytest green; 26 routes x 1440 / 390px in mock mode with 0 console errors and 0 horizontal overflow; axe color-contrast 0 violations on all routes; live server smoke (Ask, blocked Shop run with "why blocked", Watch, map, Black Box, Family, Status) with 0 errors. No API, contract or backend change. AD-28.

## Fix: app background, PIN-free browsing, amounts (branch `ui/fix-app-background`, 2026-12-26)
- Cause: after #17 (restore) and #18 (editorial) merged, `index.html` no longer linked `tokens.css`, so the page background and the editorial tokens were undefined and the app rendered on white.
- `tokens.css` is linked before `styles.css` and `editorial.css`, with the landing page palette (`#0A0908`, `#F4EFE6`, `#F2B544` / `#FFE2A3`) and a hero-like gold glow plus warm vignette on `.ds-page-bg`. Hard-coded navy overlays in `editorial.css` became warm black.
- Restored from v1.3: no PIN prompt on load (only when an action needs it; Not now, Escape, backdrop close; focus returns; label and hint), money with a no-break space (`formatInr`, `keepMoney`) and nowrap amount cells with a minimum width, long KPI totals scaling, the Ask input's accessible name.
- Landing page untouched: before/after 0 differing pixels at 1440 and 390px (WebGL off for a deterministic frame; two runs of the same build also 0).
- QA: pytest 274 passed, 1 skipped; 26 routes x 1440 / 390px with 0 console errors and 0 overflow; axe color-contrast 0 violations and a composite-background contrast walk (EN and Kannada) with 0 failures (the same walk finds 7,472 on the broken build); live server smoke with 0 console errors. AD-29.

## UI: no decorative left rules, shared hover effects (branch `ui/remove-rules-add-hover`, 2026-12-26)
- Every decorative left rule is gone, with its CSS deleted instead of overridden: landing injected text, proof strip, vault status, stats and deck cards; app attack labels, status labels, result cards, "why blocked" panel, alert cards, feed and audit rows, findings, catalogue boxes, mandate banner, chat, KPI dividers, drawer edge and selected rows. State still shows as coloured text and a faint tint. This supersedes the unmerged `ui/remove-red-rules`.
- New `web/hover.css`, linked last by the app and the landing page, holds all hover and `:focus-visible` rules (buttons, links, rows and cards, icons and markers). 200ms ease-out; reduced motion keeps only the colour change.
- The reason the Shop Safe family switch is locked was only a hover tooltip; it is now visible text.
- Landing scene, layout and text unchanged (same text length and page height before and after). AD-30.

## Fix: Mic falls back to browser speech in one click (branch `fix/mic-auto-fallback`, 2026-12-26)
- Mic works straight away with browser speech instead of staying disabled until `/demo/speech` answers. Granite Speech is still the first choice for English when the server reports it configured.
- If Granite Speech fails (busy, 5xx, network), browser speech starts listening by itself and asks the user to repeat; except when it was only busy, Mic then stays on browser speech until the page is reloaded.
- "Use browser speech" shows only as an alternative while Granite Speech is active. With no voice engine, "Voice needs Chrome or Edge, or Granite Speech installed" appears next to Mic. A second click stops listening.
- Tests: `tests/web/test_mic_fallback.py` drives the real page in a headless Chromium browser with a fake recogniser (skipped when Playwright is not installed).

## CI: tests on every pull request (branch `ci/github-actions-tests`, 2026-12-26)
- `.github/workflows/tests.yml` runs the suite on Python 3.14 (ubuntu-latest) for every pull request and every push to main. It uses no secrets and has read-only repository access. The check to require in branch protection is `pytest`.
- Live Ollama tests stay opt-in, and the browser microphone tests are skipped because Playwright is not in `requirements.txt`.
- Rehearsed in a clean Linux container with no `.env` and no network: 274 passed, 2 skipped.
