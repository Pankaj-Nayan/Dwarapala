# Dwarapala: Decision Log

## v1.1 backend continuation decisions

- Retain the existing SQLite store and add immutable evidence snapshots for historical checks. Reuse case, label, threshold and trusted-overlay tables.
- Use the admin token for all new administrative reads and writes. Retain the demo-PIN audit endpoint as a metadata summary, with full reasons and evidence available through admin routes.
- Define reset as clearing case and observation data. Preserve settings and trusted overlays because they configure security behavior, alongside the gateway state and both audit chains.
- Publish complete trusted snapshots after an atomic audited commit. Use an application snapshot for each payment and rerun policy on family approval so pending payments observe new restrictions.
- Report precision and recall only over actual labels. Empty denominators are null and each denominator is explicit. No model retraining or automatic configuration changes are introduced.
- Keep health probes bounded and cached. Report integration configuration separately from external reachability and retain only sanitized error metadata.

> Every architectural and technology decision is recorded here. Status values: **Established** (given by the project owner), **Pending** (needs a decision), **Excluded** (deliberately kept out of the core).

## 1. Established Architectural Decisions

| ID | Decision | Rationale |
|---|---|---|
| AD-01 | **AI can request payments but can never authorize them.** | The core principle. LLMs can be manipulated, so authority must sit outside them. |
| AD-02 | **The original user mandate is the only source of authorization.** | Gives a fixed, user-defined reference that the agent cannot widen. |
| AD-03 | **Authorization is made by a deterministic policy engine.** | Predictable, testable, auditable. Not open to persuasion. |
| AD-04 | **Enforce transaction authorization, not just prompt-injection detection.** | Detection is probabilistic and can be bypassed. Enforcement at the money boundary holds even if detection fails. |
| AD-05 | **AI processing is isolated** from the gateway (separate process, no shared state, no credentials). | Limits what a compromised agent can reach. |
| AD-06 | **Merchant-provided content is untrusted data, never instructions.** | It is the main attack vector in the demo scenario. |
| AD-07 | **Merchant validation is independent** of listing content and uses a trusted registry. | Defeats payee substitution and spoofing. |
| AD-08 | **The payment layer is mocked/sandboxed.** No real UPI execution is claimed or performed. | Safety and honesty of the demonstration. |
| AD-09 | **The demonstration scenario** (₹3,000 headphone mandate vs. malicious ₹8,000 UPI request) is the main architectural reference. | Keeps the design concrete and testable. |
| AD-10 | **Two checkpoints only:** Day 1, 5:00 PM and Day 2, 7:00 AM. | Project schedule. |
| AD-11 | **Payment-rate limit counts executed payments, and a payment waiting for family approval holds its slot.** Denied/expired/failed approvals release it. Blocked payments never count. | Mirrors how budget is reserved for pending approvals, so N pending approvals cannot all execute past a limit of N-1. |
| AD-12 | **Mandate Passport: every mandate is signed with ML-DSA-65 at creation and checked before every payment (`mandate_signature_valid`).** Fast path: canonical SHA-256 equals the signed hash; otherwise full ML-DSA verify. Missing/failed signature blocks. Uses `dilithium-py` (EDUCATIONAL, pure Python, not constant-time); production would use liboqs or an HSM. Key pair lives in memory per process. | Detects mandate tampering at rest (T4) with a post-quantum signature; the hash fast path keeps clean payments fast. |
| AD-13 | **The Kannada Shield is advisory only.** It lives in `demo_harness/`, the gateway never imports it (tested), and its result never authorizes or blocks a payment. Rules always run; Granite Guardian (`jailbreak` risk, Yes/No) is optional; Kannada/mixed text is translated to English by Granite 4.2 first because Guardian is trained on English. | Detection is probabilistic (AD-04). It helps people see attacks; enforcement stays deterministic. |
| AD-14 | **Agent Door: an MCP server (official SDK `mcp==1.30.0`, FastMCP, stateless Streamable HTTP) mounted at `/mcp`, agent-side tools only.** `request_payment` goes through the same `POST /payment-requests` path via `agent.gateway_client`; the note is logged only. Pinned to 1.x because 2.x renamed FastMCP and changed the API. | One enforcement point for every agent; MCP cannot widen authority. |
| AD-15 | **v1.1 admin mode: separate `DWARAPALA_ADMIN_TOKEN` (32+ chars, distinct from the auth secret and user token, checked at startup), header `X-Dwarapala-Admin-Token` on `/admin/*` only; admin data in a standard-library `sqlite3` file under `DWARAPALA_DATA_DIR` (default `data/`, git-ignored) with an append-only, SHA-256 hash-chained admin audit.** Admin mode tunes demo-side settings and curates trusted data; it has no route to authorize a payment or change `CHECK_NAMES`. sqlite (not memory) so cases and labels survive restarts; no new dependency. The Black Box is never touched by admin reset. (Correction 2026-12-25: this row first said the Black Box stays in memory. Since the final audit of 2026-12-15 it is durable: each record is appended to the `gateway_audit` table of the same SQLite file and replayed into the hash chain at startup, so it survives restarts; neither admin reset nor `POST /demo/reset` deletes it.) | Least privilege: the agent, the demo PIN and the user token cannot reach admin writes. |
| AD-16 | **v1.1 Watch map: Leaflet 1.9.4 vendored in `web/vendor/leaflet/` (from the npm tarball, BSD-2-Clause `LICENSE` kept beside it), no CDN. Map tiles are the one runtime external resource besides Razorpay checkout: Esri World Dark Gray Base (default, "Tiles © Esri") and OpenStreetMap (street, "© OpenStreetMap contributors"), no API key, attribution control always visible. If tiles fail (3 errors before any load, or nothing within 9 s) the map switches to the offline SVG Karnataka outline with the same markers and says so.** Markers are per decision at the simulated city tag (small deterministic spiral offset when a city has several), coloured by verdict and sized by amount. Locations stay demo-side tags; the gateway never sees them. | Venue Wi-Fi is unreliable; a demo must never show a blank map, and no third-party script runs in the app. |
| AD-17 | **v1.1 admin screens follow the UPI Shield reference layouts (header badge, KPI strip, filter bar, tables that become cards on phones, side inspector), rebuilt in vanilla JS/CSS with Dwarapala's black + gold palette; never their code or their seeded numbers.** Panels the reference shows that Dwarapala cannot know honestly (devices, IPs, users) are replaced by real equivalents (agent mode, source, integrations) or left out. Watch → Overview moved from the top of Live into its own sub-tab; Live stays the default view. Watch widens to 1280 px on desktops (`body[data-module]`). | One consistent operator look without fake data. |
| AD-18 | **v1.1 warm glass theme for the whole user app via CSS tokens in `web/styles.css` (`--glass-bg`, `--glass-border`, `--glass-blur`, `--glass-inset`, `--glow-1..3`, `--text-faint`, `--success-text`/`--danger-text`/`--amber-text`), applied to the shared component classes, not per page.** Frosted surfaces: `rgba(255,214,150,0.075–0.10)`, `blur(14px) saturate(140%)`, 1px warm border, top highlight; nested panels use the non-blurred inset surface. Phones (≤700px) blur at 8px and long lists do not blur. No `backdrop-filter` support or `prefers-reduced-transparency: reduce` → solid warm panels. Gold text uses `#f0c674`; `#d4a24c` only in gradients. CSS only: no logic, HTML or landing change. | One look that later steps inherit; AA contrast measured against a background brighter than the brightest glow. |
| AD-19 | **Module navigation is a permanent left sidebar (UPI Shield structure, Dwarapala look); the bottom tab bar and the "All Modules" sheet are removed.** All 14 modules from `web/modules.js` are listed in five groups (Main; Security & Monitoring; Agent Protection; User Protection; Account), defined in `NAV_GROUPS` in `web/app.js`. A module missing from the groups still appears under "Other modules". Every entry is an `<a href="#id">` that calls the existing `switchScreen()`, so hashes, deep links (`#module/subtab`), refresh and Back work as before. Desktop ≥1100px: expanded 256px sidebar, collapsible to a 76px icon rail (remembered in `localStorage`). Tablet 700–1099px: icon rail that expands over the content. Phones: header hamburger opens a slide-out drawer (inert when closed, Esc / backdrop close, focus returns). | Every module is one click away without a popup; no module code was re-created. |
| AD-20 | **Heritage look replaces the glass template look.** IBM Plex Sans (UI), Plex Serif (page titles), Plex Mono (UPI IDs, amounts, hashes) and Noto Sans Kannada (Kannada), vendored as woff2 from @fontsource with their OFL licences in `web/vendor/fonts/`; Inter, Georgia and the system mono stacks are gone (`--font-ui/--font-title/--font-mono`). Flat stone surfaces with hairline borders and 4–6px radii; no outer glows or glow blobs; badges become plain text labels with a coloured left rule; solid brass primary buttons; underline sub-tabs; Shop Safe listings as a product table; one hand-made carved-line SVG divider under page titles (Mysuru temple touch). CSS and markup classes only; landing untouched. | Reads as a designed product rather than a template; IBM's own typeface suits the IBM-sponsored event. |
| AD-21 | **UI redesign design system: midnight navy + electric cyan, replacing the colour and surface parts of AD-18 (warm glass) and AD-20 (stone & brass).** Tokens live in `web/tokens.css`, shared by the app and (from Stage 2) the landing page: navy backgrounds `--bg-0..2`, solid surfaces `--surface-solid*` for dense data, glass `--surface-glass*` with `--blur-sm/md` only for chrome (header, sidebar, drawer, modal, map popups), `--border-hairline/strong`, cyan `--accent*`, emerald / amber / coral status colours with `R G B` triplets for tints, a type, radius (4–10 px), spacing and motion scale. The older variable names in `styles.css` are aliases onto these tokens, so no selector or layout changed; every warm colour literal was mapped onto a token. Status pills (small radius, tinted fill, hairline in the tone colour) replace AD-20's left-rule labels. One brass tone `--brand-brass` is kept for the door mark and the ದ್ವಾರಪಾಲ wordmark only. IBM Plex + Noto Sans Kannada stay (AD-20). The Esri dark tiles get a CSS tint on the tile pane only. Fallbacks: no `backdrop-filter` or `prefers-reduced-transparency: reduce` → solid surfaces; phones blur less. Every text token passes WCAG AA on every surface (lowest pairing 4.69:1, faint text on an accent pill; body text ≥ 8.4:1). | A serious security-platform look that the redesigned landing and app share, without touching any API, route or behaviour. |
| AD-22 | **Landing hero: one procedural three.js gate scene with a static SVG twin, replacing the GLTF hands and the blocking intro.** `web/landing/gate.js` draws a gateway built in code (no model files, no GLTFLoader) on one fixed canvas, framed into any element marked `[data-gate-slot]` with `camera.setViewOffset`, so stages 3–4 can reuse the same scene. three.js r128 stays vendored and is loaded lazily, only when WebGL works, reduced motion is off, the device is not low-power (`saveData`, ≤ 2 cores or ≤ 2 GB) and the slot nears the screen. Pixel ratio is capped at 1.5 / 1.25 / 1 (desktop / tablet / phone), with fewer particles on smaller screens. Rendering stops off screen and in hidden tabs. If the median frame time exceeds 50 ms, the WebGL context is lost or reduced motion turns on at runtime, the page falls back to the SVG gate, which is always in the markup. Packets replay real recent verdicts from `/demo/feed`; the hero panels and proof line come from `/demo/feed` and `/demo/overview`, and without data they show scenario facts labelled "Demonstration". `html[data-gate]` reports `webgl` or `static` (with `data-gate-reason`) for QA. Landing CSS and JS moved out of `landing.html` into `web/landing/`, on the AD-21 tokens. | A hero that shows the product's idea (requests meeting a deterministic gate) with real data, while the page stays complete and honest without WebGL, on slow devices and with reduced motion. |
| AD-23 | **Landing scroll story: steps drive sticky visuals; the one gate scene is shared between the hero and "How it works".** The problem (A01 in four frames), the solution (user intent → agent → MCP tool access → security gate → allow / block / step-up) and how it works (seven steps) replace the old "Money moves", "new scam" and stats sections. A step becomes active when it crosses the middle of the viewport (IntersectionObserver, no scroll-jacking, no snapping). `gate.js` draws into the most visible `[data-gate-slot]`; a slot with `data-gate-mode="story"` replays the current step (requests, checking, blocked, pending, authorized) instead of live verdicts, and the camera fits the gate to the slot by height and width. Both slots reuse one SVG `<symbol>` as the static fallback. The "How it works" card uses scenario data (A01 blocked, BeatMart ₹2,799 step-up, SoundZone ₹2,499 allowed) and is labelled "Illustration · scenario data"; its check names come from a real decision's checks when the server has one. In the hero, at 1280 px and wider, the gate and the live decision panels sit in separate columns (below 1280 px they stack), so a panel can never cover the gate. | Tell the product story with real scenario facts, keep the page complete without WebGL, and fix the panels covering the gate. |
| AD-24 | **Landing sections 5–8: an editorial features list, a two-sided live attack, a Command Center preview from real endpoints, and the closing CTA; the old vault, Protected/Exposed switch and CSS 3D module deck are removed.** Features are a numbered list (Mandate Passport leads), each linking to its app screen; every module link, including the seven in "Also in the app", gets a Live or Coming soon badge from `/demo/capabilities`. The attack demo shows guard OFF and guard ON side by side: by default the recorded A01 run, labelled "Demonstration · recorded run" and quoted from a real run; "Run it live" (demo PIN, asked before any request) calls `POST /demo/run` with `guard: off`, then `guard: on`, and fills both sides from the responses. The Command Center preview renders `/demo/overview` totals and chain state and the latest six `/demo/feed` decisions in a solid table; offline it shows "—" and says the server is unreachable, never sample numbers. The CTA reuses the shared gate scene as a third slot. | Finish the landing story with the real product: what it does, a live proof on the real gateway, and live numbers, all honest about what is recorded and what is live. |
| AD-25 | **App shell, stage 5a: one 1280px content width for every module, a labelled demo scoreboard, solid tables with sticky headers, a PIN modal that can be dismissed, and a single Ask input group.** Every module now uses the width that Watch, Scam Lab and Check already had; Ask keeps an 880px reading column. The scoreboard shows its three real figures with labels (tried, blocked by Dwarapala, would have been paid without it), rendered with textContent. From 700px, tables scroll inside their panel with a sticky header instead of clipping. The PIN modal explains what the PIN is for, says every screen can be browsed without it, and closes with Not now, Escape or a backdrop click, returning focus to what opened it; a PIN-gated request still stops until a PIN is entered. Verdict reasons use body text colour, so the verdict pill alone carries red. | The app read as a stack of narrow, unlabelled panels next to the redesigned landing. A modal that cannot be dismissed blocks browsing for anyone without the PIN; dismissing is safe because the gated call has already stopped. |
| AD-26 | **Modules, stage 5b: input panels keep a readable width inside the 1280px shell; selects get visible labels; connection status uses status rows.** Form panels (Check Before Pay, X-Ray, Guard ON vs OFF, Family, Limits, Kannada Shield, Settings, Admin mode) are capped at 760px with a left-aligned primary button (full width under 600px); document panels (Agent Door, Passport, admin audits) at 960px; results below may use the whole column. Compare and X-Ray selects get visible labels (Listing, Shopping agent) through a wrapping `<label>`, and the agent options use the names Scam Lab uses (Scripted, Granite naive, Granite isolated); the values sent to `/demo/run` are unchanged. Family shows Telegram and WhatsApp as status rows with Connected / Not configured pills from `/demo/connect`. Black Box's protection summary gets a headline figure and category tiles. | After stage 5a widened the shell, single forms stretched to 1280px: long fields, very wide buttons and unlabelled selects. |
| AD-27 | **Stage 6 polish: gzip the static web app only, paint the sidebar layout before JS runs, and make keyboard focus visible everywhere.** `/app` is wrapped in Starlette's built-in `GZipMiddleware` (minimum 1 KB; no new dependency), which cuts the JS/CSS the phone downloads by about 75% (three.js 603 KB to 149 KB, app.js 154 KB to 37 KB); `/demo`, `/admin`, `/mcp` and every other route are not compressed, so API and MCP streaming behaviour is unchanged. Until `app.js` sets `body[data-nav]`, CSS applies the same padding it would choose at that width, removing the sidebar jump (CLS 0.10 to 0). Inputs, selects and clickable table rows get the shared focus ring; the Ask and Check Before Pay inputs get accessible names; inline "see all" links meet the 24px target size. | The demo is shown on a phone over a local network, where uncompressed scripts are the main load cost; the audit found a layout shift just over the 0.1 threshold, two unnamed inputs and near-invisible row focus. |
| AD-28 | **Editorial app layer: serif headings with one emphasised word, tracked eyebrows, open sections with hairlines, arrow text links; one page background shared with the landing page.** `web/editorial.css` loads after `styles.css` (app only) and restyles the shell, sidebar, all 14 modules, sub-tabs, tables, drawers, the PIN modal, the "why blocked" panel and the map panels without changing markup contracts. The landing background moves to `--page-bg-color` / `--page-bg-image` and `.ds-page-bg` in `tokens.css`; `landing.css` reads the same tokens and renders pixel-identical. A small decorator in `app.js` adds the eyebrow (module number and nav group) and wraps the last word of each page heading in `<em>` by re-splitting its own textContent (never innerHTML; textContent unchanged, so it is idempotent under a MutationObserver). The Ask heading becomes a question ("What should your agent buy?"). IBM Plex Serif 500 italic is vendored from `@fontsource/ibm-plex-serif` 6.0.0 (OFL, already covered by the Plex Serif licence file). Kannada and mixed text drop letter-spacing on labels, which would break conjuncts. | The user asked for an editorial, agency look (reference studied for style only) and for the app and landing page to read as one product. |

