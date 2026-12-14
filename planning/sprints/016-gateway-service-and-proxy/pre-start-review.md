# Sprint 016: Pre-start review

Status: architecture draft for owner review. Reviewed source snapshot: `main` at `e2e24145c60f627f2aa72492dfd2bdcca975ed17`. Sprint 015's recorded close passed 24 of 25 checks. Its image failure was carried to 016 by owner decision. That historical result is neither a fresh baseline nor a waiver.

## Findings and resolutions in this draft

| Finding | Plan |
|---|---|
| 012 attributes local MCP and local tools to Agents. The sold Gateway edition includes Evidence, while the Gateway CI profile omits it. | Keep local MCP attribution and add Gateway-owned proxy actions. Prove both profiles with the same mandatory decision sink. |
| JWT projects only a principal today; the middleware also admits credentials made for other surfaces. | Retain typed, verified facts and enforce class/audience/binding for the new routes. Unknown tenant stays generic 401 without a tenant row. |
| `api/mcp/` shares server dependencies across app lifespans. | Make both modern and retained legacy MCP app-owned. Reverse-lifespan and two-app tests must observe different adapters. |
| `ModelCaller.chat()` uses a single alias today. `api/services/usage.py` is best effort. | Extend governed routing where needed and account by physical attempt using durable state. Reuse the existing model, policy and evidence seams. |
| Header policy checks settle only the preflight. A remotely reusable allow would cross the execution boundary. | Bind final parsed action and revisions inside the platform proxy. Keep authorization internal and execute within the same call path. |
| Scope and navigation for five pages, legacy admission and operator receipt access were open. | Explicit route/scope matrix, conditional nav/palette, dedicated test credential and edition verification. |
| The draft assumed both SDK transport behavior and OAuth responsibilities. | Check actual release sources. Accept the modern version only at the Gateway edge, support preprovisioned upstream credentials, and log the interactive upstream OAuth scope question. |

## Primary references checked

- [MCP 2026-07-28 Streamable HTTP](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/2026-07-28/docs/specification/2026-07-28/basic/transports/streamable-http.mdx). Host/origin rules and the applicable request mirrors are explicit. Required missing or mismatching mirrors yield HTTP 400 / JSON-RPC -32020.
- [MCP authorization](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/2026-07-28/docs/specification/2026-07-28/basic/authorization/index.mdx). RFC 9728 discovery, resource/audience binding and client-side RFC 9207 validation are separate responsibilities.
- [Python SDK v2.2.0 deployment](https://github.com/modelcontextprotocol/python-sdk/blob/v2.2.0/docs/run/deploy.md). Modern transport is sessionless. `stateless_http` controls the legacy leg. Configure Host/Origin protection explicitly. Run the exact locked client/server pair before claiming interop.

## Performance proposal

On a dedicated Linux reference host with 4 vCPU and 16 GiB RAM, run the API, Postgres and Valkey locally with a bounded controlled peer, production evidence enabled and documented worker/pool sizes. Suggested floor: at 32 concurrent callers, the single-tenant chain produces at least 200 recorded decisions/s with p95 added decision latency at most 50 ms. On each external HTTP execution route, target at least 100 completed requests/s and p95 added overhead at most 120 ms relative to the equivalent peer, with zero unexplained failures or dropped decisions in the measured window. Publish ingress/peer time, p99 and actual host/image configuration. These are draft engineering targets, pending reference-host baseline and owner ratification, and are separate from user-visible model response time.

If chain contention is the cause of a miss after measuring pool, connection and policy overhead, compare batched linking and per-tenant sharding in a separate ADR before release. Prefer preserving one verifiable chain if measured requirements can be met. Every candidate still commits evidence before dispatch. A failed benchmark remains a release blocker until the measured problem is fixed against the ratified floor.

## Before first implementation

- [ ] Reconcile the intended worktree with current main and any accepted local changes. Confirm the migration head, action map, client support, tool versions and exact builder file lists.
- [ ] Measure the baseline in the target environment, capture image identities and finish WP0 with the unchanged scanner. The remote repository snapshot reports legacy pins, so this draft cannot certify candidate artifacts.
- [ ] Ratify the performance floor/reference host and the supported upstream credential scope recorded in the question log. Define secure runtime settings and fixture ceilings before code.
- [ ] Run the independent second review and record specific resolutions. Obtain the sprint go-ahead per the program method before Builder implementation.
