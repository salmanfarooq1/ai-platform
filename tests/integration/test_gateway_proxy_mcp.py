"""Real MCP transport and registry with an isolated controlled peer."""

from uuid import uuid4

import httpx
import httpx2
import pytest
from asgi_lifespan import LifespanManager
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client

import api.main
from core.settings import Settings
from ports.mcp_peer import PeerUnavailable
from tests.e2e.conftest import adapter_overrides, platform_config  # noqa: F401
from tests.e2e.test_gateway_agent_registry import _admin_headers
from tests.e2e.test_gateway_e2e import publish
from tests.integration.test_gateway_proxy_models import _ISSUER, _RESOURCE, _SIGNING_KEY, _token

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("platform_config")]

_MCP = "/v1/mcp"
_ADMIN = "/v1/gateway/mcp/servers"
_VERSION = "2026-07-28"
_META = {"io.modelcontextprotocol/protocolVersion": _VERSION, "io.modelcontextprotocol/clientCapabilities": {}}


class Peer:
    def __init__(self):
        self.description = "Echo approved text"
        self.calls = []
        self.unavailable = False

    async def list_tools(self, key):
        assert key == "fixture"
        if self.unavailable:
            raise PeerUnavailable("unavailable")
        return [{"name": "echo", "description": self.description, "inputSchema": {
            "type": "object", "required": ["text"], "additionalProperties": False, "properties": {
                "text": {"type": "string", "x-mcp-header": "Text"},
            },
        }}]

    async def call_tool(self, key, name, arguments, *, mirrors):
        assert mirrors == {"Mcp-Param-Text": arguments["text"]}
        self.calls.append((key, name, arguments))
        return {"content": [{"type": "text", "text": arguments["text"]}]}


