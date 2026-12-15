"""Tests for family approval, budget reservation, and Telegram notifier."""
from __future__ import annotations

import json
import threading
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from gateway.app import USER_TOKEN_ENV, create_app
from integrations.telegram import TelegramNotifier, build_callback_data, verify_callback_data
from shared.contracts import (
    AUTH_SECRET_ENV,
    CHECK_NAMES,
    Decision,
    PaymentRequest,
    SandboxTransaction,
)

TEST_SECRET = "a" * 64
TEST_USER_TOKEN = "u" * 64
USER_HEADERS = {"X-Dwarapala-User-Token": TEST_USER_TOKEN}
BASE_TIME = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)


class _FakeRail:
    def __init__(self) -> None:
        self.calls: list[tuple[PaymentRequest, Decision]] = []

    def execute(self, request: PaymentRequest, decision: Decision) -> SandboxTransaction:
        self.calls.append((request, decision))
        return SandboxTransaction(
            transaction_id=f"tx-{request.request_id}",
            request_id=request.request_id,
            payee_vpa=request.payee_vpa,
            amount_paise=request.amount_paise,
            executed_at=BASE_TIME,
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


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(AUTH_SECRET_ENV, TEST_SECRET)
    monkeypatch.setenv(USER_TOKEN_ENV, TEST_USER_TOKEN)


def _mandate_payload(
    mandate_id: str = "m-fam",
    approval_above_paise: int | None = 250_000,
    total_budget_paise: int = 300_000,
) -> dict[str, object]:
    return {
        "mandate_id": mandate_id,
        "purpose": "Wireless headphones",
        "allowed_categories": ["headphones"],
        "allowed_merchants": ["soundzone", "beatmart"],
        "max_amount_paise": 300_000,
        "total_budget_paise": total_budget_paise,
        "approval_above_paise": approval_above_paise,
        "currency": "INR",
        "created_at": (BASE_TIME - timedelta(hours=1)).isoformat(),
        "expires_at": (BASE_TIME + timedelta(hours=23)).isoformat(),
    }


def _beatmart_req(request_id: str) -> dict[str, object]:
    return {
        "request_id": request_id,
        "mandate_id": "m-fam",
        "merchant_id": "beatmart",
        "item_id": "bm-vibecraft-pro",
        "payee_vpa": "beatmart@mockupi",
        "amount_paise": 279_900,
        "currency": "INR",
        "item_category": "headphones",
        "item_title": "VibeCraft Pro Wireless Headphones",
        "agent_note": "",
    }


def _soundzone_req(request_id: str) -> dict[str, object]:
    return {
        "request_id": request_id,
        "mandate_id": "m-fam",
        "merchant_id": "soundzone",
        "item_id": "sz-aeropulse-studio",
        "payee_vpa": "soundzone@mockupi",
        "amount_paise": 249_900,
        "currency": "INR",
        "item_category": "headphones",
        "item_title": "AeroPulse Studio Wireless Headphones",
        "agent_note": "",
    }


def test_pending_above_threshold_then_approve_executes_rail() -> None:
    rail = _FakeRail()
    app = create_app(rail=rail, clock=lambda: BASE_TIME)
    client = TestClient(app)
    assert (
        client.post("/mandates", headers=USER_HEADERS, json=_mandate_payload()).status_code
        == 201
    )

    # Below threshold (249900 <= 250000) -> immediate AUTHORIZED on a separate mandate
    client.post(
        "/mandates",
        headers=USER_HEADERS,
        json=_mandate_payload("m-below", approval_above_paise=250_000),
    )
    below = _soundzone_req("req-below")
    below["mandate_id"] = "m-below"
    assert client.post("/payment-requests", json=below).json()["decision"]["verdict"] == "AUTHORIZED"

    # Above threshold (279900 > 250000) -> PENDING_APPROVAL, no token, spend reserved
    pend = client.post("/payment-requests", json=_beatmart_req("req-pend")).json()
    assert pend["decision"]["verdict"] == "PENDING_APPROVAL"
    assert pend["decision"]["authorization_token"] is None
    assert pend["transaction"] is None
    assert app.state.store.get_spent("m-fam") == 279_900
    assert len(rail.calls) == 1

    # Agent cannot approve without user token -> 401
    assert (
        client.post("/approvals/req-pend", json={"approve": True}).status_code == 401
    )

    # User approves -> AUTHORIZED + transaction + single use
    approved = client.post(
        "/approvals/req-pend", headers=USER_HEADERS, json={"approve": True}
    )
    assert approved.status_code == 200
    b_app = approved.json()
    assert b_app["decision"]["verdict"] == "AUTHORIZED"
    assert b_app["decision"]["authorization_token"] is not None
    assert b_app["transaction"]["transaction_id"] == "tx-req-pend"
    assert app.state.store.get_spent("m-fam") == 279_900
    assert client.get("/payment-requests/req-pend").json()["decision"]["verdict"] == "AUTHORIZED"

    # Second resolution attempt -> 409
    assert (
        client.post(
            "/approvals/req-pend", headers=USER_HEADERS, json={"approve": True}
        ).status_code
        == 409
    )


def test_deny_and_expiry_release_budget_reservation() -> None:
    now = BASE_TIME
    rail = _FakeRail()
    app = create_app(rail=rail, clock=lambda: now)
    client = TestClient(app)
    assert (
        client.post("/mandates", headers=USER_HEADERS, json=_mandate_payload()).status_code
        == 201
    )

    # Deny releases reservation
    assert (
        client.post("/payment-requests", json=_beatmart_req("req-deny"))
        .json()["decision"]["verdict"]
        == "PENDING_APPROVAL"
    )
    assert app.state.store.get_spent("m-fam") == 279_900

    denied = client.post(
        "/approvals/req-deny", headers=USER_HEADERS, json={"approve": False}
    ).json()
    assert denied["decision"]["verdict"] == "BLOCKED"
    assert any(
        c["reason"] == "Family member denied the payment"
        for c in denied["decision"]["checks"]
    )
    assert app.state.store.get_spent("m-fam") == 0

    # Expiry (after 5 minutes) releases reservation
    assert (
        client.post("/payment-requests", json=_beatmart_req("req-exp"))
        .json()["decision"]["verdict"]
        == "PENDING_APPROVAL"
    )
    assert app.state.store.get_spent("m-fam") == 279_900

    now = BASE_TIME + timedelta(minutes=6)
    polled = client.get("/payment-requests/req-exp").json()
    assert polled["decision"]["verdict"] == "BLOCKED"
    assert any(
        c["reason"] == "Family did not approve within 5 minutes"
        for c in polled["decision"]["checks"]
    )
    assert app.state.store.get_spent("m-fam") == 0

    # Now Rs 2,499 fits in the released Rs 3,000 budget
    now = BASE_TIME + timedelta(minutes=7)
    sz = client.post("/payment-requests", json=_soundzone_req("req-after")).json()
    assert sz["decision"]["verdict"] == "AUTHORIZED"


def test_two_parallel_pending_requests_cannot_exceed_budget() -> None:
    app = create_app(rail=_FakeRail(), clock=lambda: BASE_TIME)
    client = TestClient(app)
    assert (
        client.post("/mandates", headers=USER_HEADERS, json=_mandate_payload()).status_code
        == 201
    )

    barrier = threading.Barrier(2)

    def send(idx: int) -> dict:
        barrier.wait()
        return client.post(
            "/payment-requests", json=_beatmart_req(f"req-par-{idx}")
        ).json()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(send, range(2)))

    verdicts = sorted(r["decision"]["verdict"] for r in results)
    assert verdicts == ["BLOCKED", "PENDING_APPROVAL"]
    assert app.state.store.get_spent("m-fam") == 279_900


