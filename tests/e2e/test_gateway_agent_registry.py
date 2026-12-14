"""The registry API uses the authenticated tenant for writes and reads."""

from uuid import UUID

from core.identity.admin import admin_connection, create_key


def _admin_headers(database_url, tenant):
    with admin_connection(database_url) as conn:
        key = create_key(conn, UUID(tenant.principal_id), ["admin"])
    return {"Authorization": f"Bearer {key.token}"}


async def test_registry_permissions_and_stop_conflict_over_http(database_url, make_client, tenants):
    tenant_a, tenant_b = tenants
    admin_a = make_client(_admin_headers(database_url, tenant_a))
    admin_b = make_client(_admin_headers(database_url, tenant_b))
    reader = make_client(tenant_a.headers("query_only"))
    path = "/v1/agent/registry"
    registration = {"agent_principal_id": tenant_a.principal_id, "kind": "external", "cost_centre": "finance"}

    assert (await reader.get(path)).status_code == 403
    assert (await reader.post(path, json=registration)).status_code == 403
    assert (await admin_b.post(path, json=registration)).status_code == 404

    created = await admin_a.post(path, json=registration)
    assert created.status_code == 200
    agent = created.json()
    assert agent["principal_id"] == tenant_a.principal_id
    assert agent["owner_id"] == tenant_a.principal_id
    assert agent["cost_centre"] == "finance"
    assert agent["revision"] == 1
    assert agent["stopped"] is False
    assert (await admin_a.post(path, json=registration)).json() == agent
    assert (await admin_b.get(path)).json() == {"items": [], "next_cursor": None}

    stop_path = f"{path}/{agent['id']}/stop"
    stop = {"stopped": True, "expected_revision": 1}
    assert (await admin_b.put(stop_path, json=stop)).status_code == 404
    updated = await admin_a.put(stop_path, json=stop)
    assert updated.status_code == 200
    assert updated.json() == {**agent, "stopped": True, "revision": 2}
    assert (await admin_a.put(stop_path, json=stop)).json() == updated.json()

    stale_resume = await admin_a.put(stop_path, json={**stop, "stopped": False})
    assert stale_resume.status_code == 409
    assert (await admin_a.get(path)).json() == {"items": [updated.json()], "next_cursor": None}


async def test_standalone_only_serves_gateway_operator_routes(platform_config, database_url, tenant_a, request, monkeypatch):
    import httpx
    from asgi_lifespan import LifespanManager

    import api.main
    from core.settings import Settings
    from tests.e2e.conftest import adapter_overrides

    monkeypatch.setattr(api.main, "settings", Settings(
        mode="local", deploy_shape="multi_tenant", gateway_deployment="standalone", enabled_modules="gateway,evidence",
    ))
    app = api.main.create_app(adapter_overrides=adapter_overrides(request))
    async with LifespanManager(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://gateway",
        headers=_admin_headers(database_url, tenant_a),
    ) as client:
        assert (await client.get("/v1/agent/registry")).json() == {"items": [], "next_cursor": None}
        assert (await client.get("/v1/receipts/keys")).status_code == 200
        for path in ("/v1/search", "/v1/ingest", "/v1/agent/query", "/v1/mcp/messages/"):
            assert (await client.post(path, json={})).status_code == 404
        assert (await client.get("/v1/mcp/sse")).status_code == 404
        assert app.state.agent_graph is None
        assert app.state.embedded is None
