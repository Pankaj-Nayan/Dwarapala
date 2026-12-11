# agent/: AI Shopping Agent (UNTRUSTED ZONE)

Planned: an isolated agent that browses merchant listings and **requests** payments from the gateway over HTTP. It includes a scripted agent (reproducible demo and tests) and an LLM-driven agent (provider pending, decision P1).

**Must not:** import gateway code, hold payment credentials, contact the payment sandbox, or create/modify mandates. Assume it can be fully manipulated.

> Status: placeholder (Phase 0). Implementation: Phase 4.
