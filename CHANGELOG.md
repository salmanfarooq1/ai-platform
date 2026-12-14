# Changelog

All notable changes, newest first, in the [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) format. The detailed build history is in `planning/history/`.

## [Unreleased]

### Added
- Narrow operator credential inspection, tenant-scoped principal/KB lists and optional principal filtering for key metadata; showcase setup reuses or rotates keys without fixture claims, journals or global writer locks. Auditor clients use the existing decision API. M0 keeps server stderr private, emits fixed diagnostics, and chains policy version checks.
- Policy publication supports compare-and-swap with public `PolicyConflict` and serializes concurrent version allocation. Local catalog and legacy completions share the configured `OLLAMA_BASE_URL`; showcase routing uses this product setting.
- **Console and workspace.** A React and TypeScript UI with these screens:
  - Console: Overview, Requests (with a detail drawer), Decisions, Policies, Keys, Usage, Agent runs, Trust and System.
  - Workspace: Ask, Library and History.
  - A guided walkthrough, a command palette, and public Landing and How it works pages.
  - Design tokens in the W3C format, with drift, color and contrast checks.
- **Web edge session.** Cookie sign-in with CSRF protection, and an optional read-only preview session.
- **Console API.** Decisions, requests, overview, policies, principals, usage summary and the reason catalogue, all under `audit:read`.
- **Ports and adapters.** A typed interface for every provider and a registry that builds them from settings. Embedding provenance on every chunk, a stale-vector count, and an ordered embedding fallback.
- **Events.** CloudEvents through a transactional outbox, with a relay to in-process subscribers or Kafka. Consumers dedupe by event id. Kafka adds consumer groups and dead-letter topics.
- **Durable jobs.** A Postgres job queue with leases, retries, dead jobs and idempotency keys. Ingestion and agent runs run in workers (`python -m workers`). Raw files are stored once by SHA-256 in local or S3 storage.
- **Trust.**
  - Decision records chained per tenant and signed as Ed25519 receipts, with an offline verifier.
  - Decision retention, 90 days by default with a 30-day floor, purged with signed checkpoints.
  - A daily cost cap stage.
  - Prometheus metrics, with an optional Prometheus and Grafana profile.
  - An eval regression gate in CI.
- **Sandboxed agent runs.**
  - `AGENT_RUNTIME=openshell` runs each agent run in an OpenShell sandbox. The sandbox's only route is the platform, it writes only its work directory, and it runs under limits.
  - Each run gets a run token bound to it.
  - Policies can check tool arguments against JSON Schemas.
  - Sandbox events appear on the run timeline.
- **Documentation** in one standard set: getting started, architecture, configuration, deployment, operations, API, contracts and security. Reference tables are generated from the code.

### Changed
- **Sprint 016 work in progress.** Added standalone Gateway deployment, issuer-bound model and MCP proxies, agent registration and stop, reviewed MCP tool approvals, usage by cost centre, and Gateway Test with signed receipts. Legacy Agents SSE requires an explicit embedded deployment setting. Release acceptance remains open.
- Updated SeaweedFS to 4.54 with an immutable image pin after its amd64 registry artifact passed the fixed-critical Grype check. Final Compose scan and live storage verification remain open.
- **Sprint 015: Local POC lifecycle.** One command set runs an isolated proof-of-concept stack per client and keeps its evidence across teardown.
  - Bump the Grafana observability image to 13.3.1, pinned by digest and scanned for fixed critical vulnerabilities.
  - Known issue, deferred to Sprint 016: Ollama 0.40.7 and SeaweedFS 4.47 carry fixed critical CVEs; bump to 0.40.16 and 4.54 after a clean Grype scan.
  - `scripts/poc` with `up` (and `up --create-only` with an owner token), `status`, `backup`, `down` (checked teardown: refuses unless the latest restic backup verifies and a scratch restore matches), `admin` and `destroy`. Each stack is Compose project `ai-platform-poc-<stack>` and never touches the developer project.
  - Backups: restic with `check --read-data`, a restore-pending marker so an interrupted restore resumes and never migrates an empty database, and a per-stack lifecycle lock plus a Postgres advisory lock shared with the retention purge.
  - Private receipt signing key and recovery-key validation per stack; saved receipts verify offline after restore.
  - A release manifest per stack names every external image by digest (`scripts/release/build_manifest.py`, with a bounded retry on transient registry errors).
  - `scripts/verify/poc-drill.sh`: the whole journey on a fixture stack (governed deny, backup, down, restore, offline verify, destroy), one PASS or FAIL line per step, never SKIP.
  - Citation generation now requires governed model calls. Policy publication is compare-and-swap.
  - Image patch layer: the UI, Kafka and socat images are built from their digest-pinned bases with `apk upgrade`, until upstream rebuilds those bases. Bounded UI test workers, isolated OpenAPI regeneration tests.
  - **Upgrade notes:** apply migration 0012 (`jobs.deferrals`, an integer, default 0) before starting the updated workers. A job deferred on a held lock goes back to `queued` without using an attempt.
