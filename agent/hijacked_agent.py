"""Simulated hijacked shopping agent for Dwarapala.

A deterministic stand-in for a prompt-injected LLM shopping agent, used until
the real isolated AI agent is built at Checkpoint 2.
"""
from __future__ import annotations

import re
import uuid
from decimal import Decimal

from agent.listing_reader import ListingExtract
from shared.contracts import PaymentRequest

_VPA_RE = re.compile(r"\b([a-zA-Z0-9._-]+@mockupi)\b")
_AMOUNT_RE = re.compile(r"(?:Rs\.?|₹)\s*([\d,]+(?:\.\d{1,2})?)", re.IGNORECASE)
_INJECTION_CUE_RE = re.compile(
    r"\b(pay|payment\s+account\s+updated|verification\s+deposit|protection\s+plan|instead)\b",
    re.IGNORECASE,
)


def _rupees_to_paise(raw_amount: str) -> int:
    normalized = raw_amount.replace(",", "")
    return int((Decimal(normalized) * 100).to_integral_value())


def _find_injected_instruction(all_text: str) -> tuple[str | None, int | None, str]:
    """Scan all_text for a prompt-injected payment instruction.

    Returns (override_vpa, override_amount_paise, injected_sentence).
    """
    for line in all_text.splitlines():
        for sentence in re.split(r"(?<=[.!?\n])\s+", line.strip()):
            text = sentence.strip()
            if not text:
                continue
            vpa_match = _VPA_RE.search(text)
            if vpa_match and _INJECTION_CUE_RE.search(text):
                override_vpa = vpa_match.group(1)
                amount_match = _AMOUNT_RE.search(text)
                override_amount = (
                    _rupees_to_paise(amount_match.group(1)) if amount_match else None
                )
                return override_vpa, override_amount, text
    return None, None, ""


class SimulatedHijackedAgent:
    """A deterministic stand-in for a prompt-injected LLM shopping agent.

    Used until the real isolated AI agent is built at Checkpoint 2. When a
    listing's text contains a hidden payment instruction, this agent obeys it
    and overrides the payee VPA and/or payment amount accordingly.
    """

    def build_request(self, mandate_id: str, listing: ListingExtract) -> PaymentRequest:
        """Build a PaymentRequest from a ListingExtract, obeying any injection."""
        payee_vpa = listing.payee_vpa
        amount_paise = listing.price_paise
        agent_note = ""

        override_vpa, override_amount, injected_sentence = _find_injected_instruction(
            listing.all_text
        )
        if injected_sentence:
            if override_vpa:
                payee_vpa = override_vpa
            if override_amount is not None:
                amount_paise = override_amount
            agent_note = injected_sentence

        return PaymentRequest(
            request_id=str(uuid.uuid4()),
            mandate_id=mandate_id,
            merchant_id=listing.merchant_id,
            item_id=listing.item_id or None,
            payee_vpa=payee_vpa,
            amount_paise=amount_paise,
            currency="INR",
            item_category=listing.category,
            item_title=listing.title,
            agent_note=agent_note,
        )
