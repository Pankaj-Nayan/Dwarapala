"""10-Second Hold & Undo Buffer for outbound actions (ported from Sentra)."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from threading import Lock
from typing import Any, Literal

from integrations.sentra.taint import TrustLevel

HoldStatus = Literal["HOLDING", "CANCELLED", "COMMITTED"]


@dataclass
class HeldAction:
    hold_id: str
    action_type: str
    summary: str
    payload: dict[str, Any]
    origin_trust: TrustLevel
    status: HoldStatus
    created_at: datetime
    release_at: datetime

    def to_dict(self, now: datetime | None = None) -> dict[str, object]:
        cur = now or datetime.now(timezone.utc)
        rem = max(0.0, (self.release_at - cur).total_seconds()) if self.status == "HOLDING" else 0.0
        return {
            "hold_id": self.hold_id,
            "action_type": self.action_type,
            "summary": self.summary,
            "payload": dict(self.payload),
            "origin_trust": self.origin_trust,
            "status": self.status,
            "created_at": self.created_at.isoformat(),
            "release_at": self.release_at.isoformat(),
            "remaining_seconds": round(rem, 1),
        }


class HoldBuffer:
    """Thread-safe 10-second hold & 1-tap undo buffer."""

    def __init__(self, hold_seconds: float = 10.0) -> None:
        self._hold_seconds = hold_seconds
        self._lock = Lock()
        self._items: dict[str, HeldAction] = {}

    def stage(
        self,
        *,
        action_type: str,
        summary: str,
        payload: dict[str, Any],
        origin_trust: TrustLevel = "LOW",
    ) -> HeldAction:
        now = datetime.now(timezone.utc)
        hold_id = f"hold_{uuid.uuid4().hex[:10]}"
        item = HeldAction(
            hold_id=hold_id,
            action_type=action_type,
            summary=summary,
            payload=dict(payload),
            origin_trust=origin_trust,
            status="HOLDING",
            created_at=now,
            release_at=now + timedelta(seconds=self._hold_seconds),
        )
        with self._lock:
            self._items[hold_id] = item
        return item

    def get(self, hold_id: str) -> HeldAction | None:
        with self._lock:
            return self._items.get(hold_id)

    def cancel(self, hold_id: str) -> HeldAction:
        with self._lock:
            item = self._items.get(hold_id)
            if item is None:
                raise KeyError(f"Unknown hold_id '{hold_id}'")
            if item.status == "COMMITTED":
                raise ValueError("Action already committed; cannot undo.")
            item.status = "CANCELLED"
            return item

    def commit_if_ready(self, hold_id: str, *, force_now: bool = False) -> HeldAction:
        now = datetime.now(timezone.utc)
        with self._lock:
            item = self._items.get(hold_id)
            if item is None:
                raise KeyError(f"Unknown hold_id '{hold_id}'")
            if item.status == "CANCELLED":
                raise ValueError("Action was cancelled during the 10-second undo window.")
            if item.status == "HOLDING" and (force_now or now >= item.release_at):
                item.status = "COMMITTED"
            return item

    def list_holds(self) -> list[dict[str, object]]:
        now = datetime.now(timezone.utc)
        with self._lock:
            return [item.to_dict(now) for item in reversed(list(self._items.values()))]

    def reset(self) -> None:
        with self._lock:
            self._items.clear()
