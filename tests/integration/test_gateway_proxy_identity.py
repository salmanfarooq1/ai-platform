"""The Gateway registry uses real tenant RLS, revision checks and transactional audit."""

from uuid import UUID

import pytest

from core.database.tenant import tenant_connection
from core.identity.gateway_agents import (
    PrincipalUnavailable,
    RegistryConflict,
    list_agents,
    lookup_agent,
    register_agent,
    set_agent_stopped,
)
from tests.db_fixtures import principal_of


async def test_registry_rows_are_tenant_isolated(db_pool, tenant_a, tenant_b):
    admin_a = principal_of(tenant_a, ("admin",))
    admin_b = principal_of(tenant_b, ("admin",))
    agent = await register_agent(db_pool, admin_a, admin_a.id, "external", "finance", None)

    assert await lookup_agent(db_pool, admin_a, agent.id) == agent
    assert await lookup_agent(db_pool, admin_b, agent.id) is None
    assert await list_agents(db_pool, admin_b, None, 10) == []
    assert await set_agent_stopped(db_pool, admin_b, agent.id, True, 1) is None
    with pytest.raises(PrincipalUnavailable):
        await register_agent(db_pool, admin_a, admin_b.id, "external", None, None)
    async with tenant_connection(db_pool, admin_b.tenant_id) as conn:
        assert await conn.fetchval("SELECT count(*) FROM gateway_agents") == 0


async def test_registry_stop_is_repeatable_and_rejects_stale_changes(db_pool, tenant_a):
    admin = principal_of(tenant_a, ("admin",))
    original = await register_agent(db_pool, admin, admin.id, "client", None, None)
    assert await register_agent(db_pool, admin, admin.id, "client", None, None) == original
    with pytest.raises(RegistryConflict):
        await register_agent(db_pool, admin, admin.id, "ours", None, None)

    stopped = await set_agent_stopped(db_pool, admin, original.id, True, original.revision)
    assert stopped is not None and stopped.stopped and stopped.revision == 2
    assert await set_agent_stopped(db_pool, admin, original.id, True, 1) == stopped
    with pytest.raises(RegistryConflict):
        await set_agent_stopped(db_pool, admin, original.id, False, 1)

    async with tenant_connection(db_pool, admin.tenant_id) as conn:
        rows = await conn.fetch(
            "SELECT event->>'type' AS type FROM outbox WHERE event->>'type' LIKE 'platform.gateway.agent.%' ORDER BY created_at"
        )
    assert [row["type"] for row in rows] == [
        "platform.gateway.agent.registered.v1", "platform.gateway.agent.updated.v1",
    ]


async def test_audit_failure_rolls_back_registration(db_pool, tenant_a, monkeypatch):
    async def unavailable_audit(_conn, _event):
        raise RuntimeError("fixture: outbox unavailable")

    monkeypatch.setattr("core.identity.gateway_agents.write_outbox", unavailable_audit)

    admin = principal_of(tenant_a, ("admin",))
    with pytest.raises(RuntimeError, match="outbox unavailable"):
        await register_agent(db_pool, admin, UUID(tenant_a.principal_id), "client", None, None)
    assert await list_agents(db_pool, admin, None, 10) == []
