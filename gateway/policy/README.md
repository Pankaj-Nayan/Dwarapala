# gateway/policy/: Deterministic Policy Engine

The core of Dwarapala's security guarantee.

Planned: pure functions `(mandate, request, merchant validation result, transaction state, time) → decision + reasons`. Default deny. Every rule is evaluated and every violation is reported.

**Must not:** perform I/O, call networks or AI, use randomness, or depend on FastAPI.

> Status: placeholder (Phase 0). Implementation: Phase 1. See [docs/SECURITY_DESIGN.md §5](../../docs/SECURITY_DESIGN.md).
