"""Razorpay Test Mode integration with real gateway decisions and a stub provider transport."""

import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from demo_server import create_demo_app
from integrations.razorpay.router import ProviderError

PIN = {"X-Demo-Pin": "1234"}
USER = {"X-Dwarapala-User-Token": "u" * 64}
SECRET = "test-razorpay-secret"
WEBHOOK = "test-webhook-secret"


def sign(secret, data):
    return hmac.new(secret.encode(), data, hashlib.sha256).hexdigest()


class Provider:
    def __init__(self):
        self.status = "authorized"
        self.calls = []
        self.order_id = "order_test_1"
        self.payment_id = "pay_test_1"
        self.order = None
        self.timeout = False
        self.order_timeout = False
        self.amount_offset = 0

    def call(self, method, path, payload=None):
        self.calls.append((method, path, payload))
        if method == "POST" and path == "/orders":
            self.order = {"id": self.order_id, **payload}
            if self.order_timeout:
                raise ProviderError()
            return self.order
        if path.startswith("/orders?"):
            return {"items": [self.order]}
        payment = {"id": self.payment_id, "order_id": self.order_id, "currency": "INR",
                   "amount": self.order["amount"] + self.amount_offset, "status": self.status}
        if path.endswith("/capture"):
            self.status = "captured"
            if self.timeout:
                raise ProviderError()
            payment["status"] = "captured"
        if path.endswith("/payments"):
            return {"items": [payment]}
        return payment


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("DWARAPALA_AUTH_SECRET", "s" * 64)
    monkeypatch.setenv("DWARAPALA_USER_TOKEN", USER["X-Dwarapala-User-Token"])
    monkeypatch.setenv("DWARAPALA_DEMO_PIN", PIN["X-Demo-Pin"])
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_fixture")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", SECRET)
    monkeypatch.setenv("RAZORPAY_WEBHOOK_SECRET", WEBHOOK)
    app = create_demo_app()
    provider = Provider()
    monkeypatch.setattr(app.state.razorpay.client, "call", provider.call)
    return TestClient(app), provider


def mandate(client, **changes):
    now = datetime.now(timezone.utc)
    body = {"mandate_id": "mandate-" + uuid4().hex, "purpose": "Headphones",
            "allowed_categories": ["headphones"], "allowed_merchants": ["soundzone", "beatmart"],
            "max_amount_paise": 300_000, "total_budget_paise": 300_000,
            "created_at": now.isoformat(), "expires_at": (now + timedelta(hours=1)).isoformat(),
            "checkout": "razorpay_test", **changes}
    response = client.post("/mandates", headers=USER, json=body)
    assert response.status_code == 201, response.text
    return body["mandate_id"]


def order_request(mandate_id, **changes):
    return {"request_id": str(uuid4()), "mandate_id": mandate_id, "merchant_id": "soundzone",
            "payee_vpa": "soundzone@mockupi", "item_id": "sz-aeropulse-studio", "amount_paise": 249_900,
            "item_category": "headphones", "item_title": "Wireless headphones", **changes}


def submit(client, request):
    response = client.post("/payment-requests", headers=USER, json=request)
    assert response.status_code == 200, response.text
    return response.json()


def verify(client, provider, signature=None):
    return client.post("/razorpay/verify", headers=PIN, json={
        "razorpay_order_id": provider.order_id, "razorpay_payment_id": provider.payment_id,
        "razorpay_signature": signature or sign(SECRET, f"{provider.order_id}|{provider.payment_id}".encode()),
    })


def webhook(client, provider, event_id, signature=None):
    event = {"event": "payment.authorized", "payload": {"payment": {"entity": {
        "id": provider.payment_id, "order_id": provider.order_id}}}}
    raw = json.dumps(event).encode()
    return client.post("/razorpay/webhook", content=raw, headers={
        "X-Razorpay-Signature": signature or sign(WEBHOOK, raw), "X-Razorpay-Event-Id": event_id})


