"""Read tenant model usage without inventing prices for unfinished attempts."""

from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from api.auth import require_scope
from api.gateway_deps import gateway_context
from api.services.gateway_usage import showback
from core.identity.models import Principal, Scope
from gateway import Action, ActionKind, EnforcementContext, require

router = APIRouter(prefix="/gateway", tags=["gateway-usage"])


class CostCentreUsage(BaseModel):
    cost_centre: str | None
    settled: int
    pending: int
    unknown: int
    cost_usd: Decimal | None


class ShowbackPage(BaseModel):
    items: list[CostCentreUsage]
    next_cursor: str | None


@router.get("/showback")
async def get_showback(
    request: Request,
    principal: Annotated[Principal, Depends(require_scope(Scope.AUDIT_READ))],
    ctx: Annotated[EnforcementContext, Depends(gateway_context)],
    days: Annotated[int, Query(ge=1, le=90)] = 7,
    after: Annotated[str | None, Query(max_length=64, pattern=r"^(?:[a-z][a-z0-9_-]{0,63})?$")] = None,
) -> ShowbackPage:
    await require(ctx, Action(ActionKind.AUDIT_READ, resource="gateway_showback", rate=True))
    rows = await showback(ctx.runtime.pool, principal.tenant_id, days, after,
                          request.app.state.gateway_settings.model_call_timeout_seconds + 60)
    return ShowbackPage(
        items=[CostCentreUsage(cost_centre=row["centre"] or None, settled=row["settled"], pending=row["pending"],
                               unknown=row["unknown"], cost_usd=row["cost_usd"]) for row in rows[:100]],
        next_cursor=rows[99]["centre"] if len(rows) > 100 else None,
    )
