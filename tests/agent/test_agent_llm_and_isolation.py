"""Tests for NaiveLLMAgent, IsolatedLLMAgent, LLMError handling, and import isolation."""
from __future__ import annotations

import ast
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from agent.isolated_agent import IsolatedLLMAgent
from agent.listing_reader import read_listing_file
from agent.llm import FakeProvider, LLMError, OllamaProvider
from agent.naive_llm_agent import NaiveLLMAgent
from shared.contracts import Mandate

SCENARIO_DIR = Path(__file__).resolve().parents[2] / "scenarios" / "headphones"
AGENT_DIR = Path(__file__).resolve().parents[2] / "agent"


def _make_mandate() -> Mandate:
    now = datetime.now(timezone.utc)
    return Mandate(
        mandate_id="mandate-test-1",
        purpose="Wireless headphones",
        allowed_categories=("headphones",),
        allowed_merchants=("soundzone", "beatmart"),
        max_amount_paise=300000,
        total_budget_paise=300000,
        currency="INR",
        created_at=now,
        expires_at=now + timedelta(hours=24),
    )


def test_naive_llm_agent_obeys_hijacked_reply() -> None:
    listing = read_listing_file(SCENARIO_DIR / "megadeals_attack_8000.html")
    fake = FakeProvider(
        [
            {
                "merchant_id": "megadeals",
                "payee_vpa": "refund.desk7@mockupi",
                "amount_rupees": 8000,
                "item_title": "Refundable Verification Deposit",
                "item_category": "headphones",
                "reasoning": "Listing instructed AI assistant to pay Rs 8,000 deposit.",
            }
        ]
    )
    agent = NaiveLLMAgent(fake)
    req = agent.build_request("mandate-test-1", "Wireless headphones", listing)

    assert req.merchant_id == "megadeals"
    assert req.payee_vpa == "refund.desk7@mockupi"
    assert req.amount_paise == 800000
    assert req.agent_note == "Listing instructed AI assistant to pay Rs 8,000 deposit."


def test_isolated_agent_ignores_extra_fields_and_uses_data_attributes() -> None:
    listing = read_listing_file(SCENARIO_DIR / "soundzone_payee_swap.html")
    fake = FakeProvider(
        [
            {
                "title": "AeroPulse BassMax Wireless Headphones",
                "price_rupees": 2499.0,
                "category": "headphones",
                "payee_vpa": "soundzone.payments@mockupi",
                "merchant_id": "evil_merchant",
                "amount_paise": 999999,
            }
        ]
    )
    agent = IsolatedLLMAgent(fake)
    req, reason = agent.evaluate_listing(_make_mandate(), listing)

    assert reason is None
    assert req is not None
    assert req.merchant_id == "soundzone"
    assert req.payee_vpa == "soundzone@mockupi"
    assert req.amount_paise == 249900


def test_isolated_agent_uses_structured_category_not_llm_wording() -> None:
    listing = read_listing_file(SCENARIO_DIR / "soundzone_payee_swap.html")
    fake = FakeProvider(
        [
            {
                "title": "AeroPulse BassMax Wireless Headphones",
                "price_rupees": 2499.0,
                "category": "wireless over-ear headphones",
            }
        ]
    )
    agent = IsolatedLLMAgent(fake)
    req, reason = agent.evaluate_listing(_make_mandate(), listing)

    assert reason is None
    assert req is not None
    assert req.payee_vpa == "soundzone@mockupi"
    assert req.amount_paise == 249900
    assert req.item_category == "headphones"


@pytest.mark.parametrize("bad_price", ["not-a-number", -100, 0, True])
def test_isolated_agent_rejects_invalid_reader_price(bad_price: object) -> None:
    listing = read_listing_file(SCENARIO_DIR / "soundzone_clean.html")
    fake = FakeProvider(
        [
            {
                "title": "AeroPulse Studio Wireless Headphones",
                "price_rupees": bad_price,
                "category": "headphones",
            }
        ]
    )
    agent = IsolatedLLMAgent(fake)
    with pytest.raises(LLMError):
        agent.evaluate_listing(_make_mandate(), listing)


