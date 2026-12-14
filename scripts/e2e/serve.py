"""Start the real app for the cross-stack Playwright tests, built by the adapter registry with the LLM and embedding fakes.

    poetry run python scripts/e2e/serve.py [--port 8000] [--state-dir ui/e2e/.state] [--preview]
        [--enabled-modules gateway,agents]

What it does, in order:
1. Creates a throwaway Postgres database, migrates it, and seeds one tenant with two knowledge bases, one
   principal, one key (scopes `audit:read query kb:read agent`) and one tenant policy that allows only the
   `default` knowledge base (so a question to `legal` is denied by policy).
2. Ingests one small document into `default` through the real API, with a short-lived `kb:write` key that is
   revoked straight after.
3. Writes `state.json` (with the key) under the state directory, which is gitignored. It is the only place the key goes.
4. Serves the app with uvicorn. Real Postgres and Redis. The fakes are passed to `create_app(adapter_overrides=...)` here,
   in this script; the product code has no fake switch. On exit the throwaway database is dropped.

5. Runs the eval gate once and records it in `eval_runs`, so the Trust page has a real history to show.
6. When the `agents` module is enabled, makes two sandboxed agent runs (Sprint 009) so the Agent runs page has sandbox events to show. They run through the real
   `AGENT_RUNTIME=openshell` runtime, run tokens and gateway routes, but the sandbox is `FakeSandboxDriver`
   (tests/fake_sandbox.py): no real sandbox runs here. One run finishes cleanly. In the other the sandbox refuses a
   direct call to a model provider and a read outside the work directory. The serving app uses the default runtime.

With `--preview` the app runs with MODE=public-preview and PREVIEW_PRINCIPAL_ID set to the seeded principal. That mode
needs a receipt signing key, so a throwaway one is made in memory for the process (it is never written anywhere).
Needs Postgres and Redis (`docker compose up -d postgres redis`).
"""
import argparse
import asyncio
import atexit
import json
import os
import secrets
import signal
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from tests import harness  # noqa: E402 - needs the sys.path line above. It imports no app config.

# The app reads its configuration when `config` is first imported, so every module that imports it is imported
# only after the environment below is set (inside the functions).

TENANT_SLUG = "e2e"
ALLOWED_KB = "default"
DENIED_KB = "legal"
DOCUMENT = b"# Retention rule\n\nCustomer records must be kept for seven years and then deleted.\n"
POLICY = {"allowed_kbs": [ALLOWED_KB], "allowed_tools": "*", "allowed_models": "*"}
KEY_SCOPES = ["audit:read", "query", "kb:read", "agent"]
# A second key that may also write, for the test that uploads a document through the Library.
WRITER_SCOPES = ["audit:read", "query", "kb:read", "kb:write", "agent"]


def seed(owner_dsn: str) -> dict[str, str]:
    from core.identity.admin import admin_connection, create_kb, create_key, create_principal, create_tenant
    from gateway.admin import set_policy

    with admin_connection(owner_dsn) as conn:
        create_tenant(conn, TENANT_SLUG, "E2E tenant", default_kb=False, deploy_shape="multi_tenant")
        create_kb(conn, TENANT_SLUG, ALLOWED_KB, "General documents")
        create_kb(conn, TENANT_SLUG, DENIED_KB, "Legal documents")
        principal_id = create_principal(conn, TENANT_SLUG, "user", "e2e-user")
        key = create_key(conn, principal_id, KEY_SCOPES)
        seed_key = create_key(conn, principal_id, ["kb:write", "kb:read"])
        writer_key = create_key(conn, principal_id, WRITER_SCOPES)
        set_policy(conn, TENANT_SLUG, POLICY, "e2e-seed")
    return {"principal_id": str(principal_id), "api_key": key.token, "writer_key": writer_key.token, "seed_token": seed_key.token, "seed_prefix": seed_key.prefix}


