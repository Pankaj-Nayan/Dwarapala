"""FastAPI application factory for the Dwarapala security gateway."""
from __future__ import annotations

import os
from collections.abc import Callable
from datetime import datetime, timezone

from fastapi import FastAPI

from gateway.api import build_router
from gateway.audit import AuditRecorder
from gateway.mandate import MandateStore
from gateway.merchant_validation import init_trusted_registry
from gateway.rail import PaymentRail
from shared.contracts import AUTH_SECRET_ENV

_MIN_SECRET_LENGTH = 32


def _default_clock() -> datetime:
    return datetime.now(timezone.utc)


def create_app(
    rail: PaymentRail | None = None,
    clock: Callable[[], datetime] | None = None,
) -> FastAPI:
    """Create and configure the Dwarapala gateway FastAPI application."""
    secret = os.environ.get(AUTH_SECRET_ENV, "")
    if len(secret) < _MIN_SECRET_LENGTH:
        raise RuntimeError(
            f"Environment variable {AUTH_SECRET_ENV} must be set and at least "
            f"{_MIN_SECRET_LENGTH} characters long."
        )

    registry = init_trusted_registry()
    store = MandateStore()
    audit = AuditRecorder()
    effective_clock = clock if clock is not None else _default_clock

    app = FastAPI(title="Dwarapala Security Gateway")
    app.state.store = store
    app.state.audit = audit
    app.state.registry = registry

    app.include_router(
        build_router(
            store=store,
            audit=audit,
            secret=secret,
            clock=effective_clock,
            rail=rail,
        )
    )
    return app
