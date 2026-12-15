"""FastAPI router for Sentra features (/sentra/*)."""
from __future__ import annotations

import hmac
import os
from typing import Any

from fastapi import APIRouter, Header, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from integrations.sentra.imap_reader import (
    ImapAuthError,
    ImapConnectionError,
    fetch_and_scan_inbox,
)
from integrations.sentra.inbox_scanner import scan_message
from integrations.sentra.taint import TrustLevel, check_sink_allowed, classify_origin
from integrations.sentra.undo_buffer import HoldBuffer

DEMO_PIN_ENV = "DWARAPALA_DEMO_PIN"


class ScanInboxBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sender: str = Field(min_length=1, max_length=200)
    subject: str = Field(default="", max_length=200)
    body: str = Field(min_length=1, max_length=2000)
    attachments: list[str] = Field(default_factory=list)


class TaintCheckBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    origin: str = Field(min_length=1, max_length=64)
    sink: str = Field(min_length=1, max_length=64)
    has_oob_approval: bool = False


class HoldCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_type: str = Field(min_length=1, max_length=64)
    summary: str = Field(min_length=1, max_length=300)
    payload: dict[str, Any] = Field(default_factory=dict)
    origin: str = Field(default="external_page", max_length=64)


class FetchInboxBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(default="", max_length=200)
    app_password: str = Field(default="", max_length=200)
    imap_host: str = Field(default="imap.gmail.com", min_length=3, max_length=120)
    limit: int = Field(default=5, ge=1, le=10)


def _verify_pin(x_demo_pin: str | None) -> None:
    expected = os.environ.get(DEMO_PIN_ENV, "").strip()
    if (
        not expected
        or not x_demo_pin
        or not hmac.compare_digest(x_demo_pin.encode("utf-8"), expected.encode("utf-8"))
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing demo PIN",
        )


def create_sentra_router(hold_buffer: HoldBuffer | None = None) -> APIRouter:
    """Create the /sentra FastAPI router."""
    buffer = hold_buffer or HoldBuffer(hold_seconds=10.0)
    router = APIRouter()

    @router.post("/scan-inbox")
    def post_scan_inbox(
        body: ScanInboxBody,
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        _verify_pin(x_demo_pin)
        return scan_message(
            sender=body.sender,
            subject=body.subject,
            body=body.body,
            attachments=body.attachments,
        )

    @router.post("/fetch-inbox")
    def post_fetch_inbox(
        body: FetchInboxBody,
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        _verify_pin(x_demo_pin)
        email_addr = body.email.strip()
        app_pass = body.app_password.strip()
        imap_host = body.imap_host.strip()
        if not email_addr and not app_pass:
            # Server-held credentials are only ever sent to the server-chosen host,
            # never to a host named by the caller.
            email_addr = os.environ.get("SENTRA_IMAP_USER", "").strip()
            app_pass = os.environ.get("SENTRA_IMAP_PASS", "").strip()
            imap_host = os.environ.get("SENTRA_IMAP_HOST", "").strip() or "imap.gmail.com"
        if not email_addr or not app_pass:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Enter your email address and IMAP App Password.",
            )
        try:
            emails = fetch_and_scan_inbox(
                email_address=email_addr,
                app_password=app_pass,
                imap_host=imap_host,
                limit=body.limit,
            )
        except ImapAuthError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        except ImapConnectionError as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

        return {
            "email": email_addr,
            "count": len(emails),
            "emails": emails,
        }

    @router.post("/taint-check")
    def post_taint_check(
        body: TaintCheckBody,
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        _verify_pin(x_demo_pin)
        trust: TrustLevel = classify_origin(body.origin)
        return check_sink_allowed(
            trust,
            body.sink,
            has_oob_approval=body.has_oob_approval,
        )

    @router.post("/hold", status_code=status.HTTP_201_CREATED)
    def post_hold(
        body: HoldCreateBody,
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        _verify_pin(x_demo_pin)
        trust = classify_origin(body.origin)
        item = buffer.stage(
            action_type=body.action_type,
            summary=body.summary,
            payload=body.payload,
            origin_trust=trust,
        )
        return item.to_dict()

    @router.get("/holds")
    def get_holds(
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        _verify_pin(x_demo_pin)
        return {"holds": buffer.list_holds()}

    @router.get("/hold/{hold_id}")
    def get_hold(
        hold_id: str,
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        _verify_pin(x_demo_pin)
        item = buffer.get(hold_id)
        if item is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hold not found")
        return item.to_dict()

    @router.post("/hold/{hold_id}/cancel")
    def post_hold_cancel(
        hold_id: str,
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        _verify_pin(x_demo_pin)
        try:
            item = buffer.cancel(hold_id)
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
        return item.to_dict()

    @router.post("/hold/{hold_id}/commit")
    def post_hold_commit(
        hold_id: str,
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        _verify_pin(x_demo_pin)
        try:
            item = buffer.commit_if_ready(hold_id)
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
        return item.to_dict()

    return router
