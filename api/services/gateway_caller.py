"""Bind an external request to its issuer and current tenant agent registration."""

import re
import time
from dataclasses import replace
from hashlib import sha256
from typing import NoReturn
from uuid import UUID

from fastapi import Request

from api.gateway_deps import gateway_context
from core.identity.gateway_agents import RegisteredAgent, lookup_agent
from core.identity.jwt import IssuerIdentity
from core.identity.models import Scope
from gateway import Action, ActionKind, EnforcementContext, GatewayDenied, authorize
from gateway.types import GatewayCall, GatewayRefusal

_TRACE = re.compile(r"00-([0-9a-f]{32})-([0-9a-f]{16})-[0-9a-f]{2}")
_UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def single_header(request: Request, name: str) -> str:
    values = request.headers.getlist(name)
    return values[0] if len(values) == 1 else ""


async def refuse(ctx: EnforcementContext, kind: ActionKind, reason: GatewayRefusal, resource: str | None = None) -> NoReturn:
    decision = await authorize(ctx, Action(kind, resource=resource, gateway_refusal=reason))
    raise GatewayDenied(decision)


async def _lookup(ctx: EnforcementContext, kind: ActionKind, agent_id: UUID) -> RegisteredAgent:
    if ctx.principal is None:
        raise RuntimeError("External gateway context lacks its verified principal")
    try:
        agent = await lookup_agent(ctx.runtime.pool, ctx.principal, agent_id)
    except Exception:
        await refuse(ctx, kind, "dependency_unavailable")
    if agent is None:
        await refuse(ctx, kind, "agent_unregistered")
    return agent


async def external_context(request: Request, kind: ActionKind, *, trace_carrier: str | None = None) -> EnforcementContext:
    principal = request.state.principal
    issuer: IssuerIdentity = request.state.gateway_issuer
    ctx = await gateway_context(request, principal)
    if not principal.has_scope(Scope.QUERY):
        await refuse(ctx, kind, "missing_scope")
    if issuer.delegated:
        await refuse(ctx, kind, "delegation_unsupported")
    agent = single_header(request, "x-agent-id")
    run = single_header(request, "x-agent-run-id")
    purpose = single_header(request, "x-agent-purpose")
    trace_headers = request.headers.getlist("traceparent")
    http_trace = single_header(request, "traceparent")
    if len(trace_headers) > 1 or (trace_headers and trace_carrier is not None and http_trace != trace_carrier):
        await refuse(ctx, kind, "request_context_missing")
    trace = _TRACE.fullmatch(http_trace if trace_headers else trace_carrier or "")
    if (
        not _UUID.fullmatch(agent) or not _UUID.fullmatch(run)
        or purpose not in request.app.state.gateway_settings.gateway_purpose_codes
        or trace is None or trace[1] == "0" * 32 or trace[2] == "0" * 16
    ):
        await refuse(ctx, kind, "request_context_missing")
    row = await _lookup(ctx, kind, UUID(agent))
    ctx.gateway_call = GatewayCall(row.id, UUID(run), purpose, trace[1], row.cost_centre, row.revision)
    if row.stopped:
        await refuse(ctx, kind, "agent_stopped")
    return ctx


def bind_payload(ctx: EnforcementContext, canonical_json: bytes) -> None:
    assert ctx.gateway_call is not None
    ctx.gateway_call = replace(ctx.gateway_call, payload_hash=sha256(canonical_json).hexdigest())


async def recheck_external(request: Request, ctx: EnforcementContext, kind: ActionKind) -> None:
    issuer: IssuerIdentity = request.state.gateway_issuer
    await recheck_agent(ctx, kind, time.time(), issuer.expires_at)


async def recheck_agent(ctx: EnforcementContext, kind: ActionKind, now: float, expiry: float) -> None:
    call = ctx.gateway_call
    assert call is not None
    if expiry <= now:
        await refuse(ctx, kind, "credential_expired")
    row = await _lookup(ctx, kind, call.agent_id)
    if row.stopped:
        await refuse(ctx, kind, "agent_stopped")
    if row.revision != call.revision:
        await refuse(ctx, kind, "registry_revision_changed")
