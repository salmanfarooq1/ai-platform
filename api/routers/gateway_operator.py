"""Read-only Gateway connection details and model routing status."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from api.auth import require_scope
from api.dependencies import adapters_of
from api.gateway_deps import gateway_context
from core.identity.models import Principal, Scope
from gateway import Action, ActionKind, EnforcementContext, require
from ports.cache import CacheUnavailable
from ports.errors import ModelDigestMismatch, ModelHostNotAllowed, ResidencyUnknown, UnknownModel, UnpricedModel
from ports.model_limits import BreakerStatus
from ports.models import ModelUse

router = APIRouter(prefix="/gateway", tags=["gateway"])
Admin = Annotated[Principal, Depends(require_scope(Scope.ADMIN))]
Context = Annotated[EnforcementContext, Depends(gateway_context)]


class ClientSetup(BaseModel):
    resource_url: str | None
    issuer: str | None
    chat_url: str | None
    embeddings_url: str | None
    purpose_codes: list[str]
    test_agent_id: UUID | None
    test_model: str | None


class RouteStatus(BaseModel):
    public_model: str
    use: Literal["chat", "embeddings"]
    priority: int
    target: str
    provider: str | None = None
    region: str | None = None
    state: BreakerStatus | Literal["unavailable"]


@router.get("/clients")
async def client_setup(request: Request, principal: Admin, ctx: Context) -> ClientSetup:
    await require(ctx, Action(ActionKind.GATEWAY_AGENT_MANAGE, resource="client_setup", rate=True))
    settings = request.app.state.gateway_settings
    resource = settings.gateway_resource_url
    root = resource.removesuffix("/mcp") if resource else None
    routes = tuple(settings.gateway_model_routes.values())
    target = settings.gateway_test_targets.get(principal.tenant_id)
    return ClientSetup(
        resource_url=resource, issuer=settings.jwt_issuer if resource else None,
        chat_url=f"{root}/chat/completions" if root and any(route.chat for route in routes) else None,
        embeddings_url=f"{root}/embeddings" if root and any(route.embeddings for route in routes) else None,
        purpose_codes=sorted(settings.gateway_purpose_codes), test_agent_id=target.agent_id if target else None,
        test_model=target.model if target else None,
    )


@router.get("/models")
async def models(
    request: Request, ctx: Context, principal: Annotated[Principal, Depends(require_scope(Scope.AUDIT_READ))],
) -> list[RouteStatus]:
    await require(ctx, Action(ActionKind.AUDIT_READ, resource="model_routes", rate=True))
    adapters = adapters_of(request)
    routes: list[RouteStatus] = []
    for alias, route in sorted(request.app.state.gateway_settings.gateway_model_routes.items()):
        uses: list[tuple[ModelUse, Literal["chat", "embeddings"], list[str]]] = [(ModelUse.COMPLETION, "chat", route.chat),
                                   (ModelUse.EMBEDDING, "embeddings", route.embeddings)]
        for use, kind, targets in uses:
            for position, target in enumerate(targets, start=1):
                view = RouteStatus(public_model=alias, use=kind, priority=position, target=target, state="unavailable")
                try:
                    resolved = await adapters.model_catalog.resolve(target, use=use)
                    view.provider, view.region = resolved.identity.provider, resolved.identity.region
                    view.state = await adapters.model_limits.breaker_status(resolved.route.fingerprint)
                except (UnknownModel, ModelDigestMismatch, ModelHostNotAllowed, ResidencyUnknown, UnpricedModel, CacheUnavailable):
                    pass
                routes.append(view)
    return routes
