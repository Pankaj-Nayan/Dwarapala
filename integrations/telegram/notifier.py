"""Telegram Bot API client, notifier, and long-polling callback listener.

Uses only the Python standard library (urllib, json, hmac, hashlib, threading).
Never logs TELEGRAM_BOT_TOKEN. Network errors fail closed and never approve.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from shared.contracts import (
    AUTH_SECRET_ENV,
    CHECK_NAMES,
    Decision,
    PaymentRequest,
    Verdict,
    format_inr,
)

TELEGRAM_BOT_TOKEN_ENV = "TELEGRAM_BOT_TOKEN"
TELEGRAM_GUARDIAN_CHAT_ID_ENV = "TELEGRAM_GUARDIAN_CHAT_ID"

_TELEGRAM_API_BASE = "https://api.telegram.org"
_LONG_POLL_TIMEOUT_SECONDS = 25
_HTTP_TIMEOUT_SECONDS = 30
_MAX_BACKOFF_SECONDS = 30.0

_logger = logging.getLogger("dwarapala.telegram")


def _sign_callback(secret: bytes, action: str, request_id: str) -> str:
    msg = f"{action}|{request_id}".encode("utf-8")
    return hmac.new(secret, msg, hashlib.sha256).hexdigest()[:16]


def build_callback_data(secret: str, action: str, request_id: str) -> str:
    """Build <=64-byte callback_data: '<a|d>:<request_id>:<16-hex-hmac>'."""
    if action not in ("a", "d"):
        raise ValueError("action must be 'a' or 'd'")
    sig = _sign_callback(secret.encode("utf-8"), action, request_id)
    data = f"{action}:{request_id}:{sig}"
    if len(data.encode("utf-8")) > 64:
        raise ValueError("callback_data exceeds Telegram's 64-byte limit")
    return data


def verify_callback_data(secret: str, data: str) -> tuple[str, str] | None:
    """Verify callback_data HMAC; return (action, request_id) or None if invalid."""
    parts = data.split(":")
    if len(parts) != 3:
        return None
    action, request_id, sig = parts
    if action not in ("a", "d") or not request_id or len(sig) != 16:
        return None
    expected = _sign_callback(secret.encode("utf-8"), action, request_id)
    if not hmac.compare_digest(sig, expected):
        return None
    return action, request_id


class TelegramNotifier:
    """Sends inline Approve/Deny prompts and long-polls guardian callbacks."""

    def __init__(
        self,
        *,
        bot_token: str | None = None,
        guardian_chat_id: str | None = None,
        auth_secret: str | None = None,
        resolve_callback: Callable[[str, bool], Any] | None = None,
        api_base: str = _TELEGRAM_API_BASE,
    ) -> None:
        self._bot_token = (
            bot_token
            if bot_token is not None
            else os.environ.get(TELEGRAM_BOT_TOKEN_ENV, "").strip()
        )
        self._guardian_chat_id = (
            guardian_chat_id
            if guardian_chat_id is not None
            else os.environ.get(TELEGRAM_GUARDIAN_CHAT_ID_ENV, "").strip()
        )
        self._auth_secret = (
            auth_secret
            if auth_secret is not None
            else os.environ.get(AUTH_SECRET_ENV, "")
        )
        self._resolve_callback = resolve_callback
        self._api_base = api_base.rstrip("/")
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._offset: int | None = None
        self._delivered_lock = threading.Lock()
        self._delivered_requests: set[str] = set()
        self.last_poll: str | None = None
        self.last_error: str | None = None

    @property
    def enabled(self) -> bool:
        return bool(self._bot_token and self._guardian_chat_id)

    def set_resolver(self, resolve_callback: Callable[[str, bool], Any]) -> None:
        self._resolve_callback = resolve_callback

    def was_delivered(self, request_id: str) -> bool:
        with self._delivered_lock:
            return request_id in self._delivered_requests

    def _call_api(
        self, method: str, payload: dict[str, Any], *, timeout: int = 10
    ) -> dict[str, Any]:
        url = f"{self._api_base}/bot{self._bot_token}/{method}"
        req = urllib.request.Request(
            url=url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
        parsed = json.loads(raw)
        if not isinstance(parsed, dict) or not parsed.get("ok"):
            raise RuntimeError(f"Telegram API {method} returned ok=false")
        return parsed

    def _note_error(self, error: Exception) -> None:
        if isinstance(error, urllib.error.HTTPError):
            self.last_error = f"Telegram HTTP {error.code}"
        else:
            self.last_error = "Telegram request failed"

    def notify_pending(
        self,
        request: PaymentRequest,
        decision: Decision,
        expires_at: datetime,
    ) -> bool:
        """Send an inline Approve/Deny message to the guardian chat."""
        if not self.enabled:
            return False

        if not self._guardian_chat_id.isascii() or not self._guardian_chat_id.isdecimal():
            self.last_error = "Guardian chat ID must be a private Telegram user ID"
            return False
        try:
            approve_data = build_callback_data(self._auth_secret, "a", request.request_id)
            deny_data = build_callback_data(self._auth_secret, "d", request.request_id)
        except ValueError:
            self.last_error = "Request ID does not fit the Telegram approval button"
            return False

        text = (
            f"Dwarapala Family Approval Needed\n"
            f"Transaction request: {request.request_id}\n"
            f"Item: {request.item_title[:300]}\n"
            f"Shop: {request.merchant_id}\n"
            f"Amount: {format_inr(request.amount_paise)}\n"
            f"Payee: {request.payee_vpa}\n"
            f"Status: All {len(CHECK_NAMES)} checks passed\n"
            "Reason: The amount exceeds this mandate's family approval threshold.\n"
            f"Expires: {expires_at.isoformat()}"
        )
        payload = {
            "chat_id": self._guardian_chat_id,
            "text": text,
            "reply_markup": {
                "inline_keyboard": [
                    [
                        {"text": "Approve", "callback_data": approve_data},
                        {"text": "Deny", "callback_data": deny_data},
                    ]
                ]
            },
        }
        try:
            self._call_api("sendMessage", payload, timeout=4)
        except (OSError, ValueError, RuntimeError) as exc:
            self._note_error(exc)
            _logger.warning(
                "telegram_send_failed request_id=%s", request.request_id
            )
            return False

        with self._delivered_lock:
            self._delivered_requests.add(request.request_id)
        self.last_error = None
        return True

    def process_update(self, update: dict[str, Any]) -> None:
        """Process a single Telegram update; ignore unverified or non-guardian callbacks."""
        callback = update.get("callback_query")
        if not isinstance(callback, dict):
            return

        message = callback.get("message")
        if not isinstance(message, dict):
            return
        chat = message.get("chat")
        if not isinstance(chat, dict):
            return

        chat_id = str(chat.get("id", ""))
        if chat_id != str(self._guardian_chat_id):
            return
        sender = callback.get("from")
        if not isinstance(sender, dict) or str(sender.get("id")) != chat_id:
            return
        if chat.get("type", "private") != "private":
            return

        data = callback.get("data")
        if not isinstance(data, str):
            return

        verified = verify_callback_data(self._auth_secret, data)
        if verified is None:
            return
        action, request_id = verified
        approve = action == "a"

        if self._resolve_callback is None:
            return
        resolved = True
        try:
            response = self._resolve_callback(request_id, approve)
            verdict = getattr(getattr(response, "decision", None), "verdict", None)
            result = ("Approved" if verdict == Verdict.AUTHORIZED else
                      "Payment remained blocked" if approve else "Denied")
        except Exception:
            resolved = False
            result = "Already resolved or unavailable"

        callback_id = callback.get("id")
        if callback_id:
            try:
                self._call_api(
                    "answerCallbackQuery",
                    {
                        "callback_query_id": callback_id,
                        "text": result,
                    },
                )
            except Exception:
                pass

        message_id = message.get("message_id")
        if resolved and message_id is not None:
            try:
                self._call_api(
                    "editMessageText",
                    {
                        "chat_id": self._guardian_chat_id,
                        "message_id": message_id,
                        "text": result,
                    },
                )
            except Exception:
                pass

    def poll_once(self) -> None:
        """Execute a single getUpdates long-poll iteration."""
        payload: dict[str, Any] = {
            "timeout": _LONG_POLL_TIMEOUT_SECONDS,
            "allowed_updates": ["callback_query"],
        }
        if self._offset is not None:
            payload["offset"] = self._offset

        resp = self._call_api(
            "getUpdates", payload, timeout=_HTTP_TIMEOUT_SECONDS
        )
        updates = resp.get("result", [])
        self.last_poll = datetime.now(timezone.utc).isoformat()
        if not isinstance(updates, list):
            return

        for upd in updates:
            if not isinstance(upd, dict):
                continue
            update_id = upd.get("update_id")
            if isinstance(update_id, int):
                self._offset = update_id + 1
            self.process_update(upd)

    def _poll_loop(self) -> None:
        backoff = 1.0
        while not self._stop_event.is_set():
            try:
                self.poll_once()
                backoff = 1.0
            except (
                urllib.error.URLError,
                urllib.error.HTTPError,
                OSError,
                ValueError,
                RuntimeError,
            ) as exc:
                self._note_error(exc)
                _logger.warning("telegram_poll_error retrying_in=%.1fs", backoff)
                self._stop_event.wait(backoff)
                backoff = min(backoff * 2.0, _MAX_BACKOFF_SECONDS)

    def start(self) -> None:
        """Start the background long-polling thread if Telegram is configured."""
        if not self.enabled:
            return
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._poll_loop,
            name="dwarapala-telegram-poller",
            daemon=True,
        )
        self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        """Signal the background poller thread to stop and wait briefly."""
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout)
