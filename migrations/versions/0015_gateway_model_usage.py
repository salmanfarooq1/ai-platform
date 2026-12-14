"""Persist Gateway model usage alongside the decision that permits each attempt."""

from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

TENANT = "nullif(current_setting('app.tenant_id', true), '')::uuid"


def upgrade() -> None:
    op.execute("ALTER TABLE gateway_decisions ADD CONSTRAINT gateway_decisions_tenant_id_id_key UNIQUE (tenant_id, id)")
    op.execute("""
        CREATE TABLE gateway_model_usage (
            tenant_id uuid NOT NULL,
            decision_id uuid NOT NULL,
            cost_centre text,
            model text NOT NULL,
            status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'settled', 'unknown', 'not_dispatched')),
            tokens_in bigint CHECK (tokens_in >= 0),
            tokens_out bigint CHECK (tokens_out >= 0),
            cost_usd numeric(24, 12) CHECK (cost_usd >= 0),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            settled_at timestamptz,
            PRIMARY KEY (tenant_id, decision_id),
            FOREIGN KEY (tenant_id, decision_id) REFERENCES gateway_decisions (tenant_id, id) ON DELETE CASCADE,
            CHECK (
                (status = 'settled' AND tokens_in IS NOT NULL AND tokens_out IS NOT NULL AND cost_usd IS NOT NULL
                    AND settled_at IS NOT NULL)
                OR (status <> 'settled' AND tokens_in IS NULL AND tokens_out IS NULL AND cost_usd IS NULL
                    AND settled_at IS NULL)
            )
        )
    """)
    op.execute("CREATE INDEX gateway_model_usage_window_idx ON gateway_model_usage (tenant_id, created_at)")
    op.execute("CREATE INDEX gateway_model_usage_pending_idx ON gateway_model_usage (created_at) WHERE status='pending'")
    op.execute("ALTER TABLE gateway_model_usage ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gateway_model_usage FORCE ROW LEVEL SECURITY")
    op.execute(f"""
        CREATE POLICY gateway_model_usage_tenant ON gateway_model_usage
        USING (tenant_id = {TENANT}) WITH CHECK (tenant_id = {TENANT})
    """)
    op.execute("""
        DO $$ BEGIN
            EXECUTE format('CREATE POLICY owner_reconcile ON gateway_model_usage TO %I USING (true)', current_user);
        END $$
    """)
    op.execute("""
        CREATE FUNCTION gateway_usage_due_tenants(p_seconds integer)
        RETURNS TABLE (due_tenant uuid)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
        AS $$
            SELECT tenant_id FROM public.gateway_model_usage
            WHERE status = 'pending' AND created_at < now() - make_interval(secs => greatest(p_seconds, 60))
            GROUP BY tenant_id ORDER BY min(created_at), tenant_id LIMIT 128
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION gateway_usage_due_tenants(integer) FROM PUBLIC")
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gap_app') THEN
                REVOKE ALL ON gateway_model_usage FROM gap_app;
                GRANT SELECT, INSERT ON gateway_model_usage TO gap_app;
                GRANT EXECUTE ON FUNCTION gateway_usage_due_tenants(integer) TO gap_app;
                GRANT UPDATE (status, tokens_in, tokens_out, cost_usd, settled_at) ON gateway_model_usage TO gap_app;
            END IF;
        END $$
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only (strict rule 7).")
