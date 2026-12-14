"""App-owned 2026-07-28 MCP gateway with a bounded, audited preflight."""

import asyncio
import time
from dataclasses import replace
from typing import Any
from urllib.parse import urlsplit

from mcp.server.context import ServerRequestContext
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.exceptions import MCPError
from mcp.shared.inbound import (
    InboundLadderRejection,
    classify_inbound_request,
    find_duplicated_routing_header,
    mcp_param_headers,
    validate_mcp_param_headers,
    x_mcp_header_map,
)
from mcp.types import CallToolRequestParams, CallToolResult, ListToolsResult, PaginatedRequestParams, Tool
from mcp_types.jsonrpc import HEADER_MISMATCH
from pydantic import ValidationError
from starlette.datastructures import MutableHeaders
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse
from starlette.types import Message, Receive, Scope, Send

from api.dependencies import adapters_of
from api.gateway_deps import gateway_context
from api.services.gateway_caller import bind_payload, external_context, recheck_external, refuse
from api.services.gateway_mcp import peer_definitions
from api.services.gateway_wire import canonical_json, read_json
from core.database import gateway_mcp as registry
from core.identity.models import Scope as IdentityScope
from gateway import (
    SCHEMA_CHECK_SECONDS,
    Action,
    ActionKind,
    Decision,
    EnforcementContext,
    GatewayDenied,
    GatewayRefusal,
    authorize,
    schema_allows,
)
from ports.mcp_peer import PeerUnavailable

MCP_VERSION = "2026-07-28"
MCP_PATH = "/v1/mcp"
METADATA_PATH = "/.well-known/oauth-protected-resource" + MCP_PATH
_MAX_BODY = 64 * 1024
_MAX_RESULT = 256 * 1024
_CALL = ActionKind.GATEWAY_MCP_CALL
_LIST = ActionKind.GATEWAY_MCP_LIST


def protected_resource(resource: str, issuer: str) -> JSONResponse:
    return JSONResponse({
        "resource": resource, "authorization_servers": [issuer], "scopes_supported": ["query"],
        "bearer_methods_supported": ["header"],
    })


def protocol_error(status: int, code: int, message: str, identifier: str | int | None = None,
                   decision: Decision | None = None) -> JSONResponse:
    headers = {"X-Decision-ID": str(decision.decision_id)} if decision and decision.decision_id else None
    return JSONResponse({"jsonrpc": "2.0", "id": identifier, "error": {"code": code, "message": message}},
                        status_code=status, headers=headers)


async def _reject(request: Request, kind: ActionKind, reason: GatewayRefusal, status: int, code: int,
                  identifier: str | int | None = None) -> JSONResponse:
    ctx = await gateway_context(request, request.state.principal)
    try:
        await refuse(ctx, kind, reason)
    except GatewayDenied as failure:
        decision = failure.decision
        if decision.reason in {"decision_unrecorded", "dependency_unavailable", "policy_unavailable"}:
            return protocol_error(503, -32000, "Gateway dependency unavailable", identifier, decision)
        message = "MCP headers and request do not agree" if reason == "mcp_header_mismatch" else "Invalid MCP request"
        return protocol_error(status, code, message, identifier, decision)


async def _decision(request: Request, ctx: EnforcementContext, action: Action) -> None:
    decision = await authorize(ctx, action)
    if decision.decision_id is not None:
        request.state.mcp_decision = str(decision.decision_id)
    if not decision.allowed:
        raise GatewayDenied(decision)


def _rpc_denial(request: Request, exc: GatewayDenied) -> MCPError:
    decision = exc.decision
    if decision.decision_id is not None:
        request.state.mcp_decision = str(decision.decision_id)
    return MCPError(-32000, decision.reason)


def _visible(request: Request, ctx: EnforcementContext, pin: registry.ToolPin) -> bool:
    target = request.app.state.gateway_settings.gateway_mcp_servers.get(pin.server.server_key)
    return bool(target and target.fingerprint == pin.peer_sha256 and pin.name in target.tools and pin.approved_digest == pin.digest
                and ctx.boundary.allows_tool(f"{pin.server.server_key}.{pin.name}"))


def _tool(pin: registry.ToolPin) -> Tool:
    return Tool.model_validate({**pin.definition, "name": f"{pin.server.server_key}.{pin.name}"})


async def _authorize_catalog(request: Request, ctx: EnforcementContext, resource: str) -> None:
    assert ctx.principal is not None
    if not ctx.principal.has_scope(IdentityScope.QUERY):
        await refuse(ctx, _LIST, "missing_scope")
    if request.state.gateway_issuer.delegated:
        await refuse(ctx, _LIST, "delegation_unsupported")
    await _decision(request, ctx, Action(_LIST, resource=resource, rate=True))


