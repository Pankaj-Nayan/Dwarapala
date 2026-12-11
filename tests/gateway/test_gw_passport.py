"""Tests for the Mandate Passport (ML-DSA-65 signature, mandate_signature_valid check)."""
from __future__ import annotations

import base64
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from agent import gateway_client
from demo_server import create_demo_app
from gateway.passport import MandatePassport, canonical_mandate_bytes
from payment_sandbox.sandbox import reset_ledger
from shared.contracts import (
    AUTH_SECRET_ENV,
    CHECK_NAMES,
    Mandate,
    PaymentRequest,
    PaymentResponse,
)

TEST_PIN = "2468"
PIN = {"X-Demo-Pin": TEST_PIN}
NOW = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_ledger()
    monkeypatch.setenv(AUTH_SECRET_ENV, "p" * 64)
    monkeypatch.setenv("DWARAPALA_USER_TOKEN", "u" * 64)
    monkeypatch.setenv("DWARAPALA_DEMO_PIN", TEST_PIN)


def _mandate() -> Mandate:
    return Mandate(
        mandate_id="m-passport",
        purpose="Wireless headphones",
        allowed_categories=("headphones",),
        allowed_merchants=("soundzone",),
        max_amount_paise=300_000,
        total_budget_paise=300_000,
        created_at=NOW,
        expires_at=NOW + timedelta(hours=24),
    )


def test_canonical_bytes_are_sorted_compact_json() -> None:
    m = _mandate()
    expected = json.dumps(m.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    assert canonical_mandate_bytes(m) == expected.encode("utf-8")


def test_sign_verify_round_trip() -> None:
    passport = MandatePassport()
    m = _mandate()
    record = passport.sign(m)
    assert passport.verify_bytes(canonical_mandate_bytes(m), record.signature).valid
    fast = passport.check(m, record)
    assert fast.valid and not fast.ran_ml_dsa


@pytest.mark.parametrize("index", [0, 1, 17, 40, -1])
def test_one_flipped_byte_fails_verification(index: int) -> None:
    passport = MandatePassport()
    m = _mandate()
    record = passport.sign(m)
    data = bytearray(canonical_mandate_bytes(m))
    data[index] ^= 0x01
    assert passport.verify_bytes(bytes(data), record.signature).valid is False


def test_changed_mandate_fails_and_runs_full_verify() -> None:
    passport = MandatePassport()
    m = _mandate()
    record = passport.sign(m)
    changed = m.model_copy(update={"max_amount_paise": 900_000})
    result = passport.check(changed, record)
    assert result.valid is False and result.ran_ml_dsa is True


def test_missing_record_or_mandate_fails_closed() -> None:
    passport = MandatePassport()
    m = _mandate()
    assert passport.check(m, None).valid is False
    assert passport.check(None, passport.sign(m)).valid is False


def test_signature_from_another_key_fails() -> None:
    m = _mandate()
    record = MandatePassport().sign(m)
    assert MandatePassport().verify_bytes(canonical_mandate_bytes(m), record.signature).valid is False


# ---------- through the demo server ----------


def _wired_client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    client = TestClient(create_demo_app())

    def _create(mandate: Mandate, user_token: str | None = None) -> Mandate:
        resp = client.post(
            "/mandates",
            headers={"X-Dwarapala-User-Token": user_token or ""},
            json=mandate.model_dump(mode="json"),
        )
        assert resp.status_code == 201
        return Mandate.model_validate(resp.json())

    def _submit(req: PaymentRequest) -> PaymentResponse:
        resp = client.post("/payment-requests", json=req.model_dump(mode="json"))
        assert resp.status_code == 200
        return PaymentResponse.model_validate(resp.json())

    monkeypatch.setattr(gateway_client, "create_mandate", _create)
    monkeypatch.setattr(gateway_client, "submit", _submit)
    return client


def _lock(client: TestClient) -> str:
    resp = client.post(
        "/demo/mandate",
        headers=PIN,
        json={
            "category": "headphones",
            "max_amount_paise": 300_000,
            "total_budget_paise": 1_000_000,
            "allowed_merchants": ["soundzone"],
            "valid_hours": 24,
        },
    )
    assert resp.status_code == 201
    return resp.json()["mandate_id"]


def _buy(client: TestClient, mandate_id: str) -> dict:
    return client.post(
        "/demo/run",
        headers=PIN,
        json={"page": "soundzone_clean.html", "agent": "scripted", "guard": "on", "mandate_id": mandate_id},
    ).json()


def test_passport_endpoint_returns_public_material_only(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _wired_client(monkeypatch)
    assert client.get("/demo/passport").json() == {"supported": True}
    assert client.get("/demo/capabilities").json()["modules"]["passport"] is True
    mandate_id = _lock(client)

    assert client.get(f"/demo/mandate/{mandate_id}/passport").status_code == 401
    resp = client.get(f"/demo/mandate/{mandate_id}/passport", headers=PIN)
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) == {
        "algorithm",
        "public_key_b64",
        "signature_b64",
        "mandate_json",
        "verified",
        "timings_ms",
    }
    assert body["algorithm"] == "ML-DSA-65"
    assert body["verified"] is True
    passport: MandatePassport = client.app.state.passport
    assert base64.b64decode(body["public_key_b64"]) == passport.public_key
    assert len(base64.b64decode(body["signature_b64"])) == 3309  # ML-DSA-65 signature size
    assert json.loads(body["mandate_json"])["mandate_id"] == mandate_id

    secret = passport._MandatePassport__secret_key  # type: ignore[attr-defined]
    raw = resp.text
    assert base64.b64encode(secret).decode() not in raw
    assert secret.hex() not in raw


def test_tamper_copy_fails_but_payments_still_work(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _wired_client(monkeypatch)
    mandate_id = _lock(client)
    resp = client.post(
        f"/demo/mandate/{mandate_id}/passport/tamper", headers=PIN, json={"byte_index": 5}
    )
    assert resp.status_code == 200
    assert resp.json()["verified"] is False
    assert resp.json()["applied"] is False
    assert _buy(client, mandate_id)["verdict"] == "AUTHORIZED"


def test_apply_tamper_blocks_next_payment_on_signature_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _wired_client(monkeypatch)
    mandate_id = _lock(client)
    resp = client.post(
        f"/demo/mandate/{mandate_id}/passport/tamper",
        headers=PIN,
        json={"byte_index": 0, "apply": True},
    )
    assert resp.status_code == 200
    assert resp.json()["verified"] is False and resp.json()["applied"] is True
    assert client.app.state.store.get(mandate_id).max_amount_paise == 900_000

    result = _buy(client, mandate_id)
    assert result["verdict"] == "BLOCKED"
    failed = [c["check"] for c in result["checks"] if not c["passed"]]
    assert failed == ["mandate_signature_valid"]
    assert len(result["checks"]) == len(CHECK_NAMES)

    after = client.get(f"/demo/mandate/{mandate_id}/passport", headers=PIN).json()
    assert after["verified"] is False


def test_tamper_rejects_bad_input_and_unknown_mandate(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _wired_client(monkeypatch)
    mandate_id = _lock(client)
    url = f"/demo/mandate/{mandate_id}/passport/tamper"
    assert client.post(url, json={"byte_index": 1}).status_code == 401
    assert client.post(url, headers=PIN, json={"byte_index": -1}).status_code == 422
    assert client.post(url, headers=PIN, json={"byte_index": 1, "x": 1}).status_code == 422
    assert (
        client.post("/demo/mandate/nope/passport/tamper", headers=PIN, json={"byte_index": 1}).status_code
        == 404
    )
