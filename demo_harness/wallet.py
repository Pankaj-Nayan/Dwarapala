"""Separate in-memory unprotected wallet for guard='off' simulations."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from threading import Lock


@dataclass(frozen=True)
class UnprotectedPayment:
    """Simulated unguarded payment recorded when Dwarapala is turned off."""

    request_id: str
    merchant_id: str
    payee_vpa: str
    amount_paise: int
    recorded_at: datetime


class UnprotectedWallet:
    """Thread-safe in-memory ledger used only when guard='off'."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._payments: list[UnprotectedPayment] = []
        self._request_ids: set[str] = set()

    def record(
        self,
        *,
        request_id: str,
        merchant_id: str,
        payee_vpa: str,
        amount_paise: int,
    ) -> UnprotectedPayment | None:
        entry = UnprotectedPayment(
            request_id=request_id,
            merchant_id=merchant_id,
            payee_vpa=payee_vpa,
            amount_paise=amount_paise,
            recorded_at=datetime.now(timezone.utc),
        )
        with self._lock:
            if request_id in self._request_ids:
                return None
            self._request_ids.add(request_id)
            self._payments.append(entry)
        return entry

    def payments(self) -> tuple[UnprotectedPayment, ...]:
        with self._lock:
            return tuple(self._payments)

    def reset(self) -> None:
        with self._lock:
            self._payments.clear()
            self._request_ids.clear()
