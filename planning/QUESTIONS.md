# Questions

Open items that need a human answer. Work continues around them. When one is answered, delete it and record the answer in `DECISIONS.md`.

- **Q1.** The local dev machine is WSL Ubuntu 22.04. The commands in `AGENTS.md` were verified in a Linux cloud container (Python 3.11, Poetry 2.3, Node 22, Docker CLI present but no daemon). Confirm they work the same in WSL, especially Docker Desktop and Ollama.

## Sprint 003
- **Q5.** Public visitors of the hosted UI: should the preview key allow uploads (`kb:write`), or only asking questions? Default taken: query + read only; uploads need a separate key. Built that way, with one addition: the documented preview key also has the `agent` scope, because the UI's Ask page has an agent mode and would 403 without it. Say if the preview should be search-only.

## Sprint 004
- **Q8.** Hosted rollout of migration `0005`: it grants `gap_app` SELECT on `policies` and SELECT, INSERT on `gateway_decisions` only when the role exists (it does on Neon once B9 is done). Until a tenant is given a policy with `set-policy`, the platform default (what scopes grant) applies. Who writes the first real tenant policies?
- **Builder, Sprint 004, B10.** Redis-down behaviour changed deliberately. Before: the rate limiter and the budget check logged a warning and let the request through. Now: search, ingest and agent runs answer 503 `dependency_unavailable` (Sprint 003 QA finding M2, closed in Sprint 004). Opening an MCP session needs Redis too. Confirm this is wanted on the free tier, where Redis may be flaky.
- **Builder, Sprint 004, B11.** Docker image builds are still blocked in this sandbox, so the image was not rebuilt. The runtime stage of `Dockerfile` copies packages one by one, so a `COPY --from=builder /app/gateway gateway/` line was added (without it the image would fail to import `gateway`). Run `docker build .` where Docker Hub is reachable to confirm.

## Builder, Sprint 003
- **B8.** Docker image builds do not work in this sandbox (proxy TLS), so `ui/Dockerfile.ui` (nginx template, key guard script) and the API image start command were checked by unit tests and by reading, not by a real build and run. Run `docker build -f ui/Dockerfile.ui ui` and start it with and without `PREVIEW_API_KEY` where Docker Hub is reachable.

## Builder, Sprint 002
- **B5.** `MODEL_PRICING` has `gemini/gemini-3.5-flash-lite` at `$0 / $0` (free tier) so the config's own model has an entry. What rates apply once the key is on a paid plan?
- **B6.** Docker Hub returned `429 Too Many Requests` for the `python:3.11-slim-bookworm` base image, so `docker build` (A9) could not be completed in the Builder container. See `report.md`. Re-run `docker build -t gap-api .` where Docker Hub is reachable.
- **B7.** The integration and e2e tests use Redis database 0, not 15, because RediSearch can only create the semantic-cache index in database 0. They delete only platform-owned keys (`rl:`, `budget:`, `cache:`, `semcache:`) and refuse to run if database 0 holds any other key.

## Found in the docs pass
- **Q9.** `scripts/labs/lab_6.3_model_routing.py` imports `classify_query_complexity`, which commit `efde99f` removed from `api/services/llm.py` (Decision 7). The lab no longer runs. Keep it as a historical record, or restore a copy of the classifier inside the lab?

## Sprint 005 setup
- **Q11.** This container's network policy blocks `21st.dev` and `threeui.com` (proxy 403). GitHub and npm work. So in this container no component is copied from those sites. The equivalents are built from shadcn/ui (npm) and from three.js, `@react-three/fiber` and `@react-three/drei` (MIT, npm), with sources noted in comments. To use a specific 21st.dev or ThreeUI item, allow those hosts in the environment's network settings, or install the item on your machine with the shadcn CLI and its URL.
- **Q12.** The web edge sign-in limit (10 a minute per client IP) uses the socket address. Behind a hosting proxy that is the proxy's address, so all visitors would share one budget. Which proxy hops can be trusted to set a forwarded address, so a trusted-proxy setting can read it? Until answered, the limit is correct locally and may be too strict when hosted.
- **Q13.** `usage_log` has no principal column, so the console usage summary attributes rows to a principal through the `gateway_decisions` rows with the same request id. Should Sprint 007 add a `principal_id` column to `usage_log`?

