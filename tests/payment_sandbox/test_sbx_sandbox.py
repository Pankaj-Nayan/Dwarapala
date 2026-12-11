"""Tests for payment_sandbox.sandbox."""
from __future__ import annotations

import hashlib
import hmac
from datetime import datetime, timezone

import pytest

from payment_sandbox.sandbox import (
    SandboxRejected,
    execute_payment,
    list_transactions,
    reset_ledger,
)
from shared.contracts import (
    AUTH_SECRET_ENV,
    Decision,
    PaymentRequest,
    Verdict,
    authorization_message,
)

TEST_SECRET = "test-super-secret-key"


@pytest.fixture(autouse=True)
def _clean_sandbox(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_ledger()
    monkeypatch.setenv(AUTH_SECRET_ENV, TEST_SECRET)


def _make_request(
    request_id: str = "req-1",
    mandate_id: str = "mandate-1",
    amount_paise: int = 249900,
) -> PaymentRequest:
    return PaymentRequest(
        request_id=request_id,
        mandate_id=mandate_id,
        merchant_id="soundzone",
        payee_vpa="soundzone@mockupi",
        amount_paise=amount_paise,
        currency="INR",
        item_category="headphones",
        item_title="AeroPulse Studio Wireless Headphones",
    )


def _sign(request: PaymentRequest, secret: str = TEST_SECRET) -> str:
    return hmac.new(
        secret.encode("utf-8"),
        authorization_message(request),
        hashlib.sha256,
    ).hexdigest()


def _make_decision(
    request: PaymentRequest,
    verdict: Verdict = Verdict.AUTHORIZED,
    token: str | None = None,
    request_id: str | None = None,
    mandate_id: str | None = None,
) -> Decision:
    return Decision(
        request_id=request_id or request.request_id,
        mandate_id=mandate_id or request.mandate_id,
        verdict=verdict,
        checks=(),
        decided_at=datetime.now(timezone.utc),
        authorization_token=token,
    )


def test_sandbox_accepts_valid_authorized_payment() -> None:
    req = _make_request()
    decision = _make_decision(req, Verdict.AUTHORIZED, token=_sign(req))

    tx = execute_payment(req, decision)
    assert tx.transaction_id.startswith("sbx_")
    assert tx.request_id == req.request_id
    assert tx.payee_vpa == req.payee_vpa
    assert tx.amount_paise == req.amount_paise
    assert tx.status == "SIMULATED_SUCCESS"
    assert len(list_transactions()) == 1


def test_sandbox_rejects_blocked_verdict() -> None:
    req = _make_request()
    decision = _make_decision(req, Verdict.BLOCKED, token=_sign(req))
    with pytest.raises(SandboxRejected, match="AUTHORIZED"):
        execute_payment(req, decision)
    assert list_transactions() == []


def test_sandbox_rejects_missing_token() -> None:
    req = _make_request()
    decision = _make_decision(req, Verdict.AUTHORIZED, token=None)
    with pytest.raises(SandboxRejected, match="Missing authorization_token"):
        execute_payment(req, decision)
    assert list_transactions() == []


def test_sandbox_rejects_wrong_token() -> None:
    req = _make_request()
    decision = _make_decision(req, Verdict.AUTHORIZED, token="0" * 64)
    with pytest.raises(SandboxRejected, match="Invalid authorization_token"):
        execute_payment(req, decision)
    assert list_transactions() == []


def test_sandbox_rejects_amount_tampered_after_signing() -> None:
    req = _make_request(amount_paise=249900)
    token = _sign(req)
    tampered_req = req.model_copy(update={"amount_paise": 800000})
    decision = _make_decision(req, Verdict.AUTHORIZED, token=token)

    with pytest.raises(SandboxRejected, match="Invalid authorization_token"):
        execute_payment(tampered_req, decision)
    assert list_transactions() == []


def test_sandbox_rejects_mismatched_request_id() -> None:
    req = _make_request(request_id="req-1")
    decision = _make_decision(req, Verdict.AUTHORIZED, token=_sign(req), request_id="req-other")
    with pytest.raises(SandboxRejected, match="request_id"):
        execute_payment(req, decision)
    assert list_transactions() == []


def test_sandbox_rejects_replay() -> None:
    req = _make_request(request_id="req-replay")
    decision = _make_decision(req, Verdict.AUTHORIZED, token=_sign(req))

    execute_payment(req, decision)
    with pytest.raises(SandboxRejected, match="Replay"):
        execute_payment(req, decision)
    assert len(list_transactions()) == 1


def test_sandbox_rejects_missing_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    req = _make_request()
    decision = _make_decision(req, Verdict.AUTHORIZED, token=_sign(req))
    monkeypatch.delenv(AUTH_SECRET_ENV, raising=False)

    with pytest.raises(SandboxRejected, match=AUTH_SECRET_ENV):
        execute_payment(req, decision)
    assert list_transactions() == []
