"""Composition root for the Dwarapala demonstration server.

This module is the ONLY place that joins the trusted Dwarapala security
gateway to the downstream mock payment sandbox, mounts the demo harness
under /demo, and serves the phone-app static UI under /app/.

Run with:
    uvicorn demo_server:create_demo_app --factory --port 8001
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from agent.llm import LLMProvider
from demo_harness import create_demo_router
from gateway.app import create_app
from payment_sandbox.sandbox import execute_payment
from shared.contracts import Decision, PaymentRequest, SandboxTransaction

_WEB_DIR = Path(__file__).resolve().parent / "web"


class SandboxRail:
    """PaymentRail adapter that forwards authorized payments to the mock sandbox."""

    def execute(self, request: PaymentRequest, decision: Decision) -> SandboxTransaction:
        return execute_payment(request, decision)


def create_demo_app(llm_provider: LLMProvider | None = None) -> FastAPI:
    """Create the gateway FastAPI app wired to sandbox, /demo API, and /app UI."""
    app = create_app(rail=SandboxRail())
    app.include_router(
        create_demo_router(app.state.audit, llm_provider=llm_provider),
        prefix="/demo",
    )
    if _WEB_DIR.is_dir():
        app.mount("/app", StaticFiles(directory=str(_WEB_DIR), html=True), name="app")
    app.include_router(__import__("integrations.razorpay", fromlist=["create_razorpay_router"]).create_razorpay_router(), prefix="/razorpay")  # Razorpay
    return app
