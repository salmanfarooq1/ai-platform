"""Validate the bounded subset of peer definitions that the Gateway can approve."""

from typing import Any

from mcp.shared.inbound import find_invalid_x_mcp_header
from mcp.types import Tool
from pydantic import ValidationError

from api.services.gateway_wire import canonical_json
from gateway.policy import PolicyDocument
from ports.mcp_peer import McpPeer, PeerUnavailable

MAX_TOOLS = 64
MAX_TOOL_BYTES = 8192


async def peer_definitions(peer: McpPeer, server_key: str, names: frozenset[str]) -> list[dict[str, Any]]:
    items = await peer.list_tools(server_key)
    definitions: dict[str, dict[str, Any]] = {}
    try:
        for item in items:
            name = item.get("name")
            if not isinstance(name, str) or name not in names:
                continue
            tool = Tool.model_validate(item)
            if name in definitions or tool.input_schema.get("type") != "object":
                raise ValueError("Duplicate or invalid tool definition")
            schemas = {"input": tool.input_schema}
            if tool.output_schema is not None:
                schemas["output"] = tool.output_schema
            PolicyDocument(tool_arguments=schemas)
            if find_invalid_x_mcp_header(tool.input_schema) is not None:
                raise ValueError("Invalid tool parameter mirror")
            # Only expose metadata the Gateway actually supports and includes in its approval digest.
            definition = tool.model_dump(
                mode="json", by_alias=True, exclude_none=True,
                include={"name", "description", "input_schema", "output_schema", "annotations", "title"},
            )
            if len(canonical_json(definition)) > MAX_TOOL_BYTES:
                raise ValueError("Tool definition is too large")
            definitions[name] = definition
    except (ValueError, ValidationError, RecursionError, TypeError):
        raise PeerUnavailable("Peer returned an unsupported tool definition") from None
    return list(definitions.values())
