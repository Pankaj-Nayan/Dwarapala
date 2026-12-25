# Dwarapala: Technology Stack

> Status: v1.0 as built. Decision log: [DECISIONS.md](DECISIONS.md). The original Phase 0 recommendations were adopted; this page records what is actually used.

## 1. Runtime

| Area | Technology | Why |
|---|---|---|
| Language | **Python 3.11+** (developed and tested on 3.14) | One language for the gateway, agents and the demo |
| Web framework | **FastAPI** + **Uvicorn** | Typed APIs, automatic `/docs`, async lifespan for the Telegram poller and the MCP session manager |
| Schemas | **Pydantic v2**, `extra="forbid"` | Strict request validation; unknown fields are rejected |
| Money | integer **paise** (`int`) | Exact comparisons, no floating point |
| Tokens | **HMAC-SHA256** (standard library) | Single-use gateway-to-sandbox authorization bound to payee, amount, mandate and request |
| Audit | **SHA-256 hash chain** (standard library) | Agent Black Box, `GET /audit/verify` |
| Post-quantum signatures | **ML-DSA-65 (FIPS 204)** via `dilithium-py==1.5.1` | Mandate Passport. **Educational** pure-Python library; production would use liboqs or an HSM |
| Agent protocol | **MCP** official Python SDK `mcp==1.30.0` (FastMCP, stateless Streamable HTTP) | Agent Door at `/mcp`. Pinned to 1.x because 2.x renamed FastMCP |
| Tests | **pytest**, FastAPI `TestClient` (**httpx**) | 160 tests (1 live-Ollama test is opt-in with `RUN_OLLAMA_TESTS=1`) |

The gateway (`gateway/`) depends only on FastAPI, Pydantic, the standard library and `dilithium-py`. **No AI library is imported by `gateway/`.**

## 2. AI (outside the trust boundary)

| Model | Via | Used for |
|---|---|---|
| **IBM Granite 4.2 3B** (`granite4.2:3b`) | Ollama (local, HTTP `127.0.0.1:11434`) | Naive and isolated shopping agents, the Ask planner (English/Kannada/Kanglish), Kannada-to-English translation for the Shield |
| **IBM Granite Guardian 3 2B** (`granite3-guardian:2b`) | Ollama | Kannada Shield jailbreak-risk opinion (advisory only) |

Both are optional: without Ollama, the scripted agent, the rules planner and the rules-only Shield still work, and every gateway check is unaffected. Measured on the development laptop: a warm Guardian call took ~0.2 s, a Kannada Shield call (translate + guard) ~16 s, and the first cold call ~50 s.

## 3. Web

| Area | Technology |
|---|---|
| Phone app | Plain HTML/CSS/JavaScript (`web/`), no framework, no build step; module-driven via `/demo/capabilities`; `?mock=1` offline mode |
| Landing page | Three.js r128, vendored (`web/landing/vendor/`, MIT licence), lazy-loaded for the procedural gate scene (`web/landing/gate.js`) with a static SVG fallback; no CDN |
| Watch map | Leaflet 1.9.4, vendored (`web/vendor/leaflet/`, BSD-2-Clause licence); tiles from Esri World Dark Gray Base and OpenStreetMap (no key), offline SVG fallback |
| Fonts | IBM Plex Sans / Serif / Mono and Noto Sans Kannada, woff2 from @fontsource, vendored in `web/vendor/fonts/` with their SIL OFL 1.1 licences (no font CDN) |
| Only CDN | Razorpay `checkout.js` (test mode). Map tiles are images, not scripts (AD-16) |
| Phone access | `cloudflared tunnel --url http://127.0.0.1:8001` |

## 4. Optional integrations

| Integration | Technology | Needs |
|---|---|---|
| Family approval | Telegram Bot API (long polling, standard library HTTP) | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_GUARDIAN_CHAT_ID` |
| Checkout | Razorpay test mode | `RAZORPAY_KEY_ID` (`rzp_test_` only), `RAZORPAY_KEY_SECRET` |

## 5. Deliberately not used

| Technology | Why not |
|---|---|
| Any LLM library inside `gateway/` | The gateway must not depend on AI |
| Agent frameworks (LangChain etc.) | Hidden control flow; the agents are small |
| A database | In-memory state is enough to show the security property (see honest limits in [SECURITY_DESIGN.md](SECURITY_DESIGN.md)) |
| Real UPI / payment SDKs | Payments are simulated |
| WhatsApp, ContextForge | Stretch goals |
