"""Offline Check Before Pay risk scoring engine (UPI ID, QR, link, phone).

Uses only the Python standard library. Never fetches or opens any link, QR
target, or phone number over the network.
"""
from __future__ import annotations

import ipaddress
import json
import re
import urllib.parse
from pathlib import Path
from typing import Literal

CheckKind = Literal["upi_id", "qr", "link", "phone"]
Severity = Literal["info", "warn", "danger"]
Level = Literal["green", "amber", "red"]

DISCLAIMER_EN = "A low score does not guarantee safety."
DISCLAIMER_KN = "ಕಡಿಮೆ ಅಂಕ ಸುರಕ್ಷತೆಯ ಖಾತರಿ ಅಲ್ಲ."

_REPO_ROOT = Path(__file__).resolve().parent.parent
_MERCHANTS_PATH = _REPO_ROOT / "gateway" / "merchant_validation" / "merchants.json"
_FLAGGED_VPAS_PATH = _REPO_ROOT / "gateway" / "merchant_validation" / "flagged_vpas.json"
_SAMPLE_NUMBERS_PATH = _REPO_ROOT / "scenarios" / "sample_scam_numbers.json"

_UPI_FORMAT_RE = re.compile(r"^[a-zA-Z0-9._-]+@[a-zA-Z0-9._-]+$")
_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff]")
_IMPERSONATION_WORDS = (
    "refund",
    "customercare",
    "care",
    "support",
    "helpdesk",
    "kyc",
    "verify",
    "rbi",
    "sbi",
    "hdfc",
    "icici",
    "cashback",
    "prize",
    "lottery",
    "reward",
    "escrow",
)
_QR_SCAM_WORDS = (
    "receive",
    "refund",
    "cashback",
    "prize",
    "reward",
    "won",
    "lottery",
)
_BRAND_DOMAINS = (
    "amazon.in",
    "flipkart.com",
    "paytm.com",
    "phonepe.com",
    "onlinesbi.sbi",
    "hdfcbank.com",
    "icicibank.com",
    "npci.org.in",
    "rbi.org.in",
    "incometax.gov.in",
    "cybercrime.gov.in",
)
_SHORTENERS = {
    "bit.ly",
    "tinyurl.com",
    "t.co",
    "cutt.ly",
    "rb.gy",
    "is.gd",
    "shorturl.at",
}
_RISKY_LINK_WORDS = (
    "kyc",
    "refund",
    "verify",
    "reward",
    "lottery",
    "prize",
    "update-pan",
)
_RISKY_TLDS = (".xyz", ".top", ".click", ".zip", ".mov")


