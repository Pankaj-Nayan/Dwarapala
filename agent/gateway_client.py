"""HTTP client for communicating with the Dwarapala security gateway.

Uses only the Python standard library (urllib) with a strict 10-second timeout.
Any connection error, HTTP error, or malformed response raises an exception;
failures are never treated as approvals.
"""
from __future__ import annotations

import os
import urllib.error
import urllib.parse
import urllib.request

from shared.contracts import Mandate, PaymentRequest, PaymentResponse

DEFAULT_GATEWAY_URL = "http://127.0.0.1:8001"
GATEWAY_URL_ENV = "GATEWAY_URL"
USER_TOKEN_HEADER = "X-Dwarapala-User-Token"
REQUEST_TIMEOUT_SECONDS = 10


class GatewayClientError(RuntimeError):
    """Raised when the gateway cannot be reached or returns an HTTP/schema error."""


def _gateway_base_url() -> str:
    return os.environ.get(GATEWAY_URL_ENV, DEFAULT_GATEWAY_URL).rstrip("/")


def _post_json(
    path: str,
    payload_json: str,
    extra_headers: dict[str, str] | None = None,
) -> str:
    url = f"{_gateway_base_url()}{path}"
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(
        url=url,
        data=payload_json.encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_SECONDS) as resp:
            status = getattr(resp, "status", 200)
            body = resp.read().decode("utf-8")
            if status < 200 or status >= 300:
                raise GatewayClientError(f"Gateway returned unexpected HTTP {status}: {body}")
            return body
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise GatewayClientError(
            f"Gateway HTTP {exc.code} error on {path}: {detail}"
        ) from exc
    except urllib.error.URLError as exc:
        raise GatewayClientError(
            f"Failed to reach gateway at {url}: {exc.reason}"
        ) from exc
    except OSError as exc:
        raise GatewayClientError(f"Network error calling {url}: {exc}") from exc


def create_mandate(mandate: Mandate, user_token: str | None = None) -> Mandate:
    """Register a user mandate with the gateway over HTTP."""
    extra_headers = {USER_TOKEN_HEADER: user_token} if user_token else None
    body = _post_json("/mandates", mandate.model_dump_json(), extra_headers=extra_headers)
    return Mandate.model_validate_json(body)


def submit(request: PaymentRequest, *, user_token: str | None = None) -> PaymentResponse:
    """Submit a PaymentRequest to the gateway and return its PaymentResponse."""
    headers = {USER_TOKEN_HEADER: user_token} if user_token else None
    body = _post_json("/payment-requests", request.model_dump_json(), extra_headers=headers)
    return PaymentResponse.model_validate_json(body)


def payment_status(request_id: str, *, user_token: str | None = None) -> PaymentResponse:
    """Read an existing gateway decision and any provider execution status."""
    target = urllib.parse.quote(request_id, safe="")
    headers = {USER_TOKEN_HEADER: user_token} if user_token else {}
    request = urllib.request.Request(f"{_gateway_base_url()}/payment-requests/{target}", headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            return PaymentResponse.model_validate_json(response.read())
    except (OSError, ValueError) as exc:
        raise GatewayClientError("Gateway payment status unavailable") from exc
