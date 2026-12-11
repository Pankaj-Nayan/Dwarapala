"""Admin mode for the Dwarapala demo server (v1.1).

Admin actions tune the DEMO side only (Check Before Pay levels, Shield cut-off,
demo defaults), curate the trusted lists through a validated, audited overlay,
and manage cases and labels. Nothing here can authorize a payment, skip a
gateway check or change the order of CHECK_NAMES.
"""
from admin.auth import ADMIN_TOKEN_ENV, ADMIN_TOKEN_HEADER, validate_admin_token_env
from admin.store import AdminStore

__all__ = ["ADMIN_TOKEN_ENV", "ADMIN_TOKEN_HEADER", "AdminStore", "validate_admin_token_env"]