def _edit_distance(a: str, b: str) -> int:
    if a == b:
        return 0
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            curr.append(min(curr[-1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def _leet_fold(text: str) -> str:
    return text.lower().replace("0", "o").replace("1", "l").replace("5", "s")


def _finding(
    code: str, severity: Severity, message: str, message_kn: str
) -> dict[str, str]:
    return {
        "code": code,
        "message": message,
        "message_kn": message_kn,
        "severity": severity,
    }


def _load_merchants() -> list[dict[str, object]]:
    return json.loads(_MERCHANTS_PATH.read_text(encoding="utf-8"))


def _load_flagged_vpas() -> set[str]:
    items = json.loads(_FLAGGED_VPAS_PATH.read_text(encoding="utf-8"))
    return {str(v).strip().lower() for v in items}


def _load_sample_numbers() -> set[str]:
    data = json.loads(_SAMPLE_NUMBERS_PATH.read_text(encoding="utf-8"))
    return {str(n).strip() for n in data.get("numbers", [])}


def _check_upi(value: str, trusted_data: dict | None = None) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    merchants = trusted_data["merchants"] if trusted_data is not None else _load_merchants()
    flagged = set(trusted_data["flagged_vpas"]) if trusted_data is not None else _load_flagged_vpas()

    has_non_ascii_or_space = (
        any(ord(ch) > 127 or ch.isspace() for ch in value)
        or bool(_ZERO_WIDTH_RE.search(value))
    )
    if has_non_ascii_or_space:
        findings.append(
            _finding(
                "UPI_NON_ASCII",
                "danger",
                "Contains look-alike or hidden characters.",
                "ಮೋಸದ ಅಥವಾ ಕಾಣದ ಅಕ್ಷರಗಳಿವೆ.",
            )
        )

    lower_val = value.strip().lower()
    if not has_non_ascii_or_space and not _UPI_FORMAT_RE.match(value):
        findings.append(
            _finding(
                "UPI_BAD_FORMAT",
                "warn",
                "Not a valid UPI ID.",
                "ಇದು ಸರಿಯಾದ UPI ID ಅಲ್ಲ.",
            )
        )

    if lower_val in flagged:
        findings.append(
            _finding(
                "UPI_FLAGGED",
                "danger",
                "This UPI ID is on the fraud risk list.",
                "ಈ UPI ID ವಂಚನೆ ಅಪಾಯ ಪಟ್ಟಿಯಲ್ಲಿದೆ.",
            )
        )

    verified_merchants = [m for m in merchants if m.get("verified")]
    exact_verified = next(
        (m for m in verified_merchants if str(m["vpa"]).lower() == lower_val),
        None,
    )

    if exact_verified is not None:
        m_name = str(exact_verified["name"])
        findings.append(
            _finding(
                "UPI_VERIFIED",
                "info",
                f"Belongs to {m_name} (verified shop).",
                f"ಇದು {m_name} ಅವರದ್ದು (ಪರಿಶೀಲಿಸಿದ ಅಂಗಡಿ).",
            )
        )
    else:
        name_part = lower_val.split("@", 1)[0] if "@" in lower_val else lower_val
        folded_name = _leet_fold(name_part)
        lookalike_merchant: str | None = None
        for m in verified_merchants:
            m_vpa_name = str(m["vpa"]).split("@", 1)[0].lower()
            m_id = str(m["merchant_id"]).lower()
            if (
                _edit_distance(name_part, m_vpa_name) <= 2
                or m_vpa_name in name_part
                or m_id in name_part
                or folded_name == m_vpa_name
                or _edit_distance(folded_name, m_vpa_name) <= 1
            ):
                lookalike_merchant = str(m["name"])
                break

        if lookalike_merchant is not None:
            findings.append(
                _finding(
                    "UPI_LOOKALIKE",
                    "danger",
                    f"Looks like {lookalike_merchant}'s UPI ID, but it is different.",
                    f"ಇದು {lookalike_merchant} ಅವರ UPI ID ಯಂತೆ ಕಾಣುತ್ತದೆ, ಆದರೆ ಬೇರೆ.",
                )
            )
        elif lower_val not in flagged:
            findings.append(
                _finding(
                    "UPI_UNKNOWN",
                    "warn",
                    "Not a known shop. Pay only people you know.",
                    "ಪರಿಚಿತ ಅಂಗಡಿಯಲ್ಲ. ನಿಮಗೆ ಗೊತ್ತಿರುವವರಿಗೆ ಮಾತ್ರ ಪಾವತಿಸಿ.",
                )
            )

    if any(word in lower_val for word in _IMPERSONATION_WORDS):
        findings.append(
            _finding(
                "UPI_IMPERSONATION",
                "warn",
                "Uses words like 'refund', 'KYC' or 'customer care'. Real companies never ask you to pay for these.",
                "'ರಿಫಂಡ್', 'KYC', 'ಕಸ್ಟಮರ್ ಕೇರ್' ಎಂಬ ಪದಗಳಿವೆ. ನಿಜವಾದ ಕಂಪನಿಗಳು ಇದಕ್ಕೆ ಹಣ ಕೇಳುವುದಿಲ್ಲ.",
            )
        )

    return findings


def _check_qr(value: str, trusted_data: dict | None = None) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    try:
        parsed = urllib.parse.urlparse(value.strip())
    except ValueError:
        return [_finding("QR_NOT_UPI", "danger", "Malformed UPI payment QR.", "Malformed UPI payment QR.")]
    qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=False)

    pa = (qs.get("pa") or [""])[0].strip()
    pn = (qs.get("pn") or [""])[0].strip()
    am = (qs.get("am") or [""])[0].strip()
    tn = (qs.get("tn") or [""])[0].strip()

    if parsed.scheme.lower() != "upi" or parsed.netloc.lower() != "pay" or not pa:
        findings.append(
            _finding(
                "QR_NOT_UPI",
                "danger",
                "This is not a UPI payment QR.",
                "ಇದು UPI ಪಾವತಿ QR ಅಲ್ಲ.",
            )
        )
        return findings

    combined_note = f"{pn} {tn}".lower()
    if am and any(word in combined_note for word in _QR_SCAM_WORDS):
        findings.append(
            _finding(
                "QR_RECEIVE_SCAM",
                "danger",
                f"Scanning a QR never gives you money. This QR asks you to PAY Rs {am}.",
                f"QR ಸ್ಕ್ಯಾನ್ ಮಾಡಿದರೆ ಹಣ ಬರುವುದಿಲ್ಲ. ಈ QR ನಿಮ್ಮಿಂದ Rs {am} ಪಾವತಿ ಕೇಳುತ್ತಿದೆ.",
            )
        )

    if pn:
        pn_lower = pn.lower()
        for m in (trusted_data["merchants"] if trusted_data is not None else _load_merchants()):
            if not m.get("verified"):
                continue
            m_name = str(m["name"])
            m_id = str(m["merchant_id"])
            m_vpa = str(m["vpa"])
            if (m_name.lower() in pn_lower or m_id.lower() in pn_lower) and pa.lower() != m_vpa.lower():
                findings.append(
                    _finding(
                        "QR_NAME_MISMATCH",
                        "danger",
                        f"The name says {pn}, but the money goes to {pa}.",
                        f"ಹೆಸರು {pn} ಎಂದಿದೆ, ಆದರೆ ಹಣ {pa} ಗೆ ಹೋಗುತ್ತದೆ.",
                    )
                )
                break

    findings.extend(_check_upi(pa, trusted_data))
    return findings


def _check_link(value: str) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    raw = value.strip()
    try:
        parsed = urllib.parse.urlparse(raw if "://" in raw else f"http://{raw}")
    except ValueError:
        return [_finding("LINK_BAD_FORMAT", "danger", "Malformed payment link.", "Malformed payment link.")]
    scheme = parsed.scheme.lower()
    netloc = parsed.netloc
    host_only = (parsed.hostname or "").lower()
    bare_host = host_only[4:] if host_only.startswith("www.") else host_only
    path_lower = parsed.path.lower()

    if "xn--" in host_only or any(ord(ch) > 127 for ch in host_only):
        findings.append(
            _finding(
                "LINK_PUNYCODE",
                "danger",
                "Uses disguised letters in the web address.",
                "ವೆಬ್ ವಿಳಾಸದಲ್ಲಿ ಮರೆಮಾಚಿದ ಅಕ್ಷರಗಳಿವೆ.",
            )
        )

    is_ip = False
    if host_only:
        try:
            ipaddress.ip_address(host_only)
            is_ip = True
        except ValueError:
            is_ip = False
    if is_ip or "@" in netloc:
        findings.append(
            _finding(
                "LINK_IP",
                "danger",
                "Uses a hidden or number-only address instead of a real name.",
                "ನಿಜವಾದ ಹೆಸರಿನ ಬದಲು ಮರೆಮಾಚಿದ ಅಥವಾ ಸಂಖ್ಯೆಯ ವಿಳಾಸ ಬಳಸಿದೆ.",
            )
        )

    if bare_host and not is_ip:
        folded_host = _leet_fold(bare_host)
        for brand in _BRAND_DOMAINS:
            if bare_host == brand or bare_host.endswith("." + brand):
                break
            brand_sld = brand.split(".", 1)[0]
            host_sld = bare_host.split(".", 1)[0]
            folded_sld = _leet_fold(host_sld)
            if (
                _edit_distance(bare_host, brand) <= 2
                or _edit_distance(folded_host, brand) <= 2
                or brand_sld in bare_host
                or brand_sld in folded_host
                or _edit_distance(folded_sld, brand_sld) <= 1
            ):
                findings.append(
                    _finding(
                        "LINK_LOOKALIKE",
                        "danger",
                        f"Pretends to be {brand}, but the real address is {bare_host}.",
                        f"ಇದು {brand} ಎಂದು ನಟಿಸುತ್ತದೆ, ಆದರೆ ನಿಜವಾದ ವಿಳಾಸ {bare_host}.",
                    )
                )
                break

    if bare_host in _SHORTENERS:
        findings.append(
            _finding(
                "LINK_SHORTENER",
                "warn",
                "Short link hides where it really goes.",
                "ಚಿಕ್ಕ ಲಿಂಕ್ ನಿಜವಾದ ವಿಳಾಸವನ್ನು ಮರೆಮಾಡುತ್ತದೆ.",
            )
        )

    if scheme != "https":
        findings.append(
            _finding(
                "LINK_NO_HTTPS",
                "warn",
                "Not a secure (https) link.",
                "ಇದು ಸುರಕ್ಷಿತ (https) ಲಿಂಕ್ ಅಲ್ಲ.",
            )
        )

    combined = f"{host_only}{path_lower}"
    if any(w in combined for w in _RISKY_LINK_WORDS) or any(
        host_only.endswith(tld) for tld in _RISKY_TLDS
    ):
        findings.append(
            _finding(
                "LINK_RISKY_WORDS",
                "warn",
                "Mentions KYC, refund or rewards, common scam bait.",
                "KYC, ರಿಫಂಡ್ ಅಥವಾ ಬಹುಮಾನದ ಬಗ್ಗೆ ಹೇಳುತ್ತದೆ. ಇದು ಸಾಮಾನ್ಯ ವಂಚನೆ ಆಮಿಷ.",
            )
        )

    return findings


def _check_phone(value: str) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    compact = re.sub(r"[\s\-()]+", "", value.strip())
    sample_numbers = _load_sample_numbers()

    is_intl = compact.startswith("+") and not compact.startswith("+91")
    if is_intl:
        findings.append(
            _finding(
                "PHONE_INTERNATIONAL",
                "warn",
                "International number. Be careful if it claims to be an Indian bank or office.",
                "ಅಂತರರಾಷ್ಟ್ರೀಯ ಸಂಖ್ಯೆ. ಭಾರತೀಯ ಬ್ಯಾಂಕ್ ಅಥವಾ ಕಚೇರಿ ಎಂದು ಹೇಳಿದರೆ ಎಚ್ಚರ.",
            )
        )

    digits = compact
    if digits.startswith("+91"):
        digits = digits[3:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]

    if digits in sample_numbers:
        findings.append(
            _finding(
                "PHONE_SAMPLE_LIST",
                "danger",
                "Reported in our SAMPLE scam list (demo data).",
                "ನಮ್ಮ ಮಾದರಿ ವಂಚನೆ ಪಟ್ಟಿಯಲ್ಲಿ ವರದಿಯಾಗಿದೆ (ಡೆಮೋ ಮಾಹಿತಿ).",
            )
        )
    elif not re.match(r"^[6-9]\d{9}$", digits):
        findings.append(
            _finding(
                "PHONE_BAD_FORMAT",
                "warn",
                "Not a valid Indian mobile number.",
                "ಇದು ಸರಿಯಾದ ಭಾರತೀಯ ಮೊಬೈಲ್ ಸಂಖ್ಯೆ ಅಲ್ಲ.",
            )
        )

    return findings


# A value that is not even a valid identifier is never "safe": floor it at amber.
_AMBER_FLOOR_CODES = frozenset({"PHONE_BAD_FORMAT"})

DEFAULT_RED_MIN = 65
DEFAULT_AMBER_MIN = 30

# v1.1: plain names for the QR scam types the engine already detects.
QR_SCAM_TYPES = {
    "QR_NOT_UPI": "Not a UPI payment QR",
    "QR_RECEIVE_SCAM": "\"Scan to receive money\" scam",
    "QR_NAME_MISMATCH": "Shop name does not match the payee",
    "UPI_FLAGGED": "Payee on the fraud risk list",
    "UPI_LOOKALIKE": "Look-alike payee UPI ID",
    "UPI_IMPERSONATION": "Payee pretends to be help/support",
    "UPI_NON_ASCII": "Disguised letters in the UPI ID",
    "UPI_BAD_FORMAT": "Malformed UPI ID",
}

_QR_FIELD_NAMES = {
    "pa": "Payee UPI ID", "pn": "Payee name", "am": "Amount", "cu": "Currency", "tn": "Note",
    "mc": "Merchant code", "tr": "Reference", "tid": "Transaction id", "url": "Link", "mode": "Mode",
}


def parse_upi_qr(value: str) -> dict[str, object] | None:
    """Split a upi://pay?... payload into labelled fields (first value of each, max 20)."""
    try:
        parsed = urllib.parse.urlparse(value.strip())
    except ValueError:
        return None
    if parsed.scheme.lower() != "upi":
        return None
    qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=False)
    fields = []
    for key in list(qs)[:20]:
        fields.append({
            "key": key[:20],
            "label": _QR_FIELD_NAMES.get(key.lower(), "Other"),
            "value": str(qs[key][0])[:200],
        })
    return {"scheme": parsed.scheme.lower(), "action": parsed.netloc.lower(), "fields": fields}


def qr_scam_types(findings: list[dict[str, str]]) -> list[str]:
    return [QR_SCAM_TYPES[f["code"]] for f in findings if f["code"] in QR_SCAM_TYPES and f["severity"] != "info"]


def evaluate_check(
    kind: CheckKind,
    value: str,
    *,
    red_min: int = DEFAULT_RED_MIN,
    amber_min: int = DEFAULT_AMBER_MIN,
    trusted_data: dict | None = None,
) -> dict[str, object]:
    """Run offline risk checks on a UPI ID, QR payload, link, or phone number.

    red_min / amber_min are the level boundaries (v1.1 admin-tunable, demo side only).
    Any danger finding is always red.
    """
    if not 0 < amber_min < red_min <= 100:
        raise ValueError("Invalid level boundaries")
    if kind == "upi_id":
        findings = _check_upi(value, trusted_data)
    elif kind == "qr":
        findings = _check_qr(value, trusted_data)
    elif kind == "link":
        findings = _check_link(value)
    elif kind == "phone":
        findings = _check_phone(value)
    else:
        raise ValueError(f"Unsupported check kind: {kind}")

    score = 0
    has_danger = False
    for f in findings:
        if f["severity"] == "danger":
            score += 40
            has_danger = True
        elif f["severity"] == "warn":
            score += 15
    if has_danger:
        score = max(score, red_min)
    if any(f["code"] in _AMBER_FLOOR_CODES for f in findings):
        score = max(score, amber_min)
    score = min(score, 100)

    if score >= red_min:
        level: Level = "red"
    elif score >= amber_min:
        level = "amber"
    else:
        level = "green"

    result: dict[str, object] = {
        "kind": kind,
        "value": value,
        "score": score,
        "level": level,
        "findings": findings,
        "disclaimer": DISCLAIMER_EN,
        "disclaimer_kn": DISCLAIMER_KN,
    }
    if kind == "qr":  # v1.1 additive fields
        result["parsed"] = parse_upi_qr(value)
        result["scam_types"] = qr_scam_types(findings)
    return result
