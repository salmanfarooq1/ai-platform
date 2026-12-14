"""Internal authorization facade. Decision IDs carry no execution authority."""

from gateway.enforce import enforce
from gateway.types import Action, Decision, EnforcementContext


async def authorize(ctx: EnforcementContext, action: Action) -> Decision:
    """Authorize an action built from a verified principal and normalized execution inputs."""
    return await enforce(ctx, action)
