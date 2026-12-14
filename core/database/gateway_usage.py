"""Bounded worker reconciliation of model attempts left pending by process failure."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from core.database.outbox import write_outbox
from core.database.tenant import DbPool, tenant_connection
from ports.events import GATEWAY_USAGE_RECONCILED, CloudEvent


def reconciled_event(tenant: UUID, count: int) -> CloudEvent:
    return CloudEvent(type=GATEWAY_USAGE_RECONCILED, source="/gateway/usage", subject=str(tenant),
                      tenantid=str(tenant), data={"unknown_count": count})


async def reconcile_gateway_usage(pool: DbPool, pending_seconds: int) -> int:
    tenants = await pool.fetch("SELECT due_tenant FROM gateway_usage_due_tenants($1)", pending_seconds)
    reconciled = 0
    for item in tenants:
        tenant = item["due_tenant"]
        async with tenant_connection(pool, tenant) as conn:
            count = await conn.fetchval(
                """
                WITH batch AS (
                    SELECT decision_id FROM gateway_model_usage
                    WHERE status='pending' AND created_at < now() - make_interval(secs => $1)
                    ORDER BY created_at, decision_id LIMIT 250 FOR UPDATE SKIP LOCKED
                ), updated AS (
                    UPDATE gateway_model_usage SET status='unknown'
                    WHERE decision_id IN (SELECT decision_id FROM batch) RETURNING decision_id
                )
                SELECT count(*) FROM updated
                """, float(pending_seconds),
            )
            if count:
                await write_outbox(conn, reconciled_event(tenant, count))
                reconciled += count
    return reconciled


async def daily_gateway_totals(pool: DbPool, tenant: UUID, day: date) -> tuple[int, Decimal]:
    """Read the durable sum for attempts admitted on this UTC day."""
    start = datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc)
    async with tenant_connection(pool, tenant) as conn:
        row = await conn.fetchrow(
            """
            SELECT coalesce(sum(tokens_in + tokens_out), 0) AS tokens, coalesce(sum(cost_usd), 0) AS spend
            FROM gateway_model_usage
            WHERE created_at >= $1 AND created_at < $2 AND status='settled'
            """, start, start + timedelta(days=1),
        )
    if row is None:
        raise RuntimeError("Gateway usage aggregate was unavailable")
    return int(row["tokens"]), Decimal(row["spend"])
