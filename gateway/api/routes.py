"""FastAPI routes for the Dwarapala security gateway."""
from __future__ import annotations

import hashlib
import hmac
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from threading import Lock

from fastapi import APIRouter, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from gateway import merchant_validation, policy
from gateway.audit import AuditRecorder
from gateway.mandate import DuplicateMandateError, InvalidMandateError, MandateStore
from gateway.notifier import Notifier
from gateway.passport import MandatePassport
from gateway.rail import PaymentRail
from shared.contracts import (
    CHECK_NAMES,
    PAYMENT_RATE_WINDOW_SECONDS,
    CheckResult,
    Decision,
    Mandate,
    PaymentRequest,
    PaymentResponse,
    RazorpayTransaction,
    SandboxTransaction,
    Verdict,
    authorization_message,
)

APPROVAL_TTL = timedelta(minutes=5)


class ApprovalActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approve: bool


class ApprovalAlreadyResolvedError(Exception):
    """Raised when attempting to resolve an approval that is no longer pending."""


class RailExecutionError(Exception):
    """Raised when the downstream payment rail fails during approval execution."""


class GuardianRequiredError(Exception):
    """A test payment requiring family approval must come from the guardian."""


@dataclass(frozen=True)
class _PendingApproval:
    request: PaymentRequest
    decision: Decision
    expires_at: datetime
    reserved_paise: int


def _fail_closed_decision(
    request: PaymentRequest,
    now: datetime,
    reason: str = "Internal error - blocked for safety",
) -> Decision:
    """Return a BLOCKED decision with every check in CHECK_NAMES failed."""
    checks = tuple(
        CheckResult(check=name, passed=False, reason=reason)
        for name in CHECK_NAMES
    )
    return Decision(
        request_id=request.request_id,
        mandate_id=request.mandate_id,
        verdict=Verdict.BLOCKED,
        checks=checks,
        decided_at=now,
        authorization_token=None,
    )


def _sign_request(secret: bytes, request: PaymentRequest) -> str:
    return hmac.new(secret, authorization_message(request), hashlib.sha256).hexdigest()


