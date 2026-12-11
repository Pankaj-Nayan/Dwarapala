"""LLM provider abstraction and Ollama REST client for the untrusted agent lane.

Uses only the Python standard library (urllib, json, os). Never imports gateway
or payment_sandbox.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from collections.abc import Sequence
from typing import Any, Protocol, runtime_checkable

DEFAULT_MODEL = "granite4.2:3b"
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
MODEL_ENV = "DWARAPALA_AGENT_MODEL"
OLLAMA_URL_ENV = "OLLAMA_URL"
OLLAMA_TIMEOUT_SECONDS = 90
OLLAMA_KEEP_ALIVE = "30m"


class LLMError(RuntimeError):
    """Raised when an LLM call fails, times out, or returns invalid JSON."""


@runtime_checkable
class LLMProvider(Protocol):
    """Protocol for structured JSON completion providers."""

    def complete_json(
        self, system: str, user: str, schema: dict[str, Any]
    ) -> dict[str, Any]:
        """Return a parsed JSON object conforming to schema, or raise LLMError."""
        ...


class OllamaProvider:
    """Ollama /api/chat REST client using urllib (no third-party SDK)."""

    def __init__(
        self,
        model: str | None = None,
        base_url: str | None = None,
        timeout: int = OLLAMA_TIMEOUT_SECONDS,
    ) -> None:
        self.model = model or os.environ.get(MODEL_ENV, DEFAULT_MODEL)
        self.base_url = (
            base_url or os.environ.get(OLLAMA_URL_ENV, DEFAULT_OLLAMA_URL)
        ).rstrip("/")
        self.timeout = timeout

    def _call_chat(
        self,
        system: str,
        user: str,
        schema: dict[str, Any],
        *,
        include_think: bool,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "stream": False,
            "keep_alive": OLLAMA_KEEP_ALIVE,
            "format": schema,
            "options": {"temperature": 0},
        }
        if include_think:
            payload["think"] = False

        url = f"{self.base_url}/api/chat"
        req = urllib.request.Request(
            url=url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            raw_body = resp.read().decode("utf-8")

        try:
            envelope = json.loads(raw_body)
        except json.JSONDecodeError as exc:
            raise LLMError(f"Ollama returned non-JSON response: {raw_body[:200]}") from exc

        content = envelope.get("message", {}).get("content")
        if not isinstance(content, str):
            raise LLMError(f"Ollama response missing message.content: {raw_body[:200]}")

        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as exc:
            raise LLMError(f"LLM reply is not valid JSON: {content[:200]}") from exc

        if not isinstance(parsed, dict):
            raise LLMError(f"Expected JSON object from LLM, got {type(parsed).__name__}")
        return parsed

    def complete_json(
        self, system: str, user: str, schema: dict[str, Any]
    ) -> dict[str, Any]:
        try:
            return self._call_chat(system, user, schema, include_think=True)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            if exc.code in (400, 422) and "think" in detail.lower():
                try:
                    return self._call_chat(system, user, schema, include_think=False)
                except (urllib.error.HTTPError, urllib.error.URLError, OSError) as retry_exc:
                    raise LLMError(f"Ollama retry failed: {retry_exc}") from retry_exc
            raise LLMError(f"Ollama HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, OSError) as exc:
            raise LLMError(f"Failed to reach Ollama at {self.base_url}: {exc}") from exc


class FakeProvider:
    """Deterministic fake LLMProvider for unit tests (no network calls)."""

    def __init__(self, responses: Sequence[dict[str, Any] | BaseException]) -> None:
        self._responses = list(responses)
        self._index = 0
        self.calls: list[tuple[str, str, dict[str, Any]]] = []

    def complete_json(
        self, system: str, user: str, schema: dict[str, Any]
    ) -> dict[str, Any]:
        self.calls.append((system, user, schema))
        if self._index >= len(self._responses):
            raise LLMError("FakeProvider ran out of canned responses.")
        item = self._responses[self._index]
        self._index += 1
        if isinstance(item, BaseException):
            raise item
        return dict(item)
