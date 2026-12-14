"""Restore the pre-upgrade snapshot and verify the signed decision chain."""

import asyncio
import os
import shutil
import socket
import subprocess
from pathlib import Path
from threading import Event, Thread
from urllib.parse import unquote, urlsplit
from uuid import uuid4

import asyncpg
import httpx
import uvicorn

from core.identity.admin import admin_connection, create_principal, create_tenant
from evidence.receipts import Keyring, sign_receipt
from evidence.record import write_decision
from ports.evidence import DecisionEntry
from scripts.verify.receipt import export_from_database, verify_chain, verify_receipt
from tests import harness
from tests.integration.test_migration_0007 import _exec


def tools() -> tuple[str, str]:
    dump, restore = shutil.which("pg_dump"), shutil.which("pg_restore")
    if dump is None or restore is None:
        raise AssertionError("pg_dump and pg_restore from PostgreSQL 16 are required")
    return dump, restore


def postgres_environment(dsn: str) -> dict[str, str]:
    url = urlsplit(dsn)
    return {
        **os.environ, "PGHOST": url.hostname or "localhost", "PGPORT": str(url.port or 5432),
        "PGDATABASE": url.path.lstrip("/"), "PGUSER": unquote(url.username or ""),
        "PGPASSWORD": unquote(url.password or ""),
    }


def test_forward_upgrade_and_restore_preserve_the_existing_decision_chain(tmp_path: Path):
    harness.require_postgres()
    harness.ensure_app_role()
    dump, restore = tools()
    source, dsn = harness.create_database(prefix="gap_016_source_")
    recovery, recovery_dsn = harness.create_database(prefix="gap_016_restore_")
    try:
        harness.migrate(dsn, "0013")
        with admin_connection(dsn) as conn:
            tenant = create_tenant(conn, "pre-upgrade", default_kb=False, deploy_shape="multi_tenant")
            principal = create_principal(conn, "pre-upgrade", "service", "release fixture")

        async def write() -> None:
            async with asyncpg.create_pool(harness.app_url(dsn), min_size=1, max_size=2) as pool:
                await write_decision(pool, DecisionEntry(
                    tenant, principal, uuid4().hex, uuid4().hex, "system.read", "release",
                    "allow", "allow", "allowed", None, None, None, {},
                ))
        asyncio.run(write())

        keyring = Keyring.generate()
        snapshot = export_from_database(dsn, str(tenant))
        head = snapshot["rows"][0]
        record = head["decision"]
        detail = {**record, "tenant": {"id": str(tenant)}, "principal": {"id": str(principal)}}
        chain = {"position": head["position"], "prev_hash": head["prev_hash"], "row_hash": head["row_hash"]}
        receipt = {**sign_receipt(keyring, record, chain), "decision": detail, "chain": chain}

        backup = tmp_path / "baseline.dump"
        subprocess.run([dump, "--format=custom", f"--file={backup}"], check=True, env=postgres_environment(dsn),
                       stdout=subprocess.DEVNULL, timeout=45)
        harness.migrate(dsn)
        assert _exec(dsn, "SELECT version_num FROM alembic_version") == [("0017",)]
        assert export_from_database(dsn, str(tenant)) == snapshot
        assert _exec(dsn, "SELECT count(*) FROM gateway_test_keys") == [(0,)]
        assert _exec(dsn, "SELECT count(*) FROM gateway_model_usage") == [(0,)]
        subprocess.run([restore, "--exit-on-error", "-d", urlsplit(recovery_dsn).path.lstrip("/"), str(backup)],
                       check=True, env=postgres_environment(recovery_dsn), stdout=subprocess.DEVNULL, timeout=45)
        assert _exec(recovery_dsn, "SELECT version_num FROM alembic_version") == [("0013",)]
        assert export_from_database(recovery_dsn, str(tenant)) == snapshot
        assert all(ok for _, ok, _ in verify_chain(snapshot, keyring.public_map()))
        assert all(ok for _, ok, _ in verify_receipt(receipt, keyring.public_map()))
    finally:
        harness.drop_database(recovery)
        harness.drop_database(source)



def test_graceful_shutdown_drains_admitted_http_work():
    entered, release, completed = Event(), Event(), Event()

    async def app(scope, receive, send):
        if scope["type"] == "lifespan":
            while True:
                message = await receive()
                operation = message["type"]
                await send({"type": operation + ".complete"})
                if operation == "lifespan.shutdown":
                    return
        entered.set()
        await asyncio.to_thread(release.wait)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"drained"})
        completed.set()

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        address = f"http://127.0.0.1:{listener.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, timeout_graceful_shutdown=2, log_config=None))
        runner = Thread(target=lambda: server.run(sockets=[listener]), daemon=True)
        runner.start()
        replies: list[httpx.Response] = []
        caller = Thread(target=lambda: replies.append(httpx.get(address, timeout=5, trust_env=False)), daemon=True)
        caller.start()
        try:
            assert entered.wait(3), "The admitted request did not enter the workload"
            server.should_exit = True
            release.set()
            caller.join(5)
            runner.join(5)
            assert not runner.is_alive() and completed.is_set()
            assert len(replies) == 1 and replies[0].status_code == 200 and replies[0].content == b"drained"
        finally:
            server.should_exit = True
            release.set()
            runner.join(5)
