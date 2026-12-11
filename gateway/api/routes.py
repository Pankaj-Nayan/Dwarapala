"""FastAPI routes for the Dwarapala security gateway."""
from __future__ import annotations

import hashlib
import hmac
from collections.abc import Callable
from datetime import datetime

from fastapi import APIRouter, Header, HTTPException, status
from fastapi.responses import JSONResponse

from gateway import merchant_validation, policy
from gateway.audit import AuditRecorder
from gateway.mandate import DuplicateMandateError, InvalidMandateError, MandateStore
from gateway.rail import PaymentRail
from shared.contracts import (
    CHECK_NAMES,
    CheckResult,
    Decision,
    Mandate,
    PaymentRequest,
    PaymentResponse,
    SandboxTransaction,
    Verdict,
    authorization_message,
)


def _fail_closed_decision(
    request: PaymentRequest,
    now: datetime,
    reason: str = "Internal error - blocked for safety",
) -> Decision:
    """Return a BLOCKED decision with all 10 checks failed."""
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


def build_router(
    *,
    store: MandateStore,
    audit: AuditRecorder,
    secret: str,
    user_token: str,
    clock: Callable[[], datetime],
    rail: PaymentRail | None = None,
) -> APIRouter:
    """Construct the FastAPI router wired to gateway dependencies."""
    router = APIRouter()
    secret_bytes = secret.encode("utf-8")
    user_token_bytes = user_token.encode("utf-8")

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
            return store.create(mandate)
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

    @router.post("/payment-requests", response_model=PaymentResponse)
    def submit_payment_request(request: PaymentRequest) -> PaymentResponse | JSONResponse:
        now = clock()
        is_duplicate = store.consume_request_id(request.request_id)

        with store.lock_for(request.mandate_id):
            mandate = store.get(request.mandate_id)
            spent_paise = (
                store.get_spent(request.mandate_id) if mandate is not None else 0
            )
            revoked = (
                store.is_revoked(request.mandate_id) if mandate is not None else False
            )

            try:
                facts = merchant_validation.validate_payee(
                    request.merchant_id, request.payee_vpa, item_id=request.item_id
                )
                decision = policy.evaluate(
                    request,
                    mandate,
                    facts,
                    spent_paise,
                    is_duplicate,
                    now,
                    revoked=revoked,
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
                return PaymentResponse(decision=decision, transaction=None)

            if decision.verdict == Verdict.AUTHORIZED and all(
                c.passed for c in decision.checks
            ):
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
                    return PaymentResponse(decision=blocked, transaction=None)

                transaction: SandboxTransaction | None = None
                if rail is not None:
                    try:
                        transaction = rail.execute(request, signed_decision)
                    except Exception as exc:
                        return JSONResponse(
                            status_code=status.HTTP_502_BAD_GATEWAY,
                            content={"detail": f"Payment rail error: {exc}"},
                        )
                    store.add_spend(request.mandate_id, request.amount_paise)

                return PaymentResponse(decision=signed_decision, transaction=transaction)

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
            return PaymentResponse(decision=blocked_decision, transaction=None)

    return router