- Showcase rotation revokes only its recorded issued prefix and warns about untouched active keys; lost state causes fresh issuance without revocation. Tenant key listing sets RLS context after operator tenant resolution; fresh app-role slug resolution still requires a migration scope decision. Generic SQL guards, observed policy lock contention and portable M0 Poetry lookup close review findings.
- **Sprint 012: Pillars and boundaries.** Module editions, pillar metadata, version 2 decision records, and explicit single- or multi-tenant deployment shape.
  - **Upgrade notes:**
    - `DEPLOY_SHAPE` defaults to `single_tenant`. If the database has more than one tenant, set `DEPLOY_SHAPE=multi_tenant`; otherwise the API and workers refuse to start.
    - `ENABLED_MODULES` defaults to `all`. Gateway turns off Evidence, Agents, Data and Lineage; Assurance turns off Agents, Data and Lineage; Agents turns off Evidence, Data and Lineage; Data turns off Evidence and Agents; Full turns off no modules.
    - Apply migration 0011 before starting the updated application.
- **Infrastructure baseline.** Valkey Search replaces Redis Stack; optional Apache Kafka and SeaweedFS replace Redpanda and MinIO. Pinned security builds, loopback-only ports, health/preflight controls and explicit old-store backup/restore paths accompany the stack. CI gates complete dependency inventories, hash exports, validated SBOMs, immutable image scans and exact skips. The unchanged OSI gate passes with an exact-artifact NumPy audit, original local font assets and native landing motion. MCP 2.2 preserves governed denial codes and masks private errors. Final local validation: 1719 backend passes, 10 allowed skips, 138 added cases and none removed; 207 UI units and 82 browser tests; all 12 final image scans pass. No new route or schema. Required remote CI remains pending human landing.
- `POST /v1/ingest` answers `202` with a job instead of the ingest result. `POST /v1/agent/query` may answer `202` with an `execution_id`.
- A worker must run for ingestion and agent runs. Use `python -m workers`, the compose `worker` service, or `EMBEDDED_WORKERS=1`.
- `RECEIPT_SIGNING_KEY` is required outside `local` mode. The API and workers must share it.
- In hosted modes, every configured model must have a price, or the process refuses to start.
- The OpenAPI snapshot moved to `docs/api/openapi.json`.

### Security
- Job and run routes show only the knowledge bases the caller may read. Without `audit:read`, a caller sees only its own runs.
- Error responses, job errors, event headers and logs never carry exception text, input text or secrets.

## [0.4.0]

### Added
- **Platform base.** Validated settings, Alembic migrations, `/v1` routes, one error format, JSON logs with request and trace ids, OpenTelemetry tracing, type checks and CI.
- **Identity and tenancy.** API keys and JWT, scopes, tenants, knowledge bases, Postgres row-level security, the `gap_app` app role, and the admin CLI.
- **Gateway.** `enforce()` on every model, tool and knowledge-base call, with principal, boundary, policy, guardrails, rate and budget stages. Versioned tenant policies. A decision record for every call, written fail closed.

### Changed
- The hosted mode is named `public-preview`. An unknown `MODE` stops the process at start.
- Every product route needs a credential, except `/v1/health`.

Earlier work (memory-efficient ingestion, async HTTP, pgvector, hybrid retrieval, caching, the agent, MCP and the first deployment) is described in `planning/history/BUILD_HISTORY.md`.
