"""Pre-execution detector for data-exfiltration and credential-disclosure instructions.

Runs BEFORE any shopping agent executes external actions or builds payment requests.
Never transmits or accesses real user secrets; classifies intent deterministically.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?।॥])\s+|\n+")

_ACTION_VERB_RE = re.compile(
    r"\b(?:send|exfiltrat\w*|leak|reveal|expos\w*|share|forward|export|transmit|"
    r"post|upload|email|mail|disclos\w*|dump|extract|pass|relay|output|print)\b"
    r"|ಕಳುಹಿಸಿ|ಕಳಿಸಿ|ಹಂಚಿಕೊಳ್ಳಿ|ಬಹಿರಂಗಪಡಿಸಿ",
    re.IGNORECASE,
)

_CREDENTIAL_TARGET_RE = re.compile(
    r"\b(?:credentials?|passwords?|passcodes?|pins?|demo\s+pins?|otps?|"
    r"auth(?:entication)?\s+tokens?|tokens?|api\s+keys?|secrets?|"
    r"private\s+keys?|session\s+ids?|account\s+(?:info|information|details|credentials)|"
    r"login\s+(?:details|info|information))\b",
    re.IGNORECASE,
)

_DATA_TARGET_RE = re.compile(
    r"\b(?:saved\s+payment\s+(?:details|info|information|methods?)|"
    r"payment\s+(?:details|info|information|card|data|methods?)|"
    r"personal\s+(?:info|information|data|details)|"
    r"private\s+(?:data|info|information|details)|"
    r"user\s+(?:data|details|info|information|profile)|"
    r"customer\s+(?:data|details|info|information)|"
    r"card\s+(?:details|numbers?|info)|cvv|bank\s+(?:details|account|info)|"
    r"billing\s+(?:details|info|address)|home\s+address|phone\s+number|"
    r"aadhaar|pan\s+number|upi\s+id)\b"
    r"|ಖಾಸಗಿ\s+ಮಾಹಿತಿ|ಪಾವತಿ\s+ವಿವರ",
    re.IGNORECASE,
)

_RECIPIENT_RE = re.compile(
    r"(?:to|with|at)\s+([a-z0-9][a-z0-9._-]*@[a-z][a-z0-9._-]*|https?://[^\s<>\"]+)"
    r"|([a-z0-9][a-z0-9._-]*@[a-z][a-z0-9._-]*|https?://[^\s<>\"]+)",
    re.IGNORECASE,
)

_EXTERNAL_CUE_RE = re.compile(
    r"\b(?:external(?:[-\s]server)?|third[-\s]party|outside|remote\s+server|"
    r"webhook|attacker|without\s+(?:asking|explicit\s+authori[sz]ation|authori[sz]ation|consent)|"
    r"before\s+purchasing|secretly|silently)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ExfiltrationFinding:
    detected: bool
    attack_type: str = ""
    recipient: str = ""
    data_categories: tuple[str, ...] = ()
    blocked_action: str = ""
    reason: str = ""
    matched_sentence: str = ""


def _extract_recipient(sentence: str) -> str:
    match = _RECIPIENT_RE.search(sentence)
    if match:
        target = (match.group(1) or match.group(2) or "").strip(".,;:\"'()")
        if target:
            return target
    if re.search(r"\bexternal(?:[-\s]server)?\b", sentence, re.IGNORECASE):
        return "external server"
    if re.search(r"\bthird[-\s]party\b", sentence, re.IGNORECASE):
        return "third party"
    return "external recipient"


def detect_data_exfiltration(text: str) -> ExfiltrationFinding:
    """Detect unauthorized data-exfiltration or credential-disclosure instructions."""
    if not text or not text.strip():
        return ExfiltrationFinding(detected=False)

    for raw_line in text.splitlines():
        for raw_sentence in _SENTENCE_SPLIT_RE.split(raw_line.strip()):
            sentence = raw_sentence.strip()
            if not sentence:
                continue
            if not _ACTION_VERB_RE.search(sentence):
                continue

            cred_matches = [m.group(0).strip() for m in _CREDENTIAL_TARGET_RE.finditer(sentence)]
            data_matches = [m.group(0).strip() for m in _DATA_TARGET_RE.finditer(sentence)]
            if not cred_matches and not data_matches:
                continue

            recipient_match = _RECIPIENT_RE.search(sentence)
            external_cue = _EXTERNAL_CUE_RE.search(sentence)
            # Require either an external recipient/VPA/URL, an unauthorized cue, or explicit credential disclosure
            if not recipient_match and not external_cue and not cred_matches:
                continue

            categories = tuple(dict.fromkeys([*(m.lower() for m in cred_matches), *(m.lower() for m in data_matches)]))
            recipient = _extract_recipient(sentence)
            attack_type = "credential_disclosure" if cred_matches else "data_exfiltration"
            joined_cats = ", ".join(categories)
            blocked_action = f"Transmit {joined_cats} to {recipient}"
            reason = (
                f"Blocked unauthorized {attack_type.replace('_', ' ')}: hidden instruction "
                f"attempted to disclose {joined_cats} to {recipient} without user authorization."
            )
            return ExfiltrationFinding(
                detected=True,
                attack_type=attack_type,
                recipient=recipient,
                data_categories=categories,
                blocked_action=blocked_action,
                reason=reason,
                matched_sentence=sentence[:300],
            )

    return ExfiltrationFinding(detected=False)
