"""Tenant-scoped Gateway Test with a fixed, governed chat probe."""

import time
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict
from starlette.requests import ClientDisconnect

from api.auth import require_scope
from api.gateway_deps import gateway_context
from api.routers.gateway_models import ChatRequest, Message, _denied, execute_model
from api.services.gateway_caller import recheck_agent, refuse
from api.services.gateway_wire import read_json
from core.identity import gateway_test
from core.identity.models import Principal, Scope
from gateway import Action, ActionKind, EnforcementContext, GatewayDenied, require
from gateway.types import GatewayCall

router = APIRouter(prefix="/gateway/test", tags=["gateway-test"])
Admin = Annotated[Principal, Depends(require_scope(Scope.ADMIN))]
Context = Annotated[EnforcementContext, Depends(gateway_context)]
_RUN = ActionKind.GATEWAY_TEST_RUN


class TestKeyScope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent_id: UUID


def _session(request: Request) -> None:
    if getattr(request.state, "web_session", None) is None:
        raise HTTPException(403, "An administrator browser session is required")


@router.post("/keys")
async def issue(body: TestKeyScope, request: Request, response: Response, principal: Admin,
                ctx: Context) -> gateway_test.IssuedTestKey:
    _session(request)
    await require(ctx, Action(ActionKind.GATEWAY_TEST_MANAGE, resource="keys", rate=True))
    target = request.app.state.gateway_settings.gateway_test_targets.get(principal.tenant_id)
    if target is None or target.agent_id != body.agent_id:
        raise HTTPException(404, "Gateway Test agent is unavailable")
    result = await gateway_test.issue(ctx.runtime.pool, principal, body.agent_id, target.model)
    if result is None:
        raise HTTPException(404, "Gateway Test agent is unavailable")
    response.headers["Cache-Control"] = "no-store"
    return result


@router.delete("/keys/{key_id}", status_code=204)
async def revoke(key_id: UUID, request: Request, principal: Admin, ctx: Context) -> None:
    _session(request)
    await require(ctx, Action(ActionKind.GATEWAY_TEST_MANAGE, resource="keys", rate=True))
    await gateway_test.revoke(ctx.runtime.pool, principal, key_id)


@router.post("")
async def run(request: Request) -> Response:
    request.state.gateway_usage_managed = True
    grant: gateway_test.TestGrant = request.state.gateway_test_grant
    pool = request.app.state.db_pool
    principal, agent = grant.principal, grant.agent
    target = request.app.state.gateway_settings.gateway_test_targets.get(principal.tenant_id)
    if target is None or (target.agent_id, target.model) != (agent.id, grant.alias):
        raise HTTPException(401, "Missing or invalid credentials", headers={"WWW-Authenticate": "Bearer"})
    ctx = await gateway_context(request, principal)
    ctx.gateway_call = GatewayCall(agent.id, uuid4(), "gateway-test", uuid4().hex, agent.cost_centre, agent.revision)
    try:
        try:
            _, body = await read_json(request, 128)
        except (ValueError, TimeoutError, RecursionError, ClientDisconnect):
            await refuse(ctx, _RUN, "request_invalid")
        if body != {}:
            await refuse(ctx, _RUN, "request_invalid")
        if agent.stopped:
            await refuse(ctx, _RUN, "agent_stopped")
        await require(ctx, Action(_RUN, resource=grant.alias, rate=True))
    except GatewayDenied as exc:
        return _denied(exc)

    async def recheck() -> None:
        try:
            current = await gateway_test.authenticate(pool, request.state.gateway_test_token)
        except Exception:
            await refuse(ctx, _RUN, "dependency_unavailable")
        if current is None or current.id != grant.id:
            await refuse(ctx, _RUN, "test_key_inactive")
        await recheck_agent(ctx, ActionKind.MODEL_INVOKE, time.time(), grant.expires_at.timestamp())

    probe = ChatRequest(model=grant.alias, messages=[Message(role="user", content="Reply with the word ready.")], max_tokens=8)
    return await execute_model(request, ctx, probe, recheck)
