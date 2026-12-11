"""HTTP routes for admin mode.

* ``/admin/*``: WRITE actions and exports. Every route needs
  ``X-Dwarapala-Admin-Token``; every write needs a ``reason`` and is recorded in
  the hash-chained admin audit log.
* ``/demo/admin-audit``: read-only view of that log for the app (demo PIN).

The demo PIN, the user token and the agent can never reach an /admin write.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, field_validator

from admin.auth import ADMIN_TOKEN_HEADER, make_admin_guard
from admin.store import AdminStore

PinGuard = Callable[[str | None], None]


def _no_control(value: str) -> str:
    if any(ord(ch) < 32 and ch not in "\n\t" or ord(ch) == 127 for ch in value):
        raise ValueError("Control characters are not allowed")
    return value.strip()


class AdminWrite(BaseModel):
    """Common fields for every admin write."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=5, max_length=500)
    actor: str = Field(default="admin", min_length=1, max_length=40)

    @field_validator("reason", "actor")
    @classmethod
    def _clean(cls, v: str) -> str:
        v = _no_control(v)
        if not v:
            raise ValueError("Must not be blank")
        return v

    @field_validator("reason")
    @classmethod
    def _reason_len(cls, v: str) -> str:
        if len(v) < 5:
            raise ValueError("Give a reason of at least 5 characters")
        return v


def audit_fields(body: AdminWrite, *, action: str, target: str, before: Any, after: Any,
                 highlight: bool = False) -> dict[str, Any]:
    return {
        "actor": body.actor,
        "action": action,
        "target": target,
        "before": before,
        "after": after,
        "reason": body.reason,
        "highlight": highlight,
    }


def create_admin_routers(
    store: AdminStore,
    *,
    admin_token: str,
    require_pin: PinGuard,
) -> tuple[APIRouter, APIRouter]:
    """Return (admin_router for /admin, views_router for /demo)."""
    require_admin = make_admin_guard(admin_token)
    admin = APIRouter()
    views = APIRouter()

    def _admin(x: str | None) -> None:
        require_admin(x)

    @admin.post("/session")
    def post_session(
        x_admin: str | None = Header(default=None, alias=ADMIN_TOKEN_HEADER),
    ) -> dict[str, object]:
        """Check an admin token (used by Settings → Admin mode). Writes nothing."""
        _admin(x_admin)
        ok, bad, count = store.verify_audit()
        return {"admin": True, "audit": {"ok": ok, "first_bad_index": bad, "count": count}}

    @admin.get("/audit")
    def get_admin_audit_full(
        limit: int = Query(default=200, ge=1, le=5000),
        x_admin: str | None = Header(default=None, alias=ADMIN_TOKEN_HEADER),
    ) -> dict[str, object]:
        _admin(x_admin)
        ok, bad, count = store.verify_audit()
        return {
            "entries": store.list_audit(limit=limit),
            "verify": {"ok": ok, "first_bad_index": bad, "count": count},
        }

    @views.get("/admin-audit")
    def get_admin_audit_view(
        target: str = Query(default="", max_length=80),
        limit: int = Query(default=50, ge=1, le=500),
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        """Read-only admin audit for one section (e.g. target=thresholds)."""
        require_pin(x_demo_pin)
        ok, bad, count = store.verify_audit()
        return {
            "entries": [{**entry, "before": None, "after": None, "reason": "Administrative change"}
                        for entry in store.list_audit(target or None, limit=limit)],
            "verify": {"ok": ok, "first_bad_index": bad, "count": count},
            "latest_hash": store.latest_audit_hash(),
        }

    def not_found(detail: str) -> HTTPException:
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)

    return admin, views