class ApprovalManager:
    """Manages payment responses and single-use pending family approvals."""

    def __init__(
        self,
        *,
        store: MandateStore,
        audit: AuditRecorder,
        secret_bytes: bytes,
        clock: Callable[[], datetime],
        rail: PaymentRail | None = None,
        revalidate: Callable[[PaymentRequest, int], Decision] | None = None,
    ) -> None:
        self._store = store
        self._audit = audit
        self._secret_bytes = secret_bytes
        self._clock = clock
        self._rail = rail
        self._revalidate = revalidate
        self._lock = Lock()
        self._responses: dict[str, PaymentResponse] = {}
        self._pending: dict[str, _PendingApproval] = {}

    def record_response(self, request_id: str, response: PaymentResponse) -> None:
        with self._lock:
            self._responses[request_id] = response

    def register_pending(
        self,
        *,
        request: PaymentRequest,
        decision: Decision,
        expires_at: datetime,
        reserved_paise: int,
    ) -> PaymentResponse:
        response = PaymentResponse(decision=decision, transaction=None)
        pending = _PendingApproval(
            request=request,
            decision=decision,
            expires_at=expires_at,
            reserved_paise=reserved_paise,
        )
        with self._lock:
            self._pending[request.request_id] = pending
            self._responses[request.request_id] = response
        return response

    def _expire_locked(
        self, pending: _PendingApproval, now: datetime
    ) -> PaymentResponse:
        self._store.finish_payment_budget(pending.request.mandate_id, pending.request.request_id, captured=False)
        expired_decision = Decision(
            request_id=pending.request.request_id,
            mandate_id=pending.request.mandate_id,
            verdict=Verdict.BLOCKED,
            checks=pending.decision.checks
            + (
                CheckResult(
                    check="family_approval",
                    passed=False,
                    reason="Family did not approve within 5 minutes",
                ),
            ),
            decided_at=now,
            authorization_token=None,
        )
        self._audit.record(pending.request, expired_decision)
        resp = PaymentResponse(decision=expired_decision, transaction=None)
        with self._lock:
            self._pending.pop(pending.request.request_id, None)
            self._responses[pending.request.request_id] = resp
        return resp

    def get_response(self, request_id: str) -> PaymentResponse | None:
        with self._lock:
            pending = self._pending.get(request_id)
            resp = self._responses.get(request_id)
        if pending is None:
            return resp

        with self._store.lock_for(pending.request.mandate_id):
            with self._lock:
                current_pending = self._pending.get(request_id)
                current_resp = self._responses.get(request_id)
            if current_pending is None:
                return current_resp
            now = self._clock()
            if now >= current_pending.expires_at:
                return self._expire_locked(current_pending, now)
            return current_resp

    def expire_for_mandate(self, mandate_id: str, now: datetime) -> None:
        """Release expired approvals while the caller holds this mandate's lock."""
        with self._lock:
            expired = [pending for pending in self._pending.values()
                       if pending.request.mandate_id == mandate_id and now >= pending.expires_at]
        for pending in expired:
            self._expire_locked(pending, now)

    def resolve(self, request_id: str, *, approve: bool, guardian: bool = False) -> PaymentResponse:
        with self._lock:
            known = request_id in self._responses
            pending = self._pending.get(request_id)
        if not known:
            raise KeyError(f"Unknown payment request '{request_id}'")
        if pending is None:
            raise ApprovalAlreadyResolvedError(
                f"Approval for '{request_id}' has already been resolved"
            )

        with self._store.lock_for(pending.request.mandate_id):
            with self._lock:
                current_pending = self._pending.get(request_id)
            if current_pending is None:
                raise ApprovalAlreadyResolvedError(
                    f"Approval for '{request_id}' has already been resolved"
                )

            now = self._clock()
            if now >= current_pending.expires_at:
                return self._expire_locked(current_pending, now)

            mandate = self._store.get(current_pending.request.mandate_id)
            if approve and mandate and mandate.checkout == "razorpay_test" and not guardian:
                raise GuardianRequiredError("This payment requires approval from the configured Telegram guardian")

            if not approve:
                self._store.finish_payment_budget(current_pending.request.mandate_id, request_id, captured=False)
                denied_decision = Decision(
                    request_id=current_pending.request.request_id,
                    mandate_id=current_pending.request.mandate_id,
                    verdict=Verdict.BLOCKED,
                    checks=current_pending.decision.checks
                    + (
                        CheckResult(
                            check="family_approval",
                            passed=False,
                            reason="Family member denied the payment",
                        ),
                    ),
                    decided_at=now,
                    authorization_token=None,
                )
                self._audit.record(current_pending.request, denied_decision)
                resp = PaymentResponse(decision=denied_decision, transaction=None)
                with self._lock:
                    self._pending.pop(request_id, None)
                    self._responses[request_id] = resp
                return resp

            reviewed = current_pending.decision
            if self._revalidate is not None:
                try:
                    reviewed = self._revalidate(current_pending.request, current_pending.reserved_paise)
                    if tuple(check.check for check in reviewed.checks) != CHECK_NAMES:
                        raise RuntimeError("Incomplete approval revalidation")
                except Exception:
                    reviewed = _fail_closed_decision(current_pending.request, now, reason="Approval revalidation failed")
                if reviewed.verdict == Verdict.BLOCKED:
                    self._store.finish_payment_budget(current_pending.request.mandate_id, request_id, captured=False)
                    try:
                        self._audit.record(current_pending.request, reviewed)
                    except Exception:
                        reviewed = _fail_closed_decision(current_pending.request, now, reason="Audit log unavailable - blocked for safety")
                    response = PaymentResponse(decision=reviewed, transaction=None)
                    with self._lock:
                        self._pending.pop(request_id, None)
                        self._responses[request_id] = response
                    return response

            token = _sign_request(self._secret_bytes, current_pending.request)
            approved_decision = Decision(
                request_id=current_pending.request.request_id,
                mandate_id=current_pending.request.mandate_id,
                verdict=Verdict.AUTHORIZED,
                checks=reviewed.checks
                + (
                    CheckResult(
                        check="family_approval",
                        passed=True,
                        reason="Family member approved the payment",
                    ),
                ),
                decided_at=now,
                authorization_token=token,
            )
            try:
                self._audit.record(current_pending.request, approved_decision)
            except Exception:
                self._store.finish_payment_budget(current_pending.request.mandate_id, request_id, captured=False)
                blocked = _fail_closed_decision(
                    current_pending.request,
                    now,
                    reason="Audit log unavailable - blocked for safety",
                )
                resp = PaymentResponse(decision=blocked, transaction=None)
                with self._lock:
                    self._pending.pop(request_id, None)
                    self._responses[request_id] = resp
                return resp

            transaction: SandboxTransaction | RazorpayTransaction | None = None
            if self._rail is not None:
                try:
                    transaction = self._rail.execute(
                        current_pending.request, approved_decision
                    )
                except Exception as exc:
                    self._store.finish_payment_budget(current_pending.request.mandate_id, request_id, captured=False)
                    with self._lock:
                        self._pending.pop(request_id, None)
                        self._responses[request_id] = PaymentResponse(
                            decision=approved_decision.model_copy(
                                update={
                                    "verdict": Verdict.BLOCKED,
                                    "authorization_token": None,
                                }
                            ),
                            transaction=None,
                        )
                    raise RailExecutionError(f"Payment rail error: {exc}") from exc

            if not isinstance(transaction, RazorpayTransaction) or transaction.status != "PENDING":
                self._store.finish_payment_budget(
                    current_pending.request.mandate_id, request_id,
                    captured=isinstance(transaction, SandboxTransaction),
                )
            resp = PaymentResponse(
                decision=approved_decision, transaction=transaction
            )
            with self._lock:
                self._pending.pop(request_id, None)
                self._responses[request_id] = resp
            return resp