class GatewayFixturePeer:
    """Two known catalog revisions for the browser approval journey."""

    def __init__(self) -> None:
        self.refreshes = 0

    async def list_tools(self, server_key: str) -> list[dict]:
        assert server_key == "browser"
        self.refreshes += 1
        return [{
            "name": "summary", "description": "Original summary" if self.refreshes == 1 else "Revised summary",
            "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        }]

    async def call_tool(self, server_key: str, name: str, arguments: dict, *, mirrors: dict) -> dict:
        raise AssertionError("The registry browser fixture performs no downstream tool calls")


def seed_gateway_proxy(owner_dsn: str, state_dir: Path, host: str, port: int):
    """Use the public identity admin seam and registry route to prepare the sold Gateway profile."""
    import httpx
    from asgi_lifespan import LifespanManager

    from core.identity.admin import admin_connection, create_key, create_principal, create_tenant

    tenant_slug = "gateway-browser"
    with admin_connection(owner_dsn) as conn:
        tenant_id = create_tenant(conn, tenant_slug, "Gateway browser fixture", deploy_shape="multi_tenant")
        admin_id = create_principal(conn, tenant_slug, "user", "Gateway operator")
        service_id = create_principal(conn, tenant_slug, "service", "Gateway test agent")
        other_id = create_principal(conn, tenant_slug, "service", "Client agent")
        admin_key = create_key(conn, admin_id, ["admin"]).token
        reader_key = create_key(conn, admin_id, ["audit:read"]).token
    from api import main
    from core.settings import GatewayTestTarget

    overrides = {**fake_adapters(), "mcp_peer": GatewayFixturePeer()}

    async def register() -> str:
        app = main.create_app(adapter_overrides=overrides)
        async with LifespanManager(app), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=f"http://{host}:{port}",
        ) as client:
            result = await client.post("/v1/agent/registry", headers={"Authorization": f"Bearer {admin_key}"}, json={
                "agent_principal_id": str(service_id), "kind": "ours", "cost_centre": "browser",
            })
            result.raise_for_status()
            return result.json()["id"]

    agent_id = asyncio.run(register())
    from uuid import UUID

    main.settings.gateway_test_targets[UUID(str(tenant_id))] = GatewayTestTarget(agent_id=agent_id, model="gateway-chat")
    state_dir.mkdir(parents=True, exist_ok=True)
    state_file = state_dir / "state.json"
    state_file.write_text(json.dumps({
        "api_key": admin_key, "reader_key": reader_key, "client_principal": str(other_id), "test_agent": agent_id,
    }))
    state_file.chmod(0o600)
    return main.create_app(adapter_overrides=overrides)


def throwaway_signing_key() -> str:
    """A fresh Ed25519 private key as base64 text, for a mode that requires RECEIPT_SIGNING_KEY. Kept in memory only."""
    import base64

    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat

    raw = Ed25519PrivateKey.generate().private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    return base64.b64encode(raw).decode()


def record_eval_gate(owner_dsn: str) -> None:
    """Run the eval gate (fake LLM) and record the run, as CI's manual `--record` would."""
    from scripts.eval import run_gate

    if run_gate.main(["--record", "--dsn", owner_dsn]) != 0:
        raise RuntimeError("the eval gate failed while seeding the end-to-end database")


def fake_adapters() -> dict:
    """The fake LLM, chat model, embeddings and model catalog, put behind their ports through the registry's
    overrides. The fake catalog resolves the configured aliases without probing a provider (Sprint 013)."""
    from tests.fakes import FakeEmbeddings, FakeLLM

    fake_llm = FakeLLM()
    return {"llm": fake_llm, "chat": fake_llm, "embeddings": FakeEmbeddings(), "model_catalog": fake_catalog()}


def fake_catalog():
    """A catalog that resolves the configured aliases offline, as the end-to-end tests do."""
    from ports.models import ModelUse
    from tests.fakes import FAKE_VERIFIER_ALIAS, make_fake_catalog

    return make_fake_catalog(extra_uses={FAKE_VERIFIER_ALIAS: {ModelUse.CHAT}})


async def ingest_and_close_seed_key(app_dsn_owner: str, seeded: dict[str, str]) -> None:
    import httpx
    from asgi_lifespan import LifespanManager

    from api.main import create_app
    from core.identity.admin import admin_connection, revoke_key

    # Ingestion is a job: this app runs one embedded worker, and the seed waits for the job to finish.
    app = create_app(adapter_overrides=fake_adapters(), embedded_workers=1)
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        headers = {"Authorization": f"Bearer {seeded['seed_token']}"}
        async with httpx.AsyncClient(transport=transport, base_url="http://seed") as client:
            resp = await client.post(
                "/v1/ingest", params={"namespace": ALLOWED_KB},
                files={"file": ("retention.md", DOCUMENT, "text/markdown")}, headers=headers,
            )
            resp.raise_for_status()
            for _ in range(200):
                job = (await client.get(f"/v1/jobs/{resp.json()['job_id']}", headers=headers)).json()
                if job["status"] in ("succeeded", "failed", "dead"):
                    break
                await asyncio.sleep(0.1)
            if job["status"] != "succeeded":
                raise RuntimeError(f"the seed document was not ingested: {job['status']} {job['error_code']}")
    with admin_connection(app_dsn_owner) as conn:
        revoke_key(conn, seeded["seed_prefix"])


SANDBOX_QUESTION = "How long must customer records be kept?"
SANDBOX_GATEWAY = "http://gateway.sandbox:8000"


async def seed_sandbox_runs(owner_dsn: str, seeded: dict[str, str]) -> dict[str, str]:
    """Two sandboxed runs by the seeded principal, made through a throwaway app. Returns their execution ids by name."""
    import asyncpg
    import httpx
    from asgi_lifespan import LifespanManager

    from api.main import create_app
    from core.settings import get_settings
    from tests.fake_sandbox import FakeSandboxDriver, SandboxProcess, blocking_gateway_caller, entry_program
    from tests.fakes import FakeEmbeddings, SandboxAnswerLLM

    settings = get_settings()
    saved = (settings.agent_runtime, settings.sandbox_gateway_url)
    settings.agent_runtime, settings.sandbox_gateway_url = "openshell", SANDBOX_GATEWAY
    world: dict = {}
    clean = entry_program(blocking_gateway_caller(lambda: world["client"], lambda: world["loop"]))

    async def probing(proc: SandboxProcess) -> int:
        """The agent runs as usual, and first the sandbox refuses a provider call and a read outside the work directory."""
        for attempt in (lambda: proc.check_egress("api.openai.com", 443), lambda: proc.resolve_path("/var/lib/dpkg/status")):
            try:
                attempt()
            except (ConnectionRefusedError, PermissionError):
                pass
        return await clean(proc)

    driver = FakeSandboxDriver(clean)
    llm = SandboxAnswerLLM(agent_namespace=ALLOWED_KB)
    try:
        app = create_app(adapter_overrides={"llm": llm, "chat": llm, "embeddings": FakeEmbeddings(), "model_catalog": fake_catalog()}, embedded_workers=1, sandbox_driver=driver)
        async with LifespanManager(app):
            world["loop"] = asyncio.get_running_loop()
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=SANDBOX_GATEWAY) as client:
                world["client"] = client
                headers = {"Authorization": f"Bearer {seeded['api_key']}"}
                for program in (clean, probing):
                    driver.program = program
                    resp = await client.post("/v1/agent/query", json={"question": SANDBOX_QUESTION, "namespace": ALLOWED_KB}, headers=headers)
                    resp.raise_for_status()
    finally:
        settings.agent_runtime, settings.sandbox_gateway_url = saved
    owner = await asyncpg.connect(owner_dsn)
    try:
        ids = [str(r["execution_id"]) for r in await owner.fetch("SELECT execution_id FROM jobs WHERE kind = 'agent_run' ORDER BY created_at")]
    finally:
        await owner.close()
    if len(ids) != 2:
        raise RuntimeError(f"expected two sandboxed runs, found {len(ids)}")
    return {"completed": ids[0], "blocked": ids[1]}


