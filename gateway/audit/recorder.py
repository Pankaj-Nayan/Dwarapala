"""Audit recorder for payment requests and gateway decisions."""
from __future__ import annotations

import logging
from threading import Lock

from pydantic import BaseModel, ConfigDict

from shared.contracts import Decision, PaymentRequest

_logger = logging.getLogger("dwarapala.audit")


class AuditRecord(BaseModel):
    """Immutable audit log entry pairing a request with its gateway decision."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    request: PaymentRequest
    decision: Decision


class AuditRecorder:
    """In-memory and structured-log recorder for gateway decisions."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._records: list[AuditRecord] = []

    def record(self, request: PaymentRequest, decision: Decision) -> AuditRecord:
        """Record a request and decision; agent_note is kept for forensics only."""
        entry = AuditRecord(request=request, decision=decision)
        with self._lock:
            self._records.append(entry)
        _logger.info(
            "payment_decision request_id=%s mandate_id=%s verdict=%s",
            request.request_id,
            request.mandate_id,
            decision.verdict.value,
        )
        return entry

    def entries(self) -> tuple[AuditRecord, ...]:
        """Return a snapshot of recorded audit entries."""
        with self._lock:
            return tuple(self._records)
