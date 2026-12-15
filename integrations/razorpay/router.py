"""Razorpay Test Mode execution of gateway-authorized, explicitly opted-in mandates."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from shared.contracts import (
    AUTH_SECRET_ENV, Decision, PaymentRequest, PaymentResponse, RazorpayTransaction, Verdict,
    authorization_message,
)

RAZORPAY_KEY_ID_ENV = "RAZORPAY_KEY_ID"
RAZORPAY_KEY_SECRET_ENV = "RAZORPAY_KEY_SECRET"
WEBHOOK_SECRET_ENV = "RAZORPAY_WEBHOOK_SECRET"
_API = "https://api.razorpay.com/v1"
_EVIDENCE = "razorpay/"
_ID = re.compile(r"(?:order|pay)_[A-Za-z0-9_]{1,64}\Z")


class OrderCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transaction_id: str = Field(min_length=1, max_length=64)


class VerifyPaymentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    razorpay_order_id: str = Field(min_length=1, max_length=80)
    razorpay_payment_id: str = Field(min_length=1, max_length=80)
    razorpay_signature: str = Field(min_length=1, max_length=128)


@dataclass(frozen=True)
class RazorpayConfig:
    key_id: str
    key_secret: str
    webhook_secret: str

    @classmethod
    def from_env(cls):
        key_id = os.environ.get(RAZORPAY_KEY_ID_ENV, "").strip()
        if key_id and not key_id.startswith("rzp_test_"):
            raise RuntimeError(f"{RAZORPAY_KEY_ID_ENV} must start with 'rzp_test_' (test mode only).")
        return cls(key_id, os.environ.get(RAZORPAY_KEY_SECRET_ENV, "").strip(),
                   os.environ.get(WEBHOOK_SECRET_ENV, "").strip())

    @property
    def configured(self) -> bool:
        return bool(self.key_id and self.key_secret)

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(self.key_id.encode()).hexdigest()


class ProviderError(Exception):
    def __init__(self, status_code: int | None = None, *, reason: str | None = None):
        self.status_code = status_code
        self.reason = reason
        super().__init__("Razorpay Test Mode API request failed")


class RazorpayClient:
    def __init__(self, config: RazorpayConfig):
        self.config = config

    def call(self, method: str, path: str, payload: dict | None = None) -> dict:
        auth = base64.b64encode(f"{self.config.key_id}:{self.config.key_secret}".encode()).decode()
        req = urllib.request.Request(
            _API + path,
            data=json.dumps(payload).encode() if payload is not None else None,
            headers={"Authorization": "Basic " + auth, "Content-Type": "application/json"},
            method=method,
        )
        try:
            with urllib.request.urlopen(req, timeout=4) as response:
                result = json.load(response)
        except urllib.error.HTTPError as exc:
            try:
                error = json.loads(exc.read(16_384)).get("error", {})
                reason = error.get("reason")
            except (OSError, ValueError, AttributeError):
                reason = None
            raise ProviderError(exc.code, reason=reason) from None
        except (OSError, ValueError):
            raise ProviderError() from None
        if not isinstance(result, dict):
            raise ProviderError()
        return result

    def order(self, receipt: str, amount: int) -> str:
        # Provider receipt uniqueness also protects retries after a network timeout.
        fields = {"amount": amount, "currency": "INR", "receipt": receipt}
        try:
            order = self.call("POST", "/orders", {
                **fields,
                "partial_payment": False,
                "payment": {"capture": "manual", "capture_options": {
                    "manual_expiry_period": 12, "refund_speed": "normal",
                }},
            })
        except ProviderError as exc:
            if exc.status_code in {401, 403}:
                raise
            data = self.call("GET", "/orders?" + urllib.parse.urlencode({"receipt": receipt}))
            matches = [row for row in data.get("items", []) if row.get("receipt") == receipt]
            if len(matches) != 1:
                raise exc
            order = matches[0]
        order_id = order.get("id", "")
        if not (_valid_id(order_id, "order") and all(order.get(k) == v for k, v in fields.items())):
            raise ProviderError()
        return order_id


def _valid_id(value: Any, prefix: str) -> bool:
    return isinstance(value, str) and value.startswith(prefix + "_") and _ID.fullmatch(value) is not None


def _transaction_id(request_id: str) -> str:
    # Razorpay receipts are unique per account and limited to 40 characters.
    return "dw_" + hashlib.sha256(request_id.encode()).hexdigest()[:36]


def _signature(secret: str, message: bytes) -> str:
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def _matches_signature(secret: str, message: bytes, supplied: str) -> bool:
    return hmac.compare_digest(_signature(secret, message).encode(), supplied.encode())


class RazorpayPayments:
    """Keep provider state in the existing SQLite evidence and hash-chained journal."""

    def __init__(self, config: RazorpayConfig, journal, app_state):
        self.config = config
        self.client = RazorpayClient(config)
        self.journal = journal
        self.gateway = app_state

    def _intent(self, transaction_id: str) -> dict:
        intent = self.journal.evidence(_EVIDENCE + transaction_id)
        if intent is None:
            raise HTTPException(404, "Unknown authorized Razorpay transaction")
        return intent

    def _snapshot(self, transaction_id: str) -> dict:
        entries = self.journal.list_audit(_EVIDENCE + transaction_id, limit=1)
        return entries[0]["after"]

    def _update(self, state: dict, reason: str, **changes) -> dict:
        updated = {**state, **changes}
        if updated != state:
            self.journal.record(actor="razorpay_test", action="payment_state",
                target=_EVIDENCE + state["transaction_id"], before=state, after=updated, reason=reason)
        return updated

    def execute(self, request: PaymentRequest, decision: Decision) -> RazorpayTransaction:
        secret = os.environ.get(AUTH_SECRET_ENV, "")
        if (decision.verdict != Verdict.AUTHORIZED or decision.request_id != request.request_id
                or decision.mandate_id != request.mandate_id or not decision.authorization_token
                or not _matches_signature(secret, authorization_message(request), decision.authorization_token)):
            raise ValueError("Missing gateway authorization for Razorpay")
        record = next(rec for rec in reversed(self.gateway.audit.entries())
                      if rec.request == request and rec.decision.verdict == Verdict.AUTHORIZED)
        transaction_id = _transaction_id(request.request_id)
        state = RazorpayTransaction(transaction_id=transaction_id, request_id=request.request_id,
            payee_vpa=request.payee_vpa, amount_paise=request.amount_paise, status="PENDING").model_dump()
        with self.journal.atomic():
            if self.journal.evidence(_EVIDENCE + transaction_id):
                raise ValueError("Razorpay execution already exists for this request")
            self.journal.save_evidence(_EVIDENCE + transaction_id, "razorpay_intent", {
                "request": request.model_dump(mode="json", exclude={"agent_note"}),
                "gateway_hash": record.record_hash,
                "gateway_index": record.index,
                "account": self.config.fingerprint,
            })
            self.journal.record(actor="gateway", action="payment_authorized",
                target=_EVIDENCE + transaction_id, before=None, after={**state,
                    "gateway_hash": record.record_hash, "gateway_index": record.index,
                    "gateway_decided_at": record.decision.decided_at.isoformat()},
                reason="Gateway authorized a Razorpay Test Mode transaction")
        return self._public(self._ensure_order(self._snapshot(transaction_id)))

    @staticmethod
    def _public(state: dict) -> RazorpayTransaction:
        return RazorpayTransaction.model_validate({key: state[key] for key in RazorpayTransaction.model_fields if key in state})

    def current(self, transaction_id: str) -> RazorpayTransaction:
        self._intent(transaction_id)
        return self._public(self._snapshot(transaction_id))

    def archived_response(self, request_id: str) -> PaymentResponse | None:
        transaction_id = _transaction_id(request_id)
        intent = self.journal.evidence(_EVIDENCE + transaction_id)
        if intent is None:
            return None
        entries = self.gateway.audit.entries()
        index = intent["gateway_index"]
        if index >= len(entries):
            return None
        record = entries[index]
        if record.request.request_id != request_id or record.record_hash != intent["gateway_hash"]:
            return None
        return PaymentResponse(decision=record.decision, transaction=self.current(transaction_id))

    def _ensure_order(self, state: dict) -> dict:
        if not self.config.configured:
            return self._update(state, "Razorpay credentials unavailable", status="FAILED",
                                detail="Razorpay Test Mode is not configured")
        if state["status"] != "PENDING" or state["order_id"]:
            return state
        transaction_id = state["transaction_id"]
        try:
            order_id = self.client.order(transaction_id, state["amount_paise"])
        except ProviderError as exc:
            if exc.status_code in {401, 403}:
                return self._update(state, "Razorpay rejected credentials", status="FAILED",
                                    detail="Razorpay rejected the Test Mode credentials")
            if exc.status_code == 400 and exc.reason == "input_validation_failed":
                return self._update(state, "Razorpay rejected the order parameters", status="FAILED",
                                    detail="Razorpay rejected the Test Mode order configuration")
            return self._update(state, "Order response could not be confirmed",
                                detail="Order creation unconfirmed. Retry this transaction.")
        with self.journal.atomic():
            self.journal.save_evidence(_EVIDENCE + order_id, "razorpay_order", {"transaction_id": transaction_id})
            return self._update(state, "Razorpay order created", order_id=order_id, detail=None)

    def _authorized_now(self, request: PaymentRequest) -> bool:
        return self.gateway.revalidate_checkout(request)

    def checkout(self, transaction_id: str) -> dict:
        intent = self._intent(transaction_id)
        request = PaymentRequest.model_validate(intent["request"])
        with self.gateway.store.lock_for(request.mandate_id):
            state = self._snapshot(transaction_id)
            if state["status"] != "PENDING" or state.get("capture_payment_id") or state.get("unexpected_capture"):
                return self._public(state).model_dump()
            if not self._authorized_now(request):
                return self._finish(request, state, "CANCELLED", "Mandate no longer permits this payment").model_dump()
            self._check_account(intent)
            state = self._ensure_order(state)
            if state["status"] != "PENDING":
                self.gateway.store.finish_payment_budget(request.mandate_id, request.request_id, captured=False)
            return {**self._public(state).model_dump(), "currency": "INR",
                    "key_id": self.config.key_id if state["order_id"] else None}

    def _check_account(self, intent: dict) -> None:
        if not self.config.configured or intent["account"] != self.config.fingerprint:
            raise HTTPException(503, "The Razorpay Test Mode account for this payment is unavailable")

    def _finish(self, request: PaymentRequest, state: dict, status: str, reason: str, **changes) -> RazorpayTransaction:
        updated = self._update(state, reason, status=status, detail=reason, **changes)
        if status != "PENDING":
            self.gateway.store.finish_payment_budget(request.mandate_id, request.request_id, captured=status == "SUCCESS")
        return self._public(updated)

    def _order_tx(self, order_id: str) -> str:
        data = self.journal.evidence(_EVIDENCE + order_id) if _valid_id(order_id, "order") else None
        if data is None:
            raise HTTPException(404, "Unknown Razorpay order")
        return data["transaction_id"]

    def verify(self, body: VerifyPaymentRequest) -> RazorpayTransaction:
        tx = self._order_tx(body.razorpay_order_id)
        self._check_account(self._intent(tx))
        message = f"{body.razorpay_order_id}|{body.razorpay_payment_id}".encode()
        if not _matches_signature(self.config.key_secret, message, body.razorpay_signature):
            raise HTTPException(400, "Invalid Razorpay signature")
        return self.reconcile(tx, body.razorpay_payment_id)

    def reconcile(self, transaction_id: str, payment_id: str | None = None) -> RazorpayTransaction:
        intent = self._intent(transaction_id)
        request = PaymentRequest.model_validate(intent["request"])
        with self.gateway.store.lock_for(request.mandate_id):
            state = self._snapshot(transaction_id)
            if state["status"] != "PENDING":
                if state["status"] == "SUCCESS" and payment_id and state["payment_id"] != payment_id:
                    raise HTTPException(409, "A different payment was already captured for this order")
                return self._public(state)
            self._check_account(intent)
            payment_id = payment_id or state.get("capture_payment_id")
            if payment_id is None and state.get("unexpected_capture"):
                payment_id = state.get("payment_id")
            if payment_id is None:
                if not self._authorized_now(request):
                    return self._finish(request, state, "CANCELLED", "Mandate no longer permits this payment")
                if not state["order_id"]:
                    return self._public(state)
                try:
                    attempts = self.client.call("GET", f"/orders/{state['order_id']}/payments").get("items", [])
                except ProviderError:
                    return self._finish(request, state, "PENDING", "Provider result unconfirmed. Check status again.")
                ids = {row.get("status"): row.get("id") for row in attempts if isinstance(row, dict)}
                payment_id = ids.get("captured") or ids.get("authorized") or ids.get("failed")
                if not payment_id:
                    return self._public(state)
            if not _valid_id(payment_id, "pay"):
                raise HTTPException(400, "Invalid Razorpay payment ID")
            known_attempt = state.get("capture_payment_id")
            if known_attempt and known_attempt != payment_id:
                raise HTTPException(409, "Another payment attempt is being reconciled")
            try:
                payment = self.client.call("GET", "/payments/" + payment_id)
                self._check_payment(payment, state, payment_id)
                if payment.get("status") == "authorized" and not state.get("unexpected_capture"):
                    if not self._authorized_now(request):
                        if not known_attempt:
                            return self._finish(request, state, "CANCELLED", "Mandate no longer permits capture")
                        return self._public(state)
                    if not known_attempt:
                        state = self._update(state, "Capture requested after gateway revalidation",
                                             capture_payment_id=payment_id, detail="Awaiting verified capture")
                    payment = self.client.call("POST", "/payments/" + payment_id + "/capture",
                                               {"amount": state["amount_paise"], "currency": "INR"})
                    self._check_payment(payment, state, payment_id)
            except ProviderError:
                return self._finish(request, state, "PENDING", "Provider result unconfirmed. Check status again.")

            provider_status = payment.get("status")
            if provider_status == "captured" and state.get("capture_payment_id") == payment_id:
                return self._finish(request, state, "SUCCESS", "Provider confirmed Test Mode capture", payment_id=payment_id)
            if provider_status == "captured":
                return self._finish(request, state, "PENDING",
                                    "Unexpected provider capture. Review the Razorpay account settings.",
                                    unexpected_capture=True, payment_id=payment_id)
            if provider_status in {"failed", "refunded"}:
                # Our manual-capture order cannot settle another attempt after this local intent is closed.
                return self._finish(request, state, "FAILED", "Provider reported " + provider_status, payment_id=payment_id)
            return self._finish(request, state, "PENDING", "Awaiting verified capture", payment_id=payment_id)

    @staticmethod
    def _check_payment(payment: dict, state: dict, payment_id: str) -> None:
        expected = {"id": payment_id, "order_id": state["order_id"],
                    "amount": state["amount_paise"], "currency": "INR"}
        if not state["order_id"] or any(payment.get(key) != value for key, value in expected.items()):
            raise HTTPException(400, "Razorpay payment does not match the authorized order")

    def cancel(self, transaction_id: str) -> RazorpayTransaction:
        request = PaymentRequest.model_validate(self._intent(transaction_id)["request"])
        with self.gateway.store.lock_for(request.mandate_id):
            state = self._snapshot(transaction_id)
            if state["status"] == "PENDING" and not state.get("capture_payment_id") and not state.get("unexpected_capture"):
                return self._finish(request, state, "CANCELLED", "Customer closed Test Mode checkout")
            return self._public(state)

    def webhook(self, raw: bytes, signature: str, event_id: str) -> dict:
        if not self.config.webhook_secret:
            raise HTTPException(503, "Razorpay webhook secret is not configured")
        if not event_id or not _matches_signature(self.config.webhook_secret, raw, signature):
            raise HTTPException(400, "Invalid Razorpay webhook")
        try:
            event = json.loads(raw)
            kind = event.get("event")
        except (ValueError, AttributeError):
            raise HTTPException(400, "Invalid Razorpay webhook body") from None
        if kind not in {"payment.authorized", "payment.captured", "payment.failed"}:
            return {"accepted": True}
        dedupe = _EVIDENCE + "event/" + hashlib.sha256(event_id.encode()).hexdigest()
        if self.journal.evidence(dedupe):
            return {"accepted": True, "duplicate": True}
        try:
            payment = event["payload"]["payment"]["entity"]
            transaction_id = self._order_tx(payment["order_id"])
            payment_id = payment["id"]
        except (KeyError, TypeError):
            raise HTTPException(400, "Missing Razorpay payment data") from None
        except HTTPException as exc:
            if exc.status_code == 404:
                return {"accepted": True, "unrelated": True}
            raise
        result = self.reconcile(transaction_id, payment_id)
        if result.status == "PENDING" and result.detail == "Provider result unconfirmed. Check status again.":
            raise HTTPException(503, "Razorpay reconciliation needs a retry")
        self.journal.save_evidence(dedupe, "razorpay_webhook", {"transaction_id": transaction_id})
        return {"accepted": True}


def create_razorpay_router(payments: RazorpayPayments) -> APIRouter:
    router = APIRouter()

    def require_pin(pin: str | None) -> None:
        expected = os.environ.get("DWARAPALA_DEMO_PIN", "")
        if not expected or not pin or not hmac.compare_digest(pin.encode(), expected.encode()):
            raise HTTPException(401, "Invalid or missing demo PIN")

    @router.get("/config")
    def config():
        return {"configured": payments.config.configured, "mode": "test",
                "webhook_configured": bool(payments.config.webhook_secret)}

    @router.post("/order")
    def order(body: OrderCreateRequest, x_demo_pin: str | None = Header(default=None)):
        require_pin(x_demo_pin)
        return payments.checkout(body.transaction_id)

    @router.post("/verify")
    def verify(body: VerifyPaymentRequest, x_demo_pin: str | None = Header(default=None)):
        require_pin(x_demo_pin)
        result = payments.verify(body)
        return {**result.model_dump(), "verified": result.status == "SUCCESS"}

    @router.post("/status")
    def payment_status(body: OrderCreateRequest, x_demo_pin: str | None = Header(default=None)):
        require_pin(x_demo_pin)
        return payments.reconcile(body.transaction_id)

    @router.post("/cancel")
    def cancel(body: OrderCreateRequest, x_demo_pin: str | None = Header(default=None)):
        require_pin(x_demo_pin)
        return payments.cancel(body.transaction_id)

    @router.post("/webhook")
    async def webhook(request: Request, x_razorpay_signature: str = Header(default=""),
                      x_razorpay_event_id: str = Header(default="")):
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > 256_000:
                raise HTTPException(413, "Razorpay webhook is too large")
        return await run_in_threadpool(payments.webhook, bytes(raw), x_razorpay_signature, x_razorpay_event_id)

    return router
