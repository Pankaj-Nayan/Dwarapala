"""Concurrency tests verifying per-mandate serialization of payment decisions."""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from gateway.app import USER_TOKEN_ENV, create_app
from shared.contracts import (
    AUTH_SECRET_ENV,
    Decision,
    PaymentRequest,
    SandboxTransaction,
)

TEST_SECRET = "b" * 64
TEST_USER_TOKEN = "u" * 64
BASE_TIME = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)


class SlowFakeRail:
    def __init__(self, delay_seconds: float = 0.3) -> None:
        self._delay_seconds = delay_seconds

    def execute(self, request: PaymentRequest, decision: Decision) -> SandboxTransaction:
        time.sleep(self._delay_seconds)
        return SandboxTransaction(
            transaction_id=f"tx-{request.request_id}",
            request_id=request.request_id,
            payee_vpa=request.payee_vpa,
            amount_paise=request.amount_paise,
            executed_at=BASE_TIME,
        )


def test_concurrent_requests_on_same_mandate_do_not_overspend(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(AUTH_SECRET_ENV, TEST_SECRET)
    monkeypatch.setenv(USER_TOKEN_ENV, TEST_USER_TOKEN)
    app = create_app(rail=SlowFakeRail(0.3), clock=lambda: BASE_TIME)
    client = TestClient(app)

    create_resp = client.post(
        "/mandates",
        headers={"X-Dwarapala-User-Token": TEST_USER_TOKEN},
        json={
            "mandate_id": "m-concurrent",
            "purpose": "Wireless headphones",
            "allowed_categories": ["headphones"],
            "allowed_merchants": ["soundzone", "beatmart"],
            "max_amount_paise": 300_000,
            "total_budget_paise": 300_000,
            "currency": "INR",
            "created_at": (BASE_TIME - timedelta(hours=1)).isoformat(),
            "expires_at": (BASE_TIME + timedelta(hours=23)).isoformat(),
        },
    )
    assert create_resp.status_code == 201

    barrier = threading.Barrier(3)

    def send_request(idx: int) -> dict:
        barrier.wait()
        resp = client.post(
            "/payment-requests",
            json={
                "request_id": f"req-conc-{idx}",
                "mandate_id": "m-concurrent",
                "merchant_id": "soundzone",
                "item_id": "sz-aeropulse-studio",
                "payee_vpa": "soundzone@mockupi",
                "amount_paise": 249_900,
                "currency": "INR",
                "item_category": "headphones",
                "item_title": "Wireless Headphones",
                "agent_note": "",
            },
        )
        assert resp.status_code == 200
        return resp.json()

    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(send_request, range(3)))

    authorized = [r for r in results if r["decision"]["verdict"] == "AUTHORIZED"]
    blocked = [r for r in results if r["decision"]["verdict"] == "BLOCKED"]

    assert len(authorized) == 1
    assert len(blocked) == 2

    for body in blocked:
        failed = [c["check"] for c in body["decision"]["checks"] if not c["passed"]]
        assert failed == ["within_total_budget"]

    assert app.state.store.get_spent("m-concurrent") == 249_900