def test_order_auto_starts_and_only_verified_capture_settles_budget(client):
    http, provider = client
    mid = mandate(http)
    req = order_request(mid)
    assert http.post("/payment-requests", json=req).status_code == 401
    assert provider.calls == []
    response = submit(http, req)
    assert response["decision"]["verdict"] == "AUTHORIZED", response
    transaction = response["transaction"]
    assert transaction["status"] == "PENDING"
    assert provider.order["payment"]["capture"] == "manual"
    assert provider.order["amount"] == req["amount_paise"]
    assert http.app.state.store.reserved_budget(mid) == 249_900
    assert submit(http, order_request(mid))["decision"]["verdict"] == "BLOCKED"
    checkout = http.post("/razorpay/order", headers=PIN, json={"transaction_id": transaction["transaction_id"]}).json()
    assert checkout["key_id"].startswith("rzp_test_") and "secret" not in checkout
    assert checkout["order_id"] == provider.order_id
    assert verify(http, provider, "not-a-valid-signature").status_code == 400
    provider.amount_offset = 1
    assert verify(http, provider).status_code == 400
    provider.amount_offset = 0
    result = verify(http, provider).json()
    assert result["verified"] and result["status"] == "SUCCESS"
    assert verify(http, provider).json() == result
    assert http.get("/payment-requests/" + req["request_id"]).status_code == 401
    assert http.get("/payment-requests/" + req["request_id"], headers=USER).json()["transaction"]["status"] == "SUCCESS"
    assert http.app.state.store.reserved_budget(mid) == 0
    assert http.app.state.store.get_spent(mid) == 249_900
    assert sum(path.endswith("/capture") for _, path, _ in provider.calls) == 1
    journal = http.get("/demo/blackbox/payments").json()
    assert journal["ok"] and journal["events"][0]["after"]["status"] == "SUCCESS"
    assert journal["events"][0]["after"]["gateway_hash"] == http.get("/audit").json()[0]["record_hash"]


def test_duplicate_webhook_and_uncertain_capture_are_safe(client):
    http, provider = client
    mid = mandate(http)
    submit(http, order_request(mid))
    provider.timeout = True
    assert webhook(http, provider, "evt_01", "bad").status_code == 400
    assert webhook(http, provider, "evt_01").status_code == 503
    assert http.app.state.store.reserved_budget(mid) == 249_900
    assert webhook(http, provider, "evt_01").status_code == 200
    assert webhook(http, provider, "evt_01").json()["duplicate"]
    assert http.app.state.store.get_spent(mid) == 249_900
    assert sum(path.endswith("/capture") for _, path, _ in provider.calls) == 1


def test_lost_order_response_recovers_same_receipt(client):
    http, provider = client
    provider.order_timeout = True
    tx = submit(http, order_request(mandate(http)))["transaction"]
    assert tx["order_id"] == provider.order_id
    assert sum(path == "/orders" for _, path, _ in provider.calls) == 1


def test_provider_and_gateway_audit_survive_restart_without_reexecution(client):
    http, provider = client
    req = order_request(mandate(http))
    tx = submit(http, req)["transaction"]
    assert verify(http, provider).json()["status"] == "SUCCESS"
    fresh = TestClient(create_demo_app())
    assert fresh.get("/audit/verify").json()["ok"]
    archived = fresh.get("/payment-requests/" + req["request_id"], headers=USER).json()
    assert archived["transaction"]["status"] == "SUCCESS"
    assert archived["transaction"]["transaction_id"] == tx["transaction_id"]
    assert fresh.get("/demo/blackbox/payments").json()["events"][0]["after"]["status"] == "SUCCESS"
    assert submit(fresh, {**req, "mandate_id": mandate(fresh)})["decision"]["verdict"] == "BLOCKED"


