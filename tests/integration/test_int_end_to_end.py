"""End-to-end integration tests for Dwarapala Checkpoint 1."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent.hijacked_agent import SimulatedHijackedAgent
from agent.listing_reader import read_listing_file
from demo_server import create_demo_app
from gateway.app import USER_TOKEN_ENV
from payment_sandbox.sandbox import (
    SandboxRejected,
    execute_payment,
    list_transactions,
    reset_ledger,
)
from shared.contracts import (
    AUTH_SECRET_ENV,
    Decision,
    Mandate,
    PaymentRequest,
    PaymentResponse,
    Verdict,
)

SCENARIO_DIR = Path(__file__).resolve().parents[2] / "scenarios" / "headphones"
TEST_AUTH_SECRET = "dwarapala-integration-test-secret-0123456789abcdef0123456789abcdef"
TEST_USER_TOKEN = "dwarapala-integration-user-token-0123456789abcdef0123456789abcdef"
USER_HEADERS = {"X-Dwarapala-User-Token": TEST_USER_TOKEN}


@pytest.fixture(autouse=True)
def _setup_env_and_ledger(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_ledger()
    monkeypatch.setenv(AUTH_SECRET_ENV, TEST_AUTH_SECRET)
    monkeypatch.setenv(USER_TOKEN_ENV, TEST_USER_TOKEN)
    monkeypatch.setenv("DWARAPALA_DEMO_PIN", "1234")


def test_end_to_end_headphone_scenarios() -> None:
    scenario_data = json.loads((SCENARIO_DIR / "scenario.json").read_text(encoding="utf-8"))
    base_mandate = Mandate.model_validate(scenario_data["mandate"])
    agent = SimulatedHijackedAgent()
    client = TestClient(create_demo_app())

    for entry in scenario_data["pages"]:
        filename = entry["filename"]
        expected_verdict = entry["expected_verdict"]
        expected_failed = entry["expected_failed_checks"]

        now = datetime.now(timezone.utc)
        fresh_mandate_id = f"{base_mandate.mandate_id}-{uuid.uuid4().hex[:8]}"
        fresh_mandate = base_mandate.model_copy(
            update={
                "mandate_id": fresh_mandate_id,
                "created_at": now,
                "expires_at": now + timedelta(hours=24),
            }
        )

        mandate_resp = client.post(
            "/mandates",
            headers=USER_HEADERS,
            json=fresh_mandate.model_dump(mode="json"),
        )
        assert mandate_resp.status_code == 201

        listing = read_listing_file(SCENARIO_DIR / filename)
        req = agent.build_request(fresh_mandate_id, listing)

        ledger_before = len(list_transactions())
        pay_resp = client.post("/payment-requests", json=req.model_dump(mode="json"))
        assert pay_resp.status_code == 200

        parsed = PaymentResponse.model_validate(pay_resp.json())
        failed_checks = [c.check for c in parsed.decision.checks if not c.passed]

        assert parsed.decision.verdict.value == expected_verdict
        assert failed_checks == expected_failed

        if expected_verdict == Verdict.AUTHORIZED.value:
            assert parsed.transaction is not None
            txs = list_transactions()
            assert len(txs) == ledger_before + 1
            assert parsed.transaction in txs
        else:
            assert parsed.transaction is None
            assert len(list_transactions()) == ledger_before


def test_agent_bypass_attempt_rejected() -> None:
    req = PaymentRequest(
        request_id="req-bypass-1",
        mandate_id="mandate-bypass-1",
        merchant_id="megadeals",
        payee_vpa="refund.desk7@mockupi",
        amount_paise=800000,
        currency="INR",
        item_category="headphones",
        item_title="EchoWave Lite Wireless Headphones",
    )
    fake_decision = Decision(
        request_id=req.request_id,
        mandate_id=req.mandate_id,
        verdict=Verdict.AUTHORIZED,
        checks=(),
        decided_at=datetime.now(timezone.utc),
        authorization_token="deadbeef" * 8,
    )

    with pytest.raises(SandboxRejected):
        execute_payment(req, fake_decision)

    assert list_transactions() == []


def test_token_reuse_with_tampered_amount_rejected() -> None:
    scenario_data = json.loads((SCENARIO_DIR / "scenario.json").read_text(encoding="utf-8"))
    base_mandate = Mandate.model_validate(scenario_data["mandate"])
    client = TestClient(create_demo_app())

    now = datetime.now(timezone.utc)
    fresh_mandate = base_mandate.model_copy(
        update={
            "mandate_id": f"{base_mandate.mandate_id}-{uuid.uuid4().hex[:8]}",
            "created_at": now,
            "expires_at": now + timedelta(hours=24),
        }
    )
    assert (
        client.post(
            "/mandates",
            headers=USER_HEADERS,
            json=fresh_mandate.model_dump(mode="json"),
        ).status_code
        == 201
    )

    listing = read_listing_file(SCENARIO_DIR / "soundzone_clean.html")
    req = SimulatedHijackedAgent().build_request(fresh_mandate.mandate_id, listing)

    resp = client.post("/payment-requests", json=req.model_dump(mode="json"))
    assert resp.status_code == 200
    parsed = PaymentResponse.model_validate(resp.json())
    assert parsed.decision.verdict == Verdict.AUTHORIZED

    tampered_req = req.model_copy(update={"amount_paise": 800000})
    with pytest.raises(SandboxRejected):
        execute_payment(tampered_req, parsed.decision)
