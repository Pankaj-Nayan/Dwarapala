"""Hash-chained, tamper-evident audit recorder for Dwarapala decisions."""
from __future__ import annotations

import hashlib
import json
import logging
from threading import Lock

from pydantic import BaseModel, ConfigDict

from shared.contracts import Decision, PaymentRequest

_logger = logging.getLogger("dwarapala.audit")

GENESIS_PREV_HASH = "0" * 64


def _compute_record_hash(
    prev_hash: str,
    request: PaymentRequest,
    decision: Decision,
) -> str:
    """Compute SHA-256 over prev_hash + canonical JSON of request and decision."""
    payload = {
        "request": request.model_dump(mode="json"),
        "decision": decision.model_dump(mode="json"),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256((prev_hash + canonical).encode("utf-8")).hexdigest()


class AuditRecord(BaseModel):
    """Immutable hash-chained audit log entry."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    index: int
    prev_hash: str
    record_hash: str
    request: PaymentRequest
    decision: Decision


class AuditRecorder:
    """In-memory hash-chained decision log (the agent black box)."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._records: list[AuditRecord] = []

    def record(self, request: PaymentRequest, decision: Decision) -> AuditRecord:
        """Append a hash-chained record; tokens are stripped before storage."""
        sanitized_decision = decision.model_copy(update={"authorization_token": None})
        with self._lock:
            index = len(self._records)
            prev_hash = (
                GENESIS_PREV_HASH if index == 0 else self._records[-1].record_hash
            )
            record_hash = _compute_record_hash(prev_hash, request, sanitized_decision)
            entry = AuditRecord(
                index=index,
                prev_hash=prev_hash,
                record_hash=record_hash,
                request=request,
                decision=sanitized_decision,
            )
            self._records.append(entry)

        _logger.info(
            "payment_decision index=%d request_id=%s mandate_id=%s verdict=%s",
            entry.index,
            request.request_id,
            request.mandate_id,
            sanitized_decision.verdict.value,
        )
        return entry

    def entries(self) -> tuple[AuditRecord, ...]:
        """Return a snapshot of recorded audit entries, newest last."""
        with self._lock:
            return tuple(self._records)

    def verify_chain(self) -> tuple[bool, int | None]:
        """Verify hash chain integrity; return (ok, first_bad_index)."""
        with self._lock:
            for i, rec in enumerate(self._records):
                expected_prev = (
                    GENESIS_PREV_HASH if i == 0 else self._records[i - 1].record_hash
                )
                if rec.index != i or rec.prev_hash != expected_prev:
                    return (False, i)
                expected_hash = _compute_record_hash(
                    rec.prev_hash, rec.request, rec.decision
                )
                if rec.record_hash != expected_hash:
                    return (False, i)
        return (True, None)
