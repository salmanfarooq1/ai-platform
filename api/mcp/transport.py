"""Application-owned bridge between the legacy MCP SSE transport and FastAPI."""

from dataclasses import dataclass

from mcp.server.sse import SseServerTransport
from starlette.types import Receive, Scope, Send

from api.errors import decision_response, error_response
from api.mcp.context import McpContext, current_mcp_context, current_principal
from api.mcp.server import PlatformMCPServer, create_mcp_server
from api.observability import current_request_id, current_trace_id
from api.versioning import API_PREFIX
from core.identity.models import Principal
from gateway import LIMITED_PATHS, Action, ActionKind, build_context, enforce


@dataclass
class LegacyMcp:
    server: PlatformMCPServer
    transport: SseServerTransport
    context: McpContext | None = None


class SseApp:
    """Open an SSE stream on this app's transport only."""

    def __init__(self, state: LegacyMcp):
        self.state = state

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        principal = scope.get("state", {}).get("principal")
        context = self.state.context
        if not isinstance(principal, Principal):
            response = error_response(
                "unauthorized", "Missing or invalid credentials", 401, headers={"WWW-Authenticate": "Bearer"},
            )
            await response(scope, receive, send)
            return
        if context is None:
            response = error_response("service_unavailable", "MCP is unavailable", 503)
            await response(scope, receive, send)
            return
        ctx = await build_context(
            context.runtime, principal, current_request_id(), current_trace_id(), required_module="agents",
        )
        decision = await enforce(ctx, Action(ActionKind.KB_READ, rate=scope.get("path") in LIMITED_PATHS))
        if not decision.allowed:
            await decision_response(decision)(scope, receive, send)
            return
        lowlevel = self.state.server._lowlevel_server
        async with self.state.transport.connect_sse(scope, receive, send) as streams:
            await lowlevel.run(streams[0], streams[1], lowlevel.create_initialization_options())


class MessagesApp:
    """Bind this verified caller and this app's resources to a posted message."""

    def __init__(self, state: LegacyMcp):
        self.state = state

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        context = self.state.context
        if context is None:
            response = error_response("service_unavailable", "MCP is unavailable", 503)
            await response(scope, receive, send)
            return
        caller_token = current_principal.set(scope.get("state", {}).get("principal"))
        context_token = current_mcp_context.set(context)
        try:
            await self.state.transport.handle_post_message(scope, receive, send)
        finally:
            current_mcp_context.reset(context_token)
            current_principal.reset(caller_token)


def create_legacy_mcp() -> tuple[LegacyMcp, SseApp, MessagesApp]:
    state = LegacyMcp(create_mcp_server(), SseServerTransport(f"{API_PREFIX}/mcp/messages/"))
    return state, SseApp(state), MessagesApp(state)
