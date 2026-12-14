"""Issuer-bound model execution with real registry, evidence and usage storage."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import httpx
import jwt
import pytest
from asgi_lifespan import LifespanManager

import api.main
from api.services.gateway_usage import settle
from core.database.gateway_usage import reconcile_gateway_usage
from core.database.tenant import tenant_connection
from core.settings import Settings
from scripts.verify.receipt import verify_receipt
from tests.e2e.conftest import adapter_overrides, platform_config  # noqa: F401
from tests.e2e.test_gateway_agent_registry import _admin_headers
from tests.e2e.test_gateway_e2e import publish
from tests.fakes import FakeEmbeddings, FakeLLM

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("platform_config")]

_RESOURCE = "http://localhost/v1/mcp"
_ISSUER = "https://issuer.invalid"
_SIGNING_KEY = "test-issuer-key-" * 3


def _token(tenant, audience=_RESOURCE, *, delegated=False, scopes='query'):
    claims = {
        "sub": tenant.principal_id, "tenant_id": tenant.id, "iss": _ISSUER, "aud": audience,
        "exp": int((datetime.now(timezone.utc) + timedelta(minutes=5)).timestamp()), "scope": scopes,
    }
    if delegated:
        claims["act"] = {"sub": "fixture"}
    return jwt.encode(claims, _SIGNING_KEY, algorithm="HS256")


class UsageEmbeddings(FakeEmbeddings):
    async def embed_resolved(self, resolved, texts):
        return replace(await super().embed_resolved(resolved, texts), tokens_in=4)


async def test_model_proxy_records_attempts_and_refuses_wrong_credentials_and_stopped_agents(
    database_url, tenant_a, tenant_b, owner_pool, request, monkeypatch,
):
    settings = Settings(
        mode="local", deploy_shape="multi_tenant", enabled_modules="gateway,evidence", gateway_deployment="standalone",
        jwt_issuer=_ISSUER, jwt_audience="internal", jwt_secret=_SIGNING_KEY,
        gateway_resource_url=_RESOURCE, gateway_purpose_codes={"test"},
        gateway_model_routes={"external-model": {
            "chat": [api.main.settings.llm_model], "embeddings": [api.main.settings.embed_model],
        }},
    )
    monkeypatch.setattr(api.main, "settings", settings)
    llm, embeddings = FakeLLM(), UsageEmbeddings()
    app = api.main.create_app(adapter_overrides={**adapter_overrides(request), "llm": llm, "embeddings": embeddings})
    body = {"model": "external-model", "messages": [{"role": "user", "content": "Summarize the policy."}]}
    chat = "/v1/chat/completions"
    async with LifespanManager(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://gateway",
    ) as client:
        admin = _admin_headers(database_url, tenant_a)
        registered = await client.post("/v1/agent/registry", headers=admin, json={
            "agent_principal_id": tenant_a.principal_id, "kind": "external", "cost_centre": "proof",
        })
        assert registered.status_code == 200, registered.text
        agent = registered.json()
        caller = {
            "Authorization": f"Bearer {_token(tenant_a)}", "X-Agent-ID": agent["id"], "X-Agent-Run-ID": str(uuid4()),
            "X-Agent-Purpose": "test", "traceparent": f"00-{uuid4().hex}-{uuid4().hex[:16]}-01",
        }

        for credential in (_admin_headers(database_url, tenant_a)["Authorization"],
                           f"Bearer {_token(tenant_a, 'internal')}"):
            denied = await client.post(chat, headers={**caller, "Authorization": credential}, json=body)
            assert denied.status_code == 401, denied.text
        missing = await client.post(chat, headers={"Authorization": caller["Authorization"]}, json=body)
        assert missing.status_code == 400 and missing.json()["error"]["code"] == "request_context_missing"
        foreign = await client.post(chat, headers={**caller, "Authorization": f"Bearer {_token(tenant_b)}"}, json=body)
        assert foreign.status_code == 403 and foreign.json()["error"]["code"] == "agent_unregistered"
        delegated = await client.post(chat, headers={
            **caller, "Authorization": f"Bearer {_token(tenant_a, delegated=True)}",
        }, json=body)
        assert delegated.status_code == 403 and delegated.json()["error"]["code"] == "delegation_unsupported"
        for invalid_body in (
            {**body, "provider": "untrusted"}, {**body, "temperature": 4},
            {**body, "messages": [{"role": "user", "content": "x" * (128 * 1024)}]},
        ):
            invalid = await client.post(chat, headers=caller, json=invalid_body)
            assert invalid.status_code == 400 and invalid.json()["error"]["code"] == "request_invalid"
        assert not llm.calls

        result = await client.post(chat, headers=caller, json=body)
        assert result.status_code == 200, result.text
        assert result.json()["object"] == "chat.completion"
        assert len(llm.calls) == 1
        first_id = UUID(result.headers["X-Decision-ID"])
        receipt = await client.get(f"/v1/receipts/{first_id}", headers=admin)
        assert receipt.status_code == 200, receipt.text
        assert "action_sha256" in receipt.text and agent["id"] in receipt.text
        assert body["messages"][0]["content"] not in receipt.text
        public_keys = app.state.receipt_keys.public_map()
        checks = verify_receipt(receipt.json(), public_keys)
        assert all(ok for _, ok, _ in checks), checks

        stream = await client.post(chat, headers=caller, json={**body, "stream": True})
        assert stream.status_code == 200, stream.text
        assert stream.text.endswith("data: [DONE]\n\n")
        assert len(llm.calls) == 2

        from openai import AsyncOpenAI

        sdk_transport = httpx.AsyncClient(transport=httpx.ASGITransport(app=app))
        async with AsyncOpenAI(
            base_url="http://gateway/v1", api_key=_token(tenant_a), http_client=sdk_transport,
            default_headers={key: value for key, value in caller.items() if key != "Authorization"}, max_retries=0,
        ) as sdk:
            parsed = await sdk.chat.completions.create(model=body["model"], messages=body["messages"],
                                                       max_tokens=100, temperature=0.2)
            assert parsed.object == "chat.completion"
            vectors = await sdk.embeddings.create(model=body["model"], input="SDK input", encoding_format="float")
            assert vectors.data[0].index == 0
            streamed = await sdk.chat.completions.create(model=body["model"], messages=body["messages"], stream=True)
            chunks = [chunk async for chunk in streamed]
            assert chunks[-1].choices[0].finish_reason == "stop"

        embedded = await client.post("/v1/embeddings", headers=caller, json={"model": "external-model", "input": "index me"})
        assert embedded.status_code == 200, embedded.text
        assert embedded.json()["usage"] == {"prompt_tokens": 4, "total_tokens": 4}

        async with tenant_connection(app.state.db_pool, UUID(tenant_a.id)) as conn:
            usage = await conn.fetch("SELECT cost_centre, status, tokens_in FROM gateway_model_usage ORDER BY created_at")
        assert len(usage) == 6
        assert {(row["cost_centre"], row["status"]) for row in usage} == {("proof", "settled")}
        assert usage[-1]["tokens_in"] == 4
        usage_totals = result.json()["usage"]
        assert await settle(
            app.state.db_pool, UUID(tenant_a.id), first_id,
            usage_totals["prompt_tokens"], usage_totals["completion_tokens"], Decimal(0),
        ) is False
        showback = await client.get("/v1/gateway/showback", headers=admin)
        assert showback.status_code == 200, showback.text
        totals = showback.json()["items"][0]
        assert Decimal(totals.pop("cost_usd")) == 0
        assert totals == {"cost_centre": "proof", "settled": 6, "pending": 0, "unknown": 0}
        assert showback.json()["next_cursor"] is None
        foreign_showback = await client.get("/v1/gateway/showback", headers=_admin_headers(database_url, tenant_b))
        assert foreign_showback.json()["items"] == []

        stopped = await client.put(f"/v1/agent/registry/{agent['id']}/stop", headers=admin, json={
            "expected_revision": agent["revision"], "stopped": True,
        })
        assert stopped.status_code == 200, stopped.text
        denied = await client.post(chat, headers=caller, json=body)
        assert denied.status_code == 403 and denied.json()["error"]["code"] == "agent_stopped"
        assert len(llm.calls) == 4

        resumed = await client.put(f"/v1/agent/registry/{agent['id']}/stop", headers=admin, json={
            "expected_revision": stopped.json()["revision"], "stopped": False,
        })
        assert resumed.status_code == 200, resumed.text
        original_write = app.state.gateway_runtime.decisions.write

        async def refused_write(_entry, _events):
            raise ConnectionError("test decision sink unavailable")

        monkeypatch.setattr(app.state.gateway_runtime.decisions, "write", refused_write)
        unrecorded = await client.post(chat, headers=caller, json={**body, "stream": True})
        assert unrecorded.status_code == 503, unrecorded.text
        assert unrecorded.json()["error"]["code"] == "decision_unrecorded"
        assert len(llm.calls) == 4
        monkeypatch.setattr(app.state.gateway_runtime.decisions, "write", original_write)

        from api.routers import gateway_models

        original_recheck = gateway_models.recheck_external

        async def stop_between_decision_and_dispatch(request, ctx, kind):
            stopped_during_attempt = await client.put(f"/v1/agent/registry/{agent['id']}/stop", headers=admin, json={
                "expected_revision": resumed.json()["revision"], "stopped": True,
            })
            assert stopped_during_attempt.status_code == 200, stopped_during_attempt.text
            await original_recheck(request, ctx, kind)

        monkeypatch.setattr(gateway_models, "recheck_external", stop_between_decision_and_dispatch)
        denied_during_attempt = await client.post(chat, headers=caller, json=body)
        assert denied_during_attempt.status_code == 403
        assert denied_during_attempt.json()["error"]["code"] == "agent_stopped"
        assert len(llm.calls) == 4
        async with tenant_connection(app.state.db_pool, UUID(tenant_a.id)) as conn:
            assert await conn.fetchval("SELECT count(*) FROM gateway_model_usage WHERE status='not_dispatched'") == 1


        # Repeated sub-microdollar charges remain in the durable cap total with no cache booking.
        monkeypatch.setattr(gateway_models, "recheck_external", original_recheck)
        again = await client.put(f"/v1/agent/registry/{agent['id']}/stop", headers=admin, json={
            "expected_revision": resumed.json()["revision"] + 1, "stopped": False,
        })
        assert again.status_code == 200, again.text
        await publish(database_url, tenant_a, {"allowed_models": "*", "daily_cost_cap_usd": 0.0000005})
        monkeypatch.setattr(gateway_models, "price", lambda *_: Decimal("0.000000250000"))
        for _ in range(2):
            billed = await client.post(chat, headers=caller, json=body)
            assert billed.status_code == 200, billed.text
            assert Decimal(billed.headers["X-Cost-USD"]) == Decimal("0.00000025")
        capped = await client.post(chat, headers=caller, json=body)
        assert capped.status_code == 429 and capped.json()["error"]["code"] == "cost_cap_exceeded"
        assert len(llm.calls) == 6
        totals = await client.get("/v1/gateway/showback", headers=admin)
        assert Decimal(totals.json()["items"][0]["cost_usd"]) == Decimal("0.0000005")

        await owner_pool.execute(
            """
            UPDATE gateway_model_usage
            SET status='pending', tokens_in=NULL, tokens_out=NULL, cost_usd=NULL, settled_at=NULL,
                created_at=now() - interval '3 minutes'
            WHERE decision_id=$1
            """, first_id,
        )
        assert await reconcile_gateway_usage(app.state.db_pool, 60) == 1
        assert await reconcile_gateway_usage(app.state.db_pool, 60) == 0
        statement = "SELECT event->'data'->>'unknown_count' FROM outbox WHERE event->>'type'='platform.gateway.usage.reconciled.v1'"
        assert await owner_pool.fetchval(statement) == "1"
        showback = (await client.get("/v1/gateway/showback", headers=admin)).json()["items"][0]
        assert showback["unknown"] == 1 and showback["pending"] == 0
