"""Tenant-managed MCP servers and approved tool definition pins."""

from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None

TENANT = "nullif(current_setting('app.tenant_id', true), '')::uuid"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE gateway_mcp_servers (
            tenant_id uuid NOT NULL REFERENCES tenants(id),
            id uuid NOT NULL DEFAULT gen_random_uuid(),
            server_key text NOT NULL CHECK (server_key ~ '^[a-z][a-z0-9_-]{0,31}$'),
            revision bigint NOT NULL DEFAULT 1 CHECK (revision > 0),
            PRIMARY KEY (tenant_id, id),
            UNIQUE (tenant_id, server_key)
        )
    """)
    op.execute("""
        CREATE TABLE gateway_mcp_tools (
            tenant_id uuid NOT NULL,
            server_id uuid NOT NULL,
            name text NOT NULL CHECK (name ~ '^[A-Za-z0-9_.-]{1,64}$'),
            candidate jsonb NOT NULL,
            digest text NOT NULL CHECK (digest ~ '^[0-9a-f]{64}$'),
            peer_sha256 text NOT NULL CHECK (peer_sha256 ~ '^[0-9a-f]{64}$'),
            approved_digest text CHECK (approved_digest ~ '^[0-9a-f]{64}$'),
            approved_definition jsonb,
            CHECK ((approved_digest IS NULL) = (approved_definition IS NULL)),
            PRIMARY KEY (tenant_id, server_id, name),
            FOREIGN KEY (tenant_id, server_id) REFERENCES gateway_mcp_servers(tenant_id, id) ON DELETE CASCADE
        )
    """)
    for table in ("gateway_mcp_servers", "gateway_mcp_tools"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY {table}_tenant ON {table} USING (tenant_id = {TENANT}) WITH CHECK (tenant_id = {TENANT})")
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gap_app') THEN
                REVOKE ALL ON gateway_mcp_servers, gateway_mcp_tools FROM gap_app;
                GRANT SELECT, INSERT ON gateway_mcp_servers TO gap_app;
                GRANT UPDATE (revision) ON gateway_mcp_servers TO gap_app;
                GRANT SELECT, INSERT, DELETE ON gateway_mcp_tools TO gap_app;
                GRANT UPDATE (candidate, digest, peer_sha256, approved_digest, approved_definition) ON gateway_mcp_tools TO gap_app;
            END IF;
        END $$
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only (strict rule 7).")
