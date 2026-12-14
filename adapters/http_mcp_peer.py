"""Outbound modern MCP over a configured IP pin and normal TLS hostname verification."""

import asyncio
import json
from collections.abc import Mapping
from typing import Any, cast
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

from core.secrets import SecretRefError, resolve_secret
from core.settings import GatewayMcpServer
from ports.mcp_peer import PeerUnavailable
from ports.models import SecretRef

_VERSION = "2026-07-28"
_MAX_RESPONSE = 256 * 1024


class HttpMcpPeer:
    def __init__(
        self, servers: Mapping[str, GatewayMcpServer], *, transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._servers = servers
        self._transport = transport

    async def _request(
        self, server_key: str, method: str, params: dict[str, Any], mirrors: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        server = self._servers.get(server_key)
        if server is None or (method == "tools/call" and params["name"] not in server.tools):
            raise PeerUnavailable("Peer is not configured")
        target = urlsplit(server.url)
        assert target.hostname is not None
        request_id = uuid4().hex
        try:
            credential = (await asyncio.to_thread(resolve_secret, SecretRef.parse(server.secret_ref))).reveal()
            headers = {
                "Host": target.netloc, "Authorization": f"Bearer {credential}",
                "Accept": "application/json, text/event-stream", "Accept-Encoding": "identity",
                "Mcp-Protocol-Version": _VERSION, "Mcp-Method": method,
            }
            if method == "tools/call":
                headers["Mcp-Name"] = params["name"]
                if mirrors:
                    headers.update({key: value for key, value in mirrors.items() if key.lower().startswith("mcp-param-")})
            envelope = {
                "jsonrpc": "2.0", "id": request_id, "method": method,
                "params": {**params, "_meta": {"io.modelcontextprotocol/protocolVersion": _VERSION, "io.modelcontextprotocol/clientCapabilities": {}}},
            }
            async with asyncio.timeout(15), httpx.AsyncClient(trust_env=False, follow_redirects=False, transport=self._transport) as client:
                # A fresh client prevents pooling by IP across peers sharing that IP.
                async with client.stream(
                    "POST", f"https://{server.pinned_ip}{target.path}", json=envelope, headers=headers,
                    extensions={"sni_hostname": target.hostname},
                ) as response:
                    if response.status_code != 200 or response.headers.get("content-type", "").split(";")[0] != "application/json":
                        raise PeerUnavailable("Peer reply did not use the supported JSON transport")
                    if response.headers.get("content-encoding", "identity").lower() != "identity":
                        raise PeerUnavailable("Peer reply used an unsupported content encoding")
                    raw = bytearray()
                    async for chunk in response.aiter_raw():
                        if len(raw) + len(chunk) > _MAX_RESPONSE:
                            raise PeerUnavailable("Peer reply exceeded the size limit")
                        raw.extend(chunk)
            message = json.loads(raw)
        except (httpx.HTTPError, ValueError, RecursionError, TimeoutError, SecretRefError):
            raise PeerUnavailable("Peer request failed") from None
        if (
            not isinstance(message, dict) or message.get("id") != request_id or message.get("jsonrpc") != "2.0"
            or "error" in message or not isinstance(message.get("result"), dict)
        ):
            raise PeerUnavailable("Invalid peer reply")
        return cast(dict[str, Any], message["result"])

    async def list_tools(self, server_key: str) -> list[dict[str, Any]]:
        result = await self._request(server_key, "tools/list", {})
        tools = result.get("tools")
        if not isinstance(tools, list) or len(tools) > 128 or result.get("nextCursor") is not None:
            raise PeerUnavailable("Peer tool listing is outside the supported subset")
        if any(not isinstance(tool, dict) for tool in tools):
            raise PeerUnavailable("Invalid peer tool definition")
        return cast(list[dict[str, Any]], tools)

    async def call_tool(
        self, server_key: str, name: str, arguments: Mapping[str, Any], *, mirrors: Mapping[str, str],
    ) -> dict[str, Any]:
        return await self._request(server_key, "tools/call", {"name": name, "arguments": dict(arguments)}, mirrors)
