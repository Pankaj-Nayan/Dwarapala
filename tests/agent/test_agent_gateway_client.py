"""Tests for agent.gateway_client fail-closed behavior."""
from __future__ import annotations

import pytest

from agent.gateway_client import GATEWAY_URL_ENV, GatewayClientError, submit
from shared.contracts import PaymentRequest


def test_gateway_client_submit_fails_closed_when_unreachable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(GATEWAY_URL_ENV, "http://127.0.0.1:9")
    req = PaymentRequest(
        request_id="req-unreachable-1",
        mandate_id="mandate-1",
        merchant_id="soundzone",
        payee_vpa="soundzone@mockupi",
        amount_paise=249900,
        currency="INR",
        item_category="headphones",
        item_title="AeroPulse Studio Wireless Headphones",
    )

    with pytest.raises(GatewayClientError):
        submit(req)
