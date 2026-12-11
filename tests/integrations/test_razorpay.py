"""Tests for integrations.razorpay TEST MODE order & signature verification."""
from __future__ import annotations

import hashlib
import hmac
import io
import json
from datetime import datetime, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from integrations.razorpay.router import (
    DEMO_PIN_ENV,
    RAZORPAY_KEY_ID_ENV,
    RAZORPAY_KEY_SECRET_ENV,
    create_razorpay_router,
)
from shared.contracts import SandboxTransaction

TEST_PIN = "1234"
TEST_KEY_ID = "rzp_test_1234567890"
TEST_KEY_SECRET = "razorpay-test-secret-abcdef123456"


class _FakeHTTPResponse:
    def __init__(self, payload: dict[str, object]) -> None:
        self._buf = io.BytesIO(json.dumps(payload).encode("utf-8"))

    def read(self) -> bytes:
        return self._buf.read()

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def _make_tx(tx_id: str = "sbx_tx_1", amount_paise: int = 249900) -> SandboxTransaction:
    return SandboxTransaction(
        transaction_id=tx_id,
        request_id="req-1",
        payee_vpa="soundzone@mockupi",
        amount_paise=amount_paise,
        executed_at=datetime.now(timezone.utc),
    )


def _make_app() -> FastAPI:
    app = FastAPI()
    app.include_router(create_razorpay_router(), prefix="/razorpay")
    return app


def test_order_amount_matches_transaction_and_verify_succeeds_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(DEMO_PIN_ENV, TEST_PIN)
    monkeypatch.setenv(RAZORPAY_KEY_ID_ENV, TEST_KEY_ID)
    monkeypatch.setenv(RAZORPAY_KEY_SECRET_ENV, TEST_KEY_SECRET)

    tx = _make_tx("sbx_valid_1", 279900)
    monkeypatch.setattr("integrations.razorpay.router.list_transactions", lambda: [tx])

    captured_requests: list[dict[str, object]] = []

    def fake_urlopen(req, timeout=15):
        captured_requests.append(json.loads(req.data.decode("utf-8")))
        return _FakeHTTPResponse({"id": "order_rzp_001"})

    monkeypatch.setattr("integrations.razorpay.router.urllib.request.urlopen", fake_urlopen)

    client = TestClient(_make_app())
    order_resp = client.post(
        "/razorpay/order",
        json={"transaction_id": "sbx_valid_1"},
        headers={"X-Demo-Pin": TEST_PIN},
    )
    assert order_resp.status_code == 200
    data = order_resp.json()
    assert data == {
        "key_id": TEST_KEY_ID,
        "order_id": "order_rzp_001",
        "amount_paise": 279900,
        "currency": "INR",
    }
    assert captured_requests[0]["amount"] == 279900
    assert captured_requests[0]["currency"] == "INR"
    assert captured_requests[0]["receipt"] == "sbx_valid_1"

    payment_id = "pay_rzp_001"
    sig = hmac.new(
        TEST_KEY_SECRET.encode("utf-8"),
        f"order_rzp_001|{payment_id}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    verify_resp = client.post(
        "/razorpay/verify",
        json={
            "razorpay_order_id": "order_rzp_001",
            "razorpay_payment_id": payment_id,
            "razorpay_signature": sig,
        },
        headers={"X-Demo-Pin": TEST_PIN},
    )
    assert verify_resp.status_code == 200
    assert verify_resp.json() == {
        "verified": True,
        "payment_id": payment_id,
        "transaction_id": "sbx_valid_1",
    }

    # Replay must be rejected with 400
    replay_resp = client.post(
        "/razorpay/verify",
        json={
            "razorpay_order_id": "order_rzp_001",
            "razorpay_payment_id": payment_id,
            "razorpay_signature": sig,
        },
        headers={"X-Demo-Pin": TEST_PIN},
    )
    assert replay_resp.status_code == 400


def test_unknown_transaction_returns_404(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(DEMO_PIN_ENV, TEST_PIN)
    monkeypatch.setenv(RAZORPAY_KEY_ID_ENV, TEST_KEY_ID)
    monkeypatch.setenv(RAZORPAY_KEY_SECRET_ENV, TEST_KEY_SECRET)
    monkeypatch.setattr("integrations.razorpay.router.list_transactions", lambda: [])

    client = TestClient(_make_app())
    resp = client.post(
        "/razorpay/order",
        json={"transaction_id": "sbx_does_not_exist"},
        headers={"X-Demo-Pin": TEST_PIN},
    )
    assert resp.status_code == 404


def test_tampered_signature_returns_400(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(DEMO_PIN_ENV, TEST_PIN)
    monkeypatch.setenv(RAZORPAY_KEY_ID_ENV, TEST_KEY_ID)
    monkeypatch.setenv(RAZORPAY_KEY_SECRET_ENV, TEST_KEY_SECRET)

    tx = _make_tx("sbx_valid_2", 249900)
    monkeypatch.setattr("integrations.razorpay.router.list_transactions", lambda: [tx])
    monkeypatch.setattr(
        "integrations.razorpay.router.urllib.request.urlopen",
        lambda req, timeout=15: _FakeHTTPResponse({"id": "order_rzp_002"}),
    )

    client = TestClient(_make_app())
    order_resp = client.post(
        "/razorpay/order",
        json={"transaction_id": "sbx_valid_2"},
        headers={"X-Demo-Pin": TEST_PIN},
    )
    assert order_resp.status_code == 200

    bad_resp = client.post(
        "/razorpay/verify",
        json={
            "razorpay_order_id": "order_rzp_002",
            "razorpay_payment_id": "pay_rzp_002",
            "razorpay_signature": "0" * 64,
        },
        headers={"X-Demo-Pin": TEST_PIN},
    )
    assert bad_resp.status_code == 400


def test_missing_config_returns_503(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(DEMO_PIN_ENV, TEST_PIN)
    monkeypatch.delenv(RAZORPAY_KEY_ID_ENV, raising=False)
    monkeypatch.delenv(RAZORPAY_KEY_SECRET_ENV, raising=False)

    client = TestClient(_make_app())
    resp = client.post(
        "/razorpay/order",
        json={"transaction_id": "sbx_any"},
        headers={"X-Demo-Pin": TEST_PIN},
    )
    assert resp.status_code == 503
    assert "not configured" in resp.json()["detail"].lower()


def test_non_test_key_refused_at_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(RAZORPAY_KEY_ID_ENV, "rzp_live_not_allowed")
    monkeypatch.setenv(RAZORPAY_KEY_SECRET_ENV, TEST_KEY_SECRET)

    with pytest.raises(RuntimeError, match="rzp_test_"):
        create_razorpay_router()
