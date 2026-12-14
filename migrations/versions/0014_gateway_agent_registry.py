"""Register the tenant principals allowed to use the Gateway protocol front."""

from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

TENANT = "nullif(current_setting('app.tenant_id', true), '')::uuid"


def upgrade() -> None:
    op.execute("ALTER TABLE principals ADD CONSTRAINT principals_tenant_id_id_key UNIQUE (tenant_id, id)")
    op.execute("""
        CREATE TABLE gateway_agents (
            tenant_id uuid NOT NULL,
            id uuid NOT NULL DEFAULT gen_random_uuid(),
            principal_id uuid NOT NULL,
            owner_id uuid NOT NULL,
            kind text NOT NULL CHECK (kind IN ('ours', 'client', 'external')),
            cost_centre text CHECK (cost_centre ~ '^[a-z][a-z0-9_-]{0,63}$'),
            card_digest text CHECK (card_digest ~ '^sha256:[0-9a-f]{64}$'),
            stopped boolean NOT NULL DEFAULT false,
            revision bigint NOT NULL DEFAULT 1 CHECK (revision > 0),
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (tenant_id, id),
            UNIQUE (tenant_id, principal_id),
            FOREIGN KEY (tenant_id, principal_id) REFERENCES principals (tenant_id, id),
            FOREIGN KEY (tenant_id, owner_id) REFERENCES principals (tenant_id, id)
        )
    """)
    op.execute("ALTER TABLE gateway_agents ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gateway_agents FORCE ROW LEVEL SECURITY")
    op.execute(f"""
        CREATE POLICY gateway_agents_tenant ON gateway_agents
        USING (tenant_id = {TENANT}) WITH CHECK (tenant_id = {TENANT})
    """)
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gap_app') THEN
                REVOKE ALL ON gateway_agents FROM gap_app;
                GRANT SELECT, INSERT ON gateway_agents TO gap_app;
                GRANT UPDATE (stopped, revision) ON gateway_agents TO gap_app;
            END IF;
        END $$
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only (strict rule 7).")
