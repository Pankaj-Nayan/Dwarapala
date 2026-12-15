"""Hash-chained, tamper-evident audit recorder for Dwarapala decisions."""
from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable, Iterable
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
    """Hash-chained decision log with optional durable append storage."""

    def __init__(self, records: Iterable[AuditRecord] = (),
                 persist: Callable[[int, str], None] | None = None) -> None:
        self._lock = Lock()
        self._records = list(records)
        self._persist = persist
        self._writable = self.verify_chain()[0]

    def record(self, request: PaymentRequest, decision: Decision) -> AuditRecord:
        """Append a hash-chained record; tokens are stripped before storage."""
        sanitized_decision = decision.model_copy(update={"authorization_token": None})
        with self._lock:
            if not self._writable:
                raise RuntimeError("Cannot append to a broken audit chain")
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
            if self._persist:
                self._persist(index, entry.model_dump_json())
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
        return self.verify_snapshot(self.entries())

    @staticmethod
    def verify_snapshot(records: tuple[AuditRecord, ...]) -> tuple[bool, int | None]:
        """Verify the same immutable snapshot a reader is about to use."""
        prev_hash = GENESIS_PREV_HASH
        for index, record in enumerate(records):
            if record.index != index or record.prev_hash != prev_hash:
                return False, index
            if record.record_hash != _compute_record_hash(prev_hash, record.request, record.decision):
                return False, index
            prev_hash = record.record_hash
        return True, None
