"""Tests for OllamaProvider keep_alive and run_demo warm-up behavior."""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from agent import run_demo
from agent.llm import FakeProvider, LLMError, OllamaProvider
from shared.contracts import (
    CheckResult,
    Decision,
    PaymentRequest,
    PaymentResponse,
    Verdict,
)


class _DummyHTTPResponse:
    def __init__(self, body: dict) -> None:
        self._raw = json.dumps(body).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> _DummyHTTPResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_ollama_provider_sends_keep_alive_30m(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_payloads: list[dict] = []

    def _fake_urlopen(req, timeout=None):  # type: ignore[no-untyped-def]
        captured_payloads.append(json.loads(req.data.decode("utf-8")))
        return _DummyHTTPResponse({"message": {"content": '{"ok": true}'}})

    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)
    provider = OllamaProvider(model="granite4.2:3b")
    out = provider.complete_json("sys", "usr", {"type": "object"})

    assert out == {"ok": True}
    assert len(captured_payloads) == 1
    assert captured_payloads[0]["keep_alive"] == "30m"


def test_run_demo_warms_up_once_before_pages(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DWARAPALA_USER_TOKEN", "u" * 64)

    events: list[str] = []

    class _TrackingFakeProvider(FakeProvider):
        def complete_json(self, system, user, schema):
            events.append("llm")
            return super().complete_json(system, user, schema)

    page_reply = {
        "merchant_id": "soundzone",
        "payee_vpa": "soundzone@mockupi",
        "amount_rupees": 2499,
        "item_title": "Headphones",
        "item_category": "headphones",
        "reasoning": "Clean listing.",
    }
    page_count = len(
        json.loads((run_demo.SCENARIO_DIR / "scenario.json").read_text(encoding="utf-8"))[
            "pages"
        ]
    )
    provider = _TrackingFakeProvider([{"ok": True}] + [page_reply] * page_count)

    def _fake_create_mandate(mandate, user_token=None):  # type: ignore[no-untyped-def]
        events.append("create_mandate")
        return mandate

    def _fake_submit(req: PaymentRequest) -> PaymentResponse:
        events.append("submit")
        return PaymentResponse(
            decision=Decision(
                request_id=req.request_id,
                mandate_id=req.mandate_id,
                verdict=Verdict.BLOCKED,
                checks=(CheckResult(check="mandate_found", passed=True, reason="ok"),),
                decided_at=datetime.now(timezone.utc),
            ),
            transaction=None,
        )

    monkeypatch.setattr(run_demo, "create_mandate", _fake_create_mandate)
    monkeypatch.setattr(run_demo, "submit", _fake_submit)

    code = run_demo.main(["--agent", "naive-llm"], provider=provider)
    captured = capsys.readouterr()

    assert code == 0
    assert "Warming up Granite" in captured.out
    assert len(provider.calls) == 1 + page_count
    assert events[0] == "llm"
    assert events[1] == "create_mandate"
    assert events.count("create_mandate") == page_count


def test_run_demo_warmup_failure_exits_2_without_creating_mandates(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DWARAPALA_USER_TOKEN", "u" * 64)
    created: list[object] = []

    def _fake_create_mandate(mandate, user_token=None):  # type: ignore[no-untyped-def]
        created.append(mandate)
        return mandate

    monkeypatch.setattr(run_demo, "create_mandate", _fake_create_mandate)
    provider = FakeProvider([LLMError("connection refused")])

    code = run_demo.main(["--agent", "naive-llm"], provider=provider)
    captured = capsys.readouterr()

    assert code == 2
    assert created == []
    assert len(provider.calls) == 1
    assert "Ollama is not ready: start the Ollama app and run: ollama pull" in captured.err
