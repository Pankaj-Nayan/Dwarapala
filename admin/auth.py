"""Admin token handling: environment validation and constant-time header check."""
from __future__ import annotations

import hmac
import os

from fastapi import HTTPException, status

from shared.contracts import AUTH_SECRET_ENV

ADMIN_TOKEN_ENV = "DWARAPALA_ADMIN_TOKEN"
ADMIN_TOKEN_HEADER = "X-Dwarapala-Admin-Token"
USER_TOKEN_ENV = "DWARAPALA_USER_TOKEN"
_MIN_LENGTH = 32


def validate_admin_token_env() -> str:
    """Return the admin token, or raise RuntimeError if it is missing, short or reused."""
    token = os.environ.get(ADMIN_TOKEN_ENV, "")
    if len(token) < _MIN_LENGTH:
        raise RuntimeError(
            f"Environment variable {ADMIN_TOKEN_ENV} must be set and at least "
            f"{_MIN_LENGTH} characters long."
        )
    for other in (AUTH_SECRET_ENV, USER_TOKEN_ENV):
        if hmac.compare_digest(token.encode("utf-8"), os.environ.get(other, "").encode("utf-8")):
            raise RuntimeError(f"{ADMIN_TOKEN_ENV} must be different from {other}.")
    return token


def make_admin_guard(expected_token: str):
    """Build a checker that raises 401 unless the header equals the admin token."""
    expected = expected_token.encode("utf-8")

    def require_admin(header_value: str | None) -> None:
        if header_value is None or not hmac.compare_digest(header_value.encode("utf-8"), expected):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or missing admin token",
            )

    return require_admin
