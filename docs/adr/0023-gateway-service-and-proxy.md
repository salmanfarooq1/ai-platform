# ADR 0023: One Gateway engine for embedded and standalone deployments

**Status:** Implemented on the Sprint 016 branch. Release acceptance remains open.

## Decision

- Embedded and standalone ASGI front ends share `gateway.authorize()`, `enforce()`, tenant policy, and the decision sink. Standalone loads the gateway route set from the same image as embedded. The worker and schema owner run separately.
- External chat, embeddings and MCP require issuer JWTs whose audience is the configured MCP resource. The deployment's operator audience is distinct. The issuer identity must resolve to an active principal and its registered agent. Decision evidence includes server-derived agent attribution and a canonical action digest.
- Stop and revision checks run immediately before dispatch. Requests admitted before a stop may finish. No executor stores a reusable allow.
- Stateless MCP 2026-07-28 uses the pinned SDK. Legacy Agents SSE is an embedded opt-in. The proxy exposes approved, tenant-permitted tool definitions. It validates peer identity with HTTPS to a vetted IP, checks for definition drift, and uses a separate pre-provisioned credential. Peer listing and execution are separate remote operations.
- External model aliases map to ordered catalog routes. Moving past an open circuit breaker creates a fresh decision for the next candidate. A physical call with an uncertain outcome is never retried by the proxy. Buffered SSE starts after output validation and durable usage settlement.
- Gateway Test keys are random, hashed, valid for five minutes and restricted to the configured tenant agent and chat probe. The browser keeps the key in component memory. The same model executor persists signed receipts for the probe.

## Operations

Apply a default-deny egress policy to the release workload and independently verify it with a controlled allowed destination and a controlled non-allowlisted destination. Run migrations as a separate schema-owner task. Keep the application database role subject to forced RLS. Use a restored pre-upgrade backup for recovery from an incompatible forward migration. The release procedure requires a tested restore and isolation proof.

[Acceptance](../../planning/sprints/016-gateway-service-and-proxy/acceptance.md)
