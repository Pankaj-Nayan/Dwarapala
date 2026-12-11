"""Demo "user app" (composition-root code) for the Dwarapala phone UI.

Plays the role of the user by creating fresh mandates via
agent.gateway_client.create_mandate with DWARAPALA_USER_TOKEN, then running
the selected shopping agent and submitting requests over HTTP via
agent.gateway_client.submit (or recording into an isolated in-memory
unprotected wallet when guard='off').
"""
from __future__ import annotations

from demo_harness.router import DEMO_PIN_ENV, create_demo_router
from demo_harness.wallet import UnprotectedPayment, UnprotectedWallet

__all__ = [
    "DEMO_PIN_ENV",
    "UnprotectedPayment",
    "UnprotectedWallet",
    "create_demo_router",
]
