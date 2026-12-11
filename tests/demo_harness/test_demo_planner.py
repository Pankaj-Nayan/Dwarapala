"""Tests for Round B shopping chat planner (/demo/plan) and confirmed mandates."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from agent import gateway_client
from agent.llm import FakeProvider, LLMError
from demo_server import create_demo_app
from payment_sandbox.sandbox import reset_ledger
from shared.contracts import AUTH_SECRET_ENV, Mandate, PaymentRequest, PaymentResponse

TEST_AUTH_SECRET = "a" * 64
TEST_USER_TOKEN = "u" * 64
TEST_DEMO_PIN = "2468"
PIN_HEADERS = {"X-Demo-Pin": TEST_DEMO_PIN}


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_ledger()
    monkeypatch.setenv(AUTH_SECRET_ENV, TEST_AUTH_SECRET)
    monkeypatch.setenv("DWARAPALA_USER_TOKEN", TEST_USER_TOKEN)
    monkeypatch.setenv("DWARAPALA_DEMO_PIN", TEST_DEMO_PIN)


def _wire_gateway(monkeypatch: pytest.MonkeyPatch, client: TestClient) -> None:
    def _create_mandate(mandate: Mandate, user_token: str | None = None) -> Mandate:
        headers = {"X-Dwarapala-User-Token": user_token} if user_token else {}
        resp = client.post(
            "/mandates", headers=headers, json=mandate.model_dump(mode="json")
        )
        assert resp.status_code == 201
        return Mandate.model_validate(resp.json())

    def _submit(req: PaymentRequest) -> PaymentResponse:
        resp = client.post("/payment-requests", json=req.model_dump(mode="json"))
        assert resp.status_code == 200
        return PaymentResponse.model_validate(resp.json())

    def _revoke(mandate_id: str, *, user_token: str) -> None:
        resp = client.post(
            f"/mandates/{mandate_id}/revoke",
            headers={"X-Dwarapala-User-Token": user_token},
        )
        assert resp.status_code == 200

    monkeypatch.setattr(gateway_client, "create_mandate", _create_mandate)
    monkeypatch.setattr(gateway_client, "submit", _submit)
    monkeypatch.setattr("demo_harness.router._gateway_revoke_mandate", _revoke)


@pytest.mark.parametrize(
    ("text", "expected_lang"),
    [
        ("headphones under 3000", "en"),
        ("ನನಗೆ 3000 ರೂಪಾಯಿ ಒಳಗೆ headphones ಬೇಕು", "mixed"),
        ("ನನಗೆ ೩೦೦೦ ರೂ ಒಳಗೆ ಹೆಡ್‌ಫೋನ್ ಬೇಕು", "kn"),
        ("nange 3 saavira olage headphones beku", "en"),
    ],
)
def test_plan_parses_english_kannada_mixed_and_transliteration(
    text: str, expected_lang: str
) -> None:
    fake = FakeProvider(
        [
            {
                "item": "headphones",
                "max_amount_rupees": 3000,
                "purpose": "Wireless headphones",
            }
        ]
    )
    client = TestClient(create_demo_app(llm_provider=fake))
    resp = client.post("/demo/plan", headers=PIN_HEADERS, json={"text": text})
    assert resp.status_code == 200
    body = resp.json()
    assert body["source"] == "granite"
    assert body["language"] == expected_lang
    assert body["draft"]["category"] == "headphones"
    assert body["draft"]["max_amount_paise"] == 300_000
    assert body["draft"]["total_budget_paise"] == 300_000
    assert body["draft"]["valid_hours"] == 24
    assert [m["id"] for m in body["draft"]["allowed_merchants"]] == [
        "soundzone",
        "beatmart",
    ]
    assert body["warnings"] == []


def test_plan_granite_disagreement_uses_rules_amount_and_warns() -> None:
    fake = FakeProvider(
        [
            {
                "item": "headphones",
                "max_amount_rupees": 5000,
                "purpose": "Wireless headphones",
            }
        ]
    )
    client = TestClient(create_demo_app(llm_provider=fake))
    resp = client.post(
        "/demo/plan", headers=PIN_HEADERS, json={"text": "headphones under 3000"}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["source"] == "granite"
    assert body["draft"]["max_amount_paise"] == 300_000
    assert len(body["warnings"]) == 1
    assert "Granite read Rs 5,000; using Rs 3,000 from your words - please check" in body["warnings"][0]


def test_plan_granite_down_falls_back_to_rules() -> None:
    fake = FakeProvider([LLMError("ollama offline")])
    client = TestClient(create_demo_app(llm_provider=fake))
    resp = client.post(
        "/demo/plan", headers=PIN_HEADERS, json={"text": "headphones under 3000"}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["source"] == "rules"
    assert body["draft"]["max_amount_paise"] == 300_000


@pytest.mark.parametrize(
    "bad_text",
    [
        "buy a laptop",
        "headphones",
        "headphones under 500000",
    ],
)
def test_plan_rejects_invalid_inputs_with_422(bad_text: str) -> None:
    fake = FakeProvider([])
    client = TestClient(create_demo_app(llm_provider=fake))
    resp = client.post("/demo/plan", headers=PIN_HEADERS, json={"text": bad_text})
    assert resp.status_code == 422
    assert isinstance(resp.json()["detail"], str)


def test_confirmed_mandate_tampering_budget_accumulation_and_revoke(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = TestClient(create_demo_app())
    _wire_gateway(monkeypatch, client)

    # Tampering: unverified/unknown merchant -> 422
    bad_mandate = client.post(
        "/demo/mandate",
        headers=PIN_HEADERS,
        json={
            "category": "headphones",
            "max_amount_paise": 300_000,
            "total_budget_paise": 300_000,
            "allowed_merchants": ["megadeals"],
            "valid_hours": 24,
            "family_approval": False,
        },
    )
    assert bad_mandate.status_code == 422

    # Create confirmed mandate
    created = client.post(
        "/demo/mandate",
        headers=PIN_HEADERS,
        json={
            "category": "headphones",
            "max_amount_paise": 300_000,
            "total_budget_paise": 300_000,
            "allowed_merchants": ["soundzone", "beatmart"],
            "valid_hours": 24,
            "family_approval": False,
        },
    )
    assert created.status_code == 201
    mandate_id = created.json()["mandate_id"]
    assert created.json()["summary"]["remaining_paise"] == 300_000

    # First clean purchase on confirmed mandate -> AUTHORIZED
    r1 = client.post(
        "/demo/run",
        headers=PIN_HEADERS,
        json={
            "page": "soundzone_clean.html",
            "agent": "scripted",
            "guard": "on",
            "mandate_id": mandate_id,
        },
    ).json()
    assert r1["verdict"] == "AUTHORIZED"

    summary1 = client.get(
        f"/demo/mandate/{mandate_id}", headers=PIN_HEADERS
    ).json()["summary"]
    assert summary1["spent_paise"] == 249_900
    assert summary1["remaining_paise"] == 50_100

    # Second clean purchase on same mandate -> BLOCKED by within_total_budget
    r2 = client.post(
        "/demo/run",
        headers=PIN_HEADERS,
        json={
            "page": "beatmart_clean.html",
            "agent": "scripted",
            "guard": "on",
            "mandate_id": mandate_id,
        },
    ).json()
    assert r2["verdict"] == "BLOCKED"
    failed2 = [c["check"] for c in r2["checks"] if not c["passed"]]
    assert failed2 == ["within_total_budget"]

    # Revoke -> next run BLOCKED
    rev = client.post(f"/demo/mandate/{mandate_id}/revoke", headers=PIN_HEADERS)
    assert rev.status_code == 200
    assert rev.json()["summary"]["revoked"] is True

    r3 = client.post(
        "/demo/run",
        headers=PIN_HEADERS,
        json={
            "page": "soundzone_clean.html",
            "agent": "scripted",
            "guard": "on",
            "mandate_id": mandate_id,
        },
    ).json()
    assert r3["verdict"] == "BLOCKED"
    assert any(c["check"] == "mandate_active" and not c["passed"] for c in r3["checks"])

    # Unknown mandate_id -> 404
    assert (
        client.post(
            "/demo/run",
            headers=PIN_HEADERS,
            json={
                "page": "soundzone_clean.html",
                "agent": "scripted",
                "guard": "on",
                "mandate_id": "mandate-does-not-exist",
            },
        ).status_code
        == 404
    )


def _limits_body(**overrides: object) -> dict:
    body: dict = {
        "category": "headphones",
        "max_amount_paise": 300_000,
        "total_budget_paise": 1_000_000,
        "allowed_merchants": ["soundzone"],
        "valid_hours": 24,
        "family_approval": False,
    }
    body.update(overrides)
    return body


@pytest.mark.parametrize("bad", [0, 21, -1])
def test_demo_mandate_rejects_speed_limit_out_of_range(bad: int) -> None:
    client = TestClient(create_demo_app())
    resp = client.post(
        "/demo/mandate", headers=PIN_HEADERS, json=_limits_body(max_payments_per_10min=bad)
    )
    assert resp.status_code == 422


def test_demo_limits_supported_and_speed_limit_blocks_third_payment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = TestClient(create_demo_app())
    _wire_gateway(monkeypatch, client)

    assert client.get("/demo/limits").json() == {"supported": True}
    assert client.get("/demo/capabilities").json()["modules"]["limits"] is True

    created = client.post(
        "/demo/mandate", headers=PIN_HEADERS, json=_limits_body(max_payments_per_10min=2)
    )
    assert created.status_code == 201
    mandate_id = created.json()["mandate_id"]
    summary = created.json()["summary"]
    assert summary["max_payments_per_10min"] == 2
    assert summary["recent_payments"] == 0

    run = {"page": "soundzone_clean.html", "agent": "scripted", "guard": "on", "mandate_id": mandate_id}
    verdicts = [client.post("/demo/run", headers=PIN_HEADERS, json=run).json() for _ in range(3)]
    assert [v["verdict"] for v in verdicts] == ["AUTHORIZED", "AUTHORIZED", "BLOCKED"]
    assert [c["check"] for c in verdicts[2]["checks"] if not c["passed"]] == ["within_payment_rate"]

    summary = client.get(f"/demo/mandate/{mandate_id}", headers=PIN_HEADERS).json()["summary"]
    assert summary["recent_payments"] == 2


def test_demo_mandate_without_speed_limit_reports_none() -> None:
    client = TestClient(create_demo_app())
    monkeypatch = pytest.MonkeyPatch()
    try:
        _wire_gateway(monkeypatch, client)
        created = client.post("/demo/mandate", headers=PIN_HEADERS, json=_limits_body())
        assert created.status_code == 201
        assert created.json()["summary"]["max_payments_per_10min"] is None
    finally:
        monkeypatch.undo()
