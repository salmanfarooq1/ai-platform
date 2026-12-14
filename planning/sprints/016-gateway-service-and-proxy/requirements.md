# Sprint 016: Gateway service and proxy. Requirements

Gateway pillar, M1 protocol front. First MG journey step: an external model client and an MCP client call through the same policy and evidence boundary. Depends on the accepted 012 module boundaries and 013 governed model path. Close the image gate carried from 015 before proxy implementation.

## Scope

1. **One decision authority.** Add an internal AuthZEN-shaped `authorize()` facade over `enforce()`. Embedded calls and the standalone ASGI gateway use the same enforcement and evidence sink. Mount an explicit route set for each deployment. Prove that an authenticated denied call makes no downstream request.
2. **External caller identity and stop.** Verify issuer, audience, expiry and subject and bind the confirmed tenant principal to a registered agent. Require agent id, run id, trace context and a purpose code for execution. Tenant admins register, list and stop agents. Keep the registry available in the Gateway edition. Record valid-principal denials, including missing context, unregistered or stopped agents. An invalid credential receives a generic 401.
3. **Protocol clients.** Ship bounded OpenAI-style chat (JSON and buffered SSE) and embeddings through the 013 ModelCaller. Ship stateless MCP 2026-07-28 with protected-resource discovery, metadata/body agreement and an explicit client support matrix. Retain deprecated local HTTP+SSE only when explicitly enabled alongside the Agents module. Isolate MCP state by application.
4. **Governed MCP upstream tools.** Tenant admins register a deployment-approved endpoint and approve a tool definition revision and input schema. A separately provisioned upstream credential comes from a deployment secret reference, scoped to one server. Control API egress independently, enforce argument policy on the exact forwarded call, and block changed definitions until reapproval. Publish only pinned tool metadata allowed for that caller.
5. **Operator journey.** Deliver Agents, MCP registry, Gateway Test, Connect clients, Models and providers, and usage by cost centre. Use a short-lived test-only key for a real, governed test request. Show stages and outcome from the signed record. Show incomplete cost accounting explicitly. Provide copyable setup for verified clients, with an issuer-supplied credential for external requests.
6. **Operational proof.** Before feature work, verify and digest-pin the final Ollama and SeaweedFS artifacts and pass the unchanged image gate. Measure chain and HTTP overhead with Postgres and Valkey, publish the test shape and prove both deployment modes, denial behavior, and edition isolation. Document configuration, startup validation, draining, upgrades and rollback.

## Out of scope

- AuthZEN 1.0 HTTP, purpose-based policy and replay (018). Output guardrail expansion, approval workflow, elicitation and incremental stream scanning (019).
- OIDC sign-in, delegation and run identity (020). External clients already use the configured issuer. A preprovisioned upstream credential is supported here. An interactive per-user upstream OAuth grant flow requires its own reviewed persistence, callback and issuer-validation contract.
- Sidecar deployment, a third-party authorization data plane, signed Agent Cards, and private signed-manifest registry (later). The admin-approved tool definition digest is a local approval record.
- Chat tools/function calling, realtime audio, files, batch jobs, arbitrary provider options, arbitrary upstream MCP methods and automatic protocol downgrade. Document the supported subset.
- Global cancellation of already-dispatched calls and cross-vendor billing reconciliation. The registry stop closes subsequent admissions. The console marks unconfirmed costs.

## Nav placement

Governance > Agents and MCP registry. Gateway > Test, Connect clients, Models and providers. Usage adds a cost centre breakdown. Navigation, palette and direct routes use the same server-provided capability and scope rules.

## Questions this sprint closes

- Carry-forward from 015: final Ollama and SeaweedFS image verification.
- Agent id is a server-issued UUID bound to one registered tenant principal in v1. Only tenant admins manage the stop flag.
- Proposed performance floor and reference environment are documented in the pre-start review for ratification before implementation.
