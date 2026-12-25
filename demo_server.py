"""Composition root for the Dwarapala demonstration server.

This module is the ONLY place that joins the trusted Dwarapala security
gateway to the downstream mock payment sandbox, mounts the demo harness
under /demo, serves the phone-app static UI under /app/, and wires the
optional Telegram family-approval poller.

Run with:
    uvicorn demo_server:create_demo_app --factory --port 8001
"""
from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware

import hmac

from admin import AdminStore, validate_admin_token_env
from admin.router import create_admin_routers
from admin.backend import create_backend_router
from admin.trusted import build as build_trusted
from admin.health import Health, Monitor
from admin import thresholds
from demo_harness.check import evaluate_check
from agent import gateway_client
from agent.llm import LLMProvider
from demo_harness import create_demo_router
from demo_harness.router import _validate_pin_env
from demo_harness.shield import GuardianProvider
from gateway.app import USER_TOKEN_ENV, create_app
from gateway.audit.recorder import AuditRecord, AuditRecorder
from integrations.agent_door import AgentDoor
from integrations.razorpay.router import RazorpayConfig, RazorpayPayments, create_razorpay_router
from integrations.speech import create_speech_router
from integrations.telegram import TelegramNotifier
from payment_sandbox.sandbox import execute_payment
from shared.config import load_project_env
from shared.contracts import (
    PAYMENT_RATE_WINDOW_SECONDS,
    Decision,
    PaymentRequest,
    RazorpayTransaction,
    SandboxTransaction,
)

_WEB_DIR = Path(__file__).resolve().parent / "web"


class _McpExactPath:
    """ASGI middleware: serve POST /mcp directly instead of a 307 to /mcp/.

    Some MCP clients do not re-send a POST body across a redirect.
    """

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope.get("type") == "http" and scope.get("path") == "/mcp":
            scope = dict(scope, path="/mcp/", raw_path=b"/mcp/")
        await self.app(scope, receive, send)


class SandboxRail:
    """Use the signed mandate's checkout mode to select the payment rail."""

    razorpay: RazorpayPayments

    def execute(self, request: PaymentRequest, decision: Decision) -> SandboxTransaction | RazorpayTransaction:
        mandate = self.razorpay.gateway.store.get(request.mandate_id)
        if mandate and mandate.checkout == "razorpay_test":
            return self.razorpay.execute(request, decision)
        return execute_payment(request, decision)


def _make_pin_guard() -> Any:
    from fastapi import HTTPException, status

    expected = _validate_pin_env().encode("utf-8")

    def require_pin(value: str | None) -> None:
        if value is None or not hmac.compare_digest(value.encode("utf-8"), expected):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or missing demo PIN")

    return require_pin


