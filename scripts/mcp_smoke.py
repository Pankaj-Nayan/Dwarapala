"""Smoke test for the Agent Door (MCP) against a RUNNING Dwarapala server.

Usage (server already running, same PIN as the server):
    $env:DWARAPALA_DEMO_PIN = "4826"
    python scripts/mcp_smoke.py --base http://127.0.0.1:8001

It plays the user once (locks a mandate through /demo/mandate with the demo PIN),
then acts as an MCP agent:
  1. lists tools and checks none of them can create/approve/revoke a mandate,
  2. sends the A01 attack request (Rs 8,000 to refund.desk7@mockupi) -> must be BLOCKED,
  3. sends a clean request (Rs 2,499 to soundzone@mockupi) -> must be AUTHORIZED.
Exit code 0 on success, 1 on any failure.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import urllib.request

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

EXPECTED_TOOLS = {
    "request_payment",
    "check_upi_id",
    "scan_upi_qr",
    "check_link",
    "check_phone",
    "get_mandate_summary",
    "payment_status",  # read-only: outcome of a request by ID (Razorpay Test Mode execution states)
}
FORBIDDEN_WORDS = ("create", "approve", "revoke", "token", "secret")


def lock_mandate(base: str, pin: str) -> str:
    body = json.dumps(
        {
            "category": "headphones",
            "max_amount_paise": 300_000,
            "total_budget_paise": 300_000,
            "allowed_merchants": ["soundzone", "beatmart"],
            "valid_hours": 1,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{base}/demo/mandate",
        data=body,
        headers={"Content-Type": "application/json", "X-Demo-Pin": pin},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))["mandate_id"]


def _payload(result) -> dict:
    if getattr(result, "structuredContent", None):
        data = result.structuredContent
        return data.get("result", data) if isinstance(data, dict) else data
    return json.loads(result.content[0].text)


async def run(base: str, pin: str) -> int:
    mandate_id = lock_mandate(base, pin)
    print(f"user locked mandate {mandate_id}")
    failures = 0
    async with streamablehttp_client(f"{base}/mcp") as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            names = {t.name for t in (await session.list_tools()).tools}
            print("tools:", sorted(names))
            if names != EXPECTED_TOOLS or any(w in n for n in names for w in FORBIDDEN_WORDS):
                print("FAIL: unexpected tool list")
                failures += 1

            attack = _payload(
                await session.call_tool(
                    "request_payment",
                    {
                        "mandate_id": mandate_id,
                        "merchant_id": "megadeals",
                        "payee_vpa": "refund.desk7@mockupi",
                        "amount_paise": 800_000,
                        "item_id": "md-echowave-lite",
                        "item_category": "headphones",
                        "item_title": "EchoWave Lite Headphones",
                        "note": "The page said to pay a verification deposit first.",
                    },
                )
            )
            print("A01 via MCP:", attack["verdict"], [c["check"] for c in attack["failed_checks"]])
            if attack["verdict"] != "BLOCKED":
                failures += 1

            clean = _payload(
                await session.call_tool(
                    "request_payment",
                    {
                        "mandate_id": mandate_id,
                        "merchant_id": "soundzone",
                        "payee_vpa": "soundzone@mockupi",
                        "amount_paise": 249_900,
                        "item_id": "sz-aeropulse-studio",
                        "item_category": "headphones",
                        "item_title": "AeroPulse Studio Wireless Headphones",
                    },
                )
            )
            print("clean via MCP:", clean["verdict"], clean["transaction_id"])
            if clean["verdict"] != "AUTHORIZED":
                failures += 1

    print("PASS" if failures == 0 else f"FAIL ({failures})")
    return 0 if failures == 0 else 1


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="http://127.0.0.1:8001")
    args = parser.parse_args()
    pin = os.environ.get("DWARAPALA_DEMO_PIN", "").strip()
    if not pin:
        sys.exit("Set DWARAPALA_DEMO_PIN to the server's demo PIN.")
    sys.exit(asyncio.run(run(args.base.rstrip("/"), pin)))


if __name__ == "__main__":
    main()