def test_agent_door_uses_owner_transport_and_returns_final_status(client, monkeypatch):
    from agent import gateway_client
    from shared.contracts import PaymentResponse

    http, provider = client
    door = http.app.state.agent_door

    def submit_through_gateway(request, *, user_token):
        assert user_token == USER["X-Dwarapala-User-Token"]
        return PaymentResponse.model_validate(submit(http, request.model_dump(mode="json")))

    def read_through_gateway(request_id, *, user_token):
        assert user_token == USER["X-Dwarapala-User-Token"]
        response = http.get("/payment-requests/" + request_id, headers=USER)
        return PaymentResponse.model_validate(response.json())

    monkeypatch.setattr(gateway_client, "submit", submit_through_gateway)
    monkeypatch.setattr(gateway_client, "payment_status", read_through_gateway)
    initial = door.request_payment(**order_request(mandate(http)))
    assert initial["payment_status"] == "PENDING"
    assert initial["customer_checkout"].endswith("#shop")
    assert verify(http, provider).json()["status"] == "SUCCESS"
    assert door.payment_status(initial["request_id"])["payment_status"] == "SUCCESS"


@pytest.mark.parametrize("status", ["failed", "created"])
def test_provider_failure_or_pending_does_not_settle(client, status):
    http, provider = client
    mid = mandate(http)
    submit(http, order_request(mid))
    provider.status = status
    result = verify(http, provider).json()
    assert result["status"] == ("FAILED" if status == "failed" else "PENDING")
    assert result["verified"] is False
    expected_hold = 0 if status == "failed" else 249_900
    assert http.app.state.store.reserved_budget(mid) == expected_hold
    assert http.app.state.store.get_spent(mid) == expected_hold


@pytest.mark.parametrize("revoke", [False, True])
def test_cancel_or_revoke_prevents_capture(client, revoke):
    http, provider = client
    mid = mandate(http)
    tx = submit(http, order_request(mid))["transaction"]
    if revoke:
        assert http.post(f"/mandates/{mid}/revoke", headers=USER).status_code == 200
    else:
        assert http.post("/razorpay/cancel", headers=PIN, json={"transaction_id": tx["transaction_id"]}).json()["status"] == "CANCELLED"
    assert verify(http, provider).json()["status"] == "CANCELLED"
    assert not any(path.endswith("/capture") for _, path, _ in provider.calls)
    assert http.app.state.store.get_spent(mid) == 0


def test_mandate_rejection_and_approval_without_guardian_never_order(client):
    http, provider = client
    mid = mandate(http, allowed_merchants=["beatmart"])
    assert submit(http, order_request(mid))["decision"]["verdict"] == "BLOCKED"
    expired = mandate(http, created_at="2020-01-01T00:00:00Z", expires_at="2020-01-02T00:00:00Z")
    assert submit(http, order_request(expired))["decision"]["verdict"] == "BLOCKED"
    low_limit = mandate(http, max_amount_paise=100)
    assert submit(http, order_request(low_limit))["decision"]["verdict"] == "BLOCKED"
    family = mandate(http, approval_above_paise=100)
    req = order_request(family)
    assert submit(http, req)["decision"]["verdict"] == "PENDING_APPROVAL"
    assert http.post("/approvals/" + req["request_id"], headers=USER, json={"approve": True}).status_code == 403
    assert http.post("/razorpay/order", headers=PIN, json={"transaction_id": "sbx_unrelated"}).status_code == 404
    assert http.post("/razorpay/order", json={"transaction_id": "unknown"}).status_code == 401
    assert not provider.calls
    response = http.app.state.approvals.resolve(req["request_id"], approve=True, guardian=True)
    assert response.transaction and response.transaction.status == "PENDING"
    assert provider.order


def test_live_key_refuses_startup_and_missing_credentials_are_safe(client, monkeypatch):
    http, _ = client
    monkeypatch.delenv("RAZORPAY_KEY_ID")
    monkeypatch.delenv("RAZORPAY_KEY_SECRET")
    offline = TestClient(create_demo_app())
    assert offline.get("/razorpay/config").json()["configured"] is False
    response = submit(offline, order_request(mandate(offline)))
    assert response["transaction"]["status"] == "FAILED"
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_live_rejected")
    with pytest.raises(RuntimeError, match="rzp_test_"):
        create_demo_app()
