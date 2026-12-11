from concurrent.futures import ThreadPoolExecutor

from tests.demo_harness.test_watch_insights import client, _env, PIN, _run
from tests.conftest import TEST_ADMIN_TOKEN
import pytest
from admin import thresholds

ADMIN = {"X-Dwarapala-Admin-Token": TEST_ADMIN_TOKEN}
REASON = {"reason": "Reviewed actual observation"}


def observation(client, value="upi://[invalid"):
    return client.post("/demo/check", headers=PIN, json={"kind": "qr", "value": value}).json()["report_key"]


def test_cases_labels_and_duplicate_concurrency(client):
    key = observation(client)
    body = {**REASON, "report_key": key, "title": "Review flagged QR"}
    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(lambda _: client.post("/admin/cases", headers=ADMIN, json=body), range(2)))
    assert sorted(r.status_code for r in responses) == [201, 409]
    case = next(r.json() for r in responses if r.status_code == 201)
    for state in ("investigating", "resolved", "dismissed", "open"):
        assert client.post(f"/admin/cases/{case['id']}/status", headers=ADMIN,
                           json={**REASON, "status": state}).json()["status"] == state
    assert client.post(f"/admin/cases/{case['id']}/notes", headers=ADMIN,
                       json={**REASON, "text": "Evidence reviewed"}).status_code == 200
    detail = client.get(f"/admin/cases/{case['id']}", headers=ADMIN).json()
    assert len(detail["history"]) == 6
    assert client.post("/admin/labels", headers=ADMIN,
                       json={**REASON, "report_key": key, "label": "correct"}).status_code == 200
    clean = observation(client, "upi://pay?pa=soundzone@mockupi")
    assert client.post("/admin/labels", headers=ADMIN,
                       json={**REASON, "report_key": clean, "label": "false_negative"}).status_code == 200
    metrics = client.get("/admin/learning", headers=ADMIN).json()
    assert metrics["precision"] == {"value": 1, "label_count": 1}
    assert metrics["recall"] == {"value": 0.5, "label_count": 2}
    assert metrics["label_count"] == 2
    assert client.app.state.admin_store.verify_audit()[0]


def test_decision_evidence_and_validation(client):
    _run(client, "megadeals_attack_8000.html")
    report = next(r for r in client.get("/admin/reports", headers=ADMIN).json()["reports"] if r["kind"] == "decision")
    record = client.get("/audit").json()[0]
    assert report["evidence"]["record_hash"] == record["record_hash"]
    assert report["evidence"]["audit_index"] == 0
    assert "transaction_id" in report["evidence"]
    assert client.post("/admin/cases", headers=ADMIN, json={**REASON, "report_key": "invented", "title": "Review"}).status_code == 404
    assert client.post("/admin/cases", headers=ADMIN, json={"reason": "bad", "report_key": report["key"], "title": "Review"}).status_code == 422
    assert client.post("/admin/labels", headers=ADMIN, json={**REASON, "report_key": report["key"], "label": "false_negative"}).status_code == 422


@pytest.mark.parametrize("changes", [{"check_red_min": 81}, {"check_red_min": 40, "check_amber_min": 45},
    {"default_speed_limit": True}, {"default_speed_limit": 1.5}, {"gateway_checks": []}, {"shield_cutoff": "0.2"}])
def test_invalid_thresholds(client, changes):
    assert client.post("/admin/thresholds", headers=ADMIN, json={**REASON, "changes": changes}).status_code == 422
    assert client.app.state.admin_store.verify_audit()[2] == 0


