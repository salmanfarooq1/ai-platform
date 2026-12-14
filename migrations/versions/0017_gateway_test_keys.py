"""Short-lived, one-purpose Gateway Test credentials."""

from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE gateway_test_keys (
            tenant_id uuid NOT NULL,
            id uuid NOT NULL DEFAULT gen_random_uuid(),
            agent_id uuid NOT NULL,
            actor_id uuid NOT NULL,
            secret_hash text NOT NULL UNIQUE CHECK (secret_hash ~ '^[0-9a-f]{64}$'),
            model_alias text NOT NULL,
            expires_at timestamptz NOT NULL,
            revoked_at timestamptz,
            PRIMARY KEY (tenant_id,id),
            FOREIGN KEY (tenant_id,agent_id) REFERENCES gateway_agents(tenant_id,id),
            FOREIGN KEY (actor_id,tenant_id) REFERENCES principals(id,tenant_id)
        )
    """)
    op.execute("ALTER TABLE gateway_test_keys ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gateway_test_keys FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY gateway_test_keys_tenant ON gateway_test_keys
        USING (tenant_id = nullif(current_setting('app.tenant_id',true),'')::uuid)
    """)
    op.execute("""
        DO $$ BEGIN
            EXECUTE format('CREATE POLICY owner_auth_lookup ON gateway_test_keys TO %I USING (true)', current_user);
        END $$
    """)
    op.execute("""
        CREATE FUNCTION auth_gateway_test_key(p_digest text)
        RETURNS TABLE (key_id uuid, tenant_id uuid, agent_id uuid, model_alias text, expires_at timestamptz)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
        AS $$
            SELECT id, k.tenant_id, k.agent_id, k.model_alias, k.expires_at
            FROM public.gateway_test_keys k
            WHERE k.secret_hash = p_digest AND k.revoked_at IS NULL AND k.expires_at > now()
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION auth_gateway_test_key(text) FROM PUBLIC")
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='gap_app') THEN
                REVOKE ALL ON gateway_test_keys FROM gap_app;
                GRANT SELECT (tenant_id,id,agent_id,actor_id,model_alias,expires_at,revoked_at),
                      INSERT (tenant_id,agent_id,actor_id,secret_hash,model_alias,expires_at),
                      UPDATE (revoked_at) ON gateway_test_keys TO gap_app;
                GRANT EXECUTE ON FUNCTION auth_gateway_test_key(text) TO gap_app;
            END IF;
        END $$
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only (strict rule 7).")
