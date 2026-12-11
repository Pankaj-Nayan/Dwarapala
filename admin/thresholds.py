"""Admin-tunable DEMO-SIDE risk thresholds (v1.1).

Only these values can be tuned. They affect advisory tools and demo defaults:
Check Before Pay level boundaries, the Kannada Shield cut-off, the family-approval
amount used by demo runs, and the speed limit pre-filled for new demo mandates.
The 13 gateway checks (shared.contracts.CHECK_NAMES) are not here and can never be
changed or turned off.
"""
from __future__ import annotations

from typing import Any
import math

SETTING_KEY = "thresholds"

DEFAULTS: dict[str, Any] = {
    "check_red_min": 65,          # Check Before Pay: score >= this is red (any danger finding is always red)
    "check_amber_min": 30,        # score >= this is amber
    "shield_cutoff": 0.5,         # Kannada Shield flags text scoring >= this
    "family_approval_paise": 250_000,  # demo runs with family approval ask above this amount
    "default_speed_limit": None,  # max payments per 10 min pre-filled for new demo mandates (None = none)
}

# (min, max) allowed for manual changes.
BOUNDS: dict[str, tuple[float, float]] = {
    "check_red_min": (40, 80),
    "check_amber_min": (10, 60),
    "shield_cutoff": (0.2, 0.8),
    "family_approval_paise": (50_000, 1_000_000),
    "default_speed_limit": (1, 20),
}

LABELS: dict[str, str] = {
    "check_red_min": "Check Before Pay: red from score",
    "check_amber_min": "Check Before Pay: amber from score",
    "shield_cutoff": "Kannada Shield cut-off",
    "family_approval_paise": "Family approval above (paise)",
    "default_speed_limit": "Default speed limit (payments / 10 min)",
}


def current(store: Any | None) -> dict[str, Any]:
    if store is None:
        return dict(DEFAULTS)
    saved = store.get_setting(SETTING_KEY, {}) or {}
    return validate(dict(DEFAULTS), saved)


def _num(key: str, value: Any) -> Any:
    if key == "default_speed_limit" and value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{key} must be a number")
    if not math.isfinite(value):
        raise ValueError(f"{key} must be finite")
    if key != "shield_cutoff":
        if isinstance(value, float) and not value.is_integer():
            raise ValueError(f"{key} must be a whole number")
        value = int(value)
    else:
        value = round(float(value), 2)
    lo, hi = BOUNDS[key]
    if not lo <= value <= hi:
        raise ValueError(f"{key} must be between {lo} and {hi}")
    return value


def validate(base: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    """Return the new full threshold set, or raise ValueError."""
    unknown = set(changes) - set(DEFAULTS)
    if unknown:
        raise ValueError(f"Unknown or protected setting: {sorted(unknown)[0]} (gateway checks cannot be changed here)")
    new = dict(base)
    for k, v in changes.items():
        new[k] = _num(k, v)
    if not new["check_amber_min"] < new["check_red_min"]:
        raise ValueError("Amber must start below red")
    return new


def stricter_or_equal(key: str, old: Any, new: Any) -> bool:
    """True if `new` is at least as strict as `old` for this key."""
    if key == "default_speed_limit":
        if new is None:
            return old is None
        return old is None or new <= old
    # Lower boundary / cut-off / approval amount = flags or asks more often = stricter.
    return new <= old


def loosened_keys(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    return [k for k in DEFAULTS if old.get(k) != new.get(k) and not stricter_or_equal(k, old.get(k), new.get(k))]