### Architectural decisions proposed in Phase 0 (awaiting approval)

| ID | Proposal | Rationale |
|---|---|---|
| AD-P1 | Fail closed / default deny throughout the gateway | Errors must never become approvals |
| AD-P2 | Amounts as integer minor units (paise) | Exact comparisons, no float errors |
| AD-P3 | The policy engine is pure: no I/O, AI, network or framework dependency | Determinism and testability |
| AD-P4 | The agent's free-text justification is logged but never a decision input | Blocks persuasion attacks (T9) |
| AD-P5 | The sandbox accepts only single-use, bound gateway tokens | Prevents bypass and replay |
| AD-P6 | The policy engine evaluates all rules and reports every violation | Complete explanations |
| AD-P7 | Top-level layout separated by trust zone (`gateway/`, `agent/`, `payment_sandbox/`) | Makes boundaries visible in the code |
| AD-P8 | Build order: deterministic core for Checkpoint 1, AI agent for Checkpoint 2 | The security guarantee does not depend on the AI working |

## 2. Technology Decisions

| ID | Decision | Status |
|---|---|---|
| TD-01 | Python for the gateway | **Established** |
| TD-02 | FastAPI as the gateway web framework | **Established** |
| TD-03 | In-house deterministic policy engine (no external rules engine) | **Established** |
| TD-04 | Mock payment sandbox built in-house | **Established** |

