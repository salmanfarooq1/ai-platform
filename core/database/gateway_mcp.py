"""Tenant-scoped MCP server, candidate and approval persistence."""

import json
from dataclasses import dataclass
from hashlib import sha256
from typing import Any
from uuid import UUID

from core.database.outbox import write_outbox
from core.database.tenant import DbConnection, DbPool, DbRecord, tenant_connection
from core.identity.models import Principal
from ports.events import GATEWAY_MCP_UPDATED, CloudEvent


class PinConflict(Exception):
    """The candidate or registry revision changed."""


@dataclass(frozen=True)
class Server:
    id: UUID
    server_key: str
    revision: int


@dataclass(frozen=True)
class ToolPin:
    server: Server
    name: str
    definition: dict[str, Any]
    digest: str
    peer_sha256: str
    approved_digest: str | None
    approved_definition: dict[str, Any] | None


def tool_digest(definition: dict[str, Any]) -> str:
    return sha256(json.dumps(definition, ensure_ascii=False, allow_nan=False, sort_keys=True,
                             separators=(",", ":")).encode()).hexdigest()


def _server(row: DbRecord) -> Server:
    return Server(row["id"], row["server_key"], row["revision"])


def _pin(row: DbRecord) -> ToolPin:
    previous = row["approved_definition"]
    return ToolPin(_server(row), row["name"], json.loads(row["candidate"]), row["digest"], row["peer_sha256"],
                   row["approved_digest"], json.loads(previous) if previous is not None else None)


def mcp_event(actor: Principal, server: Server, operation: str) -> CloudEvent:
    return CloudEvent(type=GATEWAY_MCP_UPDATED, source="/gateway/mcp", subject=str(server.id), tenantid=str(actor.tenant_id),
                      data={"server_id": str(server.id), "actor_id": str(actor.id),
                            "revision": server.revision, "operation": operation})


