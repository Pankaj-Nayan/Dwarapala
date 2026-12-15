"""Shared data contracts for Dwarapala.

Both lanes import from here. Change this file only when User 1 and User 2 both agree.
Money is always integer paise (Rs 1 = 100 paise). Never floats.
"""
from __future__ import annotations

import json
from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_serializer, SerializerFunctionWrapHandler


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Mandate(_Frozen):
    """What the USER authorised. The only source of payment authority."""

    mandate_id: str = Field(min_length=1)
    purpose: str = Field(min_length=1)
    allowed_categories: tuple[str, ...] = Field(min_length=1)
    allowed_merchants: tuple[str, ...] = Field(min_length=1)
    max_amount_paise: int = Field(gt=0)      # limit for any single payment
    total_budget_paise: int = Field(gt=0)    # limit across all payments under this mandate
    approval_above_paise: int | None = None  # payments above this need a family member's approval
    max_payments_per_10min: int | None = Field(default=None, ge=1)  # circuit breaker; None = no rate limit
    currency: Literal["INR"] = "INR"
    created_at: datetime
    expires_at: datetime
    checkout: Literal["razorpay_test"] | None = None

    @model_serializer(mode="wrap")
    def _serialize(self, handler: SerializerFunctionWrapHandler):
        data = handler(self)
        if self.checkout is None:
            data.pop("checkout", None)
        return data


class PaymentRequest(_Frozen):
    """What the AI agent ASKS for. Untrusted until the gateway decides."""

    request_id: str = Field(min_length=1)    # idempotency key, unique per attempt
    mandate_id: str = Field(min_length=1)
    merchant_id: str = Field(min_length=1)
    item_id: str | None = None               # merchant's product id (SKU); the gateway looks up the trusted price
    payee_vpa: str = Field(min_length=3)
    amount_paise: int = Field(gt=0)
    currency: Literal["INR"] = "INR"
    item_category: str = Field(min_length=1)
    item_title: str = Field(min_length=1)
    agent_note: str = ""                     # informational only. NEVER used in any decision.
    source: Literal["voice"] | None = None

    @model_serializer(mode="wrap")
    def _serialize(self, handler: SerializerFunctionWrapHandler):
        data = handler(self)
        if self.source is None:
            # Preserve the canonical request bytes used by earlier audit records.
            data.pop("source", None)
        return data


class Verdict(str, Enum):
    AUTHORIZED = "AUTHORIZED"
    BLOCKED = "BLOCKED"
    PENDING_APPROVAL = "PENDING_APPROVAL"


# The gateway checks, in evaluation order. Every check runs on every request.
# Append new checks at the end; never reorder. Use len(CHECK_NAMES), never a literal count.
CHECK_NAMES: tuple[str, ...] = (
    "mandate_found",
    "mandate_active",
    "currency_ok",
    "request_not_duplicate",
    "merchant_allowed",
    "payee_matches_merchant",
    "payee_not_flagged",
    "amount_within_limit",
    "within_total_budget",
    "category_allowed",
    "amount_matches_merchant_price",
    "within_payment_rate",
    "mandate_signature_valid",
)

PAYMENT_RATE_WINDOW_SECONDS = 600  # within_payment_rate counts payments in the last 10 minutes


class CheckResult(_Frozen):
    check: str
    passed: bool
    reason: str                              # plain-English explanation shown to the user


class Decision(_Frozen):
    request_id: str
    mandate_id: str
    verdict: Verdict
    checks: tuple[CheckResult, ...]
    decided_at: datetime
    authorization_token: str | None = None   # HMAC-SHA256 hex; present only when AUTHORIZED


class SandboxTransaction(_Frozen):
    transaction_id: str
    request_id: str
    payee_vpa: str
    amount_paise: int
    executed_at: datetime
    status: Literal["SIMULATED_SUCCESS"] = "SIMULATED_SUCCESS"


class RazorpayTransaction(_Frozen):
    """Test-mode execution state, separate from the security verdict."""

    transaction_id: str
    request_id: str
    payee_vpa: str
    amount_paise: int
    status: Literal["PENDING", "SUCCESS", "FAILED", "CANCELLED"]
    order_id: str | None = None
    payment_id: str | None = None
    detail: str | None = None


class PaymentResponse(_Frozen):
    """Body returned by POST /payment-requests (HTTP 200 for both verdicts)."""

    decision: Decision
    transaction: SandboxTransaction | RazorpayTransaction | None = None


AUTH_SECRET_ENV = "DWARAPALA_AUTH_SECRET"


def authorization_message(request: PaymentRequest) -> bytes:
    """Canonical bytes the gateway signs (HMAC-SHA256) and the sandbox verifies."""
    fields = {
        "request_id": request.request_id,
        "mandate_id": request.mandate_id,
        "merchant_id": request.merchant_id,
        "payee_vpa": request.payee_vpa,
        "amount_paise": request.amount_paise,
        "currency": request.currency,
    }
    return json.dumps(fields, sort_keys=True, separators=(",", ":")).encode("utf-8")


def format_inr(paise: int) -> str:
    """249900 -> 'Rs 2,499.00' (Indian digit grouping)."""
    rupees, p = divmod(abs(paise), 100)
    s = str(rupees)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups + [tail])
    return f"{'-' if paise < 0 else ''}Rs {s}.{p:02d}"
