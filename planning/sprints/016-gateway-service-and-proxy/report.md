# Sprint 016 implementation report

**Release status: open.** Cloud branch `sprint/016-gateway-service-and-proxy` starts at `e2e24145c60f627f2aa72492dfd2bdcca975ed17`.

| Work | Result |
|---|---|
| WP0 | SeaweedFS 4.54 passed the fixed-critical scan of its immutable amd64 registry manifest. The running and initializer images use the same index pin. The exact image binary passed ten S3 contracts and SigV4 checks on loopback. Ollama 0.40.16 and the complete Compose image inventory still require the final image gate. |
| WP1 | Standalone and embedded share the decision authority. The tenant registry uses forced RLS, revisioned stop and transactional outbox events. External execution verifies the issuer and resource audience and checks the active binding immediately before dispatch. |
| WP2 | OpenAI-compatible chat, buffered SSE and embeddings use the existing model caller with per-attempt evidence. Provider usage is attributed to the agent’s cost centre. Daily admission reads exact settled totals from PostgreSQL alongside existing internal counters. The worker reconciles stale intents as unknown. |
| WP3 | MCP 2026-07-28 runs stateless with authenticated metadata, exact mirrors and tenant-reviewed tool definitions. The outbound adapter uses pinned IPs, hostname-verified TLS and separately provisioned credentials. Legacy Agents SSE is an embedded opt-in. |
| WP4 | The console provides agent stop and resume, versioned tool approvals, client setup, route health, cost centres and a short-lived Gateway Test credential. The probe and external model routes share the actual executor and decision sink. |
| WP5 | Shipped smoke, recovery, egress and load commands. Added an egress NetworkPolicy renderer for a compatible Kubernetes deployment. Native PostgreSQL recovery and the Chromium operator journeys have passed. |

## Evidence

- [Backend unit suite](evidence/cloud-final-unit.txt) recorded 1,663 passes and zero skips. The initial baseline was 1,635 passes with four environment-dependent failures. The [static checks](evidence/cloud-resumed-static.txt) passed Ruff, mypy, import contracts, migration DDL, generated docs, image pins and eval.
- [Post-review regressions](evidence/cloud-reviewed-feature.txt) passed 62 checks with zero skips, including model and MCP clients, tenant boundaries, policy writer concurrency, exact budget accounting, breaker cleanup, TLS hostname verification, database recovery and graceful drain.
- [Dependency licence gate](evidence/cloud-licences.txt) passed under CPython 3.11.18 with 129 Python packages and 236 npm packages.
- [Edition smoke tests](evidence/cloud-edition-smoke.txt) passed for Gateway, Assurance, Agents, Data and Full configurations.
- [Targeted integration](evidence/cloud-targeted-integration.txt) passed 387 cases and exposed an outdated expected table inventory; the corrected [migration suite](evidence/cloud-migrations-fixed.txt) passed all nine cases. This run excluded the Docker-dependent PoC directory and RefCo lifecycle test.
- [End-to-end and contract tests](evidence/cloud-targeted-e2e-contracts.txt) passed 586 cases. Ten live object-store cases were skipped without an endpoint in that run; the separate SeaweedFS live run below passed those cases.
- [Gateway browser tests](evidence/cloud-reviewed-browser.txt) passed three operator journeys. [UI unit tests](evidence/cloud-ui-unit.txt) passed 224 cases across 32 files. Typecheck, lint, production build, tokens, chunk and copy checks passed.
- [SeaweedFS fixed-critical report](evidence/seaweedfs-amd64-candidate.cdx.json) records the immutable amd64 scan. [SeaweedFS live results](evidence/cloud-seaweedfs-live.txt) record ten passes, successful signed uploads and downloads, and HTTP 403 for modified and expired signed requests.
- [Decision-chain benchmark](evidence/cloud-decision-chain.txt) recorded 41,000 decisions. At concurrency 32, the measured result was 302.93 decisions per second and 87.723 ms p95 on a Cloud runner with a 2-vCPU quota and 8 GiB RAM. The proposed reference-host threshold remains open.

The full integration and end-to-end rerun reached 57% with no failures before the Cloud filesystem filled. Subsequent fixture setup errors were caused by the storage failure. The Docker-dependent portion remains unverified.

## Release gates

- **A0.** The managed VFS daemon ran out of space unpacking the pinned PostgreSQL image. The candidate Ollama amd64 image alone has 3,397,600,037 compressed layer bytes. The unchanged scanner also failed while unpacking the API image. The Cloud workspace has less than 250 MiB overlay space. [PostgreSQL pull failure](evidence/postgres-layer-failure.txt) · [Docker gate attempt](evidence/cloud-docker-image-attempt.txt)
- **A4 and A-sec.** The deployed egress proof requires a NetworkPolicy-capable deployment and two controlled, healthy TLS endpoints. The Cloud test fixtures cover application controls and protocol behavior.
- **A7.** Reference-host load measurements and owner ratification of the proposed decision and HTTP floors remain outstanding. The isolated database restore and ASGI drain tests verify their respective local paths.

## Final Terra 6.1 review

- Removed the gap between SQL settlement and Redis bookkeeping. Model admission reads the durable token and spend totals, preserving fixed decimal precision across repeated small charges.
- Released half-open breaker trials after a refusal or cancellation and retained the existing provider failure behavior.
- Governed MCP discovery and ping with the same scope and delegation checks as catalog access. Model status now opens to audit readers in the API, sidebar, palette and direct routes.

## Proposed commit groups

- `feat(gateway): govern external model and MCP calls` for the protocol fronts, storage, identity, execution, evidence and backend tests.
- `feat(ui): add Gateway operator workflows` for the console, generated client types and browser tests.
- `chore(ops): verify Gateway deployment and recovery` for the image pin, deployment controls, release tooling and sprint evidence.

Only the owner can approve the exact commit command. The Cloud worktree remains uncommitted.
