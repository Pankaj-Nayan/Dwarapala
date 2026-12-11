"""Notifier protocol for out-of-band family payment approvals."""
from __future__ import annotations

from datetime import datetime
from typing import Protocol, runtime_checkable

from shared.contracts import Decision, PaymentRequest


@runtime_checkable
class Notifier(Protocol):
    """Port for notifying a guardian when a payment requires family approval."""

    def notify_pending(
        self,
        request: PaymentRequest,
        decision: Decision,
        expires_at: datetime,
    ) -> bool:
        """Send an approval prompt. Return True if delivered to an external channel."""
        ...