async def register(pool: DbPool, actor: Principal, key: str) -> Server:
    async with tenant_connection(pool, actor.tenant_id) as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO gateway_mcp_servers (tenant_id,server_key) VALUES ($1,$2)
            ON CONFLICT (tenant_id,server_key) DO NOTHING RETURNING id,server_key,revision
            """, actor.tenant_id, key,
        )
        if row is not None:
            server = _server(row)
            await write_outbox(conn, mcp_event(actor, server, "registered"))
            return server
        existing = await conn.fetchrow("SELECT id,server_key,revision FROM gateway_mcp_servers WHERE server_key=$1", key)
        assert existing is not None
        return _server(existing)


async def servers(pool: DbPool, tenant: UUID) -> list[Server]:
    async with tenant_connection(pool, tenant) as conn:
        rows = await conn.fetch("SELECT id,server_key,revision FROM gateway_mcp_servers ORDER BY server_key LIMIT 32")
    return [_server(row) for row in rows]


async def server_by_id(pool: DbPool, tenant: UUID, identifier: UUID) -> Server | None:
    async with tenant_connection(pool, tenant) as conn:
        row = await conn.fetchrow("SELECT id,server_key,revision FROM gateway_mcp_servers WHERE id=$1", identifier)
    return _server(row) if row else None


_PIN_SELECT = """
SELECT s.id,s.server_key,s.revision,t.name,t.candidate,t.digest,t.peer_sha256,t.approved_digest,t.approved_definition
FROM gateway_mcp_tools t JOIN gateway_mcp_servers s ON (t.tenant_id,t.server_id)=(s.tenant_id,s.id)
"""


async def pins(pool: DbPool, tenant: UUID, identifier: UUID | None = None) -> list[ToolPin]:
    async with tenant_connection(pool, tenant) as conn:
        rows = await conn.fetch(
            _PIN_SELECT + " WHERE ($1::uuid IS NULL OR s.id=$1) ORDER BY s.server_key,t.name LIMIT 2048", identifier,
        )
    return [_pin(row) for row in rows]


async def pin(pool: DbPool, tenant: UUID, key: str, name: str) -> ToolPin | None:
    async with tenant_connection(pool, tenant) as conn:
        row = await conn.fetchrow(_PIN_SELECT + " WHERE s.server_key=$1 AND t.name=$2", key, name)
    return _pin(row) if row else None


async def _advance(conn: DbConnection, identifier: UUID, revision: int) -> Server:
    row = await conn.fetchrow(
        """
        UPDATE gateway_mcp_servers SET revision=revision+1
        WHERE id=$1 AND revision=$2 RETURNING id,server_key,revision
        """, identifier, revision,
    )
    if row is None:
        raise PinConflict
    return _server(row)


async def refresh(pool: DbPool, actor: Principal, previous: Server, definitions: list[dict[str, Any]], peer_sha256: str) -> Server:
    async with tenant_connection(pool, actor.tenant_id) as conn:
        server = await _advance(conn, previous.id, previous.revision)
        await conn.execute("DELETE FROM gateway_mcp_tools WHERE server_id=$1 AND NOT name=ANY($2::text[])",
                           server.id, [item["name"] for item in definitions])
        for item in definitions:
            await conn.execute(
                """
                INSERT INTO gateway_mcp_tools (tenant_id,server_id,name,candidate,digest,peer_sha256)
                VALUES ($1,$2,$3,$4::jsonb,$5,$6)
                ON CONFLICT (tenant_id,server_id,name)
                DO UPDATE SET candidate=excluded.candidate,digest=excluded.digest,peer_sha256=excluded.peer_sha256,
                    approved_digest=CASE WHEN gateway_mcp_tools.peer_sha256=excluded.peer_sha256
                                         THEN gateway_mcp_tools.approved_digest END,
                    approved_definition=CASE WHEN gateway_mcp_tools.peer_sha256=excluded.peer_sha256
                                             THEN gateway_mcp_tools.approved_definition END
                """, actor.tenant_id, server.id, item["name"], json.dumps(item, allow_nan=False), tool_digest(item), peer_sha256,
            )
        await write_outbox(conn, mcp_event(actor, server, "refreshed"))
        return server


async def approve(pool: DbPool, actor: Principal, previous: Server, name: str, digest: str, peer_sha256: str) -> Server:
    async with tenant_connection(pool, actor.tenant_id) as conn:
        server = await _advance(conn, previous.id, previous.revision)
        changed = await conn.fetchval(
            """
            UPDATE gateway_mcp_tools SET approved_digest=$3, approved_definition=candidate
            WHERE server_id=$1 AND name=$2 AND digest=$3 AND peer_sha256=$4 RETURNING name
            """, server.id, name, digest, peer_sha256,
        )
        if changed is None:
            raise PinConflict
        await write_outbox(conn, mcp_event(actor, server, "approved"))
        return server


@dataclass(frozen=True)
class DispatchState:
    agent_revision: int
    stopped: bool
    approved: bool


async def dispatch_state(
    pool: DbPool, principal: Principal, agent_id: UUID, pin: ToolPin,
) -> DispatchState | None:
    """Read agent and tool approval at the same database snapshot immediately before the dial."""
    async with tenant_connection(pool, principal.tenant_id) as conn:
        row = await conn.fetchrow(
            """
            SELECT a.revision,a.stopped,EXISTS (
                SELECT 1 FROM gateway_mcp_servers s JOIN gateway_mcp_tools t ON (s.tenant_id,s.id)=(t.tenant_id,t.server_id)
                WHERE s.id=$3 AND s.revision=$4 AND t.name=$5
                    AND t.digest=$6 AND t.approved_digest=$6 AND t.peer_sha256=$7
            ) AS approved
            FROM gateway_agents a JOIN principals p ON (p.tenant_id,p.id)=(a.tenant_id,a.principal_id)
            WHERE a.id=$1 AND a.principal_id=$2 AND p.disabled_at IS NULL
            """,
            agent_id, principal.id, pin.server.id, pin.server.revision, pin.name, pin.digest, pin.peer_sha256,
        )
    return DispatchState(row["revision"], row["stopped"], row["approved"]) if row else None
