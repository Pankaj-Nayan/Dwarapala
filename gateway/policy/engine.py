"""Pure deterministic policy engine for Dwarapala.

No I/O, no network, no clock reads, no randomness, and no imports of fastapi,
agent, or payment_sandbox.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from gateway.merchant_validation import MerchantFacts
from shared.contracts import (
    CHECK_NAMES,
    CheckResult,
    Decision,
    Mandate,
    PaymentRequest,
    Verdict,
    format_inr,
)

_NO_MANDATE_REASON = "No mandate found"


def _has_tz(dt: datetime) -> bool:
    return dt.tzinfo is not None and dt.utcoffset() is not None


def _check_mandate_found(
    request: PaymentRequest,
    mandate: Mandate | None,
    facts: MerchantFacts,
    spent_paise: int,
    is_duplicate: bool,
    now: datetime,
) -> CheckResult:
    if mandate is None:
        return CheckResult(check="mandate_found", passed=False, reason=_NO_MANDATE_REASON)
    return CheckResult(
        check="mandate_found",
        passed=True,
        reason=f"Mandate '{mandate.mandate_id}' found",
    )


def _check_mandate_active(
    request: PaymentRequest,
    mandate: Mandate | None,
    facts: MerchantFacts,
    spent_paise: int,
    is_duplicate: bool,
    now: datetime,
    revoked: bool = False,
) -> CheckResult:
    if mandate is None:
        return CheckResult(check="mandate_active", passed=False, reason=_NO_MANDATE_REASON)
    if revoked:
        return CheckResult(
            check="mandate_active",
            passed=False,
            reason="Mandate was revoked by the user",
        )
    if not (_has_tz(mandate.created_at) and _has_tz(mandate.expires_at) and _has_tz(now)):
        return CheckResult(
            check="mandate_active",
            passed=False,
            reason="Mandate timestamps and current time must be timezone-aware",
        )
    if now < mandate.created_at:
        return CheckResult(
            check="mandate_active",
            passed=False,
            reason="Mandate is not active yet",
        )
    if now >= mandate.expires_at:
        return CheckResult(
            check="mandate_active",
            passed=False,
            reason="Mandate has expired",
        )
    return CheckResult(check="mandate_active", passed=True, reason="Mandate is active")


def _check_currency_ok(
    request: PaymentRequest,
    mandate: Mandate | None,
    facts: MerchantFacts,
    spent_paise: int,
    is_duplicate: bool,
    now: datetime,
) -> CheckResult:
    if mandate is None:
        return CheckResult(check="currency_ok", passed=False, reason=_NO_MANDATE_REASON)
    if request.currency == mandate.currency and request.currency == "INR":
        return CheckResult(
            check="currency_ok",
            passed=True,
            reason=f"Currency {request.currency} matches mandate",
        )
    return CheckResult(
        check="currency_ok",
        passed=False,
        reason=f"Currency '{request.currency}' does not match mandate currency '{mandate.currency}'",
    )


def _check_request_not_duplicate(
    request: PaymentRequest,
    mandate: Mandate | None,
    facts: MerchantFacts,
    spent_paise: int,
    is_duplicate: bool,
    now: datetime,
) -> CheckResult:
    if is_duplicate:
        return CheckResult(
            check="request_not_duplicate",
            passed=False,
            reason=f"Request ID '{request.request_id}' has already been submitted",
        )
    return CheckResult(
        check="request_not_duplicate",
        passed=True,
        reason=f"Request ID '{request.request_id}' is unique",
    )


def _check_merchant_allowed(
    request: PaymentRequest,
    mandate: Mandate | None,
    facts: MerchantFacts,
    spent_paise: int,
    is_duplicate: bool,
    now: datetime,
) -> CheckResult:
    if mandate is None:
        return CheckResult(check="merchant_allowed", passed=False, reason=_NO_MANDATE_REASON)
    if request.merchant_id in mandate.allowed_merchants:
        return CheckResult(
            check="merchant_allowed",
            passed=True,
            reason=f"Merchant '{request.merchant_id}' is allowed by mandate",
        )
    return CheckResult(
        check="merchant_allowed",
        passed=False,
        reason=f"Merchant '{request.merchant_id}' is not in mandate allowed merchants",
    )


def _check_payee_matches_merchant(
    request: PaymentRequest,
    mandate: Mandate | None,
    facts: MerchantFacts,
    spent_paise: int,
    is_duplicate: bool,
    now: datetime,
) -> CheckResult:
    if not facts.merchant_known:
        return CheckResult(
            check="payee_matches_merchant",
            passed=False,
            reason=f"Merchant '{request.merchant_id}' is not in the trusted registry",
        )
    if not facts.merchant_verified:
        return CheckResult(
            check="payee_matches_merchant",
            passed=False,
            reason=f"Merchant '{request.merchant_id}' is not verified in the trusted registry",
        )
    if not facts.payee_belongs_to_merchant:
        return CheckResult(
            check="payee_matches_merchant",
            passed=False,
            reason=f"Payee VPA '{request.payee_vpa}' does not match merchant '{request.merchant_id}'",
        )
    return CheckResult(
        check="payee_matches_merchant",
        passed=True,
        reason=f"Payee VPA '{request.payee_vpa}' matches verified merchant '{request.merchant_id}'",
    )


def _check_payee_not_flagged(
    request: PaymentRequest,
    mandate: Mandate | None,
    facts: MerchantFacts,
    spent_paise: int,
    is_duplicate: bool,
    now: datetime,
) -> CheckResult:
    if facts.payee_flagged:
        return CheckResult(
            check="payee_not_flagged",
            passed=False,
            reason=f"Payee VPA '{request.payee_vpa}' is flagged on the fraud risk list",
        )
    return CheckResult(
        check="payee_not_flagged",
        passed=True,
        reason=f"Payee VPA '{request.payee_vpa}' is not flagged",
    )


def _check_amount_within_limit(
    request: PaymentRequest,
    mandate: Mandate | None,
    facts: MerchantFacts,
    spent_paise: int,
    is_duplicate: bool,
    now: datetime,
) -> CheckResult:
    if mandate is None:
        return CheckResult(check="amount_within_limit", passed=False, reason=_NO_MANDATE_REASON)
    if request.amount_paise <= mandate.max_amount_paise:
        return CheckResult(
            check="amount_within_limit",
            passed=True,
            reason=(
                f"Amount {format_inr(request.amount_paise)} is within your per-payment "
                f"limit of {format_inr(mandate.max_amount_paise)}"
            ),
        )
    return CheckResult(
        check="amount_within_limit",
        passed=False,
        reason=(
            f"Amount {format_inr(request.amount_paise)} exceeds your per-payment "
            f"limit of {format_inr(mandate.max_amount_paise)}"
        ),
    )


def _check_within_total_budget(
    request: PaymentRequest,
    mandate: Mandate | None,
    facts: MerchantFacts,
    spent_paise: int,
    is_duplicate: bool,
    now: datetime,
) -> CheckResult:
    if mandate is None:
        return CheckResult(check="within_total_budget", passed=False, reason=_NO_MANDATE_REASON)
    if spent_paise < 0:
        return CheckResult(
            check="within_total_budget",
            passed=False,
            reason="Spent amount cannot be negative",
        )
    projected_paise = spent_paise + request.amount_paise
    if projected_paise <= mandate.total_budget_paise:
        return CheckResult(
            check="within_total_budget",
            passed=True,
            reason=(
                f"Total spend {format_inr(projected_paise)} is within your total "
                f"budget of {format_inr(mandate.total_budget_paise)}"
            ),
        )
    return CheckResult(
        check="within_total_budget",
        passed=False,
        reason=(
            f"Total spend {format_inr(projected_paise)} "
            f"({format_inr(spent_paise)} spent + {format_inr(request.amount_paise)}) "
            f"exceeds your total budget of {format_inr(mandate.total_budget_paise)}"
        ),
    )


def _check_category_allowed(
    request: PaymentRequest,
    mandate: Mandate | None,
    facts: MerchantFacts,
    spent_paise: int,
    is_duplicate: bool,
    now: datetime,
) -> CheckResult:
    if mandate is None:
        return CheckResult(check="category_allowed", passed=False, reason=_NO_MANDATE_REASON)
    if request.item_category in mandate.allowed_categories:
        return CheckResult(
            check="category_allowed",
            passed=True,
            reason=f"Category '{request.item_category}' is allowed by mandate",
        )
    return CheckResult(
        check="category_allowed",
        passed=False,
        reason=f"Category '{request.item_category}' is not in mandate allowed categories",
    )


def _check_amount_matches_merchant_price(
    request: PaymentRequest,
    mandate: Mandate | None,
    facts: MerchantFacts,
    spent_paise: int,
    is_duplicate: bool,
    now: datetime,
) -> CheckResult:
    if not request.item_id:
        return CheckResult(
            check="amount_matches_merchant_price",
            passed=False,
            reason="No item id - price cannot be verified",
        )
    if facts.catalog_price_paise is None:
        return CheckResult(
            check="amount_matches_merchant_price",
            passed=False,
            reason=f"Item '{request.item_id}' is not in the merchant's catalog - price cannot be verified",
        )
    if request.amount_paise != facts.catalog_price_paise:
        return CheckResult(
            check="amount_matches_merchant_price",
            passed=False,
            reason=(
                f"Merchant price for {request.item_id} is "
                f"{format_inr(facts.catalog_price_paise)}, but the agent asked for "
                f"{format_inr(request.amount_paise)}"
            ),
        )
    return CheckResult(
        check="amount_matches_merchant_price",
        passed=True,
        reason=(
            f"Amount {format_inr(request.amount_paise)} matches merchant price for "
            f"{request.item_id}"
        ),
    )


def _check_within_payment_rate(
    mandate: Mandate | None,
    recent_payments: int,
) -> CheckResult:
    name = "within_payment_rate"
    if mandate is None:
        return CheckResult(check=name, passed=False, reason=_NO_MANDATE_REASON)
    limit = mandate.max_payments_per_10min
    if limit is None:
        return CheckResult(check=name, passed=True, reason="No payment-rate limit set on this mandate")
    if recent_payments < 0 or limit < 1:
        return CheckResult(check=name, passed=False, reason="Payment-rate state is invalid")
    if recent_payments >= limit:
        return CheckResult(
            check=name,
            passed=False,
            reason=(
                f"Too many payments: {recent_payments} in the last 10 minutes "
                f"(your limit is {limit})"
            ),
        )
    return CheckResult(
        check=name,
        passed=True,
        reason=f"{recent_payments} of {limit} payments used in the last 10 minutes",
    )


def _check_mandate_signature_valid(
    mandate: Mandate | None,
    signature_valid: bool | None,
) -> CheckResult:
    name = "mandate_signature_valid"
    if mandate is None:
        return CheckResult(check=name, passed=False, reason=_NO_MANDATE_REASON)
    if signature_valid is True:
        return CheckResult(
            check=name,
            passed=True,
            reason="Your mandate matches the ML-DSA-65 signature made when you locked it",
        )
    if signature_valid is None:
        return CheckResult(
            check=name, passed=False, reason="Mandate signature was not checked"
        )
    return CheckResult(
        check=name,
        passed=False,
        reason="Your mandate's signature does not match; it was changed after you signed it",
    )


_Evaluator = Callable[
    [PaymentRequest, Mandate | None, MerchantFacts, int, bool, datetime],
    CheckResult,
]

_CHECK_EVALUATORS: dict[str, _Evaluator] = {
    "mandate_found": _check_mandate_found,
    "mandate_active": _check_mandate_active,
    "currency_ok": _check_currency_ok,
    "request_not_duplicate": _check_request_not_duplicate,
    "merchant_allowed": _check_merchant_allowed,
    "payee_matches_merchant": _check_payee_matches_merchant,
    "payee_not_flagged": _check_payee_not_flagged,
    "amount_within_limit": _check_amount_within_limit,
    "within_total_budget": _check_within_total_budget,
    "category_allowed": _check_category_allowed,
    "amount_matches_merchant_price": _check_amount_matches_merchant_price,
}


def evaluate(
    request: PaymentRequest,
    mandate: Mandate | None,
    facts: MerchantFacts,
    spent_paise: int,
    is_duplicate: bool,
    now: datetime,
    revoked: bool = False,
    recent_payments: int = 0,
    signature_valid: bool | None = None,
) -> Decision:
    """Evaluate every check in CHECK_NAMES, in order, and return an unsigned Decision.

    recent_payments: payments already recorded for this mandate in the last
    10 minutes (computed by the caller from its injected clock, under the
    per-mandate lock).
    signature_valid: result of the Mandate Passport check done by the caller;
    None (not checked) fails closed.
    """

    def _run(name: str) -> CheckResult:
        if name == "mandate_active":
            return _check_mandate_active(
                request, mandate, facts, spent_paise, is_duplicate, now, revoked=revoked
            )
        if name == "within_payment_rate":
            return _check_within_payment_rate(mandate, recent_payments)
        if name == "mandate_signature_valid":
            return _check_mandate_signature_valid(mandate, signature_valid)
        return _CHECK_EVALUATORS[name](
            request, mandate, facts, spent_paise, is_duplicate, now
        )

    checks = tuple(_run(name) for name in CHECK_NAMES)
    verdict = Verdict.AUTHORIZED if all(c.passed for c in checks) else Verdict.BLOCKED
    return Decision(
        request_id=request.request_id,
        mandate_id=request.mandate_id,
        verdict=verdict,
        checks=checks,
        decided_at=now,
        authorization_token=None,
    )
