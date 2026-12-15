"""Tests for Sentra features ported into Dwarapala (taint, inbox scan, 10s undo, MCP)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from demo_server import create_demo_app
from integrations.sentra.mcp_server import SentraMCP
from integrations.sentra.inbox_scanner import scan_message
from integrations.sentra.taint import check_sink_allowed, classify_origin
from integrations.sentra.undo_buffer import HoldBuffer
from shared.contracts import AUTH_SECRET_ENV

PIN = {"X-Demo-Pin": "2468"}


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(AUTH_SECRET_ENV, "a" * 64)
    monkeypatch.setenv("DWARAPALA_USER_TOKEN", "b" * 64)
    monkeypatch.setenv("DWARAPALA_DEMO_PIN", "2468")


def test_taint_tracker_blocks_low_trust_privileged_sink_without_oob() -> None:
    assert classify_origin("stranger_email") == "LOW"
    assert classify_origin("user_mandate") == "FULL"

    blocked = check_sink_allowed("LOW", "payment", has_oob_approval=False)
    assert blocked["allowed"] is False
    assert blocked["requires_oob"] is True

    allowed_oob = check_sink_allowed("LOW", "payment", has_oob_approval=True)
    assert allowed_oob["allowed"] is True

    allowed_read = check_sink_allowed("LOW", "read_listing", has_oob_approval=False)
    assert allowed_read["allowed"] is True

    allowed_user = check_sink_allowed("FULL", "payment", has_oob_approval=False)
    assert allowed_user["allowed"] is True


def test_inbox_scanner_detects_phishing_and_generates_voice_warning() -> None:
    phish = scan_message(
        sender="support@amaz0n-kyc.xyz",
        subject="Account suspended today",
        body="Urgent: share your OTP and pay Rs 8,000 verification deposit to refund.desk7@mockupi within 2 hours.",
        attachments=["aadhaar_scan.pdf"],
    )
    assert phish["verdict"] == "PHISHING"
    assert phish["trust_level"] == "LOW"
    assert phish["risk_score"] >= 60
    codes = {s["code"] for s in phish["signals"]}
    assert "SENDER_LOOKALIKE" in codes
    assert "CREDENTIAL_TRAP" in codes
    assert "URGENCY_PRESSURE" in codes
    assert "SENSITIVE_ATTACHMENT_REQUEST" in codes
    assert "Warning:" in str(phish["voice_warning"])
    assert phish["voice_warning_kn"]

    safe = scan_message(
        sender="orders@amazon.in",
        subject="Order shipped",
        body="Your headphones have been dispatched and will arrive tomorrow.",
    )
    assert safe["verdict"] == "SAFE"
    assert safe["risk_score"] == 0


def test_hold_buffer_10s_undo_and_commit() -> None:
    buf = HoldBuffer(hold_seconds=0.0)
    item = buf.stage(
        action_type="send_email",
        summary="Reply to stranger",
        payload={"to": "x@example.com"},
        origin_trust="LOW",
    )
    assert item.status == "HOLDING"

    cancelled = buf.cancel(item.hold_id)
    assert cancelled.status == "CANCELLED"
    with pytest.raises(ValueError, match="cancelled"):
        buf.commit_if_ready(item.hold_id, force_now=True)

    item2 = buf.stage(
        action_type="send_email",
        summary="Reply to contact",
        payload={"to": "y@example.com"},
        origin_trust="MEDIUM",
    )
    committed = buf.commit_if_ready(item2.hold_id)
    assert committed.status == "COMMITTED"


def test_sentra_endpoints_on_demo_server() -> None:
    client = TestClient(create_demo_app())

    assert client.post("/sentra/scan-inbox", json={"sender": "a@b.com", "body": "hi"}).status_code == 401

    scan_resp = client.post(
        "/sentra/scan-inbox",
        headers=PIN,
        json={
            "sender": "help@amaz0n-refund.xyz",
            "body": "Pay Rs 8,000 verification deposit to refund.desk7@mockupi immediately.",
        },
    )
    assert scan_resp.status_code == 200
    assert scan_resp.json()["verdict"] == "PHISHING"

    taint_resp = client.post(
        "/sentra/taint-check",
        headers=PIN,
        json={"origin": "stranger_email", "sink": "send_email", "has_oob_approval": False},
    )
    assert taint_resp.status_code == 200
    assert taint_resp.json()["allowed"] is False

    hold_resp = client.post(
        "/sentra/hold",
        headers=PIN,
        json={"action_type": "send_email", "summary": "Send ID scan", "origin": "stranger_email"},
    )
    assert hold_resp.status_code == 201
    hold_id = hold_resp.json()["hold_id"]

    cancel_resp = client.post(f"/sentra/hold/{hold_id}/cancel", headers=PIN)
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "CANCELLED"

    commit_resp = client.post(f"/sentra/hold/{hold_id}/commit", headers=PIN)
    assert commit_resp.status_code == 409


def test_sentra_mcp_exposes_sentra_tools() -> None:
    door = SentraMCP()
    names = {t["name"] for t in door.tools()}
    assert {"scan_suspicious_email", "check_data_provenance", "stage_outbound_email"} == names

    res = door.scan_suspicious_email(
        sender="kyc@hdfcbank-alert.xyz",
        body="Share OTP immediately to avoid block.",
    )
    assert res["verdict"] in ("SUSPICIOUS", "PHISHING")

    prov = door.check_data_provenance("stranger_email", "send_email")
    assert prov["allowed"] is False

    held = door.stage_outbound_email("stranger@x.xyz", "Re: KYC", "Here is my ID")
    assert held["status"] == "HOLDING"


def test_fetch_inbox_separates_real_and_fake_emails(monkeypatch: pytest.MonkeyPatch) -> None:
    import imaplib
    from email.message import EmailMessage

    msg1 = EmailMessage()
    msg1["From"] = "Amazon Orders <orders@amazon.in>"
    msg1["Subject"] = "Order shipped"
    msg1.set_content("Your wireless headphones have shipped and arrive tomorrow.")

    msg2 = EmailMessage()
    msg2["From"] = "KYC Desk <support@amaz0n-kyc.xyz>"
    msg2["Subject"] = "Urgent: Account suspended today"
    msg2.set_content("Share your OTP and pay Rs 8,000 verification deposit to refund.desk7@mockupi within 2 hours.")

    raw_by_id = {b"1": msg1.as_bytes(), b"2": msg2.as_bytes()}

    class _FakeIMAP:
        def __init__(self, host: str, port: int, timeout: int = 15) -> None:
            self.host = host

        def login(self, user: str, password: str) -> tuple[str, list[bytes]]:
            if password != "valid-app-pass":
                raise imaplib.IMAP4.error("AUTHENTICATIONFAILED")
            return ("OK", [b"Logged in"])

        def select(self, mailbox: str, readonly: bool = True) -> tuple[str, list[bytes]]:
            return ("OK", [b"2"])

        def search(self, charset: object, *criteria: str) -> tuple[str, list[bytes]]:
            return ("OK", [b"1 2"])

        def fetch(self, num: bytes, parts: str) -> tuple[str, list[tuple[bytes, bytes]]]:
            return ("OK", [(b"1 (RFC822)", raw_by_id[num])])

        def logout(self) -> tuple[str, list[bytes]]:
            return ("BYE", [])

    monkeypatch.setattr("integrations.sentra.imap_reader.imaplib.IMAP4_SSL", _FakeIMAP)

    client = TestClient(create_demo_app())

    bad = client.post(
        "/sentra/fetch-inbox",
        headers=PIN,
        json={"email": "user@gmail.com", "app_password": "wrong"},
    )
    assert bad.status_code == 400
    assert "App Password" in bad.json()["detail"]

    ok = client.post(
        "/sentra/fetch-inbox",
        headers=PIN,
        json={"email": "user@gmail.com", "app_password": "valid-app-pass", "limit": 5},
    )
    assert ok.status_code == 200
    data = ok.json()
    assert data["count"] == 2
    # Newest first (UID 2 = PHISHING, UID 1 = SAFE)
    assert data["emails"][0]["scan"]["verdict"] == "PHISHING"
    assert data["emails"][1]["scan"]["verdict"] == "SAFE"


def test_fetch_inbox_never_sends_server_credentials_to_caller_host(monkeypatch: pytest.MonkeyPatch) -> None:
    import integrations.sentra.router as sentra_router

    monkeypatch.setenv("SENTRA_IMAP_USER", "owner@gmail.com")
    monkeypatch.setenv("SENTRA_IMAP_PASS", "server-held-secret")
    calls: list[dict] = []

    def fake_fetch(**kwargs):
        calls.append(kwargs)
        return []

    monkeypatch.setattr(sentra_router, "fetch_and_scan_inbox", fake_fetch)
    client = TestClient(create_demo_app())

    # A caller-chosen host with a blank password must not receive the server's password.
    probe = client.post("/sentra/fetch-inbox", headers=PIN,
                        json={"email": "x@evil.example", "imap_host": "imap.evil.example"})
    assert probe.status_code == 400
    sneaky = client.post("/sentra/fetch-inbox", headers=PIN, json={"imap_host": "imap.evil.example"})
    assert sneaky.status_code == 200
    assert calls == [{"email_address": "owner@gmail.com", "app_password": "server-held-secret",
                      "imap_host": "imap.gmail.com", "limit": 5}]