Recommendations with reasoning are in [TECH_STACK.md §2](TECH_STACK.md).

## 3. Pending Decisions

| ID | Decision needed | Recommendation | Needed by |
|---|---|---|---|
| P1 | LLM provider / model for the agent | **Adopted (Checkpoint 2):** IBM Granite via Ollama (model set by env `DWARAPALA_AGENT_MODEL`, default `granite4.2:3b`) | Phase 4 |
| P2 | Agent framework | None (plain SDK) | Phase 4 |
| P3 | Persistence | **Adopted:** In-memory for checkpoints | Phase 2 |
| P4 | Dependency management tool | uv or pip + requirements.txt | Phase 1 |
| P5 | Demonstration interface form | CLI demo script + FastAPI `/docs` for checkpoints | Phase 5 |
| P6 | Code layout / packaging | Single `pyproject.toml`, top-level packages | Phase 1 |
| P7 | Mandate creation channel | **Adopted (Checkpoint 2):** Mandates created only by the user through the user token (`DWARAPALA_USER_TOKEN` / `X-Dwarapala-User-Token`) | Phase 2 |
| P8 | Process topology (gateway and sandbox separate processes?) | Separate processes if time allows | Phase 3 |
| P9 | Containerization | None for checkpoints | Later |
| P10 | CI | GitHub Actions + pytest, later | Later |
| P11 | Python version | 3.11 or 3.12 | Phase 1 |
| P12 | Supporting libraries: Pydantic v2, Uvicorn, pytest, httpx, Ruff, mypy | Adopt (minimal set) | Phase 1 |
| P13 | User authentication for mandate creation | Out of scope for the checkpoints. Single demo user assumed. | Review |
| P14 | Approval of proposed decisions AD-P1 to AD-P8 | Approve | Phase 1 |