def test_threshold_suggestions_rollback_and_consumers(client):
    initial = client.get("/admin/thresholds", headers=ADMIN).json()["values"]
    suggestion = client.get("/admin/thresholds/suggestions", headers=ADMIN).json()["suggested"]
    assert not thresholds.loosened_keys(initial, suggestion)
    changed = client.post("/admin/thresholds", headers=ADMIN, json={**REASON, "changes": suggestion}).json()
    assert changed["values"] == suggestion
    response = client.post("/demo/mandate", headers=PIN, json={"category": "headphones", "max_amount_paise": 300000,
        "total_budget_paise": 300000, "allowed_merchants": ["soundzone"], "valid_hours": 1, "family_approval": True})
    assert response.status_code == 201
    mandate = client.app.state.store.get(response.json()["mandate_id"])
    assert mandate.approval_above_paise == suggestion["family_approval_paise"]
    assert mandate.max_payments_per_10min == suggestion["default_speed_limit"]
    rollback = client.post("/admin/thresholds/rollback", headers=ADMIN, json={**REASON, "audit_index": changed["audit_index"]})
    assert rollback.json()["values"] == initial
    assert client.post("/admin/thresholds/rollback", headers=ADMIN, json={**REASON, "audit_index": changed["audit_index"]}).status_code == 409


def test_trusted_reload_preserves_checks_and_authorization(client):
    data = client.get("/admin/trusted", headers=ADMIN).json()
    assert len(data["checks"]) == 13
    assert client.post("/admin/trusted/flagged", headers=ADMIN, json={**REASON, "vpa": "soundzone@mockupi", "operation": "add"}).status_code == 200
    blocked = _run(client, "soundzone_clean.html")
    assert blocked["verdict"] == "BLOCKED" and len(blocked["checks"]) == 13
    check = client.post("/demo/check", headers=PIN, json={"kind": "upi_id", "value": "soundzone@mockupi"}).json()
    assert check["level"] == "red"
    client.post("/admin/trusted/flagged", headers=ADMIN, json={**REASON, "vpa": "soundzone@mockupi", "operation": "remove"})
    assert _run(client, "soundzone_clean.html")["verdict"] == "AUTHORIZED"
    client.post("/admin/trusted/catalog", headers=ADMIN, json={**REASON, "merchant_id": "soundzone", "item_id": "sz-aeropulse-studio", "operation": "remove"})
    assert _run(client, "soundzone_clean.html")["verdict"] == "BLOCKED"


@pytest.mark.parametrize("body", [{"vpa": "sоundzone@mockupi", "operation": "add"},
    {"vpa": "someone @mockupi", "operation": "add"}, {"vpa": "abc", "operation": "remove"}])
def test_invalid_vpa(client, body):
    assert client.post("/admin/trusted/flagged", headers=ADMIN, json={**REASON, **body}).status_code == 422


@pytest.mark.parametrize("price", [0, -1, True, 1.1, "100"])
def test_invalid_catalog_price(client, price):
    assert client.post("/admin/trusted/catalog", headers=ADMIN, json={**REASON, "merchant_id": "soundzone",
        "item_id": "test", "operation": "add", "price_paise": price}).status_code == 422


def test_export_reset_and_health(client, monkeypatch):
    monkeypatch.setattr("admin.health.model_status", lambda: {"ollama_reachable": False, "pulled_models": []})
    _run(client, "soundzone_clean.html")
    chain = client.get("/audit").json()
    key = observation(client)
    client.post("/admin/cases", headers=ADMIN, json={**REASON, "title": "Review", "report_key": key})
    client.post("/admin/thresholds", headers=ADMIN, json={**REASON, "changes": {"check_red_min": 60}})
    exported = client.get("/admin/export", headers=ADMIN).json()
    assert len(exported["cases"]) == 1 and exported["admin_audit_verify"]["ok"]
    assert TEST_ADMIN_TOKEN not in str(exported)
    assert client.get("/admin/export").status_code == 401
    health = client.get("/admin/system-status", headers=ADMIN).json()
    assert health["blackbox"]["ok"] and health["ml_dsa"]["ok"]
    assert health["requests"] > 0 and health["errors"] > 0
    assert health["models"]["pulled_models"] == []
    assert client.post("/admin/reset", headers=PIN, json=REASON).status_code == 401
    assert client.post("/admin/reset", headers=ADMIN, json={"reason": " "}).status_code == 422
    assert client.post("/admin/reset", headers=ADMIN, json=REASON).status_code == 200
    assert client.get("/audit").json() == chain
    assert client.get("/admin/cases", headers=ADMIN).json()["cases"] == []
    assert client.get("/admin/thresholds", headers=ADMIN).json()["values"]["check_red_min"] == 60
    assert client.app.state.admin_store.verify_audit() == (True, None, 3)