async def _list_tools(context: ServerRequestContext[Any], params: PaginatedRequestParams | None) -> ListToolsResult:
    request = context.request
    assert isinstance(request, Request)
    if request.state.mcp_method == "tools/call":
        # The SDK internally calls tools/list to validate annotated header mirrors.
        # This returns only the already checked definition and performs no listing or peer I/O.
        pin = request.state.mcp_pin
        return ListToolsResult(tools=[_tool(pin)])
    ctx = await gateway_context(request, request.state.principal)
    assert ctx.principal is not None
    try:
        await _authorize_catalog(request, ctx, "catalog")
        if params and params.cursor is not None:
            raise MCPError(-32602, "Tool catalog does not support pagination")
        try:
            pins = await registry.pins(ctx.runtime.pool, ctx.principal.tenant_id)
        except Exception:
            await refuse(ctx, _LIST, "dependency_unavailable")
        tools = [_tool(pin) for pin in pins if _visible(request, ctx, pin)]
        if len(canonical_json([tool.model_dump(mode="json") for tool in tools])) > _MAX_RESULT:
            await refuse(ctx, _LIST, "dependency_unavailable")
        return ListToolsResult(tools=tools)
    except GatewayDenied as exc:
        raise _rpc_denial(request, exc) from None


async def _call_tool(context: ServerRequestContext[Any], params: CallToolRequestParams) -> CallToolResult:
    request = context.request
    assert isinstance(request, Request)
    ctx: EnforcementContext = request.state.mcp_authority
    pin: registry.ToolPin = request.state.mcp_pin
    arguments = params.arguments or {}
    key = pin.server.server_key
    assert ctx.principal is not None
    try:
        await _decision(request, ctx, Action(_CALL, resource=params.name, arguments=arguments, rate=True))
        await recheck_external(request, ctx, _CALL)
        peer = adapters_of(request).mcp_peer
        try:
            target = request.app.state.gateway_settings.gateway_mcp_servers[key]
            definitions = await peer_definitions(peer, key, target.tools)
        except PeerUnavailable:
            await refuse(ctx, _CALL, "dependency_unavailable", params.name)
        definition = next((item for item in definitions if item["name"] == pin.name), None)
        if definition is None or registry.tool_digest(definition) != pin.digest:
            await refuse(ctx, _CALL, "tool_definition_changed", params.name)

        call = ctx.gateway_call
        assert call is not None
        try:
            state = await registry.dispatch_state(ctx.runtime.pool, ctx.principal, call.agent_id, pin)
        except Exception:
            await refuse(ctx, _CALL, "dependency_unavailable", params.name)
        if request.state.gateway_issuer.expires_at <= time.time():
            await refuse(ctx, _CALL, "credential_expired", params.name)
        if state is None:
            await refuse(ctx, _CALL, "agent_unregistered", params.name)
        if state.stopped:
            await refuse(ctx, _CALL, "agent_stopped", params.name)
        if state.agent_revision != call.revision:
            await refuse(ctx, _CALL, "registry_revision_changed", params.name)
        if not state.approved:
            await refuse(ctx, _CALL, "tool_definition_changed", params.name)
        try:
            async with asyncio.timeout(15):
                mirrors = mcp_param_headers(x_mcp_header_map(pin.definition["inputSchema"]), arguments)
                reply = await peer.call_tool(key, pin.name, arguments, mirrors=mirrors)
                result = CallToolResult.model_validate(reply)
            if len(canonical_json(result.model_dump(mode="json"))) > _MAX_RESULT:
                raise PeerUnavailable("Peer result was too large")
            if pin.definition.get("outputSchema") is not None and not result.is_error:
                async with asyncio.timeout(SCHEMA_CHECK_SECONDS):
                    if not await asyncio.to_thread(schema_allows, pin.definition["outputSchema"], result.structured_content):
                        raise PeerUnavailable("Peer result did not match the approved schema")
            return result
        except (PeerUnavailable, TimeoutError, ValidationError, ValueError, RecursionError):
            await refuse(ctx, _CALL, "dependency_unavailable", params.name)
    except GatewayDenied as exc:
        raise _rpc_denial(request, exc) from None


async def _prepare_call(request: Request, body: dict[str, Any]) -> None:
    params = body["params"]
    trace = params["_meta"].get("traceparent")
    ctx = await external_context(request, _CALL, trace_carrier=trace if isinstance(trace, str) else None)
    if trace is not None and not isinstance(trace, str):
        await refuse(ctx, _CALL, "request_context_missing")
    parsed = CallToolRequestParams.model_validate(params)
    arguments = parsed.arguments or {}
    bind_payload(ctx, canonical_json({"name": parsed.name, "arguments": arguments}))
    key, separator, name = parsed.name.partition(".")
    assert ctx.principal is not None
    if not separator or len(parsed.name) > 97 or not ctx.boundary.allows_tool(parsed.name):
        await refuse(ctx, _CALL, "tool_not_allowed")
    try:
        pin = await registry.pin(ctx.runtime.pool, ctx.principal.tenant_id, key, name)
    except Exception:
        await refuse(ctx, _CALL, "dependency_unavailable")
    if pin is None or not _visible(request, ctx, pin):
        await refuse(ctx, _CALL, "tool_definition_changed")
    schema = pin.definition["inputSchema"]
    if any(len(request.headers.getlist(header)) > 1 for header in request.headers if header.startswith("mcp-param-")) or (
        validate_mcp_param_headers(schema, arguments, request.headers) is not None
    ):
        await refuse(ctx, _CALL, "mcp_header_mismatch")
    assert ctx.gateway_call is not None
    ctx.gateway_call = replace(ctx.gateway_call, tool_sha256=pin.digest, tool_revision=pin.server.revision)
    try:
        async with asyncio.timeout(SCHEMA_CHECK_SECONDS):
            valid = await asyncio.to_thread(schema_allows, schema, arguments)
    except (TimeoutError, ValueError, RecursionError):
        valid = False
    if not valid:
        await refuse(ctx, _CALL, "tool_argument_not_allowed", parsed.name)
    request.state.mcp_authority = ctx
    request.state.mcp_pin = pin


