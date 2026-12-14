"""Standalone Gateway mounts an explicit operator surface."""

import pytest
from pydantic import ValidationError

from core.settings import Settings


@pytest.mark.parametrize(("modules", "receipts"), [("gateway", False), ("gateway,evidence", True)])
def test_standalone_routes_match_operator_surface(monkeypatch, modules, receipts):
    import api.main

    monkeypatch.setattr(api.main, "settings", Settings(mode="local", gateway_deployment="standalone", enabled_modules=modules))
    app = api.main.create_app()
    paths = app.openapi()["paths"]

    assert "/v1/health" in paths
    assert "/v1/agent/registry" in paths
    assert "/v1/decisions" in paths
    assert ("/v1/receipts/keys" in paths) is receipts
    assert ("/v1/trust/summary" in paths) is receipts
    assert {"/v1/search", "/v1/ingest", "/v1/agent/query", "/v1/jobs"}.isdisjoint(paths)
    assert all(not getattr(route, "path", "").startswith(("/v1/mcp", "/v1/sandbox")) for route in app.routes)
    assert not hasattr(app.state, "legacy_mcp")
    with pytest.raises(ValueError, match="cannot start embedded execution"):
        api.main.create_app(embedded_workers=1)


@pytest.mark.parametrize(("values", "message"), [
    ({"enabled_modules": "all"}, "requires ENABLED_MODULES"),
    ({"embedded_workers": 1}, "cannot start EMBEDDED_WORKERS"),
    ({"embedded_relay": True}, "cannot start EMBEDDED_WORKERS"),
])
def test_standalone_configuration_rejects_embedded_execution(values, message):
    config = {"mode": "local", "gateway_deployment": "standalone", "enabled_modules": "gateway", **values}
    with pytest.raises(ValidationError, match=message):
        Settings(**config)


async def test_startup_failure_releases_gateway_database_and_cache(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from asgi_lifespan import LifespanManager

    import api.main

    settings = Settings(mode="local", gateway_deployment="standalone", enabled_modules="gateway")
    pool = SimpleNamespace(close=AsyncMock())
    cache = SimpleNamespace(close=AsyncMock(), ensure_semantic_index=AsyncMock(side_effect=RuntimeError("index failed")))
    adapters = SimpleNamespace(cache=cache, decisions=object(), events=object())
    monkeypatch.setattr(api.main, "settings", settings)
    monkeypatch.setattr(api.main, "validate_model_files", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(api.main, "create_pool", AsyncMock(return_value=pool))
    monkeypatch.setattr(api.main, "assert_deploy_shape", AsyncMock())
    monkeypatch.setattr(api.main, "build_adapters", lambda *_args, **_kwargs: adapters)

    with pytest.raises(RuntimeError, match="index failed"):
        async with LifespanManager(api.main.create_app()):
            pytest.fail("gateway started with an unavailable cache")

    cache.close.assert_awaited_once()
    pool.close.assert_awaited_once()



def test_legacy_sse_is_embedded_opt_in(monkeypatch):
    import api.main

    monkeypatch.setattr(api.main, "settings", Settings(mode="local", enabled_modules="gateway,agents"))
    assert not api.main.create_app().state.mcp_mounted
    monkeypatch.setattr(api.main, "settings", Settings(mode="local", enabled_modules="gateway,agents", mcp_legacy_sse=True))
    assert api.main.create_app().state.mcp_mounted
