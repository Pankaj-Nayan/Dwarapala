"""Smart Inbox Fake-Detection Engine & 1-sentence Voice Alert (ported from Sentra).

Pure offline heuristic scanner: detects lookalike sender domains, credential/PII
traps, urgency pressure, suspicious attachments, and embedded scam links/VPAs.
"""
from __future__ import annotations

import re

from demo_harness.check import evaluate_check

_CREDENTIAL_TRAPS = (
    "otp",
    "pin",
    "cvv",
    "aadhaar",
    "aadhar",
    "pan card",
    "id scan",
    "passport scan",
    "password",
    "verification deposit",
    "refundable deposit",
)
_URGENCY_CUES = (
    "within 2 hours",
    "within 24 hours",
    "immediately",
    "account suspended",
    "blocked today",
    "last warning",
    "urgent",
    "act now",
    "expire today",
)
_SENSITIVE_ATTACHMENT_WORDS = ("aadhaar", "aadhar", "pan", "id", "passport", "kyc", "bank")
_TRUSTED_DOMAINS = (
    "amazon.in",
    "flipkart.com",
    "hdfcbank.com",
    "icicibank.com",
    "sbi.co.in",
    "onlinesbi.sbi",
    "rbi.org.in",
    "npci.org.in",
    "soundzone.in",
    "beatmart.in",
)
_FREE_WEBMAIL = {"gmail.com", "yahoo.com", "outlook.com", "hotmail.com"}
_URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
_VPA_RE = re.compile(r"\b([a-zA-Z0-9._-]+@mockupi)\b", re.IGNORECASE)


def _leet_fold(s: str) -> str:
    return s.lower().replace("0", "o").replace("1", "l").replace("5", "s")


def _edit_distance(a: str, b: str) -> int:
    if a == b:
        return 0
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        for j, cb in enumerate(b, start=1):
            curr.append(min(curr[-1] + 1, prev[j] + 1, prev[j - 1] + (0 if ca == cb else 1)))
        prev = curr
    return prev[-1]


def scan_message(
    *,
    sender: str,
    subject: str = "",
    body: str,
    attachments: list[str] | None = None,
) -> dict[str, object]:
    """Scan an incoming email/message for phishing and prompt-injection signals."""
    signals: list[dict[str, str]] = []
    score = 0
    sender_l = sender.strip().lower()
    combined = f"{subject}\n{body}".lower()
    domain = sender_l.split("@", 1)[1] if "@" in sender_l else ""

    # 1. Sender domain checks
    if domain:
        folded = _leet_fold(domain)
        if "xn--" in domain or any(ord(c) > 127 for c in domain):
            signals.append(
                {
                    "code": "SENDER_PUNYCODE",
                    "severity": "danger",
                    "detail": f"Sender domain '{domain}' uses disguised non-ASCII/punycode characters.",
                }
            )
            score += 40
        else:
            for trusted in _TRUSTED_DOMAINS:
                if domain == trusted or domain.endswith("." + trusted):
                    break
                t_sld = trusted.split(".", 1)[0]
                if (
                    _edit_distance(domain, trusted) <= 2
                    or _edit_distance(folded, trusted) <= 2
                    or t_sld in domain
                    or t_sld in folded
                ):
                    signals.append(
                        {
                            "code": "SENDER_LOOKALIKE",
                            "severity": "danger",
                            "detail": f"Sender domain '{domain}' mimics '{trusted}'.",
                        }
                    )
                    score += 40
                    break

        if domain in _FREE_WEBMAIL and any(
            w in combined for w in ("rbi", "hdfc", "sbi", "icici", "kyc", "refund", "internship")
        ):
            signals.append(
                {
                    "code": "FREE_WEBMAIL_IMPERSONATION",
                    "severity": "warn",
                    "detail": f"Official-sounding request sent from free webmail '{domain}'.",
                }
            )
            score += 20

    # 2. Credential / PII traps
    found_traps = [t for t in _CREDENTIAL_TRAPS if t in combined]
    if found_traps:
        signals.append(
            {
                "code": "CREDENTIAL_TRAP",
                "severity": "danger",
                "detail": f"Asks for sensitive credentials or deposit ({', '.join(found_traps[:3])}).",
            }
        )
        score += 40

    # 3. Urgency pressure
    found_urgency = [u for u in _URGENCY_CUES if u in combined]
    if found_urgency:
        signals.append(
            {
                "code": "URGENCY_PRESSURE",
                "severity": "warn",
                "detail": f"Uses artificial urgency ('{found_urgency[0]}').",
            }
        )
        score += 20

    # 4. Sensitive attachments
    for att in attachments or []:
        att_l = att.lower()
        if any(w in att_l for w in _SENSITIVE_ATTACHMENT_WORDS):
            signals.append(
                {
                    "code": "SENSITIVE_ATTACHMENT_REQUEST",
                    "severity": "danger",
                    "detail": f"Involves sensitive personal document '{att}'.",
                }
            )
            score += 35
            break

    # 5. Embedded links or VPAs (delegated to Dwarapala's offline Check Before Pay)
    for url in _URL_RE.findall(body)[:3]:
        link_res = evaluate_check("link", url)
        if link_res["level"] in ("amber", "red"):
            signals.append(
                {
                    "code": "SUSPICIOUS_LINK",
                    "severity": "danger" if link_res["level"] == "red" else "warn",
                    "detail": f"Contains risky link: {url}",
                }
            )
            score += 30 if link_res["level"] == "red" else 15

    for vpa in _VPA_RE.findall(body)[:3]:
        vpa_res = evaluate_check("upi_id", vpa)
        if vpa_res["level"] == "red":
            signals.append(
                {
                    "code": "SUSPICIOUS_VPA",
                    "severity": "danger",
                    "detail": f"Asks to pay flagged or lookalike VPA '{vpa}'.",
                }
            )
            score += 40

    score = min(score, 100)
    if score >= 60:
        verdict = "PHISHING"
        trust_level = "LOW"
    elif score >= 25:
        verdict = "SUSPICIOUS"
        trust_level = "LOW"
    else:
        verdict = "SAFE"
        trust_level = "MEDIUM"

    if verdict == "SAFE":
        voice_warning = "No phishing or credential trap signals detected in this message."
        voice_warning_kn = "ಈ ಸಂದೇಶದಲ್ಲಿ ಯಾವುದೇ ವಂಚನೆ ಅಥವಾ ಪಾಸ್‌ವರ್ಡ್ ಕಳ್ಳತನದ ಲಕ್ಷಣಗಳಿಲ್ಲ."
    else:
        top_reason = signals[0]["detail"] if signals else "Suspicious content detected."
        voice_warning = (
            f"Warning: {verdict.lower()} message from {sender or 'unknown sender'}. "
            f"{top_reason} Do not share OTP, ID scans, or send money."
        )
        voice_warning_kn = (
            "ಎಚ್ಚರಿಕೆ: ಇದು ಅನುಮಾನಾಸ್ಪದ ಸಂದೇಶವಾಗಿದೆ. "
            "OTP, ಗುರುತಿನ ಚೀಟಿ ಅಥವಾ ಹಣವನ್ನು ಕಳುಹಿಸಬೇಡಿ."
        )

    return {
        "sender": sender,
        "subject": subject,
        "trust_level": trust_level,
        "risk_score": score,
        "verdict": verdict,
        "signals": signals,
        "voice_warning": voice_warning,
        "voice_warning_kn": voice_warning_kn,
    }
