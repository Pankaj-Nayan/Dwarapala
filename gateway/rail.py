"""Payment rail protocol implemented by downstream payment sandboxes."""
from __future__ import annotations

from typing import Protocol, runtime_checkable

from shared.contracts import Decision, PaymentRequest, RazorpayTransaction, SandboxTransaction


@runtime_checkable
class PaymentRail(Protocol):
    """Port for executing gateway-authorized payments."""

    def execute(self, request: PaymentRequest, decision: Decision) -> SandboxTransaction | RazorpayTransaction:
        """Execute a payment authorized by the gateway and return a transaction record."""
        ...
