# gateway/mandate/: User Payment Mandates

Planned: the mandate data model (payee, maximum amount, currency, method, purchase scope, expiry, payment count), gateway-owned storage, integrity verification, and lifecycle (active / expired / consumed / revoked).

The agent only ever holds a mandate **reference**. Mandate terms in agent requests are never trusted.

> Status: placeholder (Phase 0). Implementation: Phases 1–2. See [docs/SECURITY_DESIGN.md §4](../../docs/SECURITY_DESIGN.md).