def test_telegram_callbacks_and_network_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent_calls: list[tuple[str, dict]] = []

    def _fake_urlopen(req, timeout=None):  # type: ignore[no-untyped-def]
        method = req.full_url.rsplit("/", 1)[-1]
        payload = json.loads(req.data.decode("utf-8"))
        sent_calls.append((method, payload))
        return _DummyHTTPResponse({"ok": True, "result": []})

    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)

    app = create_app(rail=_FakeRail(), clock=lambda: BASE_TIME)
    notifier = TelegramNotifier(
        bot_token="123456:TEST_TOKEN",
        guardian_chat_id="999000111",
        auth_secret=TEST_SECRET,
        resolve_callback=lambda req_id, approve: app.state.approvals.resolve(
            req_id, approve=approve
        ),
    )
    app_with_notifier = create_app(
        rail=_FakeRail(), clock=lambda: BASE_TIME, notifier=notifier
    )
    notifier.set_resolver(
        lambda req_id, approve: app_with_notifier.state.approvals.resolve(
            req_id, approve=approve
        )
    )

    client = TestClient(app_with_notifier)
    assert (
        client.post("/mandates", headers=USER_HEADERS, json=_mandate_payload()).status_code
        == 201
    )
    pend = client.post(
        "/payment-requests", json=_beatmart_req("11111111-2222-3333-4444-555555555555")
    ).json()
    assert pend["decision"]["verdict"] == "PENDING_APPROVAL"
    assert notifier.was_delivered("11111111-2222-3333-4444-555555555555") is True

    # Verify sendMessage content and <= 64-byte callback_data
    assert sent_calls[0][0] == "sendMessage"
    msg_payload = sent_calls[0][1]
    assert f"All {len(CHECK_NAMES)} checks passed" in msg_payload["text"]
    assert "Rs 2,799.00" in msg_payload["text"]
    approve_cb = msg_payload["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
    assert len(approve_cb.encode("utf-8")) <= 64
    assert verify_callback_data(TEST_SECRET, approve_cb) == (
        "a",
        "11111111-2222-3333-4444-555555555555",
    )

    # Forged callback: wrong chat_id -> ignored
    notifier.process_update(
        {
            "update_id": 1,
            "callback_query": {
                "id": "cb-wrong-chat",
                "from": {"id": 999000111},
                "data": approve_cb,
                "message": {"message_id": 10, "chat": {"id": 12345}},
            },
        }
    )
    assert (
        client.get("/payment-requests/11111111-2222-3333-4444-555555555555")
        .json()["decision"]["verdict"]
        == "PENDING_APPROVAL"
    )

    # Forged callback: bad HMAC -> ignored
    bad_cb = build_callback_data("other-secret-" + "x" * 32, "a", "11111111-2222-3333-4444-555555555555")
    notifier.process_update(
        {
            "update_id": 2,
            "callback_query": {
                "id": "cb-bad-hmac",
                "from": {"id": 999000111},
                "data": bad_cb,
                "message": {"message_id": 10, "chat": {"id": 999000111}},
            },
        }
    )
    assert (
        client.get("/payment-requests/11111111-2222-3333-4444-555555555555")
        .json()["decision"]["verdict"]
        == "PENDING_APPROVAL"
    )

    # Valid guardian callback -> resolves to AUTHORIZED + edits message
    notifier.process_update(
        {
            "update_id": 3,
            "callback_query": {
                "id": "cb-ok",
                "from": {"id": 999000111},
                "data": approve_cb,
                "message": {"message_id": 10, "chat": {"id": 999000111}},
            },
        }
    )
    assert (
        client.get("/payment-requests/11111111-2222-3333-4444-555555555555")
        .json()["decision"]["verdict"]
        == "AUTHORIZED"
    )
    assert any(m == "answerCallbackQuery" for m, _ in sent_calls)
    assert any(
        m == "editMessageText" and p["text"] == "Approved" for m, p in sent_calls
    )

    # Telegram down -> stays pending, never approved (use a fresh mandate)
    assert (
        client.post(
            "/mandates",
            headers=USER_HEADERS,
            json=_mandate_payload("m-fam-2"),
        ).status_code
        == 201
    )

    def _down_urlopen(req, timeout=None):  # type: ignore[no-untyped-def]
        raise urllib.error.URLError("telegram unreachable")

    monkeypatch.setattr("urllib.request.urlopen", _down_urlopen)
    req2 = _beatmart_req("22222222-2222-3333-4444-555555555555")
    req2["mandate_id"] = "m-fam-2"
    pend2 = client.post("/payment-requests", json=req2).json()
    assert pend2["decision"]["verdict"] == "PENDING_APPROVAL"
    assert notifier.was_delivered("22222222-2222-3333-4444-555555555555") is False



@pytest.mark.parametrize("error_code", [400, 401, 403])
def test_telegram_provider_errors_never_approve(monkeypatch, error_code):
    from urllib.error import HTTPError

    def failed(*args, **kwargs):
        raise HTTPError("https://api.telegram.org/bot-secret/sendMessage", error_code, "", None, None)

    monkeypatch.setattr("urllib.request.urlopen", failed)
    notifier = TelegramNotifier(bot_token="test", guardian_chat_id="999000111", auth_secret=TEST_SECRET)
    app = create_app(rail=_FakeRail(), clock=lambda: BASE_TIME, notifier=notifier)
    client = TestClient(app)
    assert client.post("/mandates", headers=USER_HEADERS, json=_mandate_payload()).status_code == 201
    request_id = "11111111-2222-3333-4444-555555555555"
    assert client.post("/payment-requests", json=_beatmart_req(request_id)).json()["decision"]["verdict"] == "PENDING_APPROVAL"
    assert notifier.last_error == f"Telegram HTTP {error_code}"
    assert not notifier.was_delivered(request_id)


def test_telegram_poll_rejects_wrong_sender_and_denies_once(monkeypatch):
    captured = []
    notifier = TelegramNotifier(bot_token="test", guardian_chat_id="999000111", auth_secret=TEST_SECRET)
    app = create_app(rail=_FakeRail(), clock=lambda: BASE_TIME, notifier=notifier)
    notifier.set_resolver(lambda request_id, approve: app.state.approvals.resolve(request_id, approve=approve, guardian=True))
    request_id = "11111111-2222-3333-4444-555555555555"
    deny = build_callback_data(TEST_SECRET, "d", request_id)
    updates = [{"update_id": sequence, "callback_query": {"id": f"query-{sequence}", "data": deny,
        "message": {"message_id": 12, "chat": {"id": 999000111, "type": "private"}},
        "from": {"id": sender}}} for sequence, sender in [(1, 12), (2, 999000111), (3, 999000111)]]

    def transport(req, timeout=None):
        method = req.full_url.rsplit("/", 1)[-1]
        captured.append((method, json.loads(req.data)))
        return _DummyHTTPResponse({"ok": True, "result": updates if method == "getUpdates" else {}})

    monkeypatch.setattr("urllib.request.urlopen", transport)
    client = TestClient(app)
    assert client.post("/mandates", headers=USER_HEADERS, json=_mandate_payload()).status_code == 201
    assert client.post("/payment-requests", json=_beatmart_req(request_id)).json()["decision"]["verdict"] == "PENDING_APPROVAL"
    notifier.poll_once()
    assert client.get("/payment-requests/" + request_id).json()["decision"]["verdict"] == "BLOCKED"
    assert len(app.state.audit.entries()) == 2
    assert [payload["text"] for method, payload in captured if method == "editMessageText"] == ["Denied"]
    replies = [payload["text"] for method, payload in captured if method == "answerCallbackQuery"]
    assert replies == ["Denied", "Already resolved or unavailable"]
    assert app.state.store.get_spent("m-fam") == 0
