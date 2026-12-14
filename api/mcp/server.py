"""
MCP server instance.

Creates the central MCPServer object that all tools, resources, and
prompts register themselves onto. Import this module to access the
shared server instance. Do not define tools or resources here.
"""
from collections.abc import Awaitable, Callable
from functools import wraps
from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ResourceError, ToolError

from gateway import REASONS, GatewayDenied


def _expected_errors(fn: Callable[..., Awaitable[Any]], error_type: type[ToolError] | type[ResourceError]):
    @wraps(fn)
    async def guarded(*args: Any, **kwargs: Any) -> Any:
        try:
            return await fn(*args, **kwargs)
        except GatewayDenied as exc:
            reason = exc.decision.reason if exc.decision.reason in REASONS else "gateway_denied"
            raise error_type(reason) from None
        except Exception:
            # Keep an unexpected exception for SDK masking, with no private cause in its logs.
            raise RuntimeError("MCP operation failed") from None
    return guarded


class PlatformMCPServer(MCPServer[Any]):
    """MCP server with sanitized tool and resource failures."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.registrations: list[tuple[str, tuple[Any, ...], dict[str, Any], Callable[..., Any]]] = []

    def tool(self, *args: Any, **kwargs: Any) -> Any:
        register = super().tool(*args, **kwargs)

        def decorate(fn: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
            self.registrations.append(("tool", args, kwargs, fn))
            register(_expected_errors(fn, ToolError))
            return fn
        return decorate

    def resource(self, *args: Any, **kwargs: Any) -> Any:
        register = super().resource(*args, **kwargs)

        def decorate(fn: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
            self.registrations.append(("resource", args, kwargs, fn))
            register(_expected_errors(fn, ResourceError))
            return fn
        return decorate


    def prompt(self, *args: Any, **kwargs: Any) -> Any:
        register = super().prompt(*args, **kwargs)

        def decorate(fn: Callable[..., Any]) -> Callable[..., Any]:
            self.registrations.append(("prompt", args, kwargs, fn))
            return register(fn)
        return decorate


def _new_server() -> PlatformMCPServer:
    return PlatformMCPServer(
        "RAG-Platform",
        instructions=(
            "Compliance document research server. Use search_documents for "
            "single-namespace queries and multi_namespace_search for cross-regulation "
            "comparisons. Call list_namespaces first if you are unsure which scope to use."
        ),
    )


# Declaration target for the static tools. Runtime apps construct their own SDK server.
mcp = _new_server()


def create_mcp_server() -> PlatformMCPServer:
    import api.mcp.prompts  # noqa: F401 - registers declarations
    import api.mcp.resources  # noqa: F401 - registers declarations
    import api.mcp.tools  # noqa: F401 - registers declarations

    server = _new_server()
    for kind, args, kwargs, fn in mcp.registrations:
        decorator = getattr(server, kind)
        decorator(*args, **kwargs)(fn)
    return server
