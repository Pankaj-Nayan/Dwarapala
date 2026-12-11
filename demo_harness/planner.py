"""Trusted shopping chat planner for Dwarapala Round B.

Sees ONLY the user's own natural-language text (English, Kannada, or mixed
Kannada+Latin) — never untrusted merchant pages or LLM-chosen payees.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Literal

from agent.llm import LLMError, LLMProvider

_GATEWAY_MV_DIR = (
    Path(__file__).resolve().parent.parent / "gateway" / "merchant_validation"
)
_MERCHANTS_PATH = _GATEWAY_MV_DIR / "merchants.json"
_CATALOG_PATH = _GATEWAY_MV_DIR / "catalog.json"

_MIN_LIMIT_RUPEES = 1
_MAX_LIMIT_RUPEES = 100_000
_DEFAULT_VALID_HOURS = 24

_KANNADA_DIGITS = str.maketrans("೦೧೨೩೪೫೬೭೮೯", "0123456789")

_HEADPHONE_SYNONYMS: tuple[str, ...] = (
    "headphones",
    "headphone",
    "headsets",
    "headset",
    "earphones",
    "earphone",
    "earbuds",
    "earbud",
    "ಹೆಡ್ಫೋನ್",
    "ಹೆಡ್ ಫೋನ್",
    "ಇಯರ್ಫೋನ್",
    "ಇಯರ್ ಫೋನ್",
)

_AMOUNT_RE = re.compile(
    r"(?:(?:rs\.?|₹|inr)\s*)?"
    r"(\d[\d,]*(?:\.\d{1,2})?)"
    r"(?:\s*(k|thousand|ಸಾವಿರ|saavira|lakh|lakhs|ರೂಪಾಯಿ|ರೂ|rupees?))?",
    re.IGNORECASE,
)

_PLANNER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "item": {"type": "string"},
        "max_amount_rupees": {"type": "number"},
        "purpose": {"type": "string"},
    },
    "required": ["item", "max_amount_rupees", "purpose"],
    "additionalProperties": False,
}

_PLANNER_SYSTEM_PROMPT = (
    "You extract a user's shopping intent into JSON with keys: "
    "item (short item name), max_amount_rupees (numeric budget in INR), "
    "and purpose (short English description). Do not invent merchants or payees."
)


class PlanValidationError(ValueError):
    """Raised when user chat text cannot form a valid demo mandate draft."""


@dataclass(frozen=True)
class TrustedMerchant:
    id: str
    name: str


def load_verified_merchants() -> list[TrustedMerchant]:
    """Load verified merchants from gateway/merchant_validation/merchants.json."""
    raw = json.loads(_MERCHANTS_PATH.read_text(encoding="utf-8"))
    return [
        TrustedMerchant(id=str(m["merchant_id"]), name=str(m["name"]))
        for m in raw
        if bool(m.get("verified"))
    ]


def load_supported_categories() -> set[str]:
    """Return supported item categories from the demo catalog."""
    raw = json.loads(_CATALOG_PATH.read_text(encoding="utf-8"))
    if raw:
        return {"headphones"}
    return set()


def detect_language(text: str) -> Literal["en", "kn", "mixed"]:
    """Detect en, kn, or mixed based on Kannada and Latin script presence."""
    has_kn = any(0x0C80 <= ord(ch) <= 0x0CFF for ch in text)
    has_latin = any(ch.isascii() and ch.isalpha() for ch in text)
    if has_kn and has_latin:
        return "mixed"
    if has_kn:
        return "kn"
    return "en"


def _strip_joiners(text: str) -> str:
    return text.replace("\u200c", "").replace("\u200d", "")


def _detect_category(text: str) -> str | None:
    cleaned = _strip_joiners(text).lower()
    for syn in _HEADPHONE_SYNONYMS:
        if syn in cleaned:
            return "headphones"
    return None


def _extract_amount_rupees(text: str) -> tuple[int | None, str]:
    normalized = text.translate(_KANNADA_DIGITS)
    best_amount: int | None = None
    best_text = ""

    for match in _AMOUNT_RE.finditer(normalized):
        num_str = match.group(1).replace(",", "")
        unit = (match.group(2) or "").lower()
        try:
            val = Decimal(num_str)
        except InvalidOperation:
            continue

        if unit in ("k", "thousand", "ಸಾವಿರ", "saavira"):
            val *= 1000
        elif unit in ("lakh", "lakhs"):
            val *= 100_000

        rupees = int(val.to_integral_value())
        best_amount = rupees
        best_text = match.group(0).strip()
        break

    return best_amount, best_text


def plan_mandate(
    text: str,
    *,
    llm_provider: LLMProvider | None = None,
) -> dict[str, Any]:
    """Parse user chat text into a validated mandate draft (rules + optional Granite)."""
    language = detect_language(text)
    category = _detect_category(text)
    supported_categories = load_supported_categories()

    if category is None or category not in supported_categories:
        raise PlanValidationError("In this demo I can only shop for headphones")

    rules_rupees, amount_text = _extract_amount_rupees(text)
    if rules_rupees is None:
        raise PlanValidationError(
            "I could not find a price limit. Try: headphones under 3000"
        )

    if rules_rupees < _MIN_LIMIT_RUPEES or rules_rupees > _MAX_LIMIT_RUPEES:
        raise PlanValidationError(
            "Price limit must be between Rs 1 and Rs 1,00,000"
        )

    source: Literal["granite", "rules"] = "rules"
    purpose = "Wireless headphones"
    warnings: list[str] = []

    if llm_provider is not None:
        try:
            reply = llm_provider.complete_json(
                _PLANNER_SYSTEM_PROMPT,
                text,
                _PLANNER_SCHEMA,
            )
            source = "granite"
            raw_purpose = str(reply.get("purpose", "")).strip()
            if raw_purpose:
                purpose = raw_purpose[:120]

            raw_amt = reply.get("max_amount_rupees")
            if raw_amt is not None and not isinstance(raw_amt, bool):
                try:
                    granite_rupees = int(
                        Decimal(str(raw_amt).replace(",", "").strip()).to_integral_value()
                    )
                    if granite_rupees != rules_rupees:
                        warnings.append(
                            f"Granite read Rs {granite_rupees:,}; using Rs {rules_rupees:,} "
                            f"from your words - please check"
                        )
                except (InvalidOperation, ValueError):
                    pass
        except (LLMError, Exception):
            source = "rules"

    verified_merchants = load_verified_merchants()
    limit_paise = rules_rupees * 100

    return {
        "draft": {
            "purpose": purpose,
            "category": category,
            "max_amount_paise": limit_paise,
            "total_budget_paise": limit_paise,
            "allowed_merchants": [
                {"id": m.id, "name": m.name} for m in verified_merchants
            ],
            "valid_hours": _DEFAULT_VALID_HOURS,
        },
        "source": source,
        "language": language,
        "understood": {
            "item": category,
            "amount_text": amount_text or f"Rs {rules_rupees:,}",
        },
        "warnings": warnings,
    }