class GatewayMcp:
    def __init__(self, resource: str) -> None:
        url = urlsplit(resource)
        self.host = url.netloc
        self.origin = f"{url.scheme}://{url.netloc}"
        security = TransportSecuritySettings(
            enable_dns_rebinding_protection=True, allowed_hosts=[self.host], allowed_origins=[self.origin],
        )
        server: Server[Any] = Server("Governed Agent Platform", on_list_tools=_list_tools, on_call_tool=_call_tool)
        self.manager = StreamableHTTPSessionManager(server, json_response=True, stateless=True,
                                                    security_settings=security, max_request_body_size=_MAX_BODY)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        request = Request(scope, receive)
        hosts = request.headers.getlist("host")
        origins = request.headers.getlist("origin")
        if hosts != [self.host] or (origins and origins != [self.origin]):
            response = await _reject(request, _LIST, "request_invalid", 403, -32600)
            await response(scope, receive, send)
            return
        method = request.headers.get("mcp-method")
        kind = _CALL if method == "tools/call" else _LIST
        if (
            not request.headers.get("mcp-protocol-version") or not method
            or find_duplicated_routing_header(request.headers.items()) is not None
            or (kind == _CALL and not request.headers.get("mcp-name"))
            or "mcp-session-id" in request.headers
        ):
            response = await _reject(request, kind, "mcp_header_mismatch", 400, HEADER_MISMATCH)
            await response(scope, receive, send)
            return
        identifier: str | int | None = None
        try:
            wire, body = await read_json(request, _MAX_BODY)
            if not isinstance(body, dict) or not isinstance(body.get("method"), str) or body.get("jsonrpc") != "2.0":
                raise ValueError("Invalid RPC frame")
            candidate = body.get("id")
            if type(candidate) is int and abs(candidate) <= 2**53 - 1 or isinstance(candidate, str) and len(candidate) <= 128:
                identifier = candidate
            if identifier is None:
                raise ValueError("Expected a bounded request ID")
            verdict = classify_inbound_request(body, headers=request.headers, supported_modern_versions=(MCP_VERSION,))
            if isinstance(verdict, InboundLadderRejection):
                reason: GatewayRefusal = "mcp_header_mismatch" if verdict.code == HEADER_MISMATCH else "request_invalid"
                response = await _reject(request, kind, reason, 400, verdict.code, identifier)
                await response(scope, receive, send)
                return
            request.state.mcp_method = method
            if method == "tools/call":
                await _prepare_call(request, body)
            elif method in {"server/discover", "ping"}:
                ctx = await gateway_context(request, request.state.principal)
                await _authorize_catalog(request, ctx, method)
            elif method != "tools/list":
                response = await _reject(request, kind, "request_invalid", 400, -32601, identifier)
                await response(scope, receive, send)
                return
        except GatewayDenied as exc:
            decision = exc.decision
            mismatch = decision.reason == "mcp_header_mismatch"
            unavailable = decision.reason in {"dependency_unavailable", "decision_unrecorded", "policy_unavailable"}
            response = protocol_error(
                400 if mismatch else 503 if unavailable else 403,
                HEADER_MISMATCH if mismatch else -32000, decision.reason, identifier, decision,
            )
            await response(scope, receive, send)
            return
        except ClientDisconnect:
            return
        except (TimeoutError, ValueError, ValidationError, RecursionError):
            response = await _reject(request, kind, "request_invalid", 400, -32600, identifier)
            await response(scope, receive, send)
            return

        sent_body = False

        async def replay() -> Message:
            nonlocal sent_body
            if not sent_body:
                sent_body = True
                return {"type": "http.request", "body": wire, "more_body": False}
            return await receive()

        async def with_decision(message: Message) -> None:
            if message["type"] == "http.response.start":
                decision_id = getattr(request.state, "mcp_decision", None)
                if decision_id is not None:
                    MutableHeaders(scope=message)["X-Decision-ID"] = decision_id
            await send(message)

        await self.manager.handle_request(scope, replay, with_decision)
