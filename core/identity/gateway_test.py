"""Create and resolve a credential scoped to one registered Gateway Test agent."""

import re
import secrets
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal
from uuid import UUID

from core.database.outbox import write_outbox
from core.database.tenant import DbPool, tenant_connection
from core.identity.gateway_agents import RegisteredAgent
from core.identity.keys import hash_secret
from core.identity.models import Principal, Scope
from ports.events import GATEWAY_TEST_KEY_UPDATED, CloudEvent

_TOKEN = re.compile(r"ggt_[A-Za-z0-9_-]{43}")
_SECONDS = 300


@dataclass(frozen=True)
class TestGrant:
    id: UUID
    principal: Principal
    agent: RegisteredAgent
    alias: str
    expires_at: datetime


@dataclass(frozen=True)
class IssuedTestKey:
    id: UUID
    expires_at: datetime
    token: str = field(repr=False)


def test_key_event(actor: Principal, identifier: UUID, agent_id: UUID, operation: Literal["issued", "revoked"]) -> CloudEvent:
    return CloudEvent(type=GATEWAY_TEST_KEY_UPDATED, source="/gateway/test", subject=str(identifier), tenantid=str(actor.tenant_id),
                      data={"key_id": str(identifier), "actor_id": str(actor.id), "agent_id": str(agent_id),
                            "operation": operation})


async def issue(pool: DbPool, actor: Principal, agent_id: UUID, alias: str) -> IssuedTestKey | None:
    token = "ggt_" + secrets.token_urlsafe(32)
    async with tenant_connection(pool, actor.tenant_id) as conn:
        found = await conn.fetchval(
            """
            SELECT a.id FROM gateway_agents a
            JOIN principals p ON (p.tenant_id,p.id)=(a.tenant_id,a.principal_id)
            WHERE a.id=$1 AND p.disabled_at IS NULL
            FOR UPDATE OF a
            """, agent_id,
        )
        if found is None:
            return None
        replaced = await conn.fetch(
            """
            UPDATE gateway_test_keys SET revoked_at=now()
            WHERE agent_id=$1 AND actor_id=$2 AND revoked_at IS NULL AND expires_at > now() RETURNING id
            """, agent_id, actor.id,
        )
        for old in replaced:
            await write_outbox(conn, test_key_event(actor, old["id"], agent_id, "revoked"))
        row = await conn.fetchrow(
            """
            INSERT INTO gateway_test_keys (tenant_id,agent_id,actor_id,secret_hash,model_alias,expires_at)
            VALUES ($1,$2,$3,$4,$5,now() + make_interval(secs => $6)) RETURNING id,expires_at
            """, actor.tenant_id, agent_id, actor.id, hash_secret(token), alias, float(_SECONDS),
        )
        assert row is not None
        await write_outbox(conn, test_key_event(actor, row["id"], agent_id, "issued"))
        return IssuedTestKey(row["id"], row["expires_at"], token)


async def authenticate(pool: DbPool, token: str) -> TestGrant | None:
    if not _TOKEN.fullmatch(token):
        return None
    row = await pool.fetchrow("SELECT * FROM auth_gateway_test_key($1)", hash_secret(token))
    if row is None:
        return None
    async with tenant_connection(pool, row["tenant_id"]) as conn:
        bound = await conn.fetchrow(
            """
            SELECT a.id,a.principal_id,a.owner_id,a.kind,a.cost_centre,a.card_digest,a.stopped,a.revision,p.kind AS principal_kind
            FROM gateway_agents a JOIN principals p ON (p.id,p.tenant_id)=(a.principal_id,a.tenant_id)
            WHERE a.id=$1 AND p.disabled_at IS NULL
            """, row["agent_id"],
        )
    if bound is None:
        return None
    principal = Principal(bound["principal_id"], row["tenant_id"], bound["principal_kind"], frozenset({Scope.QUERY.value}))
    return TestGrant(row["key_id"], principal, RegisteredAgent.from_row(bound), row["model_alias"], row["expires_at"])


async def revoke(pool: DbPool, actor: Principal, identifier: UUID) -> None:
    async with tenant_connection(pool, actor.tenant_id) as conn:
        agent_id = await conn.fetchval(
            """
            UPDATE gateway_test_keys SET revoked_at=now()
            WHERE id=$1 AND revoked_at IS NULL RETURNING agent_id
            """, identifier,
        )
        if agent_id is not None:
            await write_outbox(conn, test_key_event(actor, identifier, agent_id, "revoked"))
