"""SIMULATED payment rail for Dwarapala.

No real money moves here and no real UPI or banking infrastructure is contacted.
This module simulates downstream payment execution only when presented with a
valid, single-use, gateway-issued HMAC-SHA256 authorization token bound to the
exact payment request.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import uuid
from datetime import datetime, timezone

from shared.contracts import (
    AUTH_SECRET_ENV,
    Decision,
    PaymentRequest,
    SandboxTransaction,
    Verdict,
    authorization_message,
)


class SandboxRejected(Exception):
    """Raised when the payment sandbox rejects an unverified or replayed request."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


_LEDGER: list[SandboxTransaction] = []
_EXECUTED_REQUEST_IDS: set[str] = set()


def execute_payment(request: PaymentRequest, decision: Decision) -> SandboxTransaction:
    """Execute a simulated payment if and only if the gateway decision is valid."""
    if decision.verdict != Verdict.AUTHORIZED:
        raise SandboxRejected(f"Decision verdict is {decision.verdict.value}, not AUTHORIZED.")

    if decision.request_id != request.request_id:
        raise SandboxRejected("Decision request_id does not match PaymentRequest request_id.")

    if decision.mandate_id != request.mandate_id:
        raise SandboxRejected("Decision mandate_id does not match PaymentRequest mandate_id.")

    if not decision.authorization_token:
        raise SandboxRejected("Missing authorization_token.")

    secret = os.environ.get(AUTH_SECRET_ENV)
    if not secret:
        raise SandboxRejected(f"Missing signing secret in environment variable {AUTH_SECRET_ENV}.")

    expected_token = hmac.new(
        secret.encode("utf-8"),
        authorization_message(request),
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(expected_token, decision.authorization_token):
        raise SandboxRejected("Invalid authorization_token signature.")

    if request.request_id in _EXECUTED_REQUEST_IDS:
        raise SandboxRejected(f"Replay detected: request_id {request.request_id} already executed.")

    tx = SandboxTransaction(
        transaction_id=f"sbx_{uuid.uuid4().hex}",
        request_id=request.request_id,
        payee_vpa=request.payee_vpa,
        amount_paise=request.amount_paise,
        executed_at=datetime.now(timezone.utc),
    )
    _EXECUTED_REQUEST_IDS.add(request.request_id)
    _LEDGER.append(tx)
    return tx


def list_transactions() -> list[SandboxTransaction]:
    """Return a shallow copy of all simulated transactions in the in-memory ledger."""
    return list(_LEDGER)


def reset_ledger() -> None:
    """Clear the in-memory transaction ledger and replay-tracking set."""
    _LEDGER.clear()
    _EXECUTED_REQUEST_IDS.clear()