- **Q14.** Should the UI get a Storybook component catalogue in a later sprint? It's the common standard for visual review and component docs. It isn't added now, because it brings a large toolchain and `docs/design/COMPONENTS.md` with the Vitest tests covers the need. Sprint 005b.

- **Q15.** `GET /v1/policies` doesn't return the tenant's `blocked_terms`. So when the guardrails block a query, the UI can't show which policy field is behind it. Should the console policy view expose `blocked_terms` (read-only, `audit:read`)? The terms may themselves be sensitive. Sprint 005b.

## Parked: hosting
Deployment is not a concern for now. These wait until it is.
- **Q2.** Superseded by the local-first M0 and the cloud track.
- **Q4.** Superseded by the local-first M0 and the cloud track.
- **Q6.** Superseded by the local-first M0 and the cloud track.
- **B9.** Superseded by the local-first M0 and the cloud track.
- **Q10.** Superseded by the local-first M0 and the cloud track.

## Sprint 006
- **Q16.** Which embedding providers should `EMBED_FALLBACK_MODELS` hold per mode? The setting and the adapter's ordered fallback are built and tested, but the default list is empty in every mode, because no fallback provider has been chosen (and none can be tested without a key). A fallback must emit `EMBEDDING_DIM` (768) wide vectors, or it is refused.
- **Q17.** Hosted rollout of migration `0007`: it adds `documents.embedding_model` and `embedding_dim`, backfills them from `EMBED_MODEL` and `EMBEDDING_DIM`, then sets both `NOT NULL`, in one migration. The old API image inserts chunks without them, so between the migration and the new image an ingest would fail. Run the migration and the deploy together (the Dockerfile start command already does), or split it into add-nullable, deploy, then constrain? Also check that the hosted `EMBED_MODEL` really is the model that made the existing vectors, because the backfill trusts it.
- **Q18.** `ChatModelPort.cost()` moved `litellm.completion_cost(model=..., prompt_tokens=..., completion_tokens=...)` as it was, but that call does not accept token arguments, so it raises and the graph swallows it (cost is best effort). The agent's reported cost is unaffected, because `_combine_usage` prices from `MODEL_PRICING`. Fix it (a behaviour change) or drop the call? Found while writing the chat contract suite.
- **Q20.** `/v1/health` now counts stale vectors with a function that visits every tenant (`count_stale_vectors`), once per call. That is cheap for a few tenants and linear in tenants. Cache the count in Redis for a minute, or leave it until there are many tenants?
- **Builder, Sprint 006, B12.** The `minio/minio` image could not be pulled here (Docker Hub: pull access denied; quay.io: forbidden), so the live MinIO run of the object store contract is "not verified here". The S3 adapter passed the same suite against an in-memory S3 client. Run `scripts/verify/minio.sh` where the image is reachable.
- **Builder, Sprint 006, B13.** The live stale-vector run (`scripts/verify/stale_vectors.py`) restarts the real API process with another `EMBED_MODEL`, but the LLM and embedding providers behind it are the fakes (there are no API keys here). Postgres, Redis, the process restart and the HTTP calls are real.

