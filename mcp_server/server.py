"""ClaimShield Model Context Protocol (MCP) Server (Release v1.0 / CO6).

Standards-compliant JSON-RPC 2.0 MCP Server (stdio & programmatic dispatch) exposing:
- MCP Tools (`tools/list`, `tools/call`):
  1. `lookup_irdai_non_payable_item`
  2. `compute_proportionate_deduction`
  3. `detect_duplicate_bill_charges`
  4. `calculate_bill_totals`
- MCP Resources (`resources/list`, `resources/read`):
  1. `claimshield://prompts/v2/appeal/en` — English IRDAI Appeal Template
  2. `claimshield://prompts/v2/appeal/te` — Telugu IRDAI Appeal Template
  3. `claimshield://prompts/v2/appeal/hi` — Hindi IRDAI Appeal Template
  4. `claimshield://irdai/list1-non-payables` — IRDAI List-I Non-Payable Catalog JSON
"""

from __future__ import annotations

import json
import sys
from typing import Any

from prompts.registry import PromptRegistry
from services.model_service.tools import (
    IRDAI_LIST_1_NON_PAYABLE_KEYWORDS,
    PAYABLE_IMPLANT_KEYWORDS,
    ToolExecutor,
)

REGISTERED_TOOLS_V01: tuple[str, ...] = (
    "lookup_irdai_non_payable_item",
    "compute_proportionate_deduction",
    "verify_claim_checklist",
)

MCP_TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "lookup_irdai_non_payable_item",
        "description": "Check whether a hospital bill item is an IRDAI Annexure-I List-I non-payable consumable or a payable surgical implant.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "item_name": {"type": "string", "description": "Hospital bill item description"},
                "consumables_rider_active": {"type": "boolean", "default": False},
            },
            "required": ["item_name"],
        },
    },
    {
        "name": "compute_proportionate_deduction",
        "description": "Deterministically compute IRDAI room-rent excess and proportionate deduction on eligible associated medical fees (excluding pharmacy, diagnostics, implants, ICU).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "room_charge": {"type": "integer", "minimum": 0},
                "room_cap": {"type": "integer", "minimum": 0},
                "eligible_fees": {"type": "integer", "minimum": 0},
                "days": {"type": "integer", "minimum": 1, "default": 1},
            },
            "required": ["room_charge", "room_cap", "eligible_fees"],
        },
    },
    {
        "name": "detect_duplicate_bill_charges",
        "description": "Detect duplicate diagnostic tests, overlapping Ward+ICU bed rent, and unbundled surgical package fees.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "items": {"type": "array", "items": {"type": "object"}},
            },
            "required": ["items"],
        },
    },
    {
        "name": "calculate_bill_totals",
        "description": "Compute exact integer hospital bill totals and category subtotals (zero LLM mental math).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "items": {"type": "array", "items": {"type": "object"}},
            },
            "required": ["items"],
        },
    },
]

MCP_RESOURCES: list[dict[str, str]] = [
    {
        "uri": "claimshield://prompts/v2/appeal/en",
        "name": "English Appeal Letter Template (v2)",
        "mimeType": "text/markdown",
        "description": "Grounded English IRDAI claim reconsideration appeal letter prompt template.",
    },
    {
        "uri": "claimshield://prompts/v2/appeal/te",
        "name": "Telugu Appeal Letter Template (v2)",
        "mimeType": "text/markdown",
        "description": "Grounded Telugu IRDAI claim reconsideration appeal letter prompt template.",
    },
    {
        "uri": "claimshield://prompts/v2/appeal/hi",
        "name": "Hindi Appeal Letter Template (v2)",
        "mimeType": "text/markdown",
        "description": "Grounded Hindi IRDAI claim reconsideration appeal letter prompt template.",
    },
    {
        "uri": "claimshield://irdai/list1-non-payables",
        "name": "IRDAI Annexure-I List-I Non-Payable Catalog",
        "mimeType": "application/json",
        "description": "Structured JSON list of IRDAI List-I routine non-payable items vs payable implants.",
    },
]

