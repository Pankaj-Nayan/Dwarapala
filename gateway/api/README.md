# gateway/api/: HTTP Layer

Planned: FastAPI routes for payment requests, strict request/response schemas (unknown fields rejected), normalization (amounts to integer paise), and orchestration of mandate, merchant validation, policy, audit and sandbox.

**Must not** contain authorization rules. Those belong in `policy/`.

> Status: placeholder (Phase 0). Implementation: Phase 3.
