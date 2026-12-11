"""Tests for the within_payment_rate circuit breaker (Spending Limits, F19)."""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from gateway.app import USER_TOKEN_ENV, create_app
from gateway.merchant_validation import MerchantFacts
from gateway.policy import evaluate
from shared.contracts import (
    AUTH_SECRET_ENV,
    CHECK_NAMES,
    Decision,
    Mandate,
    PaymentRequest,
    SandboxTransaction,
)

TEST_SECRET = "r" * 64
TEST_USER_TOKEN = "u" * 64
USER_HEADERS = {"X-Dwarapala-User-Token": TEST_USER_TOKEN}
BASE_TIME = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
PRICE = 249_900


class FakeRail:
    def __init__(self, delay_seconds: float = 0.0) -> None:
        self.delay_seconds = delay_seconds
        self.executed: list[str] = []

    def execute(self, request: PaymentRequest, decision: Decision) -> SandboxTransaction:
        if self.delay_seconds:
            time.sleep(self.delay_seconds)
        self.executed.append(request.request_id)
        return SandboxTransaction(
            transaction_id=f"tx-{request.request_id}",
            request_id=request.request_id,
            payee_vpa=request.payee_vpa,
            amount_paise=request.amount_paise,
            executed_at=BASE_TIME,
        )


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(AUTH_SECRET_ENV, TEST_SECRET)
    monkeypatch.setenv(USER_TOKEN_ENV, TEST_USER_TOKEN)


def _mandate_json(limit: int | None, mandate_id: str = "m-rate") -> dict:
    body = {
        "mandate_id": mandate_id,
        "purpose": "Wireless headphones",
        "allowed_categories": ["headphones"],
        "allowed_merchants": ["soundzone"],
        "max_amount_paise": 300_000,
        "total_budget_paise": 10_000_000,
        "currency": "INR",
        "created_at": (BASE_TIME - timedelta(hours=1)).isoformat(),
        "expires_at": (BASE_TIME + timedelta(hours=23)).isoformat(),
    }
    if limit is not None:
        body["max_payments_per_10min"] = limit
    return body


def _pay(client: TestClient, request_id: str, *, payee: str = "soundzone@mockupi") -> dict:
    resp = client.post(
        "/payment-requests",
        json={
            "request_id": request_id,
            "mandate_id": "m-rate",
            "merchant_id": "soundzone",
            "item_id": "sz-aeropulse-studio",
            "payee_vpa": payee,
            "amount_paise": PRICE,
            "currency": "INR",
            "item_category": "headphones",
            "item_title": "Wireless Headphones",
        },
    )
    assert resp.status_code == 200
    return resp.json()["decision"]


def _failed(decision: dict) -> list[str]:
    return [c["check"] for c in decision["checks"] if not c["passed"]]


def _client(limit: int | None, clock: Clock, rail: FakeRail | None = None) -> TestClient:
    app = create_app(rail=rail or FakeRail(), clock=clock)
    client = TestClient(app)
    assert client.post("/mandates", headers=USER_HEADERS, json=_mandate_json(limit)).status_code == 201
    return client


def test_check_is_appended_after_the_original_eleven() -> None:
    assert CHECK_NAMES.index("within_payment_rate") == 11
    assert CHECK_NAMES.index("amount_matches_merchant_price") == 10


def test_third_payment_within_10_minutes_is_blocked() -> None:
    clock = Clock(BASE_TIME)
    client = _client(2, clock)

    assert _pay(client, "r1")["verdict"] == "AUTHORIZED"
    clock.now += timedelta(minutes=1)
    assert _pay(client, "r2")["verdict"] == "AUTHORIZED"
    clock.now += timedelta(minutes=1)
    third = _pay(client, "r3")

    assert third["verdict"] == "BLOCKED"
    assert _failed(third) == ["within_payment_rate"]
    reason = next(c["reason"] for c in third["checks"] if c["check"] == "within_payment_rate")
    assert reason == "Too many payments: 2 in the last 10 minutes (your limit is 2)"
    assert len(third["checks"]) == len(CHECK_NAMES)


def test_payments_older_than_10_minutes_do_not_count() -> None:
    clock = Clock(BASE_TIME)
    client = _client(2, clock)

    assert _pay(client, "o1")["verdict"] == "AUTHORIZED"
    assert _pay(client, "o2")["verdict"] == "AUTHORIZED"
    assert _pay(client, "o3")["verdict"] == "BLOCKED"

    clock.now = BASE_TIME + timedelta(minutes=10, seconds=1)
    assert _pay(client, "o4")["verdict"] == "AUTHORIZED"


def test_blocked_payments_do_not_count() -> None:
    clock = Clock(BASE_TIME)
    client = _client(2, clock)

    for i in range(3):
        bad = _pay(client, f"bad{i}", payee="refund.desk7@mockupi")
        assert bad["verdict"] == "BLOCKED"
        assert "within_payment_rate" not in _failed(bad)

    assert _pay(client, "g1")["verdict"] == "AUTHORIZED"
    assert _pay(client, "g2")["verdict"] == "AUTHORIZED"
    assert _pay(client, "g3")["verdict"] == "BLOCKED"


def test_no_limit_means_check_passes() -> None:
    clock = Clock(BASE_TIME)
    client = _client(None, clock)
    for i in range(4):
        decision = _pay(client, f"n{i}")
        assert decision["verdict"] == "AUTHORIZED"
        rate = next(c for c in decision["checks"] if c["check"] == "within_payment_rate")
        assert rate["passed"] is True


def test_parallel_requests_cannot_exceed_the_limit() -> None:
    clock = Clock(BASE_TIME)
    rail = FakeRail(delay_seconds=0.2)
    client = _client(2, clock, rail)
    barrier = threading.Barrier(6)

    def send(idx: int) -> dict:
        barrier.wait()
        return _pay(client, f"par{idx}")

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(send, range(6)))

    authorized = [r for r in results if r["verdict"] == "AUTHORIZED"]
    blocked = [r for r in results if r["verdict"] == "BLOCKED"]
    assert len(authorized) == 2
    assert len(rail.executed) == 2
    assert all(_failed(r) == ["within_payment_rate"] for r in blocked)


def test_zero_limit_is_rejected_at_mandate_creation() -> None:
    app = create_app(rail=FakeRail(), clock=Clock(BASE_TIME))
    client = TestClient(app)
    resp = client.post("/mandates", headers=USER_HEADERS, json=_mandate_json(0))
    assert resp.status_code == 422


def test_engine_fails_closed_on_negative_count() -> None:
    mandate = Mandate.model_validate(_mandate_json(2))
    request = PaymentRequest(
        request_id="x",
        mandate_id="m-rate",
        merchant_id="soundzone",
        item_id="sz-aeropulse-studio",
        payee_vpa="soundzone@mockupi",
        amount_paise=PRICE,
        item_category="headphones",
        item_title="t",
    )
    facts = MerchantFacts(
        merchant_known=True,
        merchant_verified=True,
        payee_belongs_to_merchant=True,
        payee_flagged=False,
        catalog_price_paise=PRICE,
    )
    decision = evaluate(request, mandate, facts, 0, False, BASE_TIME, recent_payments=-1)
    rate = next(c for c in decision.checks if c.check == "within_payment_rate")
    assert rate.passed is False
    assert decision.verdict.value == "BLOCKED"
