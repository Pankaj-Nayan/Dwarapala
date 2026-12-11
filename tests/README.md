# tests/: Test Suite

| Folder | Scope |
|---|---|
| `unit/` | Components in isolation. Every policy rule has pass and fail cases. |
| `integration/` | Full request path: API → mandate → validation → policy → audit → sandbox |
| `adversarial/` | Threats T1–T12 and failure scenarios F1–F14 as executable tests |

Core security tests must **not** depend on a live LLM. They use a scripted agent. Runner: pytest (pending decision P12).

> Status: placeholder (Phase 0).
