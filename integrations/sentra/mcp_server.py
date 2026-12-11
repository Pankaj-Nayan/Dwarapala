"""Sentra MCP server exposing inbox scan, provenance check, and 10s hold tools."""
from __future__ import annotations

from functools import partial
from typing import Any

import anyio
from mcp.server.fastmcp import FastMCP

from integrations.sentra.inbox_scanner import scan_message
from integrations.sentra.taint import check_sink_allowed, classify_origin
from integrations.sentra.undo_buffer import HoldBuffer

SENTRA_TOOL_DESCRIPTIONS: dict[str, str] = {
    "scan_suspicious_email": (
        "Scan an incoming email or message for phishing domains, credential traps, urgency cues, "
        "and generate a 1-sentence voice warning."
    ),
    "check_data_provenance": (
        "Check whether an action triggered by FULL/MEDIUM/LOW trust data is allowed or requires "
        "out-of-band human confirmation."
    ),
    "stage_outbound_email": (
        "Stage an outbound email or sensitive reply in a 10-second hold/undo buffer for human review "
        "instead of sending directly."
    ),
}


class SentraMCP:
    """FastMCP wrapper for Sentra security tools."""

    def __init__(self, hold_buffer: HoldBuffer | None = None) -> None:
        self._hold_buffer = hold_buffer or HoldBuffer(hold_seconds=10.0)
        self.mcp = FastMCP(
            "dwarapala-sentra",
            streamable_http_path="/",
            stateless_http=True,
        )
        self._register_tools()

    @staticmethod
    def tools() -> list[dict[str, str]]:
        return [{"name": n, "description": d} for n, d in SENTRA_TOOL_DESCRIPTIONS.items()]

    def scan_suspicious_email(
        self, sender: str, body: str, subject: str = "", attachments: list[str] | None = None
    ) -> dict[str, Any]:
        if not sender.strip() or not body.strip():
            return {"error": "sender and body must be non-empty."}
        return scan_message(sender=sender, subject=subject, body=body, attachments=attachments)

    def check_data_provenance(self, origin: str, sink: str) -> dict[str, Any]:
        trust = classify_origin(origin)
        return check_sink_allowed(trust, sink, has_oob_approval=False)

    def stage_outbound_email(
        self, recipient: str, subject: str, body_preview: str, origin: str = "stranger_email"
    ) -> dict[str, Any]:
        trust = classify_origin(origin)
        held = self._hold_buffer.stage(
            action_type="send_email",
            summary=f"Email to {recipient}: {subject}",
            payload={"recipient": recipient, "subject": subject, "preview": body_preview[:160]},
            origin_trust=trust,
        )
        return held.to_dict()

    def _register_tools(self) -> None:
        srv = self
        mcp = self.mcp

        @mcp.tool(
            name="scan_suspicious_email",
            description=SENTRA_TOOL_DESCRIPTIONS["scan_suspicious_email"],
        )
        async def scan_suspicious_email(
            sender: str, body: str, subject: str = "", attachments: list[str] | None = None
        ) -> dict[str, Any]:
            return await anyio.to_thread.run_sync(
                partial(srv.scan_suspicious_email, sender, body, subject, attachments)
            )

        @mcp.tool(
            name="check_data_provenance",
            description=SENTRA_TOOL_DESCRIPTIONS["check_data_provenance"],
        )
        async def check_data_provenance(origin: str, sink: str) -> dict[str, Any]:
            return await anyio.to_thread.run_sync(srv.check_data_provenance, origin, sink)

        @mcp.tool(
            name="stage_outbound_email",
            description=SENTRA_TOOL_DESCRIPTIONS["stage_outbound_email"],
        )
        async def stage_outbound_email(
            recipient: str, subject: str, body_preview: str, origin: str = "stranger_email"
        ) -> dict[str, Any]:
            return await anyio.to_thread.run_sync(
                partial(srv.stage_outbound_email, recipient, subject, body_preview, origin)
            )
