"""Settle durable usage for a recorded physical model attempt."""

from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal
from uuid import UUID

from config import MODEL_PRICING
from core.database.tenant import DbPool, tenant_connection
from ports.models import ResolvedModel

_MICRO = Decimal("1000000")


def price(resolved: ResolvedModel, tokens_in: int, tokens_out: int) -> Decimal:
    ref = resolved.price_ref
    if ref is None:
        if resolved.identity.source != "local":
            raise ValueError("Missing hosted model price")
        return Decimal(0)
    rates = MODEL_PRICING[ref]
    return (
        (Decimal(str(rates["input"])) * tokens_in + Decimal(str(rates["output"])) * tokens_out) / _MICRO
    ).quantize(Decimal("0.000000000001"), rounding=ROUND_HALF_UP)


async def settle(
    pool: DbPool, tenant_id: UUID, decision_id: UUID, tokens_in: int, tokens_out: int, amount: Decimal,
) -> bool:
    """Apply one settlement. A repeat with identical totals is safe and never rebooks counters."""
    async with tenant_connection(pool, tenant_id) as conn:
        inserted = await conn.fetchval(
            """
            UPDATE gateway_model_usage
            SET status='settled', tokens_in=$2, tokens_out=$3, cost_usd=$4, settled_at=clock_timestamp()
            WHERE decision_id=$1 AND status='pending' RETURNING decision_id
            """,
            decision_id, tokens_in, tokens_out, amount,
        )
        if inserted is not None:
            return True
        matches = await conn.fetchval(
            """
            SELECT 1 FROM gateway_model_usage WHERE decision_id=$1 AND status='settled'
            AND tokens_in=$2 AND tokens_out=$3 AND cost_usd=$4
            """,
            decision_id, tokens_in, tokens_out, amount,
        )
        if matches is None:
            raise ValueError("Usage attempt is missing or disagrees with its settlement")
        return False


async def close_unsettled(
    pool: DbPool, tenant_id: UUID, decision_id: UUID, status: Literal["unknown", "not_dispatched"],
) -> None:
    async with tenant_connection(pool, tenant_id) as conn:
        await conn.execute(
            "UPDATE gateway_model_usage SET status=$2 WHERE decision_id=$1 AND status='pending'", decision_id, status,
        )


async def showback(pool: DbPool, tenant_id: UUID, days: int, after: str | None, pending_seconds: float) -> list[dict[str, Any]]:
    async with tenant_connection(pool, tenant_id) as conn:
        rows = await conn.fetch(
            """
            SELECT coalesce(cost_centre, '') AS centre,
                   count(*) FILTER (WHERE status='settled') AS settled,
                   count(*) FILTER (WHERE status='pending' AND age <= $3) AS pending,
                   count(*) FILTER (WHERE status='unknown' OR (status='pending' AND age > $3)) AS unknown,
                   sum(cost_usd) FILTER (WHERE status='settled') AS cost_usd
            FROM (
                SELECT *, extract(epoch FROM (now() - created_at))::float8 AS age
                FROM gateway_model_usage WHERE status <> 'not_dispatched' AND created_at >= now() - ($1::int * interval '1 day')
            ) AS usage
            WHERE ($2::text IS NULL OR coalesce(cost_centre, '') > $2)
            GROUP BY centre ORDER BY centre LIMIT 101
            """,
            days, after, pending_seconds,
        )
    return [dict(row) for row in rows]
