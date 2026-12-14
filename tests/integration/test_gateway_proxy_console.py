"""Gateway Test credentials work only for the configured real gateway probe."""

from uuid import UUID

import httpx
import pytest
from asgi_lifespan import LifespanManager

import api.main
from core.settings import GatewayTestTarget, Settings
from tests.e2e.conftest import adapter_overrides, platform_config  # noqa: F401
from tests.e2e.test_gateway_agent_registry import _admin_headers
from tests.fakes import FakeLLM
from tests.integration.test_gateway_proxy_models import _ISSUER, _RESOURCE, _SIGNING_KEY

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("platform_config")]


async def test_test_key_cannot_escape_its_scope(database_url, tenant_a, request, monkeypatch):
    settings = Settings(
        mode="local", deploy_shape="multi_tenant", enabled_modules="gateway,evidence", gateway_deployment="standalone",
        jwt_issuer=_ISSUER, jwt_audience="internal", jwt_secret=_SIGNING_KEY, gateway_resource_url=_RESOURCE,
        gateway_purpose_codes={"gateway-test"},
        gateway_model_routes={"test-chat": {"chat": [api.main.settings.llm_model]}},
    )
    monkeypatch.setattr(api.main, "settings", settings)
    llm = FakeLLM()
    app = api.main.create_app(adapter_overrides={**adapter_overrides(request), "llm": llm})
    async with LifespanManager(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost",
    ) as client:
        admin = _admin_headers(database_url, tenant_a)
        registration = await client.post("/v1/agent/registry", headers=admin, json={
            "agent_principal_id": tenant_a.principal_id, "kind": "external",
        })
        assert registration.status_code == 200, registration.text
        agent = registration.json()
        settings.gateway_test_targets[UUID(tenant_a.id)] = GatewayTestTarget(agent_id=agent["id"], model="test-chat")
        keys = "/v1/gateway/test/keys"
        assert (await client.post(keys, headers=admin, json={"agent_id": agent["id"]})).status_code == 403
        session = await client.post("/v1/session", json={"api_key": admin["Authorization"].removeprefix("Bearer ")})
        assert session.status_code == 200, session.text
        csrf = {"X-CSRF-Token": session.json()["csrf_token"]}
        assert (await client.post(keys, json={"agent_id": agent["id"]})).status_code == 403

        issued = await client.post(keys, headers=csrf, json={"agent_id": agent["id"]})
        assert issued.status_code == 200, issued.text
        assert issued.headers["Cache-Control"] == "no-store"
        key = issued.json()
        credential = {"Authorization": f"Bearer {key['token']}"}
        assert (await client.get("/v1/gateway/clients", headers=credential)).status_code == 401
        assert (await client.post("/v1/chat/completions", headers=credential, json={})).status_code == 401
        assert (await client.post("/v1/gateway/test", headers=admin, json={})).status_code == 401
        assert (await client.post("/v1/gateway/test", headers=credential, json={"model": "another"})).status_code == 400
        assert not llm.calls

        allowed = await client.post("/v1/gateway/test", headers=credential, json={})
        assert allowed.status_code == 200, allowed.text
        assert len(llm.calls) == 1
        assert (await client.get(f"/v1/receipts/{allowed.headers['X-Decision-ID']}", headers=admin)).status_code == 200
        assert (await client.put(f"/v1/agent/registry/{agent['id']}/stop", headers=csrf, json={
            "expected_revision": agent["revision"], "stopped": True,
        })).status_code == 200
        refused = await client.post("/v1/gateway/test", headers=credential, json={})
        assert refused.status_code == 403 and refused.json()["error"]["code"] == "agent_stopped"
        assert (await client.get(f"/v1/receipts/{refused.headers['X-Decision-ID']}", headers=admin)).status_code == 200
        assert len(llm.calls) == 1
        assert (await client.delete(f"{keys}/{key['id']}", headers=csrf)).status_code == 204
        assert (await client.post("/v1/gateway/test", headers=credential, json={})).status_code == 401
