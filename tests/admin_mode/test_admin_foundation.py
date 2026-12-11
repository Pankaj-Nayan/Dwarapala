"""Admin mode foundation: token validation, /admin auth, hash-chained admin audit."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from admin import AdminStore
from admin.router import AdminWrite
from demo_server import create_demo_app
from shared.contracts import AUTH_SECRET_ENV
TEST_ADMIN_TOKEN = "admin-test-token-" + "q" * 47  # same as tests/conftest.py

AUTH = "m" * 64
USER = "u" * 64
PIN = "2468"


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(AUTH_SECRET_ENV, AUTH)
    monkeypatch.setenv("DWARAPALA_USER_TOKEN", USER)
    monkeypatch.setenv("DWARAPALA_DEMO_PIN", PIN)


@pytest.fixture()
def client() -> TestClient:
    return TestClient(create_demo_app(admin_store=AdminStore(":memory:")))


@pytest.mark.parametrize("value", [None, "short", AUTH, USER])
def test_startup_rejects_bad_admin_token(monkeypatch: pytest.MonkeyPatch, value: str | None) -> None:
    if value is None:
        monkeypatch.delenv("DWARAPALA_ADMIN_TOKEN", raising=False)
    else:
        monkeypatch.setenv("DWARAPALA_ADMIN_TOKEN", value)
    with pytest.raises(RuntimeError, match="DWARAPALA_ADMIN_TOKEN"):
        create_demo_app(admin_store=AdminStore(":memory:"))


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"X-Dwarapala-Admin-Token": "wrong-token-" + "z" * 40},
        {"X-Dwarapala-Admin-Token": PIN},
        {"X-Dwarapala-Admin-Token": USER},
        {"X-Dwarapala-Admin-Token": AUTH},
        {"X-Demo-Pin": PIN},
        {"X-Dwarapala-User-Token": USER},
        {"X-Demo-Pin": PIN, "X-Dwarapala-User-Token": USER},
    ],
)
def test_admin_routes_reject_everything_but_the_admin_token(client: TestClient, headers: dict[str, str]) -> None:
    assert client.post("/admin/session", headers=headers).status_code == 401
    assert client.get("/admin/audit", headers=headers).status_code == 401


def test_admin_session_accepts_the_admin_token(client: TestClient) -> None:
    resp = client.post("/admin/session", headers={"X-Dwarapala-Admin-Token": TEST_ADMIN_TOKEN})
    assert resp.status_code == 200
    assert resp.json()["admin"] is True


def test_every_admin_route_requires_the_token(client: TestClient) -> None:
    paths = client.app.openapi()["paths"]
    admin_routes = [
        (path, [m.upper() for m in ops]) for path, ops in paths.items() if path.startswith("/admin")
    ]
    assert admin_routes, "no /admin routes mounted"
    for path, methods in admin_routes:
        url = path.replace("{case_id}", "case-x").replace("{key}", "x")
        for method in methods:
            if method in ("HEAD", "OPTIONS"):
                continue
            resp = client.request(method, url, headers={"X-Demo-Pin": PIN}, json={})
            assert resp.status_code == 401, (method, path, resp.status_code)


def test_admin_audit_view_needs_pin(client: TestClient) -> None:
    assert client.get("/demo/admin-audit").status_code == 401
    body = client.get("/demo/admin-audit", headers={"X-Demo-Pin": PIN}).json()
    assert body["verify"]["ok"] is True and body["entries"] == []


def test_admin_write_requires_reason() -> None:
    with pytest.raises(ValidationError):
        AdminWrite(reason="no")
    with pytest.raises(ValidationError):
        AdminWrite(reason="     ")
    with pytest.raises(ValidationError):
        AdminWrite(reason="valid reason", extra_field=1)  # type: ignore[call-arg]
    assert AdminWrite(reason="  tighten for demo ").reason == "tighten for demo"


def _audit(store: AdminStore, n: int) -> None:
    for i in range(n):
        store.record(actor="admin", action="test", target=f"thresholds/{i}", before={"v": i},
                     after={"v": i + 1}, reason="unit test entry")


def test_admin_audit_is_hash_chained_and_detects_tampering(tmp_path: Path) -> None:
    db = tmp_path / "a.sqlite3"
    store = AdminStore(str(db))
    _audit(store, 3)
    assert store.verify_audit() == (True, None, 3)
    entries = store.list_audit()
    assert [e["idx"] for e in entries] == [2, 1, 0]
    assert entries[0]["prev_hash"] == entries[1]["record_hash"]
    assert store.list_audit("thresholds/1")[0]["after"] == {"v": 2}
    store.close()

    conn = sqlite3.connect(db)
    conn.execute("UPDATE admin_audit SET reason = 'edited later' WHERE idx = 1")
    conn.commit()
    conn.close()
    assert AdminStore(str(db)).verify_audit() == (False, 1, 3)


def test_admin_data_persists_across_restarts(tmp_path: Path) -> None:
    db = str(tmp_path / "p.sqlite3")
    _audit(AdminStore(db), 2)
    assert AdminStore(db).verify_audit() == (True, None, 2)


def test_agent_and_mcp_code_never_mention_the_admin_token() -> None:
    root = Path(__file__).resolve().parents[2]
    for folder in ("agent", "integrations/agent_door", "gateway", "payment_sandbox"):
        for py in (root / folder).rglob("*.py"):
            text = py.read_text(encoding="utf-8")
            assert "ADMIN_TOKEN" not in text and "Admin-Token" not in text, py