def test_pending_approval_rechecks_registry(client):
    pending = _run(client, "beatmart_clean.html", family_approval=True)
    assert pending["verdict"] == "PENDING_APPROVAL"
    client.post("/admin/trusted/flagged", headers=ADMIN, json={**REASON, "vpa": "beatmart@mockupi", "operation": "add"})
    result = client.post("/approvals/" + pending["approval"]["request_id"],
                         headers={"X-Dwarapala-User-Token": "u" * 64}, json={"approve": True})
    assert result.status_code == 200
    assert result.json()["decision"]["verdict"] == "BLOCKED"
    assert len(result.json()["decision"]["checks"]) == 13
    assert result.json()["transaction"] is None


def test_reload_failure_rolls_back_write_and_audit(client, monkeypatch):
    from admin import trusted
    original = trusted.build
    calls = 0

    def fail_candidate(store):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise ValueError("invalid snapshot")
        return original(store)

    monkeypatch.setattr(trusted, "build", fail_candidate)
    response = client.post("/admin/trusted/flagged", headers=ADMIN,
                           json={**REASON, "vpa": "soundzone@mockupi", "operation": "add"})
    assert response.status_code == 503
    assert client.app.state.admin_store.flagged_overlay() == {}
    assert client.app.state.admin_store.verify_audit()[2] == 0
    assert _run(client, "soundzone_clean.html")["verdict"] == "AUTHORIZED"


def test_all_admin_routes_reject_wrong_tokens(client):
    for path, operations in client.app.openapi()["paths"].items():
        if not path.startswith("/admin"):
            continue
        for method in operations:
            for value in ("incorrect", "u" * 64, "2468"):
                response = client.request(method.upper(), path.replace("{case_id}", "case-x"),
                    headers={"X-Dwarapala-Admin-Token": value}, json={})
                assert response.status_code == 401, (method, path)


def test_export_redacts_known_secrets_and_metrics_relabel(client, monkeypatch):
    monkeypatch.setattr("admin.health.model_status", lambda: {})
    key = observation(client)
    client.post("/admin/cases", headers=ADMIN,
                json={**REASON, "title": "Token " + TEST_ADMIN_TOKEN, "report_key": key})
    for label in ("correct", "false_positive"):
        assert client.post("/admin/labels", headers=ADMIN, json={**REASON, "label": label, "report_key": key}).status_code == 200
    result = client.get("/admin/learning", headers=ADMIN).json()
    assert result["label_count"] == 1 and result["counts"]["fp"] == 1
    assert result["precision"]["value"] == 0 and result["recall"]["value"] is None
    exported = client.get("/admin/export", headers=ADMIN)
    assert TEST_ADMIN_TOKEN not in exported.text
    assert "[redacted]" in exported.text


def test_persistence_and_full_case_history(client, tmp_path):
    from admin import AdminStore
    from demo_server import create_demo_app
    from fastapi.testclient import TestClient
    path = str(tmp_path / "persist.sqlite3")
    first = TestClient(create_demo_app(admin_store=AdminStore(path)))
    key = observation(first)
    created = first.post("/admin/cases", headers=ADMIN, json={**REASON, "title": "Persistent evidence", "report_key": key}).json()
    for index in range(205):
        first.app.state.admin_store.add_note(created["id"], "admin", str(index), audit={
            "actor": "admin", "action": "case.note", "target": "cases/" + created["id"],
            "before": None, "after": str(index), "reason": "Persistence test"})
    first.app.state.admin_store.close()
    second = TestClient(create_demo_app(admin_store=AdminStore(path)))
    assert len(second.get("/admin/cases/" + created["id"], headers=ADMIN).json()["history"]) == 206
    assert second.post("/admin/cases", headers=ADMIN, json={**REASON, "title": "Duplicate", "report_key": key}).status_code == 409
    assert second.app.state.admin_store.verify_audit()[0]
    second.app.state.admin_store.close()
