"""Tenant-scoped registry for external gateway callers."""

from dataclasses import dataclass
from typing import Literal, cast
from uuid import UUID

from core.database.outbox import write_outbox
from core.database.tenant import DbPool, DbRecord, tenant_connection
from core.identity.models import Principal
from ports.events import GATEWAY_AGENT_REGISTERED, GATEWAY_AGENT_UPDATED, CloudEvent

AgentKind = Literal["ours", "client", "external"]
_FIELDS = "id, principal_id, owner_id, kind, cost_centre, card_digest, stopped, revision"


@dataclass(frozen=True)
class RegisteredAgent:
    id: UUID
    principal_id: UUID
    owner_id: UUID
    kind: AgentKind
    cost_centre: str | None
    card_digest: str | None
    stopped: bool
    revision: int

    @classmethod
    def from_row(cls, row: DbRecord) -> "RegisteredAgent":
        return cls(
            id=row["id"], principal_id=row["principal_id"], owner_id=row["owner_id"],
            kind=cast(AgentKind, row["kind"]), cost_centre=row["cost_centre"],
            card_digest=row["card_digest"], stopped=row["stopped"], revision=row["revision"],
        )


class RegistryConflict(Exception):
    """An existing registration or different revision won the write."""


class PrincipalUnavailable(Exception):
    """The proposed binding is unknown or ineligible in this tenant."""


async def lookup_agent(pool: DbPool, principal: Principal, agent_id: UUID) -> RegisteredAgent | None:
    async with tenant_connection(pool, principal.tenant_id) as conn:
        row = await conn.fetchrow(
            """
            SELECT a.id, a.principal_id, a.owner_id, a.kind, a.cost_centre, a.card_digest, a.stopped, a.revision
            FROM gateway_agents a
            JOIN principals p ON (p.tenant_id, p.id) = (a.tenant_id, a.principal_id)
            WHERE a.id = $1 AND a.principal_id = $2 AND p.disabled_at IS NULL
            """,
            agent_id, principal.id,
        )
    return RegisteredAgent.from_row(row) if row is not None else None


async def list_agents(
    pool: DbPool, principal: Principal, after: UUID | None, limit: int,
) -> list[RegisteredAgent]:
    async with tenant_connection(pool, principal.tenant_id) as conn:
        rows = await conn.fetch(
            f"SELECT {_FIELDS} FROM gateway_agents WHERE ($1::uuid IS NULL OR id > $1) ORDER BY id LIMIT $2",
            after, limit,
        )
    return [RegisteredAgent.from_row(row) for row in rows]


async def register_agent(
    pool: DbPool, owner: Principal, principal_id: UUID,
    kind: AgentKind, cost_centre: str | None, card_digest: str | None,
) -> RegisteredAgent:
    async with tenant_connection(pool, owner.tenant_id) as conn:
        eligible = await conn.fetchval(
            "SELECT id FROM principals WHERE id=$1 AND kind IN ('agent', 'service') AND disabled_at IS NULL",
            principal_id,
        )
        if eligible is None:
            raise PrincipalUnavailable
        row = await conn.fetchrow(
            f"""
            INSERT INTO gateway_agents (tenant_id, principal_id, owner_id, kind, cost_centre, card_digest)
            VALUES ($1, $2, $3, $4, $5, $6) ON CONFLICT (tenant_id, principal_id) DO NOTHING
            RETURNING {_FIELDS}
            """,
            owner.tenant_id, principal_id, owner.id, kind, cost_centre, card_digest,
        )
        if row is None:
            row = await conn.fetchrow(f"SELECT {_FIELDS} FROM gateway_agents WHERE principal_id=$1", principal_id)
            if row is None:
                raise RegistryConflict
            old = RegisteredAgent.from_row(row)
            if (old.owner_id, old.kind, old.cost_centre, old.card_digest) != (owner.id, kind, cost_centre, card_digest):
                raise RegistryConflict
            return old
        agent = RegisteredAgent.from_row(row)
        await write_outbox(conn, _agent_event(GATEWAY_AGENT_REGISTERED, owner, agent))
        return agent


async def set_agent_stopped(
    pool: DbPool, actor: Principal, agent_id: UUID, stopped: bool, revision: int,
) -> RegisteredAgent | None:
    async with tenant_connection(pool, actor.tenant_id) as conn:
        current = await conn.fetchrow(f"SELECT {_FIELDS} FROM gateway_agents WHERE id=$1 FOR UPDATE", agent_id)
        if current is None:
            return None
        old = RegisteredAgent.from_row(current)
        if old.stopped == stopped and old.revision in (revision, revision + 1):
            return old
        if old.revision != revision:
            raise RegistryConflict
        row = await conn.fetchrow(
            f"""
            UPDATE gateway_agents SET stopped=$2, revision=revision+1 WHERE id=$1 RETURNING {_FIELDS}
            """,
            agent_id, stopped,
        )
        assert row is not None
        agent = RegisteredAgent.from_row(row)
        await write_outbox(conn, _agent_event(GATEWAY_AGENT_UPDATED, actor, agent))
        return agent


def _agent_event(kind: str, actor: Principal, agent: RegisteredAgent) -> CloudEvent:
    return CloudEvent(
        type=kind, source="/gateway/agents", subject=str(agent.id), tenantid=str(actor.tenant_id),
        data={"agent_id": str(agent.id), "actor_id": str(actor.id), "stopped": agent.stopped, "revision": agent.revision},
    )
