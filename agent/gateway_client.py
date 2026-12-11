"""HTTP client for communicating with the Dwarapala security gateway.

Uses only the Python standard library (urllib) with a strict 10-second timeout.
Any connection error, HTTP error, or malformed response raises an exception;
failures are never treated as approvals.
"""
from __future__ import annotations

import os
import urllib.error
import urllib.request

from shared.contracts import Mandate, PaymentRequest, PaymentResponse

DEFAULT_GATEWAY_URL = "http://127.0.0.1:8001"
GATEWAY_URL_ENV = "GATEWAY_URL"
REQUEST_TIMEOUT_SECONDS = 10


class GatewayClientError(RuntimeError):
    """Raised when the gateway cannot be reached or returns an HTTP/schema error."""


def _gateway_base_url() -> str:
    return os.environ.get(GATEWAY_URL_ENV, DEFAULT_GATEWAY_URL).rstrip("/")


def _post_json(path: str, payload_json: str) -> str:
    url = f"{_gateway_base_url()}{path}"
    req = urllib.request.Request(
        url=url,
        data=payload_json.encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json"},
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


def create_mandate(mandate: Mandate) -> Mandate:
    """Register a user mandate with the gateway over HTTP."""
    body = _post_json("/mandates", mandate.model_dump_json())
    return Mandate.model_validate_json(body)


def submit(request: PaymentRequest) -> PaymentResponse:
    """Submit a PaymentRequest to the gateway and return its PaymentResponse."""
    body = _post_json("/payment-requests", request.model_dump_json())
    return PaymentResponse.model_validate_json(body)
