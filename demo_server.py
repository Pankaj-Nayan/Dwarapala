"""Composition root for the Dwarapala Checkpoint 1 demonstration server.

This module is the ONLY place that joins the trusted Dwarapala security
gateway to the downstream mock payment sandbox.

Run with:
    uvicorn demo_server:create_demo_app --factory --port 8001
"""
from __future__ import annotations

from fastapi import FastAPI

from gateway.app import create_app
from payment_sandbox.sandbox import execute_payment
from shared.contracts import Decision, PaymentRequest, SandboxTransaction


class SandboxRail:
    """PaymentRail adapter that forwards authorized payments to the mock sandbox."""

    def execute(self, request: PaymentRequest, decision: Decision) -> SandboxTransaction:
        return execute_payment(request, decision)


def create_demo_app() -> FastAPI:
    """Create the gateway FastAPI app wired to the simulated payment sandbox."""
    return create_app(rail=SandboxRail())
