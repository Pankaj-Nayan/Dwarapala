"""Shared test setup.

Every test gets a distinct admin token (required by demo_server since v1.1)
and its own data directory, so admin sqlite files never land in the repo.
"""
from __future__ import annotations

import pytest

TEST_ADMIN_TOKEN = "admin-test-token-" + "q" * 47


@pytest.fixture(autouse=True)
def _admin_env(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setattr("demo_server.load_project_env", lambda: None)
    monkeypatch.setenv("DWARAPALA_ADMIN_TOKEN", TEST_ADMIN_TOKEN)
    monkeypatch.setenv("DWARAPALA_DATA_DIR", str(tmp_path / "data"))