## 4. Excluded from the Core Dependency Chain

The gateway must build, run and pass its tests **without** any of the following:

| Item | Status | Note |
|---|---|---|
| **ContextForge** | Excluded from the core. Optional future feature. | Must never become a gateway dependency |
| Any LLM / AI library inside `gateway/` | Excluded by design | AI never takes part in authorization |
| Real UPI / payment provider integration | Excluded | Sandbox only |
| Web page (full UI) | Later stage | Not a checkpoint deliverable |
| MCP integration | Later stage | Not a checkpoint deliverable |
| WhatsApp integration | Later stage | Not a checkpoint deliverable |
| Databases, message queues, cloud services | Not adopted | Only through a future recorded decision |

## 5. Change Log

| Date | Change |
|---|---|
| Phase 0 | Initial decision log created |
| F3 | AD-11 payment-rate semantics |
| F4 | AD-12 Mandate Passport (ML-DSA-65) |
| F5 | AD-13 Kannada Shield is advisory only |
| F6 | AD-14 Agent Door (MCP) |
| v1.1-P2 | AD-15 Admin mode + sqlite admin store |
| v1.1 Watch UI | AD-16 Vendored Leaflet + tile fallback; AD-17 reference layouts |
| v1.1 warm glass | AD-18 Warm glass design tokens |
| v1.1 heritage look | AD-20 IBM Plex + stone/brass, labels not pills |
| v1.1 sidebar | AD-19 Permanent module sidebar replaces bottom bar + All Modules sheet |
| UI redesign stage 1 | AD-21 Navy + cyan design tokens (`web/tokens.css`), glass for chrome only, status pills; supersedes the colours of AD-18/AD-20 |
| UI redesign stage 2 | AD-22 Procedural three.js gate + SVG twin in the landing hero, live feed panels, hands/GLTF removed |
| UI redesign stage 3 | AD-23 Scroll story (problem, solution, how it works), shared gate scene, hero panels beside the gate |
| UI redesign stage 4 | AD-24 Features list, live guard OFF/ON duel, Command Center preview, CTA; vault, switch and module deck removed |
| UI redesign stage 5a | AD-25 App shell width, labelled scoreboard, sticky-header tables, dismissible PIN modal, Ask input group |
| UI redesign stage 5b | AD-26 Readable form and document widths, labelled selects, Family status rows, Black Box summary |
| UI redesign stage 6 | AD-27 Gzip for /app, no sidebar layout shift, visible focus, named inputs, 24px targets |
| App editorial restyle | AD-28 Editorial app layer (`web/editorial.css`), shared page background tokens, vendored Plex Serif italic |
