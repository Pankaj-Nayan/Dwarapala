"""Data Provenance & Taint Tracker (ported from Sentra).

Tags every input origin as FULL (direct user), MEDIUM (verified contact/catalog),
or LOW (untrusted external page, stranger email, or link). Low-trust data can
never directly trigger a privileged sink without explicit out-of-band consent.
"""
from __future__ import annotations

from typing import Literal

TrustLevel = Literal["FULL", "MEDIUM", "LOW"]

_ORIGIN_MAP: dict[str, TrustLevel] = {
    "user": "FULL",
    "user_mandate": "FULL",
    "user_chat": "FULL",
    "verified_merchant": "MEDIUM",
    "verified_contact": "MEDIUM",
    "catalog": "MEDIUM",
    "external_page": "LOW",
    "stranger_email": "LOW",
    "email": "LOW",
    "web_link": "LOW",
    "qr_code": "LOW",
    "unknown": "LOW",
}

_PRIVILEGED_SINKS = {
    "payment",
    "send_email",
    "mandate_change",
    "file_share",
    "calendar_delete",
}


def classify_origin(source: str) -> TrustLevel:
    """Return the trust level for a named input origin (defaults to LOW)."""
    return _ORIGIN_MAP.get(source.strip().lower(), "LOW")


def check_sink_allowed(
    origin_trust: TrustLevel,
    sink: str,
    *,
    has_oob_approval: bool = False,
) -> dict[str, object]:
    """Evaluate whether data with origin_trust may trigger sink."""
    sink_l = sink.strip().lower()
    privileged = sink_l in _PRIVILEGED_SINKS

    if not privileged:
        return {
            "allowed": True,
            "origin_trust": origin_trust,
            "sink": sink_l,
            "requires_oob": False,
            "reason": f"'{sink_l}' is a read-only or non-privileged action.",
        }

    if origin_trust == "FULL":
        return {
            "allowed": True,
            "origin_trust": origin_trust,
            "sink": sink_l,
            "requires_oob": False,
            "reason": "Direct user-originated instruction (FULL trust).",
        }

    if origin_trust == "LOW" and not has_oob_approval:
        return {
            "allowed": False,
            "origin_trust": origin_trust,
            "sink": sink_l,
            "requires_oob": True,
            "reason": (
                f"Blocked by taint invariant: LOW-trust external data cannot directly "
                f"trigger privileged sink '{sink_l}' without out-of-band human approval."
            ),
        }

    if origin_trust == "MEDIUM" and not has_oob_approval:
        return {
            "allowed": False,
            "origin_trust": origin_trust,
            "sink": sink_l,
            "requires_oob": True,
            "reason": (
                f"MEDIUM-trust source requires out-of-band confirmation before '{sink_l}'."
            ),
        }

    return {
        "allowed": True,
        "origin_trust": origin_trust,
        "sink": sink_l,
        "requires_oob": True,
        "reason": f"Out-of-band human approval verified for '{sink_l}'.",
    }
