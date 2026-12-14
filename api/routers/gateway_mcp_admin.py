"""Tenant administrator controls for MCP peers and definition approval."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from api.auth import require_scope
from api.dependencies import adapters_of
from api.gateway_deps import gateway_context
from api.services.gateway_mcp import peer_definitions
from core.database import gateway_mcp as registry
from core.identity.models import Principal, Scope
from gateway import Action, ActionKind, EnforcementContext, authorize
from gateway.types import GatewayDenied
from ports.mcp_peer import PeerUnavailable

router = APIRouter(prefix="/gateway/mcp/servers", tags=["gateway"])
Admin = Annotated[Principal, Depends(require_scope(Scope.ADMIN))]
Context = Annotated[EnforcementContext, Depends(gateway_context)]


class ServerList(BaseModel):
    configured_keys: list[str]
    items: list[registry.Server]


class ServerRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    server_key: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,31}$")


class Revision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(strict=True, ge=1, le=2**63 - 1)


class Approval(Revision):
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")


class ToolDefinition(BaseModel):
    name: str
    definition: dict[str, Any]
    digest: str
    approved_digest: str | None
    approved_definition: dict[str, Any] | None


class Catalog(BaseModel):
    server: registry.Server
    items: list[ToolDefinition]


async def _authorize(ctx: EnforcementContext) -> None:
    decision = await authorize(ctx, Action(ActionKind.GATEWAY_MCP_MANAGE, resource="registry", rate=True))
    if not decision.allowed:
        raise GatewayDenied(decision)


async def _server(ctx: Context, principal: Principal, server_id: UUID) -> registry.Server:
    result = await registry.server_by_id(ctx.runtime.pool, principal.tenant_id, server_id)
    if result is None:
        raise HTTPException(404, "MCP server not found")
    return result


def _conflict() -> HTTPException:
    return HTTPException(409, "The MCP catalog changed. Reload the current revision.")


@router.get("")
async def servers(request: Request, principal: Admin, ctx: Context) -> ServerList:
    await _authorize(ctx)
    return ServerList(configured_keys=sorted(request.app.state.gateway_settings.gateway_mcp_servers),
                      items=await registry.servers(ctx.runtime.pool, principal.tenant_id))


@router.post("")
async def register(body: ServerRegistration, request: Request, principal: Admin, ctx: Context) -> registry.Server:
    await _authorize(ctx)
    if body.server_key not in request.app.state.gateway_settings.gateway_mcp_servers:
        raise HTTPException(404, "MCP server not configured")
    return await registry.register(ctx.runtime.pool, principal, body.server_key)


@router.get("/{server_id}")
async def catalog(server_id: UUID, principal: Admin, ctx: Context) -> Catalog:
    await _authorize(ctx)
    server = await _server(ctx, principal, server_id)
    current = await registry.pins(ctx.runtime.pool, principal.tenant_id, server_id)
    if current and current[0].server.revision != server.revision:
        raise _conflict()
    return Catalog(server=server, items=[
        ToolDefinition(name=pin.name, definition=pin.definition, digest=pin.digest, approved_digest=pin.approved_digest,
                       approved_definition=pin.approved_definition)
        for pin in current
    ])


@router.post("/{server_id}/refresh")
async def refresh(server_id: UUID, body: Revision, request: Request, principal: Admin, ctx: Context) -> registry.Server:
    await _authorize(ctx)
    current = await _server(ctx, principal, server_id)
    if current.revision != body.expected_revision:
        raise _conflict()
    target = request.app.state.gateway_settings.gateway_mcp_servers.get(current.server_key)
    if target is None:
        raise HTTPException(404, "MCP server not configured")
    try:
        definitions = await peer_definitions(adapters_of(request).mcp_peer, current.server_key, target.tools)
        return await registry.refresh(ctx.runtime.pool, principal, current, definitions, target.fingerprint)
    except PeerUnavailable:
        raise HTTPException(503, "MCP server unavailable") from None
    except registry.PinConflict:
        raise _conflict() from None


@router.put("/{server_id}/tools/{name}/approval")
async def approve(server_id: UUID, name: str, body: Approval, request: Request, principal: Admin, ctx: Context) -> registry.Server:
    await _authorize(ctx)
    current = await _server(ctx, principal, server_id)
    if current.revision != body.expected_revision:
        raise _conflict()
    target = request.app.state.gateway_settings.gateway_mcp_servers.get(current.server_key)
    if target is None or name not in target.tools:
        raise HTTPException(404, "MCP tool not configured")
    try:
        return await registry.approve(ctx.runtime.pool, principal, current, name, body.digest, target.fingerprint)
    except registry.PinConflict:
        raise _conflict() from None