## Sprint 007
- **Q21.** Retention. `jobs` (with its stored answers), `outbox`, `processed_events` and the raw files in the object store have no purge, and `gateway_decisions` still has none (Q7). What are the retention periods, and may a job result (the answer text) outlive the request at all? Sprint 008 owns retention; the new tables are listed here so they are not forgotten.
- **Q22.** Closed in 019: add `POST /v1/agent/runs/{execution_id}/stop`; allow the run's own principal with `agent` scope or an `admin` principal.
- **Q23.** Hosting the worker. Render's free tier has no free background worker, so the hosted preview needs `EMBEDDED_WORKERS=1` and `EMBEDDED_RELAY=true` in the API process, or a paid worker service. Parked with the other hosting items. Also: the migration `0008` owner policy and the SECURITY DEFINER functions were tested with a non-superuser owner locally, not on Neon.
- **Q24.** Polling writes decisions. Every route goes through `enforce()`, so the Library polling `GET /v1/jobs` every 2 seconds while a job is active, and an Ask in Agent mode polling a run, each add a `kb.read` decision row and an outbox row per poll. Accept that (it is the audit rule), exempt job reads from the record, or have the UI poll less? Not changed: the brief says all three job routes are gated by `enforce()`.
- **Q25.** Blueprint additions to confirm. (1) `jobs` has extra columns beyond the blueprint list: `resource`, `result`, `error_detail`, `cancel_requested`, `started_at`, `finished_at` (the run answer, its error text for the runtime port, and stop). (2) `outbox` has `event_id` (unique with the tenant) for an idempotent producer. (3) `GET /v1/agent/runs` (a list) was added because the UI section needs it. (4) `AgentRun.result` is typed `AgentResponse`; the blueprint calls it `AgentQueryResponse`, which is an alias in code. (5) `JobAccepted.status` is the job's status (it is `queued` for a new job, and may be later for an idempotent repeat). (6) A job for ingest has `resource` `<kb>/<document id>`.


## Sprint 008
- **Q26.** Confirm the placeholders: 90 days of decision retention, 10 USD as the platform daily cost cap, and a 0.02 eval tolerance. Q7 is closed by the 90-day default; the numbers still need an owner.
- **Q27.** Retention of the other tables from Q21 (`jobs` and their stored answers, `outbox`, `processed_events`, raw files) is not done. Sprint 008 purges `gateway_decisions` only.
- **Q28.** Receipts for decisions recorded before migration `0009` (and for a deny whose chain step failed) are refused with 409 `receipt_unavailable`. Accept, or back-fill a chain for old rows (that would sign history the platform did not hash at the time)?
- **Q29.** Closed in 017: use one public RFC 3161 TSA or Rekor anchor, on by default for client installs.
- **Q30.** Blueprint additions to confirm: `eval_history` and `retention_is_default` and `grafana_url` in `GET /v1/trust/summary`; 409 `receipt_unavailable` and `chain_mismatch`; `chain_heads` table; `WORKER_METRICS_PORT`; `DAILY_COST_CAP_USD`; `deepeval` moved into the `dev` dependency group; `opentelemetry-exporter-prometheus` added.
- **Q31.** Closed in 017: use a dated revocation list; reject receipts signed at or after the key's `revoked_at` time and keep earlier receipts valid.
- **Q32.** Confirm the two embedding prices added to `MODEL_PRICING` (gemini embedding 0.0 as free tier, Azure text-embedding-3-small 0.02 per million), which a hosted mode now needs to start.

