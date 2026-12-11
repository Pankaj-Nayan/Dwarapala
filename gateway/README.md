# gateway/: Dwarapala Security Gateway (TRUSTED ZONE)

The FastAPI application that receives payment requests from the AI agent and decides **AUTHORIZED** or **BLOCKED** against the original user mandate.

| Submodule | Responsibility |
|---|---|
| `api/` | HTTP layer: strict schemas, normalization, orchestration |
| `mandate/` | User mandates: the only source of authority |
| `policy/` | Deterministic policy engine (pure logic) |
| `merchant_validation/` | Payee verification against the trusted registry |
| `audit/` | Decision records and explanations |

**Rules:** never import from `agent/`. No LLM/AI libraries. Fail closed.

> Status: placeholder (Phase 0). See [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md).