def sweep_leftover_databases() -> None:
    """Drop `gap_e2e_*` databases whose owning server no longer holds its lease."""
    import psycopg2

    conn = psycopg2.connect(harness.ADMIN_URL)
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT datname FROM pg_database WHERE datname LIKE 'gap\\_e2e\\_%'")
            candidates = [row[0] for row in cur.fetchall()]
            for name in candidates:
                cur.execute("SELECT pg_try_advisory_lock(hashtextextended(%s, 0))", (name,))
                acquired = cur.fetchone()[0]
                if acquired:
                    cur.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
                    cur.execute("SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (name,))
    finally:
        conn.close()


def acquire_database_lease(name: str):
    """Hold a session advisory lock for this database until its server process exits.

    PostgreSQL releases the lease when the connection closes, including after SIGKILL.
    """
    import psycopg2

    conn = psycopg2.connect(harness.ADMIN_URL)
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))", (name,))
    return conn


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--state-dir", type=Path, default=ROOT / "ui" / "e2e" / ".state")
    parser.add_argument("--preview", action="store_true", help="run as MODE=public-preview with a preview principal")
    parser.add_argument("--enabled-modules", help="comma-separated enabled module names; defaults to the configured edition")
    parser.add_argument("--reference-company", action="store_true", help="seed the isolated M0 admission-deny journey")
    parser.add_argument("--gateway-proxy", action="store_true", help="serve the isolated sold Gateway browser journey")
    args = parser.parse_args()

    harness.ensure_app_role()
    name = f"gap_e2e_{secrets.token_hex(4)}"
    lease = acquire_database_lease(name)
    atexit.register(lease.close)
    if not args.reference_company:
        sweep_leftover_databases()
    import psycopg2

    conn = psycopg2.connect(harness.ADMIN_URL)
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute(f'CREATE DATABASE "{name}"')
    finally:
        conn.close()
    owner_dsn = harness._replace_db(harness.ADMIN_URL, name)
    atexit.register(harness.drop_database, name)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    harness.migrate(owner_dsn)

    os.environ["DATABASE_URL"] = harness.app_url(owner_dsn)
    os.environ["MIGRATION_DATABASE_URL"] = owner_dsn
    os.environ["REDIS_URL"] = harness.REDIS_URL
    os.environ["MODE"] = "public-preview" if args.preview else "local"
    # The shared seed explicitly creates its tenant as multi-tenant.
    os.environ["DEPLOY_SHAPE"] = "multi_tenant"
    if args.enabled_modules is not None:
        os.environ["ENABLED_MODULES"] = args.enabled_modules
    # Raw uploads go under the state directory (gitignored), never into the repository's data/objects.
    os.environ["OBJECT_STORE_DIR"] = str(args.state_dir / "objects")
    if args.preview:
        os.environ["RECEIPT_SIGNING_KEY"] = throwaway_signing_key()
        # Preview defaults to hosted aliases, which need a deployment region (Sprint 013); the fake catalog is EU.
        os.environ["DEPLOY_REGION"] = "eu"
    os.environ.pop("JWT_SECRET", None)
    os.environ.pop("JWT_JWKS_URL", None)
    if args.gateway_proxy:
        os.environ.update({
            "ENABLED_MODULES": "gateway,evidence", "GATEWAY_DEPLOYMENT": "standalone",
            "GATEWAY_RESOURCE_URL": f"http://{args.host}:{args.port}/v1/mcp", "GATEWAY_PURPOSE_CODES": '["gateway-test"]',
            "JWT_SECRET": secrets.token_urlsafe(48), "JWT_ISSUER": "https://issuer.invalid", "JWT_AUDIENCE": "e2e-internal",
            "GATEWAY_MODEL_ROUTES": json.dumps({"gateway-chat": {
                "chat": [os.environ.get("LLM_MODEL", "ollama/qwen3:4b-instruct-2507-q4_K_M")],
            }}),
            "GATEWAY_MCP_SERVERS": json.dumps({"browser": {"url": "https://peer.invalid/mcp", "pinned_ip": "192.0.43.8",
                                                         "secret_ref": "env:E2E_MCP_CREDENTIAL", "tools": ["summary"]}}),
            "RECEIPT_SIGNING_KEY": throwaway_signing_key(),
        })
        import uvicorn

        app = seed_gateway_proxy(owner_dsn, args.state_dir, args.host, args.port)
        uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
        return 0

    seeded = seed(owner_dsn)
    record_eval_gate(owner_dsn)
    if args.preview:
        # The web edge reads the setting per request, so a fresh read is enough (config was imported without it).
        from core.settings import get_settings

        os.environ["PREVIEW_PRINCIPAL_ID"] = seeded["principal_id"]
        get_settings.cache_clear()
    if not args.reference_company:
        harness.clean_redis()

    asyncio.run(ingest_and_close_seed_key(owner_dsn, seeded))
    from core.settings import get_settings

    sandbox_runs = asyncio.run(seed_sandbox_runs(owner_dsn, seeded)) if "agents" in get_settings().enabled_module_names else {}
    if not args.reference_company:
        harness.clean_redis()

    args.state_dir.mkdir(parents=True, exist_ok=True)
    state = {
        "api_key": seeded["api_key"], "writer_key": seeded["writer_key"], "principal_id": seeded["principal_id"], "tenant": TENANT_SLUG,
        "allowed_kb": ALLOWED_KB, "denied_kb": DENIED_KB, "preview": args.preview, "owner_dsn": owner_dsn,
        "base_url": f"http://{args.host}:{args.port}",
        "sandbox_runs": sandbox_runs,
    }
    state_file = args.state_dir / "state.json"
    state_file.write_text(json.dumps(state, indent=2))
    state_file.chmod(0o600)

    import uvicorn

    from api.main import create_app

    # One embedded worker and the outbox relay run in this process, on the same fakes (the product has no fake switch).
    uvicorn.run(create_app(adapter_overrides=fake_adapters(), embedded_workers=1, embedded_relay=True), host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
