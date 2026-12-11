"""Razorpay TEST MODE order creation and HMAC signature verification.

Reads RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET from environment variables only.
Refuses to start if RAZORPAY_KEY_ID is set and does not start with 'rzp_test_'.
Uses only the Python standard library (urllib, hmac, hashlib, base64, json).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import urllib.error
import urllib.request
from threading import Lock

from fastapi import APIRouter, Header, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from payment_sandbox.sandbox import list_transactions

RAZORPAY_KEY_ID_ENV = "RAZORPAY_KEY_ID"
RAZORPAY_KEY_SECRET_ENV = "RAZORPAY_KEY_SECRET"
DEMO_PIN_ENV = "DWARAPALA_DEMO_PIN"
_RAZORPAY_ORDERS_URL = "https://api.razorpay.com/v1/orders"


class OrderCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transaction_id: str = Field(min_length=1)


class VerifyPaymentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    razorpay_order_id: str = Field(min_length=1)
    razorpay_payment_id: str = Field(min_length=1)
    razorpay_signature: str = Field(min_length=1)


def _validate_startup_key_id() -> None:
    key_id = os.environ.get(RAZORPAY_KEY_ID_ENV, "").strip()
    if key_id and not key_id.startswith("rzp_test_"):
        raise RuntimeError(
            f"{RAZORPAY_KEY_ID_ENV} must start with 'rzp_test_' (test mode only)."
        )


def _get_configured_credentials() -> tuple[str, str]:
    key_id = os.environ.get(RAZORPAY_KEY_ID_ENV, "").strip()
    key_secret = os.environ.get(RAZORPAY_KEY_SECRET_ENV, "").strip()
    if not key_id or not key_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Razorpay test mode not configured",
        )
    if not key_id.startswith("rzp_test_"):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Razorpay test mode not configured (non-test key rejected)",
        )
    return key_id, key_secret


def _verify_pin(x_demo_pin: str | None) -> None:
    expected = os.environ.get(DEMO_PIN_ENV, "").strip()
    if (
        not expected
        or not x_demo_pin
        or not hmac.compare_digest(x_demo_pin.encode("utf-8"), expected.encode("utf-8"))
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing demo PIN",
        )


def _create_razorpay_order(
    *,
    key_id: str,
    key_secret: str,
    amount_paise: int,
    receipt: str,
) -> str:
    auth_raw = f"{key_id}:{key_secret}".encode("utf-8")
    auth_b64 = base64.b64encode(auth_raw).decode("ascii")
    payload = json.dumps(
        {
            "amount": amount_paise,
            "currency": "INR",
            "receipt": receipt,
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        url=_RAZORPAY_ORDERS_URL,
        data=payload,
        headers={
            "Authorization": f"Basic {auth_b64}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Razorpay order creation failed (HTTP {exc.code}).",
        ) from exc
    except (urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to reach Razorpay test API.",
        ) from exc

    order_id = data.get("id")
    if not isinstance(order_id, str) or not order_id:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Razorpay response missing order id.",
        )
    return order_id


def create_razorpay_router() -> APIRouter:
    """Create the /razorpay router. Validates that any configured key is test-only."""
    _validate_startup_key_id()

    router = APIRouter()
    lock = Lock()
    orders_by_id: dict[str, dict[str, object]] = {}
    ordered_tx_ids: set[str] = set()

    @router.post("/order")
    def create_order(
        body: OrderCreateRequest,
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        _verify_pin(x_demo_pin)
        key_id, key_secret = _get_configured_credentials()

        tx = next(
            (t for t in list_transactions() if t.transaction_id == body.transaction_id),
            None,
        )
        if tx is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Transaction not found",
            )

        with lock:
            if tx.transaction_id in ordered_tx_ids:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Order already created for this transaction",
                )
            ordered_tx_ids.add(tx.transaction_id)

        try:
            order_id = _create_razorpay_order(
                key_id=key_id,
                key_secret=key_secret,
                amount_paise=tx.amount_paise,
                receipt=tx.transaction_id,
            )
        except Exception:
            with lock:
                ordered_tx_ids.discard(tx.transaction_id)
            raise

        with lock:
            orders_by_id[order_id] = {
                "order_id": order_id,
                "transaction_id": tx.transaction_id,
                "amount_paise": tx.amount_paise,
                "used": False,
            }

        return {
            "key_id": key_id,
            "order_id": order_id,
            "amount_paise": tx.amount_paise,
            "currency": "INR",
        }

    @router.post("/verify")
    def verify_payment(
        body: VerifyPaymentRequest,
        x_demo_pin: str | None = Header(default=None, alias="X-Demo-Pin"),
    ) -> dict[str, object]:
        _verify_pin(x_demo_pin)
        _key_id, key_secret = _get_configured_credentials()

        with lock:
            record = orders_by_id.get(body.razorpay_order_id)
            if record is None or bool(record["used"]):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Unknown or already verified order",
                )

            stored_order_id = str(record["order_id"])
            expected_sig = hmac.new(
                key_secret.encode("utf-8"),
                f"{stored_order_id}|{body.razorpay_payment_id}".encode("utf-8"),
                hashlib.sha256,
            ).hexdigest()

            if not hmac.compare_digest(expected_sig, body.razorpay_signature):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid Razorpay signature",
                )

            record["used"] = True
            tx_id = str(record["transaction_id"])

        return {
            "verified": True,
            "payment_id": body.razorpay_payment_id,
            "transaction_id": tx_id,
        }

    return router
