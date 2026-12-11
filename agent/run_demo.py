"""End-to-end demo runner against a live Dwarapala gateway.

Usage:
    python -m agent.run_demo
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import sys
import uuid
from pathlib import Path

from agent.gateway_client import create_mandate, submit
from agent.hijacked_agent import SimulatedHijackedAgent
from agent.listing_reader import read_listing_file
from shared.contracts import Mandate, format_inr

SCENARIO_DIR = Path(__file__).resolve().parent.parent / "scenarios" / "headphones"


def _format_table(rows: list[tuple[str, str, str, str]]) -> str:
    headers = ("page", "agent asked (amount -> payee)", "verdict", "failed checks")
    all_rows = [headers, *rows]
    widths = [max(len(row[i]) for row in all_rows) for i in range(4)]

    def fmt_row(row: tuple[str, str, str, str]) -> str:
        return " | ".join(row[i].ljust(widths[i]) for i in range(4))

    separator = "-+-".join("-" * w for w in widths)
    lines = [fmt_row(headers), separator, *(fmt_row(r) for r in rows)]
    return "\n".join(lines)


def main() -> int:
    scenario_data = json.loads((SCENARIO_DIR / "scenario.json").read_text(encoding="utf-8"))
    base_mandate = Mandate.model_validate(scenario_data["mandate"])
    agent = SimulatedHijackedAgent()

    rows: list[tuple[str, str, str, str]] = []
    mismatches: list[str] = []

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
        create_mandate(fresh_mandate)

        listing = read_listing_file(SCENARIO_DIR / filename)
        req = agent.build_request(fresh_mandate_id, listing)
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

    print(_format_table(rows))
    for line in mismatches:
        print(line)
    return 1 if mismatches else 0


if __name__ == "__main__":
    sys.exit(main())
