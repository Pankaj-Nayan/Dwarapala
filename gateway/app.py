"""FastAPI application factory for the Dwarapala security gateway."""
from __future__ import annotations

import hmac
import os
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import datetime, timezone

from fastapi import FastAPI

from gateway.api import build_router
from gateway.api.routes import ApprovalManager
from gateway.audit import AuditRecorder
from gateway.mandate import MandateStore
from gateway.merchant_validation import init_trusted_registry
from gateway.notifier import Notifier
from gateway.passport import MandatePassport
from gateway.rail import PaymentRail
from shared.contracts import AUTH_SECRET_ENV

USER_TOKEN_ENV = "DWARAPALA_USER_TOKEN"
_MIN_SECRET_LENGTH = 32


def _default_clock() -> datetime:
    return datetime.now(timezone.utc)


def create_app(
    rail: PaymentRail | None = None,
    clock: Callable[[], datetime] | None = None,
    notifier: Notifier | None = None,
    lifespan: Callable[[FastAPI], AbstractAsyncContextManager[None]] | None = None,
) -> FastAPI:
    """Create and configure the Dwarapala gateway FastAPI application."""
    secret = os.environ.get(AUTH_SECRET_ENV, "")
    if len(secret) < _MIN_SECRET_LENGTH:
        raise RuntimeError(
            f"Environment variable {AUTH_SECRET_ENV} must be set and at least "
            f"{_MIN_SECRET_LENGTH} characters long."
        )

    user_token = os.environ.get(USER_TOKEN_ENV, "")
    if len(user_token) < _MIN_SECRET_LENGTH:
        raise RuntimeError(
            f"Environment variable {USER_TOKEN_ENV} must be set and at least "
            f"{_MIN_SECRET_LENGTH} characters long."
        )
    if hmac.compare_digest(user_token.encode("utf-8"), secret.encode("utf-8")):
        raise RuntimeError(
            f"{USER_TOKEN_ENV} must be different from {AUTH_SECRET_ENV}."
        )

    registry = init_trusted_registry()
    store = MandateStore()
    passport = MandatePassport()  # fresh ML-DSA-65 key pair per process, in memory only
    audit = AuditRecorder()
    effective_clock = clock if clock is not None else _default_clock
    approvals = ApprovalManager(
        store=store,
        audit=audit,
        secret_bytes=secret.encode("utf-8"),
        clock=effective_clock,
        rail=rail,
    )

    app = FastAPI(title="Dwarapala Security Gateway", lifespan=lifespan)
    app.state.store = store
    app.state.audit = audit
    app.state.registry = registry
    app.state.approvals = approvals
    app.state.notifier = notifier
    app.state.passport = passport

    app.include_router(
        build_router(
            store=store,
            audit=audit,
            secret=secret,
            user_token=user_token,
            clock=effective_clock,
            rail=rail,
            notifier=notifier,
            approvals=approvals,
            passport=passport,
        )
    )
    return app
