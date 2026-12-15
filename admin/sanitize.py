"""Redaction for stored analyst evidence and exported free text."""
import os
import re
from typing import Any


def sanitize(value: Any) -> Any:
    secrets = [os.environ.get(name, "") for name in (
        "DWARAPALA_AUTH_SECRET", "DWARAPALA_USER_TOKEN", "DWARAPALA_ADMIN_TOKEN",
        "DWARAPALA_DEMO_PIN", "TELEGRAM_BOT_TOKEN", "TELEGRAM_GUARDIAN_CHAT_ID",
        "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET", "SENTRA_IMAP_PASS",
    )]
    if isinstance(value, str):
        for secret in secrets:
            if secret:
                if len(secret) < 16:
                    value = re.sub(r"(?<!\w)" + re.escape(secret) + r"(?!\w)", "[redacted]", value)
                else:
                    value = value.replace(secret, "[redacted]")
        return value
    if isinstance(value, list):
        return [sanitize(item) for item in value]
    if isinstance(value, dict):
        return {key: sanitize(item) for key, item in value.items()}
    return value
