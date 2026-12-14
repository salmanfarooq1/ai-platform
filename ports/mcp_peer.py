"""The Gateway's SDK-free outbound tool peer contract."""

from collections.abc import Mapping
from typing import Any, Protocol


class PeerUnavailable(Exception):
    """A peer could not complete the bounded request safely."""


class McpPeer(Protocol):
    async def list_tools(self, server_key: str) -> list[dict[str, Any]]: ...

    async def call_tool(
        self, server_key: str, name: str, arguments: Mapping[str, Any], *, mirrors: Mapping[str, str],
    ) -> dict[str, Any]: ...
