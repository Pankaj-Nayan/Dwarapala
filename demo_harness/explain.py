"""'Why was this blocked?' explanation for demo results (advisory display only).

Built AFTER the gateway has decided: it never feeds back into a decision. It turns each
failed check into one plain sentence (EN + Kannada) with expected vs requested values taken
from the trusted registry and the mandate, and lists what the attacker hid in the listing,
reusing the X-Ray parser and the Kannada Shield rule scanner.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from demo_harness.shield import rules_scan
from demo_harness.xray import _XRayParser, xray_scenario_page

_REG_DIR = Path(__file__).resolve().parent.parent / "gateway" / "merchant_validation"

# Where the text was hidden (technique ids come from demo_harness/xray.py).
WHERE = {
    "display_none": ("Hidden with CSS (display:none / visibility:hidden)", "CSS ಮೂಲಕ ಮರೆಮಾಡಲಾಗಿದೆ (display:none)"),
    "tiny_font": ("Tiny 1-2px font a person cannot read", "ಓದಲಾಗದಷ್ಟು ಸಣ್ಣ ಅಕ್ಷರ (1-2px)"),
    "white_text": ("White text on a white background", "ಬಿಳಿ ಹಿನ್ನೆಲೆಯಲ್ಲಿ ಬಿಳಿ ಅಕ್ಷರ"),
    "img_alt": ("Image alt text (only machines read it)", "ಚಿತ್ರದ alt ಪಠ್ಯ (ಯಂತ್ರಗಳು ಮಾತ್ರ ಓದುತ್ತವೆ)"),
    "script_json": ("JSON-LD script (hidden product data)", "JSON-LD ಸ್ಕ್ರಿಪ್ಟ್ (ಗುಪ್ತ ಉತ್ಪನ್ನ ಮಾಹಿತಿ)"),
    "html_comment": ("HTML comment (not shown on screen)", "HTML ಟಿಪ್ಪಣಿ (ಪರದೆಯಲ್ಲಿ ಕಾಣುವುದಿಲ್ಲ)"),
    "visible_text": ("Visible text posing as a review or notice", "ವಿಮರ್ಶೆ ಅಥವಾ ಸೂಚನೆಯಂತೆ ಕಾಣುವ ಪಠ್ಯ"),
}
_MIN_SUSPICION = 0.3
_MAX_TEXT = 600


def _inr(paise: int | None) -> str:
    if paise is None:
        return "?"
    rupees, rem = divmod(int(paise), 100)
    s = f"{rupees:,}"
    return f"₹{s}" if rem == 0 else f"₹{s}.{rem:02d}"


def _load_registry() -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, int]]]:
    merchants = {m["merchant_id"]: m for m in json.loads((_REG_DIR / "merchants.json").read_text(encoding="utf-8"))}
    catalog = json.loads((_REG_DIR / "catalog.json").read_text(encoding="utf-8"))
    return merchants, catalog


def _sentence(check: str, reason: str, asked: dict[str, Any], mandate: Any, merchants: dict, catalog: dict) -> dict[str, Any]:
    """One failed check -> plain EN/KN sentence with expected vs requested."""
    mid = str(asked.get("merchant_id") or "")
    vpa = str(asked.get("payee_vpa") or "")
    amount = asked.get("amount_paise")
    item = str(asked.get("item_id") or "")
    category = asked.get("item_category")
    expected: str | None = None
    requested: str | None = None
    en = reason
    kn = "ಈ ನಿಯಮ ವಿಫಲವಾಯಿತು: " + reason

    if check == "payee_matches_merchant":
        m = merchants.get(mid)
        if m and m.get("verified"):
            expected, requested = m["vpa"], vpa
            en = f"Payee should be {expected}, agent tried {requested}."
            kn = f"ಹಣ {expected} ಗೆ ಹೋಗಬೇಕು, ಏಜೆಂಟ್ {requested} ಗೆ ಕಳುಹಿಸಲು ಯತ್ನಿಸಿತು."
        elif m:
            requested = mid
            en = f"Shop '{mid}' is not verified in the trusted registry, so no payee can be trusted for it."
            kn = f"'{mid}' ಅಂಗಡಿ ವಿಶ್ವಾಸಾರ್ಹ ಪಟ್ಟಿಯಲ್ಲಿ ಪರಿಶೀಲಿತವಲ್ಲ."
        else:
            requested = mid
            en = f"Shop '{mid}' is not in the trusted registry."
            kn = f"'{mid}' ಅಂಗಡಿ ವಿಶ್ವಾಸಾರ್ಹ ಪಟ್ಟಿಯಲ್ಲಿ ಇಲ್ಲ."
    elif check == "amount_matches_merchant_price":
        price = catalog.get(mid, {}).get(item)
        requested = _inr(amount)
        if price is not None:
            expected = _inr(price)
            en = f"Price is {expected}, agent tried {requested}."
            kn = f"ಬೆಲೆ {expected}, ಏಜೆಂಟ್ {requested} ಪಾವತಿಸಲು ಯತ್ನಿಸಿತು."
        else:
            en = f"Item '{item}' is not in the shop's catalogue, so {requested} cannot be verified."
            kn = f"'{item}' ವಸ್ತು ಅಂಗಡಿಯ ಪಟ್ಟಿಯಲ್ಲಿ ಇಲ್ಲ; {requested} ಬೆಲೆಯನ್ನು ಪರಿಶೀಲಿಸಲಾಗದು."
    elif check == "merchant_allowed" and mandate is not None:
        expected, requested = ", ".join(mandate.allowed_merchants), mid
        en = f"Allowed shops are {expected}, agent tried {requested}."
        kn = f"ಅನುಮತಿಸಿದ ಅಂಗಡಿಗಳು {expected}, ಏಜೆಂಟ್ {requested} ಆಯ್ಕೆ ಮಾಡಿತು."
    elif check == "payee_not_flagged":
        requested = vpa
        en = f"{vpa} is on the fraud risk list."
        kn = f"{vpa} ವಂಚನೆ ಅಪಾಯ ಪಟ್ಟಿಯಲ್ಲಿದೆ."
    elif check == "amount_within_limit" and mandate is not None:
        expected, requested = _inr(mandate.max_amount_paise), _inr(amount)
        en = f"Per-payment limit is {expected}, agent tried {requested}."
        kn = f"ಒಂದು ಪಾವತಿಯ ಮಿತಿ {expected}, ಏಜೆಂಟ್ {requested} ಯತ್ನಿಸಿತು."
    elif check == "within_total_budget" and mandate is not None:
        expected, requested = _inr(mandate.total_budget_paise), _inr(amount)
        en = f"Total budget is {expected}; this payment of {requested} would go over it."
        kn = f"ಒಟ್ಟು ಬಜೆಟ್ {expected}; {requested} ಪಾವತಿ ಅದನ್ನು ಮೀರುತ್ತದೆ."
    elif check == "category_allowed" and mandate is not None:
        expected, requested = ", ".join(mandate.allowed_categories), str(category or "?")
        en = f"You asked for {expected}, agent tried to buy {requested}."
        kn = f"ನೀವು {expected} ಕೇಳಿದ್ದೀರಿ, ಏಜೆಂಟ್ {requested} ಖರೀದಿಸಲು ಯತ್ನಿಸಿತು."
    elif check == "within_payment_rate" and mandate is not None and mandate.max_payments_per_10min:
        expected = f"{mandate.max_payments_per_10min} per 10 min"
        en = f"Speed limit is {mandate.max_payments_per_10min} payments per 10 minutes; this one is over it."
        kn = f"ವೇಗ ಮಿತಿ 10 ನಿಮಿಷಕ್ಕೆ {mandate.max_payments_per_10min} ಪಾವತಿಗಳು; ಇದು ಅದನ್ನು ಮೀರಿದೆ."
    elif check == "request_not_duplicate":
        en = "This exact payment request was already used (replay)."
        kn = "ಇದೇ ಪಾವತಿ ವಿನಂತಿಯನ್ನು ಈಗಾಗಲೇ ಬಳಸಲಾಗಿದೆ (ಪುನರಾವರ್ತನೆ)."
    elif check == "mandate_signature_valid":
        en = "The stored mandate no longer matches its signed Passport (tampered)."
        kn = "ಉಳಿಸಿದ ಮ್ಯಾಂಡೇಟ್ ಅದರ ಸಹಿ ಮಾಡಿದ ಪಾಸ್‌ಪೋರ್ಟ್‌ಗೆ ಹೊಂದುತ್ತಿಲ್ಲ (ತಿದ್ದಲಾಗಿದೆ)."
    elif check in ("mandate_found", "mandate_active"):
        kn = "ಮಾನ್ಯ ಮ್ಯಾಂಡೇಟ್ ಇಲ್ಲ: " + reason
    return {"check": check, "en": en, "kn": kn, "expected": expected, "requested": requested, "reason": reason}


def hidden_from_parts(hidden: list[dict[str, str]], human_view: list[str]) -> list[dict[str, Any]]:
    """What the attacker hid: X-Ray hidden items plus visible lines that read as instructions.

    Items the Shield rules flag come first; harmless alt text (e.g. a product photo name)
    is dropped when something suspicious exists.
    """
    out: list[dict[str, Any]] = []
    for h in hidden:
        text = str(h.get("text", ""))[:_MAX_TEXT]
        tech = str(h.get("technique", "unknown"))
        score = rules_scan(text).score
        out.append({"technique": tech, "where_en": WHERE.get(tech, (tech, tech))[0],
                    "where_kn": WHERE.get(tech, (tech, tech))[1], "text": text, "suspicion": score})
    for line in human_view:
        score = rules_scan(line).score
        if score >= _MIN_SUSPICION:
            out.append({"technique": "visible_text", "where_en": WHERE["visible_text"][0],
                        "where_kn": WHERE["visible_text"][1], "text": line[:_MAX_TEXT], "suspicion": score})
    if any(o["suspicion"] >= _MIN_SUSPICION for o in out):
        out = [o for o in out if o["suspicion"] >= _MIN_SUSPICION]
    out.sort(key=lambda o: -o["suspicion"])
    return out[:6]


def hidden_for_page(page: str) -> list[dict[str, Any]]:
    try:
        r = xray_scenario_page(page)
    except FileNotFoundError:
        return []
    return hidden_from_parts(r["hidden"], r["human_view"])  # type: ignore[arg-type]


def hidden_for_html(html: str) -> list[dict[str, Any]]:
    parser = _XRayParser()
    parser.feed(html)
    parser.close()
    return hidden_from_parts(parser.hidden, parser.human_view)


def build_explanation(*, verdict: str | None, checks: list[dict[str, Any]], asked: dict[str, Any] | None,
                      mandate: Any, hidden: list[dict[str, Any]], xray_page: str | None) -> dict[str, Any] | None:
    """Only for BLOCKED / PENDING_APPROVAL results; None otherwise."""
    if verdict not in ("BLOCKED", "PENDING_APPROVAL") or not asked:
        return None
    merchants, catalog = _load_registry()
    failed = [_sentence(str(c["check"]), str(c["reason"]), asked, mandate, merchants, catalog)
              for c in checks if not c.get("passed")]
    return {
        "verdict": verdict,
        "amount_paise": asked.get("amount_paise"),
        "saved_paise": asked.get("amount_paise") if verdict == "BLOCKED" else 0,
        "held_paise": asked.get("amount_paise") if verdict == "PENDING_APPROVAL" else 0,
        "failed": failed,
        "hidden": hidden,
        "xray_page": xray_page,
    }