def build_router(
    *,
    store: MandateStore,
    audit: AuditRecorder,
    secret: str,
    user_token: str,
    clock: Callable[[], datetime],
    rail: PaymentRail | None = None,
    notifier: Notifier | None = None,
    approvals: ApprovalManager | None = None,
    passport: MandatePassport | None = None,
) -> APIRouter:
    """Construct the FastAPI router wired to gateway dependencies."""
    router = APIRouter()
    passport_service = passport if passport is not None else MandatePassport()
    secret_bytes = secret.encode("utf-8")
    user_token_bytes = user_token.encode("utf-8")
    approval_mgr = approvals or ApprovalManager(
        store=store,
        audit=audit,
        secret_bytes=secret_bytes,
        clock=clock,
        rail=rail,
    )

    def _verify_user_token(provided: str | None) -> None:
        if provided is None or not hmac.compare_digest(
            provided.encode("utf-8"), user_token_bytes
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or missing user token",
            )

    @router.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @router.post("/mandates", response_model=Mandate, status_code=status.HTTP_201_CREATED)
    def create_mandate(
        mandate: Mandate,
        x_dwarapala_user_token: str | None = Header(
            default=None, alias="X-Dwarapala-User-Token"
        ),
    ) -> Mandate:
        _verify_user_token(x_dwarapala_user_token)
        try:
            record = passport_service.sign(mandate)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Could not sign the mandate - not stored",
            ) from exc
        try:
            return store.create(mandate, passport=record)
        except InvalidMandateError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc
        except DuplicateMandateError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(exc),
            ) from exc

    @router.get("/mandates/{mandate_id}", response_model=Mandate)
    def get_mandate(mandate_id: str) -> Mandate:
        mandate = store.get(mandate_id)
        if mandate is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Mandate '{mandate_id}' not found",
            )
        return mandate

    @router.post("/mandates/{mandate_id}/revoke")
    def revoke_mandate(
        mandate_id: str,
        x_dwarapala_user_token: str | None = Header(
            default=None, alias="X-Dwarapala-User-Token"
        ),
    ) -> dict[str, object]:
        _verify_user_token(x_dwarapala_user_token)
        with store.lock_for(mandate_id):
            if not store.revoke(mandate_id):
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Mandate '{mandate_id}' not found",
                )
        return {"mandate_id": mandate_id, "revoked": True}

    @router.get("/audit")
    def get_audit() -> list[dict]:
        return [entry.model_dump(mode="json") for entry in audit.entries()]

    @router.get("/audit/verify")
    def verify_audit() -> dict[str, object]:
        ok, first_bad_index = audit.verify_chain()
        return {"ok": ok, "first_bad_index": first_bad_index}

    @router.get("/payment-requests/{request_id}", response_model=PaymentResponse)
    def get_payment_request(request_id: str, http_request: Request,
                            x_dwarapala_user_token: str | None = Header(default=None)) -> PaymentResponse:
        resp = approval_mgr.get_response(request_id)
        payments = getattr(http_request.app.state, "razorpay", None)
        if resp is None and payments is not None:
            resp = payments.archived_response(request_id)
        if resp is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Payment request '{request_id}' not found",
            )
        if isinstance(resp.transaction, RazorpayTransaction) and payments is not None:
            _verify_user_token(x_dwarapala_user_token)
            return resp.model_copy(update={"transaction": payments.current(resp.transaction.transaction_id)})
        return resp

    @router.post("/approvals/{request_id}", response_model=PaymentResponse)
    def resolve_approval(
        request_id: str,
        body: ApprovalActionRequest,
        x_dwarapala_user_token: str | None = Header(
            default=None, alias="X-Dwarapala-User-Token"
        ),
    ) -> PaymentResponse | JSONResponse:
        _verify_user_token(x_dwarapala_user_token)
        try:
            return approval_mgr.resolve(request_id, approve=body.approve)
        except KeyError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Payment request '{request_id}' not found",
            ) from exc
        except ApprovalAlreadyResolvedError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(exc),
            ) from exc
        except GuardianRequiredError as exc:
            raise HTTPException(403, str(exc)) from exc
        except RailExecutionError as exc:
            return JSONResponse(
                status_code=status.HTTP_502_BAD_GATEWAY,
                content={"detail": str(exc)},
            )

    @router.post("/payment-requests", response_model=PaymentResponse)
    def submit_payment_request(request: PaymentRequest, http_request: Request,
                               x_dwarapala_user_token: str | None = Header(default=None)) -> PaymentResponse | JSONResponse:
        now = clock()

        with store.lock_for(request.mandate_id):
            mandate = store.get(request.mandate_id)
            if mandate and mandate.checkout == "razorpay_test":
                _verify_user_token(x_dwarapala_user_token)
            is_duplicate = store.consume_request_id(request.request_id)
            approval_mgr.expire_for_mandate(request.mandate_id, now)
            spent_paise = (
                store.get_spent(request.mandate_id) if mandate is not None else 0
            )
            revoked = (
                store.is_revoked(request.mandate_id) if mandate is not None else False
            )
            recent_payments = (
                store.count_payments_since(
                    request.mandate_id,
                    now - timedelta(seconds=PAYMENT_RATE_WINDOW_SECONDS),
                )
                if mandate is not None
                else 0
            )

            try:
                signature_valid = passport_service.check(
                    mandate, store.get_passport(request.mandate_id)
                ).valid
            except Exception:
                signature_valid = False

            try:
                facts = merchant_validation.validate_payee(
                    request.merchant_id, request.payee_vpa, item_id=request.item_id,
                    registry=http_request.app.state.registry,
                )
                decision = policy.evaluate(
                    request,
                    mandate,
                    facts,
                    spent_paise,
                    is_duplicate,
                    now,
                    revoked=revoked,
                    recent_payments=recent_payments,
                    signature_valid=signature_valid,
                )
                if len(decision.checks) != len(CHECK_NAMES) or tuple(
                    c.check for c in decision.checks
                ) != CHECK_NAMES:
                    raise RuntimeError("Policy engine returned incomplete check results")
            except Exception:
                decision = _fail_closed_decision(
                    request, now, reason="Internal error - blocked for safety"
                )
                try:
                    audit.record(request, decision)
                except Exception:
                    decision = _fail_closed_decision(
                        request,
                        now,
                        reason="Audit log unavailable - blocked for safety",
                    )
                resp = PaymentResponse(decision=decision, transaction=None)
                if not is_duplicate:
                    approval_mgr.record_response(request.request_id, resp)
                return resp

            if decision.verdict == Verdict.AUTHORIZED and all(
                c.passed for c in decision.checks
            ):
                if (
                    mandate is not None
                    and mandate.approval_above_paise is not None
                    and request.amount_paise > mandate.approval_above_paise
                ):
                    pending_decision = decision.model_copy(
                        update={
                            "verdict": Verdict.PENDING_APPROVAL,
                            "authorization_token": None,
                        }
                    )
                    try:
                        audit.record(request, pending_decision)
                    except Exception:
                        blocked = _fail_closed_decision(
                            request,
                            now,
                            reason="Audit log unavailable - blocked for safety",
                        )
                        resp = PaymentResponse(decision=blocked, transaction=None)
                        approval_mgr.record_response(request.request_id, resp)
                        return resp

                    expires_at = now + APPROVAL_TTL
                    store.reserve_payment_budget(request.mandate_id, request.request_id, request.amount_paise)
                    # A payment awaiting family approval holds its rate slot, like its budget.
                    store.record_payment(request.mandate_id, request.request_id, now)
                    resp = approval_mgr.register_pending(
                        request=request,
                        decision=pending_decision,
                        expires_at=expires_at,
                        reserved_paise=request.amount_paise,
                    )
                    if notifier is not None:
                        try:
                            notifier.notify_pending(request, pending_decision, expires_at)
                        except Exception:
                            pass
                    return resp

                token = _sign_request(secret_bytes, request)
                signed_decision = decision.model_copy(
                    update={"authorization_token": token}
                )
                try:
                    audit.record(request, signed_decision)
                except Exception:
                    blocked = _fail_closed_decision(
                        request,
                        now,
                        reason="Audit log unavailable - blocked for safety",
                    )
                    resp = PaymentResponse(decision=blocked, transaction=None)
                    approval_mgr.record_response(request.request_id, resp)
                    return resp

                transaction: SandboxTransaction | RazorpayTransaction | None = None
                if rail is not None:
                    try:
                        transaction = rail.execute(request, signed_decision)
                    except Exception as exc:
                        return JSONResponse(
                            status_code=status.HTTP_502_BAD_GATEWAY,
                            content={"detail": f"Payment rail error: {exc}"},
                        )
                    if isinstance(transaction, RazorpayTransaction):
                        if transaction.status == "PENDING":
                            store.reserve_payment_budget(request.mandate_id, request.request_id, request.amount_paise)
                            store.record_payment(request.mandate_id, request.request_id, now)
                    else:
                        store.add_spend(request.mandate_id, request.amount_paise)
                        store.record_payment(request.mandate_id, request.request_id, now)

                resp = PaymentResponse(
                    decision=signed_decision, transaction=transaction
                )
                approval_mgr.record_response(request.request_id, resp)
                return resp

            blocked_decision = decision.model_copy(
                update={"verdict": Verdict.BLOCKED, "authorization_token": None}
            )
            try:
                audit.record(request, blocked_decision)
            except Exception:
                blocked_decision = _fail_closed_decision(
                    request,
                    now,
                    reason="Audit log unavailable - blocked for safety",
                )
            resp = PaymentResponse(decision=blocked_decision, transaction=None)
            if not is_duplicate:
                approval_mgr.record_response(request.request_id, resp)
            return resp

    return router
