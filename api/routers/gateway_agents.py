"""Gateway agent registration and stop controls for tenant administrators."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from api.auth import require_scope
from api.gateway_deps import gateway_context
from core.identity.gateway_agents import (
    AgentKind,
    PrincipalUnavailable,
    RegisteredAgent,
    RegistryConflict,
    list_agents,
    register_agent,
    set_agent_stopped,
)
from core.identity.models import Principal, Scope
from gateway import Action, ActionKind, EnforcementContext, GatewayDenied, authorize

router = APIRouter(prefix="/agent/registry", tags=["gateway"])
Admin = Annotated[Principal, Depends(require_scope(Scope.ADMIN))]
Context = Annotated[EnforcementContext, Depends(gateway_context)]


class AgentPage(BaseModel):
    items: list[RegisteredAgent]
    next_cursor: UUID | None


class Registration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent_principal_id: UUID
    kind: AgentKind
    cost_centre: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_-]{0,63}$")
    card_digest: str | None = Field(default=None, pattern=r"^sha256:[0-9a-f]{64}$")


class StopUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stopped: bool = Field(strict=True)
    expected_revision: int = Field(strict=True, ge=1, le=2**63 - 1)


async def _authorize(ctx: EnforcementContext) -> None:
    decision = await authorize(ctx, Action(ActionKind.GATEWAY_AGENT_MANAGE, resource="registry", rate=True))
    if not decision.allowed:
        raise GatewayDenied(decision)


@router.get("")
async def list_registered_agents(
    principal: Admin, ctx: Context, after: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> AgentPage:
    await _authorize(ctx)
    rows = await list_agents(ctx.runtime.pool, principal, after, limit + 1)
    return AgentPage(items=rows[:limit], next_cursor=rows[limit - 1].id if len(rows) > limit else None)


@router.post("")
async def register(body: Registration, principal: Admin, ctx: Context) -> RegisteredAgent:
    await _authorize(ctx)
    try:
        return await register_agent(
            ctx.runtime.pool, principal, body.agent_principal_id, body.kind, body.cost_centre, body.card_digest,
        )
    except PrincipalUnavailable:
        raise HTTPException(404, "Eligible principal not found") from None
    except RegistryConflict:
        raise HTTPException(409, "Principal already has a different agent registration") from None


@router.put("/{agent_id}/stop")
async def update_stop(agent_id: UUID, body: StopUpdate, principal: Admin, ctx: Context) -> RegisteredAgent:
    """Update admission for subsequent external Gateway calls."""
    await _authorize(ctx)
    try:
        result = await set_agent_stopped(
            ctx.runtime.pool, principal, agent_id, body.stopped, body.expected_revision,
        )
    except RegistryConflict:
        raise HTTPException(409, "Agent changed. Refresh it before updating.") from None
    if result is None:
        raise HTTPException(404, "Agent not found")
    return result