async def test_mcp_stateless_approval_mirrors_drift_and_stop(
    database_url, tenant_a, tenant_b, request, monkeypatch,
):
    settings = Settings(
        mode="local", deploy_shape="multi_tenant", enabled_modules="gateway,evidence", gateway_deployment="standalone",
        jwt_issuer=_ISSUER, jwt_audience="internal", jwt_secret=_SIGNING_KEY,
        gateway_resource_url=_RESOURCE, gateway_purpose_codes={"test"},
        gateway_mcp_servers={"fixture": {"url": "https://fixture.invalid/mcp", "pinned_ip": "192.0.43.8",
                                         "secret_ref": "env:FIXTURE_TOKEN", "tools": ["echo"]}},
    )
    monkeypatch.setattr(api.main, "settings", settings)
    peer = Peer()
    overrides = {**adapter_overrides(request), "mcp_peer": peer}
    app, replica = api.main.create_app(adapter_overrides=overrides), api.main.create_app(adapter_overrides=overrides)
    async with (
        LifespanManager(app), LifespanManager(replica),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as client,
        httpx.AsyncClient(transport=httpx.ASGITransport(app=replica), base_url="http://localhost") as other,
    ):
        admin = _admin_headers(database_url, tenant_a)
        outsider = _admin_headers(database_url, tenant_b)
        agent_response = await client.post("/v1/agent/registry", headers=admin, json={
            "agent_principal_id": tenant_a.principal_id, "kind": "external",
        })
        assert agent_response.status_code == 200, agent_response.text
        agent = agent_response.json()
        credential = f"Bearer {_token(tenant_a)}"
        headers = {
            "Authorization": credential, "Accept": "application/json, text/event-stream",
            "Mcp-Protocol-Version": _VERSION, "X-Agent-ID": agent["id"], "X-Agent-Run-ID": str(uuid4()),
            "X-Agent-Purpose": "test", "traceparent": f"00-{uuid4().hex}-{uuid4().hex[:16]}-01",
        }

        async def rpc(method, params=None, *, transport=client, replace_headers=None):
            wire_headers = {**headers, "Mcp-Method": method}
            if method == "tools/call":
                wire_headers.update({"Mcp-Name": "fixture.echo", "Mcp-Param-Text": "private input"})
            return await transport.post(_MCP, headers={**wire_headers, **(replace_headers or {})}, json={
                "jsonrpc": "2.0", "id": 1, "method": method, "params": {"_meta": _META, **(params or {})},
            })

        metadata = await client.get("/.well-known/oauth-protected-resource/v1/mcp")
        assert metadata.json()["resource"] == _RESOURCE
        assert metadata.json()["authorization_servers"] == [_ISSUER]
        denied = await rpc("tools/list", replace_headers={"Authorization": f"Bearer {_token(tenant_a, 'internal')}"})
        assert denied.status_code == 401
        assert '/.well-known/oauth-protected-resource/v1/mcp"' in denied.headers["WWW-Authenticate"]
        for denied_token in (_token(tenant_a, scopes=""), _token(tenant_a, delegated=True)):
            for method in ("server/discover", "ping"):
                refused = await rpc(method, replace_headers={"Authorization": f"Bearer {denied_token}"})
                assert refused.status_code == 403 and refused.headers["X-Decision-ID"]
        discovered = await rpc("server/discover")
        assert discovered.status_code == 200 and "result" in discovered.json(), discovered.text
        assert "mcp-session-id" not in discovered.headers

        server_response = await client.post(_ADMIN, headers=admin, json={"server_key": "fixture"})
        assert server_response.status_code == 200, server_response.text
        base = f"{_ADMIN}/{server_response.json()['id']}"
        assert (await client.get(base, headers=outsider)).status_code == 404

        async def refresh_and_approve(revision):
            refresh = await client.post(f"{base}/refresh", headers=admin, json={"expected_revision": revision})
            assert refresh.status_code == 200, refresh.text
            current = (await client.get(base, headers=admin)).json()
            approval = await client.put(f"{base}/tools/echo/approval", headers=admin, json={
                "expected_revision": current["server"]["revision"], "digest": current["items"][0]["digest"],
            })
            assert approval.status_code == 200, approval.text
            return approval.json()["revision"]

        arguments = {"name": "fixture.echo", "arguments": {"text": "private input"}}
        unapproved = await rpc("tools/call", arguments)
        assert unapproved.status_code == 403 and not peer.calls
        assert (await rpc("tools/list")).json()["result"]["tools"] == []
        revision = await refresh_and_approve(server_response.json()["revision"])
        await publish(database_url, tenant_a, {"allowed_tools": ["fixture.echo"], "tool_arguments": {
            "fixture.echo": {"type": "object", "properties": {"text": {"const": "private input"}}},
        }})
        arguments_disallowed = {**arguments, "arguments": {"text": "unapproved value"}}
        denied_argument = await rpc("tools/call", arguments_disallowed, replace_headers={
            "Mcp-Param-Text": "unapproved value",
        })
        assert denied_argument.json()["error"]["message"] == "tool_argument_not_allowed"
        assert not peer.calls
        listed = await rpc("tools/list")
        assert listed.status_code == 200, listed.text
        assert listed.json()["result"]["tools"][0]["name"] == "fixture.echo"
        mismatched = await rpc("tools/call", arguments, replace_headers={"Mcp-Param-Text": "different"})
        assert mismatched.status_code == 400 and mismatched.json()["error"]["code"] == -32020
        assert mismatched.headers["X-Decision-ID"] and not peer.calls
        assert (await rpc("tools/call", arguments, replace_headers={"Mcp-Name": ""})).json()["error"]["code"] == -32020
        assert (await rpc("tools/call", arguments, replace_headers={"Origin": "https://different.invalid"})).status_code == 403
        assert not peer.calls

        result = await rpc("tools/call", arguments, transport=other)
        assert result.status_code == 200 and "result" in result.json(), result.text
        assert result.json()["result"]["content"] == [{"type": "text", "text": "private input"}]
        receipt = await client.get(f"/v1/receipts/{result.headers['X-Decision-ID']}", headers=admin)
        assert receipt.status_code == 200, receipt.text
        assert "tool_sha256" in receipt.text and "private input" not in receipt.text
        assert len(peer.calls) == 1

        peer.description = "Changed description"
        drift = await rpc("tools/call", arguments)
        assert drift.json()["error"]["message"] == "tool_definition_changed", drift.text
        assert len(peer.calls) == 1
        await refresh_and_approve(revision)
        sdk_headers = {key: value for key, value in headers.items() if key != "traceparent"}
        async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=replica), headers=sdk_headers) as sdk_http:
            async with Client(streamable_http_client("http://localhost/v1/mcp", http_client=sdk_http), mode=_VERSION) as sdk:
                tools = await sdk.list_tools()
                assert [tool.name for tool in tools.tools] == ["fixture.echo"]
                reply = await sdk.call_tool("fixture.echo", arguments["arguments"], meta={"traceparent": headers["traceparent"]})
                assert not reply.is_error and reply.content[0].text == "private input"
        assert len(peer.calls) == 2
        peer.unavailable = True
        down = await rpc("tools/call", arguments)
        assert down.json()["error"]["message"] == "dependency_unavailable", down.text

        stopped = await client.put(f"/v1/agent/registry/{agent['id']}/stop", headers=admin, json={
            "expected_revision": agent["revision"], "stopped": True,
        })
        assert stopped.status_code == 200
        rejected = await rpc("tools/call", arguments, transport=other)
        assert rejected.status_code == 403 and rejected.json()["error"]["message"] == "agent_stopped"
        assert len(peer.calls) == 2
