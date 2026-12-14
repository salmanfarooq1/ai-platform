"""0014 adds the Gateway registry to an existing populated database."""

from core.identity.admin import admin_connection, create_principal, create_tenant
from tests import harness
from tests.integration.test_migration_0007 import _exec


def test_registry_upgrade_keeps_existing_principals_and_limits_app_grants():
    harness.require_postgres()
    harness.ensure_app_role()
    database, owner_url = harness.create_database(prefix="gap_mig14_")
    try:
        harness.migrate(owner_url, "0013")
        with admin_connection(owner_url) as conn:
            tenant = create_tenant(conn, "before-registry", default_kb=False, deploy_shape="multi_tenant")
            principal = create_principal(conn, "before-registry", "service", "existing principal")

        harness.migrate(owner_url, "0014")

        assert _exec(owner_url, "SELECT version_num FROM alembic_version") == [("0014",)]
        assert _exec(owner_url, "SELECT tenant_id::text, kind FROM principals WHERE id=%s::uuid", (str(principal),)) == [
            (str(tenant), "service"),
        ]
        assert _exec(owner_url, "SELECT count(*) FROM gateway_agents") == [(0,)]
        assert _exec(owner_url, """
            SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid='gateway_agents'::regclass
        """) == [(True, True)]
        assert _exec(owner_url, """
            SELECT has_table_privilege('gap_app', 'gateway_agents', 'DELETE'),
                   has_column_privilege('gap_app', 'gateway_agents', 'stopped', 'UPDATE'),
                   has_column_privilege('gap_app', 'gateway_agents', 'tenant_id', 'UPDATE')
        """) == [(False, True, False)]
    finally:
        harness.drop_database(database)