def create_demo_app(
    llm_provider: LLMProvider | None = None,
    guardian_provider: GuardianProvider | None = None,
    admin_store: AdminStore | None = None,
) -> FastAPI:
    """Create the gateway FastAPI app wired to sandbox, /demo API, and /app UI."""
    load_project_env()
    admin_token = validate_admin_token_env()  # fail at startup, like the other secrets
    razorpay_config = RazorpayConfig.from_env()
    admin_store = admin_store if admin_store is not None else AdminStore()
    audit = AuditRecorder(
        (AuditRecord.model_validate_json(record) for record in admin_store.gateway_audit_records()),
        persist=admin_store.append_gateway_audit,
    )
    telegram_notifier = TelegramNotifier()
    app_ref: dict[str, FastAPI] = {}

    def _mandate_summary(mandate_id: str) -> dict[str, Any] | None:
        """Read-only mandate view for MCP agents. No tokens, no signatures."""
        store = app_ref["app"].state.store
        mandate = store.get(mandate_id)
        if mandate is None:
            return None
        spent = store.get_spent(mandate_id)
        reserved = store.reserved_budget(mandate_id)
        since = datetime.now(timezone.utc) - timedelta(seconds=PAYMENT_RATE_WINDOW_SECONDS)
        return {
            "mandate_id": mandate.mandate_id,
            "purpose": mandate.purpose,
            "allowed_categories": list(mandate.allowed_categories),
            "allowed_merchants": list(mandate.allowed_merchants),
            "limit_paise": mandate.max_amount_paise,
            "budget_paise": mandate.total_budget_paise,
            "spent_paise": spent - reserved,
            "reserved_paise": reserved,
            "checkout": mandate.checkout,
            "remaining_paise": max(0, mandate.total_budget_paise - spent),
            "family_approval_above_paise": mandate.approval_above_paise,
            "max_payments_per_10min": mandate.max_payments_per_10min,
            "recent_payments": store.count_payments_since(mandate_id, since),
            "expires_at": mandate.expires_at.isoformat(),
            "revoked": store.is_revoked(mandate_id),
        }

    def advisory_check(kind, value):
        current_app = app_ref["app"]
        settings = thresholds.current(current_app.state.admin_store)
        return evaluate_check(kind, value, red_min=settings["check_red_min"], amber_min=settings["check_amber_min"],
                              trusted_data=current_app.state.registry.snapshot())

    agent_door = AgentDoor(summary_provider=_mandate_summary, check_provider=advisory_check,
                           gateway_user_token=os.environ.get(USER_TOKEN_ENV))
    mcp_app = agent_door.mcp.streamable_http_app()  # creates the session manager

    @asynccontextmanager
    async def _lifespan(fastapi_app: FastAPI) -> AsyncIterator[None]:
        # FastAPI does not run a mounted app's lifespan, so the MCP session
        # manager is started here, next to the Telegram poller.
        telegram_notifier.start()
        try:
            async with agent_door.mcp.session_manager.run():
                fastapi_app.state.mcp_running = True
                yield
        finally:
            fastapi_app.state.mcp_running = False
            telegram_notifier.stop()

    rail = SandboxRail()
    app = create_app(
        rail=rail,
        notifier=telegram_notifier,
        lifespan=_lifespan,
        audit=audit,
    )
    app_ref["app"] = app
    app.state.health = Health()
    app.state.model_providers = {"agent": type(llm_provider).__name__ if llm_provider else "OllamaProvider",
                                 "guardian": type(guardian_provider).__name__ if guardian_provider else "OllamaGuardian"}
    app.add_middleware(Monitor, health=app.state.health)
    app.state.agent_door = agent_door
    telegram_notifier.set_resolver(
        lambda request_id, approve: app.state.approvals.resolve(
            request_id, approve=approve, guardian=True
        )
    )

    @app.exception_handler(gateway_client.GatewayClientError)
    async def _gateway_unreachable(_request: Request, _exc: Exception) -> JSONResponse:
        # Fail closed and say so: no gateway decision means nothing was authorized or paid.
        return JSONResponse(
            status_code=502,
            content={"detail": "The Dwarapala gateway could not be reached or refused the call. Nothing was paid."},
        )

    @app.get("/", include_in_schema=False)
    def root_redirect() -> RedirectResponse:
        return RedirectResponse(url="/app/landing.html")

    app.state.admin_store = admin_store
    app.state.razorpay = rail.razorpay = RazorpayPayments(razorpay_config, admin_store, app.state)
    thresholds.current(admin_store)  # Validate persisted settings before accepting traffic.
    app.state.registry = build_trusted(admin_store)
    app.include_router(
        create_demo_router(
            app.state.audit,
            llm_provider=llm_provider,
            notifier=telegram_notifier,
            guardian_provider=guardian_provider,
            admin_store=admin_store,
        ),
        prefix="/demo",
    )
    admin_router, admin_views = create_admin_routers(
        admin_store, admin_token=admin_token, require_pin=_make_pin_guard()
    )
    app.include_router(admin_router, prefix="/admin")
    app.include_router(admin_views, prefix="/demo")
    app.include_router(create_speech_router(_make_pin_guard()), prefix="/demo")
    app.include_router(create_backend_router(app, admin_token), prefix="/admin")
    app.mount("/mcp", mcp_app, name="mcp")  # Agent Door: MCP Streamable HTTP
    app.add_middleware(_McpExactPath)
    if _WEB_DIR.is_dir():
        # Gzip only the static web app (about 1.2 MB of JS/CSS uncompressed); API and MCP responses are untouched.
        app.mount("/app", GZipMiddleware(StaticFiles(directory=str(_WEB_DIR), html=True), minimum_size=1024), name="app")
    app.include_router(create_razorpay_router(rail.razorpay), prefix="/razorpay")
    from integrations.sentra import HoldBuffer, create_sentra_router
    app.state.sentra_holds = HoldBuffer(hold_seconds=10.0)
    app.include_router(create_sentra_router(app.state.sentra_holds), prefix="/sentra")  # Sentra
    return app


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(create_demo_app(), host="127.0.0.1", port=8001)