## Sprint 009
- **Q33.** Which OpenShell release is pinned, and who bumps it? It is 0.1.2 (SDK wheel, Debian package and runtime archives, all with SHA-256 in `docs/runbooks/openshell.md`). The project ships a stable release about weekly and supports the latest and the previous minor line, so the pin needs an owner. Also: the live check used a gateway from the 0.1.2 Debian package with the Docker driver, not the project's Helm chart or Podman.
- **Q34.** The agent in the sandbox (`sandbox_agent/entry.py`) is a retrieve-then-answer program, not the LangGraph agent: no verifier loop, no multi-step reasoning, and the confidence is the model's own closing line. Should the LangGraph agent be packaged into a sandbox image (it needs the tool code in the image, which the sandbox is meant to keep small), or is the thin agent the intended shape?
- **Q35.** Retention of `sandbox_events` and `run_tokens` (both append-only for the app role, no purge). Same family as Q27. Revoked and expired tokens carry only a hash and a boundary.
- **Q36.** The requirement text says "in-process stays the default". Since Sprint 007 the default is `queued`. The builder kept `queued` and made `openshell` opt-in. Confirm.
- **Q37.** OpenShell 0.1.2 logs no event when Landlock refuses a file read, so a `file_denied` row exists only for the check probe (from the probe's report, marked `source: agent_check`). A real agent run that tries a forbidden read leaves no event. Accept, or look for another signal (an audit hook, or a seccomp notification) before relying on file events as evidence?
- **Q38.** Hosting. A worker that runs sandboxes needs Docker (or Podman, or a Kubernetes cluster) and the OpenShell gateway on its host, and the API must be reachable from the sandbox. The Render free tier cannot do that. Parked with Q23 and the other hosting items.
- **Q39.** Blueprint additions to confirm: `tool_arguments` in the policy document (JSON Schema 2020-12, 8 KiB, no external references); the `run_token_scope` reason; `/v1/sandbox/runs/{execution_id}/tools/{name}` and `/model`; `sandbox_events` and `timeline` on `GET /v1/agent/runs/{execution_id}` (the decisions in the timeline are the run's own, and for a caller without `audit:read` only its own principal's); a unique `(id, tenant_id)` on `principals` so a run token's foreign key cannot cross tenants; `sandbox_agent/` as a top-level package; `jsonschema` as a direct dependency.
- **Q40.** The cost shown in a sandboxed answer is the figure the agent reported (the sandbox is not trusted for it). The usage booked against the tenant is what the gateway measured on each model call. They should agree for an honest agent. Show the measured cost instead, by summing the run's model calls at the gateway?
- **Builder, Sprint 009, B14.** The container could not pull the `ghcr.io` blobs for OpenShell's supervisor and runtime images (the blob host was forbidden), and Docker Hub rate limited the Python base image. The live check therefore used images rebuilt locally from the checksum-checked release archives, on a base that was already present, and a local workload image (`docs/runbooks/openshell.md`, "Images"). Re-run `scripts/verify/openshell.sh` on a host that can pull the project's own images before relying on the result.


## Sprint 010
- **Q41.** No code in the platform consumes from Kafka yet. `KafkaEventBus.consume` and the dedupe are built and tested, but the first real consumer (and which process runs it: `python -m workers` or a separate one) is not decided. Which consumer comes first?
- **Q42.** Replaced in 011: Apache Kafka is the optional broker; Redpanda is removed.
- **Q43.** The `*` wildcard of `consume` covers the three platform event types and any type named in another `consume` call, because Kafka needs the topic list when the consumer starts. A pattern subscription would also pick up new types. Accept the list, or add a pattern with the `.dlq` topics excluded?
- **Q44.** A consumer that restarts during its retries starts counting attempts again, so a poison message can be tried more than `KAFKA_MAX_ATTEMPTS` times in total. The count is not stored. Accept, or store attempts in Postgres?
- **Q45.** Kafka topic retention and the size of `outbox` rows already sent (Q27) are separate. The topic job creates topics with the broker's default retention. What retention should the topics have?
- **Q46.** Blueprint additions to confirm: `KAFKA_SECURITY_PROTOCOL`, `KAFKA_MAX_ATTEMPTS`, `KAFKA_RETRY_BACKOFF_SECONDS` (the blueprint names only bootstrap, client id, group id and SASL), the `x-*` dead-letter headers, and that a non-CloudEvent record goes to the dead-letter topic at once.
- **Builder, Sprint 010, B15.** `docker.redpanda.com` was forbidden for the Docker daemon here, but `redpandadata/redpanda:v24.2.7` on Docker Hub pulled, so the live run was done (`evidence/kafka-live.txt`). Not verified: SASL or TLS against a secured broker, several brokers, several consumers in one group, and a broker restart during a run.
- **Builder, Sprint 010, B16.** Adding `aiokafka` ran `poetry lock`. The lock file was out of date with `pyproject.toml`: it also gained `opentelemetry-exporter-prometheus` and `prometheus-client`, which `pyproject.toml` already listed. No other package changed version.

## Sprint 011 build blockers
- **S011-runtime (resolved for testing).** Docker became reachable outside the sandbox. Existing unrelated services occupy 5432 and 8000; the sprint uses a separate compose project on 15432/16379 and a browser-runtime container. No unrelated service was stopped and no skips were added. The default-port preflight still needs a free host or a documented port-conflict result.
- **S011-template.** The blueprint asks for `planning/sprints/_template/threat-model.md`, but the owner's scope forbids touching any other sprint folder. That item remains untouched; the PR template is updated.
- **S011-export.** Poetry export plugin 1.10.1 has no `--with-hashes` option. Hashes are enabled by default; the script uses the supported command and validates hashes on every requirement.
- **S011-licence.** NumPy 2.4.2 declares `BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0`. CC0-1.0 is outside the OSI-only contract. No non-OSI exception was added. Decide whether the policy can explicitly permit public-domain dedications, or select a dependency strategy that meets it. Evidence is in Sprint 011's `licence-gate.txt`.
- **S011-scanners (download resolved).** The checksum-verified scanner binaries now download. Full-history gitleaks is clean after triaging six exact false positives; the two earlier reviewed entries remain. Image scans are being captured separately.

- **S011-baseline.** The pre-change branch collected 1591 backend cases (878 passed, 3 failed, 710 service-related skips), versus the pack's historical 1578 total (1568 passed + 10 skips). The baseline differs by 13 cases before Sprint 011 changes. Report actual collection and test deltas; do not remove tests to match the historical snapshot.

- **S011-mcp.** MCP 2.2.0 changes unexpected tool-error handling: the existing governed MCP denial test receives `Error executing tool search_documents` instead of `kb_not_allowed`. The decision is still denied, but the public reason contract changes. Restored and froze the pre-sprint MCP 2.0.0/mcp-types 2.0.0 rather than weakening the test or editing MCP product code outside the infrastructure contract. Architect decision: authorize a narrow compatibility change for expected gateway denials, or revise the SDK pin. Failure evidence is `mcp-2.2-regression.txt` and its JUnit file from the candidate run; a final integration run uses the restored pin.
- **S011-npm-licence.** Production dependencies include `caniuse-lite` 1.0.30001814 (CC-BY-4.0, through Geist/Next) and GSAP 3.15.0 (custom standard licence). Neither passes the OSI-only allowlist. The latter is a direct UI dependency, so replacing it would exceed the no-UI-change scope. The checker guesses MIT for Geist; its actual bundled licence is OFL-1.1, an OSI-approved licence, now recorded as a version-bound reviewed exception. No exception approves CC-BY or GSAP's custom terms.
- **S011-part-order.** Part a must be fully green before part b, while the stop-item rule says to finish unaffected work. Licence and MCP-pin blockers prevent a truthful part-a sign-off. Part b stays untouched pending a contract decision; no default option or elapsed wait is treated as approval.

- **S011-image-critical.** The rebuilt application passes Grype's fixed-critical gate. The pinned Grafana 13.2.2 image fails it, including OpenSSL CVE-2026-63073/CVE-2026-75803 and Go GO-2026-6612. No finding is accepted or ignored. Captured results are in Sprint 011 `evidence/image-scan.txt`; A6 and part-a sign-off remain blocked. The Go project records GO-2026-6612 at https://pkg.go.dev/vuln/GO-2026-6612.
- **S011-image-results.** The application and Redis pass the fixed-critical scan. pgvector and Prometheus also fail, alongside Grafana: the former includes fixed-critical Debian packages, the latter includes GO-2026-6612. Preserve the verified image pins and failure evidence for review; no unreviewed replacement digest or advisory exemption is invented.
- **S011-final-scan-status.** Redpanda also rejects fixable critical findings. Completed individual scans cover all images except Ollama; its scan and the corrected full-run attempt were interrupted by the session transition. `evidence/image-scan-summary.txt` distinguishes completed failures from unverified work. A6 remains blocked under the advisory stop rule; no full gate pass is claimed.

## Sprint 011 corrective dispositions
- **H1, M1–M3:** implemented regression-backed corrections; UI changes run the supply-chain job, missing scope fails closed, npm identities match the installed production tree, references are parsed, and failed checks do not suppress independent evidence or upload. See `rework-focused.txt`.
- **S011-mcp resolved:** the selected pack amendment permits the bounded SDK compatibility boundary. MCP and mcp-types are 2.2.0; exact wheel MIT evidence and original denial/concurrent-reply cases pass. Full final tier passes: 831 integration/e2e cases with the original 10 skips; unit tier passes 817. No route/schema changes.
- **S011-template resolved in pack:** the reusable template remains inside Sprint 011; shared-folder promotion is outside scope. No other sprint folder is modified.
- **S011-licence remains open:** exact artifact evidence and the bounded UI migration proposal are in `licence-remediation.md`. No CC0, CC-BY or custom-GSAP exemption is approved or implemented. The owner must select compliant artifact work or an explicit policy change for NumPy.
- **S011-certifi security update:** fresh scan data rejects certifi 2026.6.17 for critical GHSA-6q48-6c7w-9gw2. Verified and selected 2026.10.19 with the security-age exception, exact wheel hash and MPL-2.0 evidence. Only certifi changed in that lock operation; the rebuilt application passes the unchanged critical gate. Its exact MPL metadata correction was moved to the verified new version. Historical application-pass statements above describe the older advisory snapshot.
- **S011-final image coverage:** all seven final images have completed individual scan results. Application and Redis pass; Grafana, Ollama, pgvector, Prometheus and Redpanda fail. The full independent wrapper returned 1. The host Ollama timeout is preserved and superseded by the completed same-input Docker-local scan (exit 2); see `evidence/rework-final-image-results.txt`. No advisory ignore or unverified replacement is accepted.
- **S011-rework verification complete:** four control corrections and the bounded MCP compatibility path pass. Full final backend result is 1648 passed and the exact original 10 skips; no baseline case was removed. Licence and image blockers above still prevent part-a sign-off and part b. See the final Sprint 011 report for concrete proposals and evidence.
- **S011-Prometheus resolved:** newly published 3.15.1 is pinned by verified digest after its exact Apache notices, maintainer security changelog, clean scan, current-config validation and isolated old-WAL replay/query pass. Thirty-six existing profile/control tests and Compose validation pass. This supersedes the earlier five-image snapshot: four images remain blocked (Grafana, Ollama, pgvector and Redpanda). Latest Ollama source still declares affected modules; no clean replacement is assumed.

## Sprint 011 autonomous continuation dispositions

These supersede the historical open states above; final sprint acceptance remains gated by the current report.
- **S011-licence resolved:** exact-wheel compiler/member/symbol audit and installed-content guard support the bounded NumPy metadata correction; original notices remain. Local Geist assets and native landing motion remove the non-OSI UI closure. The unchanged full OSI gate passes and the non-OSI fixture fails. No policy waiver.
- **S011-part-order resolved:** the Architect's written scope/sequence disposition permits compatible part-b replacements before the temporary part-a failures close. Every final acceptance gate remains mandatory; Sprint 012 implementation still waits for final evidence.
- **S011-image component remediation:** compatible pgvector, Valkey, Prometheus and slim Grafana artifacts plus pinned Kafka/SeaweedFS/Ollama security builds pass their individual unchanged fixed-critical scans. Actual Compose runtime/init services select the recipes. The common final image path now passes all 12 immutable artifacts; captured runtime-content bindings match the live-tested artifacts. Do not relabel old failures or claim whole-sprint sign-off before the remaining full tiers pass.
- **S011-stack verified:** 34 Valkey cases, 21 Kafka cases, 10 SeaweedFS object cases and signed-URL key/expiry denial checks pass. The actual default-only Postgres/Valkey/worker set boots healthy on fresh isolated volumes without Kafka or models. Operator-controlled old-store transitions are documented; no customer data was migrated here.
- **S011-final records:** exact lock/exports, validated dependency SBOMs, full-history secret scan and generated-doc/link checks pass. Final backend passes 884 unit and 835 integration/e2e cases, exactly 10 allowed skips. Browser acceptance remains open; shared-cache interference and later slow requests are retained as failed validation evidence, not waived tests.

## Sprint 013 readiness dispositions
- **S013-provider-attempts:** the current embeddings adapter performs fallback attempts internally, while synthesis/agent retries reuse an earlier model decision. The public health probe invokes embeddings without a tenant decision, and worker ingestion passes embeddings into its pipeline without per-batch model enforcement. These are existing strict-rule-4 gaps; startup model validation cannot close them. The Architect selects mandatory per-attempt gateway enforcement and immutable catalog identity binding in 013, with SDK-internal retries disabled and retries/fallbacks orchestrated above adapters. No hosted/region feature is accepted until denied attempts, changed identities and worker batches are proved governed. The unrelated 011 stack and 012 evidence-boundary work may continue; neither review claims these paths compliant.
- **S013-health:** select metadata-only provider/model readiness with no inference on public health routes. Do not invent an unauthenticated service principal or spend on a health probe. Preserve the response contract and test that both public health paths make zero inference calls.
- **S013-secret-references:** there is no current SecretStore port. The 013 pack must define a narrow typed env/file reference resolver before using it, with no plaintext/request credentials or secret-valued logs. A remote secret service is not an implicit dependency.
- **S013-verifier:** the current agent verifier shares the hosted-capable chat adapter. The selected local-only guard/judge rule requires a separate local verifier identity and no hosted fallback, with actual-attempt enforcement like synthesis.

- **S011-clock environment:** read-only sampling in the isolated PostgreSQL store proves repeated backward wall-clock steps on this shared WSL host (`evidence/architect-database-clock*.jsonl` in Sprint 011). Synthetic Hyper-V and ACPI clock-source experiments and a brief guest-timesync pause did not establish a fix. Original `tsc` and active time synchronization were restored; no WSL/Docker restart or persistent setting change was used. The full backend tier subsequently passes unchanged. Chain position remains the causal ordinal; chronological displays and helpers that sort wall time can reorder around a correction. Do not claim that acquiring the chain lock makes the wall clock monotonic. Investigate this existing assumption during evidence-core review after the pure-move checkpoint; preserve signed historical timestamps.
- **S011-round2-PSF.** Closed 2026-10-24 (Architect, under owner decision D2). `typing-extensions==4.15.0` is also PSF-2.0. PSF-2.0 now passes only through an exact name and version line in `licence-exceptions.txt`; the two lines are `aiohappyeyeballs==2.6.1` and `typing-extensions==4.15.0`. Any other PSF-2.0 package still fails.

## Sprint 014 WP2 bounded run
- Answered 2026-11-16: Private git-ignored `.showcase/keys.env` is designed and allowed; keys remain banned from logs, output, evidence and tracked files.
- Answered 2026-11-16: `clean_redis` is acceptable when nothing else runs on shared Valkey; the Architect runs the integration suite alone.

## Sprint 014 review: fresh app-role tenant resolution

The requested list_keys regression on a fresh gap_app connection fails because tenants itself has RLS (0002): _tenant_id cannot resolve the slug before a tenant UUID is set. Setting _as_tenant before reading keys fixes owner-role reads but cannot bootstrap a tenant slug under gap_app. A general operator tenant-ID lookup through a narrow SECURITY DEFINER function needs a forward-only migration, which Sprint 014 requirements list out of scope. Scope decision requested; do not weaken RLS or initialize the test with prior tenant context. Evidence: sprints/014-reference-company/evidence/review-six-integration.txt (8 passed, 2 failed). Other five findings and checks proceed.

**Resolved (Architect, 2026-11-16):** no migration. `core/identity/admin.py` runs as the owner role by contract, so the app-role premise was wrong. The test now proves `list_keys` sets its own tenant context on a fresh owner connection. RLS unchanged.

## Sprint 015: resolved lifecycle inputs
- **S015-backup-age resolved:** use an overridable 86400-second default and compare live counts and chain heads before teardown.
- **S015-ownership resolved:** isolated per-stack Compose projects and marker-listed, label-checked volumes protect developer data.

## Sprint 015 WP0: manual real-provider eval
- `scripts/eval/run_real.py` previously invoked the legacy generation path without a governed caller. The offline eval gate now uses a governed fake caller. The manual real-provider run needs a real authenticated context, decision sink and model catalog before it can run; it currently fails closed at the required suite arguments. Its verification would spend money, so it remains outside WP0 pending an authorized design and funded run.

## Sprint 015 WP4 fix4: pending verification
- The live POC integration fixtures create and remove Docker resources, contrary to this round's read-only Docker restriction. The Architect must run the held-lock race and full live suite, plus the M0 journey and drill.
- The image gate needs verified, patched images. The Python candidate registry scan timed out with a read-only Grype cache; no fixed restic release was confirmed. The existing exception policy forbids exceptions for default-profile images. The Architect must verify candidate digests and scan final artifacts before changing pins or approving any exception. See `sprints/015-local-poc-lifecycle/evidence/wp4-fix4-images.txt`.

## Sprint 015 WP4 fix6
- Resolved by Architect decision.

## Sprint 015 WP4 fix7: image verification, DEFERRED to Sprint 016 (owner, 2026-11-19)
- Grafana is resolved (13.3.1, digest-pinned, Grype clean). Ollama and SeaweedFS below move to Sprint 016 as its first work item; the gate is unchanged and no exception was added.
- **Ollama:** CVE-2026-78663 / GO-2026-6612 affects `golang.org/x/net` and Go stdlib; CVE-2026-39834 and CVE-2026-39831 affect `golang.org/x/crypto`. Upstream 0.40.16 declares newer dependencies, but its image pull stalled, so its binary and final image scan are unverified. Retry the pull and Grype scan before pinning, or investigate an approved rebuild if the upstream artifact remains unavailable; do not add an exception.
- **SeaweedFS:** The refreshed full gate also fails on the existing 4.47 image, including CVE-2026-111497 / GO-2026-6888 in Brotli and GO-2026-6612 in Go. Review all fixed-critical findings in the scan report and verify an upstream replacement or an approved rebuild; no exception was added.

## Sprint 016 pre-start

- **Reference performance:** ratify the proposed host and decision/HTTP thresholds in [the readiness review](sprints/016-gateway-service-and-proxy/pre-start-review.md) after the clean baseline. Measure before considering a chain change.
- **Upstream OAuth:** the draft supports a separately provisioned, resource-bound server credential through the existing secret boundary. Confirm whether a first client requires interactive per-user grants in 016. If yes, review the callback, issuer validation, token storage and rotation contract before any implementation of that flow.
- **Sprint 016 release infrastructure:** The Cloud runner has a 2-vCPU quota, 8 GiB memory and less than 250 MiB of overlay storage free. Rootless Docker uses VFS and failed while unpacking the pinned PostgreSQL image. Final Compose image acceptance needs enough storage for all effective artifacts and the live Ollama models. Deployed egress verification also needs an isolated NetworkPolicy-capable environment with controlled TLS destinations.
