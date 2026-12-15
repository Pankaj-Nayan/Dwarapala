"""In-memory mandate store tracking mandates, spend, and seen request IDs."""
from __future__ import annotations

from datetime import datetime
from collections.abc import Iterable
from threading import Lock

from gateway.passport import PassportRecord
from shared.contracts import Mandate


class DuplicateMandateError(Exception):
    """Raised when creating a mandate whose ID already exists."""


class InvalidMandateError(ValueError):
    """Raised when mandate timestamps fail validation."""


def _has_timezone(dt: datetime) -> bool:
    return dt.tzinfo is not None and dt.utcoffset() is not None


class MandateStore:
    """Thread-safe in-memory store for mandates, cumulative spend, and request IDs."""

    def __init__(self, seen_requests: Iterable[str] = ()) -> None:
        self._lock = Lock()
        self._mandates: dict[str, Mandate] = {}
        self._spent_paise: dict[str, int] = {}
        self._budget_holds: dict[str, dict[str, int]] = {}
        self._revoked_mandates: set[str] = set()
        self._mandate_locks: dict[str, Lock] = {}
        self._seen_request_ids = set(seen_requests)
        # mandate_id -> {request_id: time} of executed (or approval-reserved) payments,
        # used by the within_payment_rate circuit breaker.
        self._payment_times: dict[str, dict[str, datetime]] = {}
        # mandate_id -> ML-DSA-65 Mandate Passport (signature + signed SHA-256)
        self._passports: dict[str, PassportRecord] = {}

    def lock_for(self, mandate_id: str) -> Lock:
        """Return the per-mandate lock, creating it safely under the store lock."""
        with self._lock:
            lock = self._mandate_locks.get(mandate_id)
            if lock is None:
                lock = Lock()
                self._mandate_locks[mandate_id] = lock
            return lock

    def create(self, mandate: Mandate, passport: PassportRecord | None = None) -> Mandate:
        """Validate and store a new user mandate with its passport signature."""
        if not _has_timezone(mandate.created_at) or not _has_timezone(mandate.expires_at):
            raise InvalidMandateError(
                "created_at and expires_at must include timezone information"
            )
        if mandate.expires_at <= mandate.created_at:
            raise InvalidMandateError("expires_at must be strictly after created_at")

        with self._lock:
            if mandate.mandate_id in self._mandates:
                raise DuplicateMandateError(
                    f"Mandate '{mandate.mandate_id}' already exists"
                )
            self._mandates[mandate.mandate_id] = mandate
            self._spent_paise[mandate.mandate_id] = 0
            if passport is not None:
                self._passports[mandate.mandate_id] = passport
        return mandate

    def get_passport(self, mandate_id: str) -> PassportRecord | None:
        """Return the passport stored next to the mandate, if any."""
        with self._lock:
            return self._passports.get(mandate_id)

    def simulate_storage_tamper(self, mandate_id: str, tampered: Mandate) -> None:
        """DEMO ONLY: overwrite a stored mandate in place, as a database attacker would.

        The passport is deliberately left unchanged, so the next payment fails
        mandate_signature_valid. There is no API route that edits mandates.
        """
        with self._lock:
            if mandate_id not in self._mandates or tampered.mandate_id != mandate_id:
                raise KeyError(f"Unknown mandate '{mandate_id}'")
            self._mandates[mandate_id] = tampered

    def get(self, mandate_id: str) -> Mandate | None:
        """Return the stored mandate or None if missing."""
        with self._lock:
            return self._mandates.get(mandate_id)

    def revoke(self, mandate_id: str) -> bool:
        """Mark an existing mandate as revoked. Returns False if unknown."""
        with self._lock:
            if mandate_id not in self._mandates:
                return False
            self._revoked_mandates.add(mandate_id)
            return True

    def is_revoked(self, mandate_id: str) -> bool:
        """Return True if the given mandate has been revoked by the user."""
        with self._lock:
            return mandate_id in self._revoked_mandates

    def get_spent(self, mandate_id: str) -> int:
        """Return budget committed by settled spending and outstanding reservations."""
        with self._lock:
            return self._spent_paise.get(mandate_id, 0) + sum(self._budget_holds.get(mandate_id, {}).values())

    def reserved_budget(self, mandate_id: str) -> int:
        with self._lock:
            return sum(self._budget_holds.get(mandate_id, {}).values())

    def payment_budget_hold(self, mandate_id: str, request_id: str) -> int:
        with self._lock:
            return self._budget_holds.get(mandate_id, {}).get(request_id, 0)

    def reserve_payment_budget(self, mandate_id: str, request_id: str, amount_paise: int) -> None:
        with self._lock:
            self._budget_holds.setdefault(mandate_id, {})[request_id] = amount_paise

    def finish_payment_budget(self, mandate_id: str, request_id: str, *, captured: bool) -> None:
        with self._lock:
            amount = self._budget_holds.get(mandate_id, {}).pop(request_id, None)
            if amount is None:
                return
            if captured:
                self._spent_paise[mandate_id] += amount
            else:
                self._payment_times.get(mandate_id, {}).pop(request_id, None)

    def add_spend(self, mandate_id: str, amount_paise: int) -> int:
        """Increment cumulative spend after a successful transaction or reservation."""
        if amount_paise <= 0:
            raise ValueError("amount_paise must be positive")
        with self._lock:
            if mandate_id not in self._mandates:
                raise KeyError(f"Unknown mandate '{mandate_id}'")
            new_total = self._spent_paise[mandate_id] + amount_paise
            self._spent_paise[mandate_id] = new_total
            return new_total

    def release_spend(self, mandate_id: str, amount_paise: int) -> int:
        """Release a previously reserved spend amount when an approval is denied/expired."""
        if amount_paise <= 0:
            raise ValueError("amount_paise must be positive")
        with self._lock:
            if mandate_id not in self._mandates:
                raise KeyError(f"Unknown mandate '{mandate_id}'")
            new_total = max(0, self._spent_paise[mandate_id] - amount_paise)
            self._spent_paise[mandate_id] = new_total
            return new_total

    def record_payment(self, mandate_id: str, request_id: str, at: datetime) -> None:
        """Record a payment that executed (or holds a family-approval reservation)."""
        with self._lock:
            if mandate_id not in self._mandates:
                raise KeyError(f"Unknown mandate '{mandate_id}'")
            self._payment_times.setdefault(mandate_id, {})[request_id] = at

    def release_payment(self, mandate_id: str, request_id: str) -> None:
        """Drop a reserved payment slot when an approval is denied, expires or fails."""
        with self._lock:
            self._payment_times.get(mandate_id, {}).pop(request_id, None)

    def count_payments_since(self, mandate_id: str, since: datetime, *, exclude: str | None = None) -> int:
        """Number of recorded payments for the mandate at or after `since`."""
        with self._lock:
            times = self._payment_times.get(mandate_id, {})
            return sum(1 for request_id, at in times.items() if request_id != exclude and at >= since)

    def consume_request_id(self, request_id: str) -> bool:
        """Mark request_id as seen and return True if it was already seen."""
        with self._lock:
            already_seen = request_id in self._seen_request_ids
            self._seen_request_ids.add(request_id)
            return already_seen
