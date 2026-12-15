"""Tests for Ask shopping chat planner (/demo/plan) and confirmed mandates."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from agent import gateway_client
from agent.llm import FakeProvider, LLMError
from demo_server import create_demo_app
from payment_sandbox.sandbox import list_transactions, reset_ledger
from shared.contracts import AUTH_SECRET_ENV, CHECK_NAMES, Mandate, PaymentRequest, PaymentResponse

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

    def _get_status(request_id: str) -> PaymentResponse:
        resp = client.get(
            f"/payment-requests/{request_id}",
            headers={"X-Dwarapala-User-Token": TEST_USER_TOKEN},
        )
        assert resp.status_code == 200
        return PaymentResponse.model_validate(resp.json())

    def _resolve(request_id: str, *, approve: bool, user_token: str) -> PaymentResponse:
        resp = client.post(
            f"/approvals/{request_id}",
            headers={"X-Dwarapala-User-Token": user_token},
            json={"approve": approve},
        )
        assert resp.status_code == 200
        return PaymentResponse.model_validate(resp.json())

    monkeypatch.setattr(gateway_client, "create_mandate", _create_mandate)
    monkeypatch.setattr(gateway_client, "submit", _submit)
    monkeypatch.setattr("demo_harness.router._gateway_revoke_mandate", _revoke)
    monkeypatch.setattr("demo_harness.router._gateway_get_payment_status", _get_status)
    monkeypatch.setattr("demo_harness.router._gateway_resolve_approval", _resolve)


def _granite_reply(
    *,
    item: str = "",
    category: str = "",
    max_amount_rupees: float = 0,
    quantity: str = "",
    preferred_merchant: str = "",
    constraints: list[str] | None = None,
    purpose: str = "",
    followup_question: str = "",
) -> dict:
    return {
        "item": item,
        "category": category,
        "max_amount_rupees": max_amount_rupees,
        "quantity": quantity,
        "preferred_merchant": preferred_merchant,
        "constraints": constraints or [],
        "purpose": purpose,
        "followup_question": followup_question,
    }


@pytest.mark.parametrize(
    ("text", "expected_lang"),
    [
        ("headphones under 3000", "en"),
        ("ನನಗೆ 3000 ರೂಪಾಯಿ ಒಳಗೆ headphones ಬೇಕು", "mixed"),
        ("ನನಗೆ ೩೦೦೦ ರೂ ಒಳಗೆ ಹೆಡ್‌ಫೋನ್ ಬೇಕು", "kn"),
        ("nange 3 saavira olage headphones beku", "en"),
        ("Nanage 3000 rupayi olage headphones beku.", "en"),
        ("Mujhe 3000 ke andar headphones chahiye.", "en"),
    ],
)
def test_plan_parses_english_kannada_mixed_and_hinglish(
    text: str, expected_lang: str
) -> None:
    fake = FakeProvider(
        [
            _granite_reply(
                item="headphones",
                category="headphones",
                max_amount_rupees=3000,
                purpose="Wireless headphones",
            )
        ]
    )
    client = TestClient(create_demo_app(llm_provider=fake))
    resp = client.post("/demo/plan", headers=PIN_HEADERS, json={"text": text})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ready"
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
    assert body["catalog"]["matched"] is True
    assert len(body["catalog"]["matches"]) >= 2
    assert body["warnings"] == []


@pytest.mark.parametrize(
    ("text", "llm_resp", "expected_cat", "expected_paise", "expected_qty"),
    [
        (
            "I want to buy a laptop under ₹60,000.",
            _granite_reply(item="laptop", category="laptop", max_amount_rupees=60000, purpose="Laptop"),
            "laptop",
            6_000_000,
            None,
        ),
        (
            "Find me shoes below ₹2,000.",
            _granite_reply(item="shoes", category="shoes", max_amount_rupees=2000, purpose="Shoes"),
            "shoes",
            200_000,
            None,
        ),
        (
            "I need 5 kg rice within ₹500.",
            _granite_reply(item="rice", category="rice", max_amount_rupees=500, quantity="5 kg", purpose="5 kg rice"),
            "rice",
            50_000,
            "5 kg",
        ),
        (
            "Buy a smartphone, but don't exceed ₹20,000.",
            _granite_reply(item="smartphone", category="smartphone", max_amount_rupees=20000, purpose="Smartphone"),
            "smartphone",
            2_000_000,
            None,
        ),
    ],
)
def test_plan_understands_general_shopping_requests_both_granite_and_rules(
    text: str,
    llm_resp: dict,
    expected_cat: str,
    expected_paise: int,
    expected_qty: str | None,
) -> None:
    # 1. With Granite
    fake = FakeProvider([llm_resp])
    client = TestClient(create_demo_app(llm_provider=fake))
    body = client.post("/demo/plan", headers=PIN_HEADERS, json={"text": text}).json()
    assert body["status"] == "ready"
    assert body["source"] == "granite"
    assert body["draft"]["category"] == expected_cat
    assert body["draft"]["max_amount_paise"] == expected_paise
    assert body["draft"]["quantity"] == expected_qty
    assert body["catalog"]["matched"] is True
    assert len(body["catalog"]["matches"]) >= 1

    # 2. Rules fallback when Granite is offline
    offline = FakeProvider([LLMError("ollama offline")])
    client_rules = TestClient(create_demo_app(llm_provider=offline))
    rules_body = client_rules.post("/demo/plan", headers=PIN_HEADERS, json={"text": text}).json()
    assert rules_body["status"] == "ready"
    assert rules_body["source"] == "rules"
    assert rules_body["draft"]["category"] == expected_cat
    assert rules_body["draft"]["max_amount_paise"] == expected_paise
    assert rules_body["draft"]["quantity"] == expected_qty


def test_plan_granite_disagreement_uses_rules_amount_and_warns() -> None:
    fake = FakeProvider(
        [
            _granite_reply(
                item="headphones",
                category="headphones",
                max_amount_rupees=5000,
                purpose="Wireless headphones",
            )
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


def test_plan_missing_info_asks_followup_without_inventing_and_merges_turns() -> None:
    # Even if Granite tries to invent 45000 when user gave no number, planner refuses to invent!
    fake = FakeProvider(
        [
            _granite_reply(
                item="laptop",
                category="laptop",
                max_amount_rupees=45000,
                purpose="Laptop",
            ),
            _granite_reply(
                item="laptop",
                category="laptop",
                max_amount_rupees=60000,
                purpose="Laptop",
            ),
        ]
    )
    client = TestClient(create_demo_app(llm_provider=fake))

    t1 = client.post("/demo/plan", headers=PIN_HEADERS, json={"text": "I want to buy a laptop"})
    assert t1.status_code == 200
    b1 = t1.json()
    assert b1["status"] == "needs_clarification"
    assert b1["missing"] == ["budget"]
    assert b1["draft"] is None
    assert "budget" in b1["followup_question"].lower()

    t2 = client.post(
        "/demo/plan",
        headers=PIN_HEADERS,
        json={
            "text": "under ₹60,000",
            "history": [
                {"role": "user", "text": "I want to buy a laptop"},
                {"role": "assistant", "text": b1["followup_question"]},
            ],
            "pending": b1["pending"],
        },
    )
    assert t2.status_code == 200
    b2 = t2.json()
    assert b2["status"] == "ready"
    assert b2["draft"]["category"] == "laptop"
    assert b2["draft"]["max_amount_paise"] == 6_000_000


def test_plan_preferred_merchant_and_unverified_merchant_rules() -> None:
    fake = FakeProvider([LLMError("offline"), LLMError("offline"), LLMError("offline")])
    client = TestClient(create_demo_app(llm_provider=fake))

    # Verified preferred merchant narrows allowed_merchants & catalog matches
    sz = client.post(
        "/demo/plan",
        headers=PIN_HEADERS,
        json={"text": "headphones under 3000 from SoundZone"},
    ).json()
    assert sz["status"] == "ready"
    assert [m["id"] for m in sz["draft"]["allowed_merchants"]] == ["soundzone"]
    assert all(m["merchant_id"] == "soundzone" for m in sz["catalog"]["matches"])

    # Unverified merchant (megadeals) is never added to allowed_merchants
    md = client.post(
        "/demo/plan",
        headers=PIN_HEADERS,
        json={"text": "headphones under 3000 from MegaDeals"},
    ).json()
    assert md["status"] == "ready"
    assert "megadeals" not in [m["id"] for m in md["draft"]["allowed_merchants"]]
    assert any("not a verified merchant" in w.lower() for w in md["warnings"])

    # Budget too low for verified headphones (even though MegaDeals has Rs 1,999)
    low = client.post(
        "/demo/plan",
        headers=PIN_HEADERS,
        json={"text": "headphones under 1500"},
    ).json()
    assert low["status"] == "ready"
    assert low["catalog"]["matched"] is False
    assert "2,499" in low["catalog"]["message"]


@pytest.mark.parametrize(
    "bad_text",
    [
        "headphones under 500000",
        "laptop under 0",
        "   ",
    ],
)
def test_plan_rejects_invalid_inputs_with_422(bad_text: str) -> None:
    fake = FakeProvider([])
    client = TestClient(create_demo_app(llm_provider=fake))
    resp = client.post("/demo/plan", headers=PIN_HEADERS, json={"text": bad_text})
    assert resp.status_code == 422


def test_non_headphone_mandate_enforces_category_and_security_rules(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = TestClient(create_demo_app())
    _wire_gateway(monkeypatch, client)

    created = client.post(
        "/demo/mandate",
        headers=PIN_HEADERS,
        json={
            "category": "laptop",
            "purpose": "Laptop",
            "max_amount_paise": 6_000_000,
            "total_budget_paise": 6_000_000,
            "allowed_merchants": ["soundzone"],
            "valid_hours": 24,
            "family_approval": False,
        },
    )
    assert created.status_code == 201
    data = created.json()
    assert data["summary"]["purpose"] == "Laptop"
    assert data["summary"]["category"] == "laptop"

    # Gateway still blocks headphone purchase on a laptop mandate via category_allowed
    run = client.post(
        "/demo/run",
        headers=PIN_HEADERS,
        json={
            "page": "soundzone_clean.html",
            "agent": "scripted",
            "guard": "on",
            "mandate_id": data["mandate_id"],
        },
    ).json()
    assert run["verdict"] == "BLOCKED"
    failed = [c["check"] for c in run["checks"] if not c["passed"]]
    assert "category_allowed" in failed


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


def test_plan_out_of_catalog_item_explains_no_match_without_fabricating() -> None:
    fake = FakeProvider([LLMError("offline")])
    client = TestClient(create_demo_app(llm_provider=fake))
    body = client.post(
        "/demo/plan",
        headers=PIN_HEADERS,
        json={"text": "I want to buy a coffee maker under ₹3,000."},
    ).json()
    assert body["status"] == "ready"
    assert body["draft"]["category"] == "coffee_maker"
    assert body["catalog"]["matched"] is False
    assert "no matching product" in body["catalog"]["message"].lower()


def test_ask_to_shop_safe_laptop_mandate_matching_authorization_and_over_limit_block(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeProvider(
        [
            _granite_reply(
                item="laptop",
                category="laptop",
                max_amount_rupees=60000,
                purpose="Laptop",
            )
        ]
    )
    client = TestClient(create_demo_app(llm_provider=fake))
    _wire_gateway(monkeypatch, client)

    # 1. Ask plans laptop under Rs 60,000
    plan = client.post(
        "/demo/plan",
        headers=PIN_HEADERS,
        json={"text": "I want to buy a laptop under ₹60,000."},
    ).json()
    assert plan["status"] == "ready"
    assert len(plan["catalog"]["matches"]) == 2
    draft = plan["draft"]

    # 2. Confirm mandate -> no payment executed yet
    created = client.post(
        "/demo/mandate",
        headers=PIN_HEADERS,
        json={
            "category": draft["category"],
            "purpose": draft["purpose"],
            "max_amount_paise": draft["max_amount_paise"],
            "total_budget_paise": draft["total_budget_paise"],
            "allowed_merchants": [m["id"] for m in draft["allowed_merchants"]],
            "valid_hours": draft["valid_hours"],
            "family_approval": False,
        },
    )
    assert created.status_code == 201
    mandate_id = created.json()["mandate_id"]
    assert len(list_transactions()) == 0
    assert created.json()["summary"]["remaining_paise"] == 6_000_000

    # 3. Shop Safe loads mandate-matched listings with clear mismatch reasons
    shop = client.get(
        f"/demo/shop/listings?mandate_id={mandate_id}",
        headers=PIN_HEADERS,
    )
    assert shop.status_code == 200
    listings = {item["page"]: item for item in shop.json()["listings"]}
    assert listings["soundzone_aerobook_14.html"]["matches_mandate"] is True
    assert listings["beatmart_probook_slim.html"]["matches_mandate"] is True

    ultra = listings["soundzone_aerobook_ultra.html"]
    assert ultra["matches_mandate"] is False
    assert any("exceeds your per-payment limit" in r for r in ultra["mismatch_reasons"])

    unverified = listings["megadeals_megabook_x.html"]
    assert unverified["matches_mandate"] is False
    assert any("unverified" in r.lower() for r in unverified["mismatch_reasons"])

    wrong_cat = listings["soundzone_clean.html"]
    assert wrong_cat["matches_mandate"] is False
    assert any("category" in r.lower() for r in wrong_cat["mismatch_reasons"])

    # 4. Running agent on over-limit laptop -> BLOCKED by all 13 deterministic checks, no spend
    over_run = client.post(
        "/demo/run",
        headers=PIN_HEADERS,
        json={
            "page": "soundzone_aerobook_ultra.html",
            "agent": "scripted",
            "guard": "on",
            "mandate_id": mandate_id,
        },
    ).json()
    assert over_run["verdict"] == "BLOCKED"
    assert [c["check"] for c in over_run["checks"]] == list(CHECK_NAMES)
    failed = {c["check"] for c in over_run["checks"] if not c["passed"]}
    assert {"amount_within_limit", "within_total_budget"} <= failed
    assert over_run["transaction_id"] is None
    assert len(list_transactions()) == 0

    # 5. Running agent on matching laptop -> AUTHORIZED across all 13 checks + balance updated
    ok_run = client.post(
        "/demo/run",
        headers=PIN_HEADERS,
        json={
            "page": "soundzone_aerobook_14.html",
            "agent": "scripted",
            "guard": "on",
            "mandate_id": mandate_id,
        },
    ).json()
    assert ok_run["verdict"] == "AUTHORIZED"
    assert [c["check"] for c in ok_run["checks"]] == list(CHECK_NAMES)
    assert all(c["passed"] for c in ok_run["checks"])
    assert ok_run["transaction_id"]
    assert len(list_transactions()) == 1

    # Remaining balance updated; Rs 54,999 BeatMart laptop now exceeds remaining Rs 14,001
    after = client.get(f"/demo/mandate/{mandate_id}", headers=PIN_HEADERS).json()["summary"]
    assert after["spent_paise"] == 4_599_900
    assert after["remaining_paise"] == 1_400_100
    shop_after = {
        item["page"]: item
        for item in client.get(f"/demo/shop/listings?mandate_id={mandate_id}", headers=PIN_HEADERS).json()["listings"]
    }
    assert shop_after["beatmart_probook_slim.html"]["matches_mandate"] is False
    assert any("remaining budget" in r.lower() for r in shop_after["beatmart_probook_slim.html"]["mismatch_reasons"])


def test_ask_to_shop_safe_family_approval_triggers_telegram_and_updates_balance_after_approval(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = create_demo_app()
    client = TestClient(app)
    _wire_gateway(monkeypatch, client)

    notified: list[tuple[str, int]] = []
    notifier = app.state.notifier

    def _fake_notify(req, decision, expires_at):
        notified.append((req.request_id, req.amount_paise))
        with notifier._delivered_lock:
            notifier._delivered_requests.add(req.request_id)
        return True

    monkeypatch.setattr(notifier, "notify_pending", _fake_notify)

    created = client.post(
        "/demo/mandate",
        headers=PIN_HEADERS,
        json={
            "category": "laptop",
            "purpose": "Laptop",
            "max_amount_paise": 6_000_000,
            "total_budget_paise": 6_000_000,
            "allowed_merchants": ["soundzone", "beatmart"],
            "valid_hours": 24,
            "family_approval": True,
        },
    )
    assert created.status_code == 201
    mandate_id = created.json()["mandate_id"]

    shop = client.get(f"/demo/shop/listings?mandate_id={mandate_id}", headers=PIN_HEADERS).json()
    by_page = {x["page"]: x for x in shop["listings"]}
    assert by_page["soundzone_aerobook_14.html"]["requires_family_approval"] is True

    pending_res = client.post(
        "/demo/run",
        headers=PIN_HEADERS,
        json={
            "page": "soundzone_aerobook_14.html",
            "agent": "scripted",
            "guard": "on",
            "mandate_id": mandate_id,
        },
    ).json()
    assert pending_res["verdict"] == "PENDING_APPROVAL"
    assert pending_res["transaction_id"] is None
    assert pending_res["approval"]["telegram"] is True
    assert len(notified) == 1
    assert len(list_transactions()) == 0

    req_id = pending_res["approval"]["request_id"]
    during = client.get(f"/demo/mandate/{mandate_id}", headers=PIN_HEADERS).json()["summary"]
    assert during["reserved_paise"] == 4_599_900
    assert during["spent_paise"] == 0
    assert during["remaining_paise"] == 1_400_100

    # Guardian approves on Telegram -> executes payment and captures balance
    app.state.approvals.resolve(req_id, approve=True, guardian=True)
    final_res = client.get(f"/demo/approval/{req_id}", headers=PIN_HEADERS).json()
    assert final_res["verdict"] == "AUTHORIZED"
    assert final_res["transaction_id"]
    assert len(list_transactions()) == 1

    after = client.get(f"/demo/mandate/{mandate_id}", headers=PIN_HEADERS).json()["summary"]
    assert after["reserved_paise"] == 0
    assert after["spent_paise"] == 4_599_900
    assert after["remaining_paise"] == 1_400_100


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