_MCP_TO_INTERNAL_TOOL: dict[str, str] = {
    "lookup_irdai_non_payable_item": "check_irdai_non_payable",
    "compute_proportionate_deduction": "calc_proportionate_deduction",
    "detect_duplicate_bill_charges": "detect_duplicate_charges",
    "calculate_bill_totals": "calc_bill_totals",
}


def list_planned_tools() -> list[str]:
    """Backward-compatible v0.1 helper returning planned MCP tool names."""
    return list(REGISTERED_TOOLS_V01)


class ClaimShieldMCPServer:
    """JSON-RPC 2.0 MCP Server wrapping ClaimShield's allow-listed tools and appeal templates."""

    def __init__(
        self,
        tool_executor: ToolExecutor | None = None,
        prompt_registry: PromptRegistry | None = None,
    ) -> None:
        self.tool_executor = tool_executor or ToolExecutor()
        self.prompt_registry = prompt_registry or PromptRegistry()

    def handle_request(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Process a single JSON-RPC 2.0 MCP message and return the response envelope."""
        req_id = payload.get("id")
        method = str(payload.get("method", ""))
        params = payload.get("params") or {}

        try:
            if method == "initialize":
                asked = str(params.get("protocolVersion", ""))
                result: dict[str, Any] = {
                    "protocolVersion": asked
                    if asked in {"2024-11-05", "2025-03-26", "2025-06-18"}
                    else "2024-11-05",
                    "serverInfo": {"name": "claimshield-mcp-server", "version": "1.0.0"},
                    "capabilities": {"tools": {}, "resources": {}},
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": MCP_TOOL_SPECS}
            elif method == "tools/call":
                mcp_name = str(params.get("name", ""))
                args = params.get("arguments") or {}
                internal_name = _MCP_TO_INTERNAL_TOOL.get(mcp_name, mcp_name)
                tool_out = self.tool_executor.execute(internal_name, args)
                result = {
                    "content": [
                        {"type": "text", "text": json.dumps(tool_out, ensure_ascii=False)}
                    ],
                    "structuredContent": tool_out,
                    "isError": False,
                }
            elif method == "resources/list":
                result = {"resources": MCP_RESOURCES}
            elif method == "resources/read":
                uri = str(params.get("uri", ""))
                result = self._read_resource(uri)
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Method not found: {method}"},
                }

            return {"jsonrpc": "2.0", "id": req_id, "result": result}
        except Exception as exc:  # noqa: BLE001 - map cleanly to JSON-RPC error frame
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": str(exc)},
            }

    def _read_resource(self, uri: str) -> dict[str, Any]:
        if uri == "claimshield://irdai/list1-non-payables":
            body = json.dumps(
                {
                    "irdai_list_1_non_payables": list(IRDAI_LIST_1_NON_PAYABLE_KEYWORDS),
                    "payable_internal_implants": list(PAYABLE_IMPLANT_KEYWORDS),
                },
                indent=2,
            )
            return {
                "contents": [{"uri": uri, "mimeType": "application/json", "text": body}]
            }

        prefix = "claimshield://prompts/v2/appeal/"
        if uri.startswith(prefix):
            lang = uri.removeprefix(prefix)
            if lang in {"en", "te", "hi"}:
                tmpl = self.prompt_registry.get("v2", "appeal", language=lang)  # type: ignore[arg-type]
                text = f"# System Prompt\n{tmpl.system_prompt}\n\n# User Template\n{tmpl.user_template}\n"
                return {
                    "contents": [{"uri": uri, "mimeType": "text/markdown", "text": text}]
                }

        raise FileNotFoundError(f"Unknown MCP resource URI: {uri}")

    def serve_stdio(self) -> None:
        """Run line-delimited JSON-RPC 2.0 MCP server over stdin/stdout."""
        for line in sys.stdin:
            stripped = line.strip()
            if not stripped:
                continue
            try:
                req = json.loads(stripped)
            except json.JSONDecodeError as exc:
                err = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"Parse error: {exc}"},
                }
                sys.stdout.write(json.dumps(err) + "\n")
                sys.stdout.flush()
                continue

            # A message without an id is a notification, which JSON-RPC forbids answering.
            if isinstance(req, dict) and "id" not in req:
                continue
            resp = self.handle_request(req)
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    ClaimShieldMCPServer().serve_stdio()
