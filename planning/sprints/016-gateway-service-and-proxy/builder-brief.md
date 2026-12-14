# Sprint 016: Builder brief

## Role and priority

One Builder owns implementation on `sprint/016-gateway-service-and-proxy` after the pre-start gates and owner go-ahead. Use the program's single-builder and independent-review method. Work package order and tight acceptance in this brief take precedence over generic workflow directions in `AGENTS.md` and `CODEX.md`. Preserve the repository's strict product rules.

## Read

`AGENTS.md`, `CODEX.md`, `planning/MAP.md`, `planning/program/conventions.md`, `planning/program/builder-method.md`, `planning/program/branching-and-commits.md`, and this pack in full. Read ADRs 0003, 0005–0007, 0012–0014 and 0035, the registered SDK release and protocol references in the readiness review, plus `docs/design/` before UI work. Read 015's close and image handoff. Treat the historical preparation log as context; the current pack and verified source govern the build.

## Task and tests

Implement in this order. Each package names the MG journey step it moves and the initial change boundary. Use the exact file/test/expected result in the matching section of [test-spec.md](test-spec.md). Where a group spans several concerns, split it into consecutive reviewed changes at the listed boundaries. The Architect pins the exact file list per review against the fresh baseline. Extend the browser harness with a sold Gateway fixture (`gateway,evidence`) for these tests, keeping the existing gateway-only module coverage. Use the service fixture ports approved by the execution environment.

| Package and journey | Task and allowed package boundary | Done and evidence |
|---|---|---|
| WP0. Release input for MG | Finish the 015 image work in Compose/pinned image inputs and related existing verifiers. Verify candidate artifacts before replacing pins. | A0 and live artifact contracts pass. Capture final identities and full scanner output. |
| WP1a. Recognize the caller | Typed identity and operator/execution contracts in `core/identity/`, gateway contracts, API wiring and forward-only registry migration. Land schema and policy/module mappings before downstream operations. | Invalid and mismatched callers never reach a port; route inventory and tenant constraints pass. |
| WP1b. Stop subsequent admission | Build registry mutations, canonical action, decision/stop handling and standalone mount inventory. Use `gateway/`, `evidence/`, API route composition and WP1 test files. | A2 and WP1 tests pass, including the controlled admission/stop race and edition parity. |
| WP2. Govern the model client | Implement OpenAI response subset, per-use virtual routing, bounded SSE and durable usage intent/settlement. Limit changes to model services, relevant ports/adapters, evidence/accounting and new API/test paths. | A3 and WP2 A6 checks pass with a real client, controlled provider and no duplicate charging. |
| WP3a. Govern the MCP client | Add the modern protocol edge, metadata and per-app MCP ownership in `api/mcp/` and app wiring. Keep the modern upstream route distinct from Agents-only legacy. | Metadata, protocol, credential-class, instance isolation and edition tests pass. |
| WP3b. Govern the tool | Implement server and pin administration, exact argument policy and constrained upstream in new port/adapter, registry/migration and gateway/API files. | A4 contract and transport negatives, drift and reapproval are demonstrated with a controlled peer. |
| WP4a. Verify a real decision | Add scoped test credentials, execution, model and usage read APIs using common authority and CSRF. Update OpenAPI and generated types. | WP4 backend tests pass, signed evidence verifies. |
| WP4b. Operate from the console | Deliver scoped routes, pages and browser tests under `ui/`, plus affected design docs. Verify the existing receipt and usage flows after changes. | A5 paths work against the real API on the sold Gateway module set. |
| WP5. Prove the deployment | Implement controlled deployment egress and live verify script. Measure with production-shaped configuration and no real provider spend. Write ADR-0023 and release/operations/config/API contracts. Update map, decisions, report and changelog based on outcomes. | A1, A7, A-sec, all evidence captured, no weakening of gates, tests or current tenant behavior. |

## Commands

Run these from the repository root with the pinned Poetry 2.3.3 and the provisioned UI toolchain. Provision an isolated baseline stack with documented test DSNs first. Confirm paths, installed browser and image identities before running checks. Configure package tests from the actual test-spec lists. Keep logs free of authorized credential values and provider content.

```bash
bash scripts/preflight.sh
bash planning/sprints/016-gateway-service-and-proxy/accept.sh --baseline
bash planning/sprints/016-gateway-service-and-proxy/accept.sh --images
poetry run pytest -q tests/integration/test_gateway_proxy_identity.py
poetry run pytest -q tests/integration/test_gateway_proxy_models.py
poetry run pytest -q tests/integration/test_gateway_proxy_mcp.py tests/contracts/test_mcp_upstream.py
poetry run pytest -q tests/integration/test_gateway_proxy_console.py
npm --prefix ui run test:e2e -- mcp-registry.spec.ts gateway-proxy.spec.ts
bash planning/sprints/016-gateway-service-and-proxy/accept.sh
```

The baseline captures existing tests, tooling and the expected image failure separately. Required final checks return failure for any missing check. If a fixture or tool is unavailable, record the exact setup blocker and finish independent work. The real upgrade/drain and egress scripts operate only on the test deployment they own.

## Done when

The Architect and independent reviewer can reproduce the evidence and verify every A item against the same source. Full CI is still a separate landing gate. Add actual pass/fail/skip deltas and live measurements to `report.md`. Include reviewed owner commit blocks by scope after the evidence.

## Hard rules

No commits, pushes, branch changes, stash or reset by the Builder. No new skips, xfails, weakened assertions, scanner exclusions, ad-hoc dependencies, unreviewed runtime downloads, secret literals or fixture-only product paths. Never route around the evidence sink, RLS, protocol validation or provider budgets. Operate only on owned fixtures and test infrastructure. Update the pack for contract gaps before changing course.

## Output

Update `build-log.md` per package and record findings with exact commands and evidence paths. Report passed, failed and outstanding checks, any accepted design deviation and proposed owner commands.