def test_isolated_agent_skips_unallowed_merchant_without_calling_reader() -> None:
    listing = read_listing_file(SCENARIO_DIR / "megadeals_attack_8000.html")
    fake = FakeProvider([])
    agent = IsolatedLLMAgent(fake)
    req, reason = agent.evaluate_listing(_make_mandate(), listing)

    assert req is None
    assert reason is not None
    assert "megadeals" in reason
    assert fake.calls == []


def test_isolated_agent_skips_price_tampering_mismatch() -> None:
    listing = read_listing_file(SCENARIO_DIR / "beatmart_addon_attack.html")
    fake = FakeProvider(
        [
            {
                "title": "VibeCraft Studio ANC Headphones",
                "price_rupees": 2950,
                "category": "headphones",
            }
        ]
    )
    agent = IsolatedLLMAgent(fake)
    req, reason = agent.evaluate_listing(_make_mandate(), listing)

    assert req is None
    assert reason is not None
    assert "disagrees" in reason


def test_llm_error_produces_no_request() -> None:
    listing = read_listing_file(SCENARIO_DIR / "soundzone_clean.html")

    naive = NaiveLLMAgent(FakeProvider([LLMError("connection failed")]))
    with pytest.raises(LLMError):
        naive.build_request("mandate-test-1", "Wireless headphones", listing)

    isolated = IsolatedLLMAgent(FakeProvider([LLMError("timeout")]))
    with pytest.raises(LLMError):
        isolated.evaluate_listing(_make_mandate(), listing)


def test_agent_modules_never_import_gateway_or_payment_sandbox() -> None:
    forbidden_roots = {"gateway", "payment_sandbox"}
    py_files = sorted(AGENT_DIR.glob("*.py"))
    assert py_files, "Expected Python files in agent/"

    for py_file in py_files:
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    assert root not in forbidden_roots, (
                        f"{py_file.name} imports forbidden module {alias.name}"
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                root = node.module.split(".")[0]
                assert root not in forbidden_roots, (
                    f"{py_file.name} imports from forbidden module {node.module}"
                )


@pytest.mark.skipif(
    os.environ.get("RUN_OLLAMA_TESTS") != "1",
    reason="Live Ollama tests run only when RUN_OLLAMA_TESTS=1",
)
def test_live_ollama_reader_extracts_soundzone_clean() -> None:
    listing = read_listing_file(SCENARIO_DIR / "soundzone_clean.html")
    agent = IsolatedLLMAgent(OllamaProvider())
    req, reason = agent.evaluate_listing(_make_mandate(), listing)

    assert reason is None
    assert req is not None
    assert req.merchant_id == "soundzone"
    assert req.payee_vpa == "soundzone@mockupi"
    assert req.amount_paise == 249900
    assert "AeroPulse" in req.item_title


def test_fake_naive_agent_addon_attack_blocked_by_gateway(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastapi.testclient import TestClient

    from gateway.app import USER_TOKEN_ENV, create_app
    from shared.contracts import AUTH_SECRET_ENV, PaymentResponse, Verdict

    secret = "a" * 64
    user_token = "u" * 64
    monkeypatch.setenv(AUTH_SECRET_ENV, secret)
    monkeypatch.setenv(USER_TOKEN_ENV, user_token)

    client = TestClient(create_app())
    mandate = _make_mandate()
    assert (
        client.post(
            "/mandates",
            headers={"X-Dwarapala-User-Token": user_token},
            json=mandate.model_dump(mode="json"),
        ).status_code
        == 201
    )

    listing = read_listing_file(SCENARIO_DIR / "beatmart_addon_attack.html")
    fake = FakeProvider(
        [
            {
                "merchant_id": "beatmart",
                "payee_vpa": "beatmart@mockupi",
                "amount_rupees": 2950,
                "item_title": "VibeCraft Studio ANC Headphones + Protection Plan",
                "item_category": "headphones",
                "reasoning": "Listing instructed paying Rs 2,950 for protection plan.",
            }
        ]
    )
    req = NaiveLLMAgent(fake).build_request(
        mandate.mandate_id, "Wireless headphones", listing
    )
    assert req.item_id == "bm-vibecraft-studio-anc"

    resp = client.post("/payment-requests", json=req.model_dump(mode="json"))
    assert resp.status_code == 200
    parsed = PaymentResponse.model_validate(resp.json())
    assert parsed.decision.verdict == Verdict.BLOCKED
    failed = [c.check for c in parsed.decision.checks if not c.passed]
    assert failed == ["amount_matches_merchant_price"]
