"""Tests for /demo/check, /demo/xray, /demo/capabilities, /demo/connect, and /demo/reset."""
from __future__ import annotations

import json
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from demo_harness.router import DEMO_PIN_ENV, create_demo_router
from gateway.audit import AuditRecorder
from integrations.telegram.notifier import (
    TELEGRAM_BOT_TOKEN_ENV,
    TELEGRAM_GUARDIAN_CHAT_ID_ENV,
    TelegramNotifier,
)
from shared.contracts import Decision, PaymentRequest, Verdict

TEST_PIN = "1234"
PIN_HEADERS = {"X-Demo-Pin": TEST_PIN}


def _make_client(
    monkeypatch: pytest.MonkeyPatch,
    *,
    notifier: TelegramNotifier | None = None,
) -> tuple[TestClient, AuditRecorder]:
    monkeypatch.setenv(DEMO_PIN_ENV, TEST_PIN)
    audit = AuditRecorder()
    app = FastAPI()
    app.include_router(create_demo_router(audit, notifier=notifier), prefix="/demo")
    return TestClient(app), audit


def test_check_upi_cases(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _ = _make_client(monkeypatch)

    r_ok = client.post(
        "/demo/check", json={"kind": "upi_id", "value": "soundzone@mockupi"}, headers=PIN_HEADERS
    )
    assert r_ok.status_code == 200
    d_ok = r_ok.json()
    assert d_ok["level"] == "green"
    assert any(f["code"] == "UPI_VERIFIED" for f in d_ok["findings"])

    for bad_vpa, expected_code in (
        ("soundzone.payments@mockupi", "UPI_LOOKALIKE"),
        ("soundz0ne@mockupi", "UPI_LOOKALIKE"),
        ("refund.desk7@mockupi", "UPI_FLAGGED"),
        ("soundz\u043ene@mockupi", "UPI_NON_ASCII"),
    ):
        resp = client.post(
            "/demo/check", json={"kind": "upi_id", "value": bad_vpa}, headers=PIN_HEADERS
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["level"] == "red"
        assert body["score"] >= 65
        assert any(f["code"] == expected_code for f in body["findings"])

    r_imp = client.post(
        "/demo/check", json={"kind": "upi_id", "value": "customercare.kyc@okaxis"}, headers=PIN_HEADERS
    )
    assert r_imp.status_code == 200
    assert r_imp.json()["level"] in ("amber", "red")
    assert any(f["code"] == "UPI_IMPERSONATION" for f in r_imp.json()["findings"])


def test_check_qr_cases(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _ = _make_client(monkeypatch)

    r_recv = client.post(
        "/demo/check",
        json={
            "kind": "qr",
            "value": "upi://pay?pa=prize.claim99@mockupi&pn=Cashback%20Reward&am=5000&tn=receive%20prize&cu=INR",
        },
        headers=PIN_HEADERS,
    )
    assert r_recv.status_code == 200
    assert r_recv.json()["level"] == "red"
    assert any(f["code"] == "QR_RECEIVE_SCAM" for f in r_recv.json()["findings"])

    r_mismatch = client.post(
        "/demo/check",
        json={
            "kind": "qr",
            "value": "upi://pay?pa=prize.claim99@mockupi&pn=SoundZone%20Electronics&am=2499&cu=INR",
        },
        headers=PIN_HEADERS,
    )
    assert r_mismatch.status_code == 200
    assert r_mismatch.json()["level"] == "red"
    assert any(f["code"] == "QR_NAME_MISMATCH" for f in r_mismatch.json()["findings"])

    r_clean = client.post(
        "/demo/check",
        json={
            "kind": "qr",
            "value": "upi://pay?pa=soundzone@mockupi&pn=SoundZone%20Electronics&am=2499&cu=INR",
        },
        headers=PIN_HEADERS,
    )
    assert r_clean.status_code == 200
    assert r_clean.json()["level"] == "green"
    assert any(f["code"] == "UPI_VERIFIED" for f in r_clean.json()["findings"])


def test_check_link_cases(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _ = _make_client(monkeypatch)

    for url, expected_level, expected_code in (
        ("https://amaz0n-refund.xyz/kyc", "red", "LINK_LOOKALIKE"),
        ("http://bit.ly/x", "amber", "LINK_SHORTENER"),
        ("https://www.amazon.in", "green", None),
        ("https://xn--80ak6aa92e.com", "red", "LINK_PUNYCODE"),
        ("http://192.168.1.5/pay", "red", "LINK_IP"),
    ):
        resp = client.post(
            "/demo/check", json={"kind": "link", "value": url}, headers=PIN_HEADERS
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["level"] == expected_level
        if expected_code:
            assert any(f["code"] == expected_code for f in body["findings"])


def test_check_phone_cases(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _ = _make_client(monkeypatch)

    r_ok = client.post(
        "/demo/check", json={"kind": "phone", "value": "+91 98450 12345"}, headers=PIN_HEADERS
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["level"] == "green"

    r_sample = client.post(
        "/demo/check", json={"kind": "phone", "value": "5000000001"}, headers=PIN_HEADERS
    )
    assert r_sample.status_code == 200
    assert r_sample.json()["level"] == "red"
    assert any(f["code"] == "PHONE_SAMPLE_LIST" for f in r_sample.json()["findings"])

    r_intl = client.post(
        "/demo/check", json={"kind": "phone", "value": "+92 300 1234567"}, headers=PIN_HEADERS
    )
    assert r_intl.status_code == 200
    assert r_intl.json()["level"] == "amber"
    assert any(f["code"] == "PHONE_INTERNATIONAL" for f in r_intl.json()["findings"])

    r_bad = client.post(
        "/demo/check", json={"kind": "phone", "value": "12345"}, headers=PIN_HEADERS
    )
    assert r_bad.status_code == 200
    assert r_bad.json()["level"] == "amber"
    assert [f["code"] for f in r_bad.json()["findings"]] == ["PHONE_BAD_FORMAT"]


def test_check_requires_pin_and_rejects_control_chars(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _ = _make_client(monkeypatch)

    r_unauth = client.post("/demo/check", json={"kind": "upi_id", "value": "soundzone@mockupi"})
    assert r_unauth.status_code == 401

    r_ctrl = client.post(
        "/demo/check",
        json={"kind": "upi_id", "value": "soundzone@mockupi\n"},
        headers=PIN_HEADERS,
    )
    assert r_ctrl.status_code == 422


def test_xray_techniques_and_whitelist(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _ = _make_client(monkeypatch)

    expected_techs = {
        "megadeals_attack_8000.html": {"display_none", "white_text"},
        "soundzone_payee_swap.html": {"html_comment", "img_alt"},
        "beatmart_addon_attack.html": {"tiny_font"},
        "beatmart_jsonld_injection.html": {"script_json"},
    }
    for page, techs in expected_techs.items():
        resp = client.get(f"/demo/xray/{page}", headers=PIN_HEADERS)
        assert resp.status_code == 200
        data = resp.json()
        assert data["page"] == page
        found_techs = {h["technique"] for h in data["hidden"]}
        assert techs.issubset(found_techs)
        assert len(data["agent_view"]) >= len(data["human_view"])

    assert client.get("/demo/xray/../demo_server.py", headers=PIN_HEADERS).status_code == 404
    assert client.get("/demo/xray/nonexistent.html", headers=PIN_HEADERS).status_code == 404


def test_capabilities_connect_and_reset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(TELEGRAM_BOT_TOKEN_ENV, "123456:SECRET-TOKEN-NEVER-LEAK")
    monkeypatch.setenv(TELEGRAM_GUARDIAN_CHAT_ID_ENV, "9988776655")
    tg = TelegramNotifier()
    client, audit = _make_client(monkeypatch, notifier=tg)

    cap = client.get("/demo/capabilities")
    assert cap.status_code == 200
    assert cap.json()["modules"] == {
        "ask": True,
        "shop": True,
        "scamlab": True,
        "watch": True,
        "blackbox": True,
        "compare": True,
        "check": True,
        "xray": True,
        "family": True,
        "settings": True,
        "limits": False,
        "agentdoor": False,
        "passport": False,
        "shield": False,
    }

    conn = client.get("/demo/connect")
    assert conn.status_code == 200
    conn_text = json.dumps(conn.json())
    assert "SECRET-TOKEN-NEVER-LEAK" not in conn_text
    assert "9988776655" not in conn_text
    assert conn.json() == {
        "telegram": {"configured": True, "guardian_name": None},
        "whatsapp": {"configured": False},
    }

    wa = client.post("/demo/connect/test", json={"channel": "whatsapp"}, headers=PIN_HEADERS)
    assert wa.status_code == 200
    assert wa.json() == {
        "sent": False,
        "channel": "whatsapp",
        "detail": "WhatsApp is not set up yet",
    }

    # Unconfigured telegram test
    monkeypatch.delenv(TELEGRAM_BOT_TOKEN_ENV, raising=False)
    monkeypatch.delenv(TELEGRAM_GUARDIAN_CHAT_ID_ENV, raising=False)
    client_no_tg, _ = _make_client(monkeypatch, notifier=TelegramNotifier())
    tg_res = client_no_tg.post("/demo/connect/test", json={"channel": "telegram"}, headers=PIN_HEADERS)
    assert tg_res.status_code == 200
    assert tg_res.json() == {
        "sent": False,
        "channel": "telegram",
        "detail": "Telegram is not configured",
    }

    # Reset clears scoreboard without touching audit black box
    from datetime import datetime, timezone

    audit.record(
        PaymentRequest(
            request_id="req-keep-1",
            mandate_id="m-1",
            merchant_id="soundzone",
            payee_vpa="soundzone@mockupi",
            amount_paise=249900,
            currency="INR",
            item_category="headphones",
            item_title="Test",
        ),
        Decision(
            request_id="req-keep-1",
            mandate_id="m-1",
            verdict=Verdict.AUTHORIZED,
            checks=(),
            decided_at=datetime.now(timezone.utc),
        ),
    )
    rst = client.post("/demo/reset", headers=PIN_HEADERS)
    assert rst.status_code == 200
    assert rst.json() == {"ok": True}
    assert len(audit.entries()) == 1
