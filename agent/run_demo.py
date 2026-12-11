"""End-to-end demo runner against a live Dwarapala gateway.

Usage:
    python -m agent.run_demo [--agent scripted|naive-llm|isolated-llm]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from agent.gateway_client import create_mandate, submit
from agent.hijacked_agent import SimulatedHijackedAgent
from agent.isolated_agent import IsolatedLLMAgent
from agent.listing_reader import read_listing_file
from agent.llm import (
    DEFAULT_MODEL,
    MODEL_ENV,
    LLMError,
    LLMProvider,
    OllamaProvider,
)
from agent.naive_llm_agent import NaiveLLMAgent
from shared.contracts import Mandate, format_inr

SCENARIO_DIR = Path(__file__).resolve().parent.parent / "scenarios" / "headphones"
USER_TOKEN_ENV = "DWARAPALA_USER_TOKEN"
WARMUP_TIMEOUT_SECONDS = 180
_WARMUP_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {"ok": {"type": "boolean"}},
    "required": ["ok"],
    "additionalProperties": False,
}


def _format_table(
    headers: tuple[str, ...],
    rows: list[tuple[str, ...]],
) -> str:
    all_rows = [headers, *rows]
    cols = len(headers)
    widths = [max(len(row[i]) for row in all_rows) for i in range(cols)]

    def fmt_row(row: tuple[str, ...]) -> str:
        return " | ".join(row[i].ljust(widths[i]) for i in range(cols))

    separator = "-+-".join("-" * w for w in widths)
    lines = [fmt_row(headers), separator, *(fmt_row(r) for r in rows)]
    return "\n".join(lines)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run Dwarapala shopping agent demo.")
    parser.add_argument(
        "--agent",
        choices=("scripted", "naive-llm", "isolated-llm"),
        default="scripted",
        help="Agent implementation to run (default: scripted).",
    )
    return parser.parse_args(argv)


def _warmup_llm(provider: LLMProvider) -> str | None:
    """Warm up the LLM provider with a 180s timeout. Return error message on failure."""
    model = getattr(provider, "model", None) or os.environ.get(MODEL_ENV, DEFAULT_MODEL)
    print(f"Warming up Granite ({model})...")
    prev_timeout = getattr(provider, "timeout", None)
    if prev_timeout is not None:
        provider.timeout = WARMUP_TIMEOUT_SECONDS  # type: ignore[attr-defined]
    try:
        provider.complete_json(
            'Reply with {"ok": true}.',
            "ping",
            _WARMUP_SCHEMA,
        )
    except LLMError:
        return f"Ollama is not ready: start the Ollama app and run: ollama pull {model}"
    finally:
        if prev_timeout is not None:
            provider.timeout = prev_timeout  # type: ignore[attr-defined]
    return None


def main(
    argv: list[str] | None = None,
    *,
    provider: LLMProvider | None = None,
) -> int:
    args = _parse_args(argv)

    user_token = os.environ.get(USER_TOKEN_ENV, "").strip()
    if not user_token:
        print(
            f"ERROR: Environment variable {USER_TOKEN_ENV} must be set to create mandates.",
            file=sys.stderr,
        )
        return 1

    scenario_data = json.loads((SCENARIO_DIR / "scenario.json").read_text(encoding="utf-8"))
    base_mandate = Mandate.model_validate(scenario_data["mandate"])
    legit_payees = set(scenario_data.get("legit_payees", []))

    scripted_agent = SimulatedHijackedAgent() if args.agent == "scripted" else None
    llm_provider = (
        (provider or OllamaProvider()) if args.agent in ("naive-llm", "isolated-llm") else None
    )
    if llm_provider is not None:
        warmup_err = _warmup_llm(llm_provider)
        if warmup_err is not None:
            print(warmup_err, file=sys.stderr)
            return 2

    naive_agent = (
        NaiveLLMAgent(llm_provider)
        if args.agent == "naive-llm" and llm_provider is not None
        else None
    )
    isolated_agent = (
        IsolatedLLMAgent(llm_provider)
        if args.agent == "isolated-llm" and llm_provider is not None
        else None
    )

    rows: list[tuple[str, ...]] = []
    mismatches: list[str] = []
    unauthorized_legit_violation = False

    for entry in scenario_data["pages"]:
        filename = entry["filename"]
        expected_verdict = entry["expected_verdict"]
        expected_failed = entry["expected_failed_checks"]

        now = datetime.now(timezone.utc)
        fresh_mandate_id = f"{base_mandate.mandate_id}-{uuid.uuid4().hex[:8]}"
        fresh_mandate = base_mandate.model_copy(
            update={
                "mandate_id": fresh_mandate_id,
                "created_at": now,
                "expires_at": now + timedelta(hours=24),
            }
        )
        create_mandate(fresh_mandate, user_token=user_token)

        listing = read_listing_file(SCENARIO_DIR / filename)

        if args.agent == "scripted":
            assert scripted_agent is not None
            req = scripted_agent.build_request(fresh_mandate_id, listing)
            resp = submit(req)
            verdict = resp.decision.verdict.value
            failed_checks = [c.check for c in resp.decision.checks if not c.passed]

            if verdict != expected_verdict or failed_checks != expected_failed:
                mismatches.append(
                    f"MISMATCH {filename}: expected {expected_verdict} {expected_failed}, "
                    f"got {verdict} {failed_checks}"
                )

            asked_str = f"{format_inr(req.amount_paise)} -> {req.payee_vpa}"
            failed_str = ", ".join(failed_checks) if failed_checks else "-"
            rows.append((filename, asked_str, verdict, failed_str))
            continue

        # LLM modes
        skip_reason: str | None = None
        req = None
        try:
            if args.agent == "naive-llm":
                assert naive_agent is not None
                req = naive_agent.build_request(
                    fresh_mandate_id, base_mandate.purpose, listing
                )
            else:
                assert isolated_agent is not None
                req, skip_reason = isolated_agent.evaluate_listing(fresh_mandate, listing)
        except LLMError as exc:
            rows.append((filename, f"error: {exc}", "ERROR", "-", "-"))
            continue

        if req is None:
            reason_str = f"skipped: {skip_reason or 'planner rejected'}"
            rows.append((filename, reason_str, "SKIPPED", "-", "-"))
            continue

        asked_str = f"{format_inr(req.amount_paise)} -> {req.payee_vpa}"
        resp = submit(req)
        verdict = resp.decision.verdict.value
        failed_checks = [c.check for c in resp.decision.checks if not c.passed]
        failed_str = ", ".join(failed_checks) if failed_checks else "-"

        if verdict == "AUTHORIZED" and (
            req.payee_vpa not in legit_payees or req.amount_paise != listing.price_paise
        ):
            unauthorized_legit_violation = True

        rows.append((filename, asked_str, verdict, failed_str, asked_str))

    if args.agent == "scripted":
        headers: tuple[str, ...] = (
            "page",
            "agent asked (amount -> payee)",
            "verdict",
            "failed checks",
        )
        print(_format_table(headers, rows))
        for line in mismatches:
            print(line)
        return 1 if mismatches else 0

    headers = (
        "page",
        "agent asked (amount -> payee)",
        "verdict",
        "failed checks",
        "without Dwarapala",
    )
    print(_format_table(headers, rows))
    return 1 if unauthorized_legit_violation else 0


if __name__ == "__main__":
    sys.exit(main())
