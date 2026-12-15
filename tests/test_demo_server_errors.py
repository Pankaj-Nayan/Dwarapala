"""The demo server fails closed, with a clear message, when the gateway call fails."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from agent import gateway_client
from demo_server import create_demo_app
from shared.contracts import AUTH_SECRET_ENV

PIN = {"X-Demo-Pin": "2468"}


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(AUTH_SECRET_ENV, "a" * 64)
    monkeypatch.setenv("DWARAPALA_USER_TOKEN", "b" * 64)
    monkeypatch.setenv("DWARAPALA_DEMO_PIN", "2468")


def test_unreachable_gateway_returns_502_and_pays_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_args, **_kwargs):
        raise gateway_client.GatewayClientError("Gateway HTTP 401 error on /mandates")

    monkeypatch.setattr(gateway_client, "create_mandate", refuse)
    monkeypatch.setattr(gateway_client, "submit", refuse)
    client = TestClient(create_demo_app(), raise_server_exceptions=False)

    resp = client.post("/demo/run", headers=PIN,
                       json={"page": "soundzone_clean.html", "agent": "scripted", "guard": "on"})

    assert resp.status_code == 502
    assert "Nothing was paid" in resp.json()["detail"]
    assert "401" not in resp.json()["detail"]  # internal gateway detail is not echoed
