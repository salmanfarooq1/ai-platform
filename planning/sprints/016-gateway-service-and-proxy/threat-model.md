# Sprint 016: Threat model

## Assets and trust boundaries

Protect verified tenant identity, registry and policy authority, client and upstream credentials, provider spend, tool side effects, model inputs, results and signed evidence. The boundaries are the console session and public protocol edge, gateway and tenant-scoped data, application and secret resolver, the outbound transport and upstream service, and the operator's verifier. Test using owned fixtures and disposable tenants.

## Threats

| Risk / STRIDE | Required control | Evidence |
|---|---|---|
| T1. Wrong issuer, audience or credential class. Spoofing. | Verify at the edge; confirm active tenant principal and credential type; bind dedicated execution audiences and registry. Treat delegation as unsupported. | `test_wrong_audience_401`, `test_agent_binding_and_context_are_enforced` |
| T2. Tenant or agent substitution, stale control and scope escalation. Spoofing, elevation. | Derive tenant from credentials; match registry binding; force RLS and tenant FK; enforce admin/CSRF; recheck revision at the final dispatch boundary. | `test_stopped_agent_denied`, `test_registry_and_usage_rows_are_tenant_isolated`, `test_reapproval_restores`, `test_modes_mount_distinct_route_sets` |
| T3. Ambiguous protocol mirrors or tampered dispatch input. Tampering. | Validate authenticated headers and bounded parsing; compare protocol/body; canonicalize exact inputs and bind current revisions. No portable allow token. | `test_header_mismatch_denied_and_recorded`, `test_missing_header_rejected`, `test_canonical_action_binding` |
| T4. Unapproved destination or disclosure of upstream credential. Information disclosure, elevation. | Enforce destination/TLS policy at dial plus deployment egress. No redirects or incoming credentials forwarded. Bind secret reference to server and upstream resource. | `test_outbound_policy_applies_to_actual_connection`, `test_no_token_passthrough`, live egress check |
| T5. Untrusted definitions or out-of-schema tool arguments. Tampering. | Pin the canonical definition and schema after tenant admin review, check current revision and argument policy before dispatch, mask peer errors. | `test_changed_description_blocked`, `test_reapproval_restores` |
| T6. Cross-app state or test authority escaping. Elevation, disclosure. | Keep MCP dependency graph app-local and caller context request-local. Test credentials are hashed, short-lived, tenant/target-limited and scoped to the test endpoint. | `test_app_lifespans_isolate_mcp_state`, `test_test_key_cannot_escape_its_scope` |
| T7. Unrecorded action, forged evidence or misleading usage. Repudiation. | Commit decision before dispatch, hash versioned context into signed record, tie durable usage to attempt, expose unknown outcomes explicitly. Keep content and secrets out. | `test_decision_or_registry_failure_prevents_dispatch`, `test_gateway_context_verifies_offline`, `test_attempt_usage_is_durable_and_idempotent` |
| T8. Expensive calls, blocked disconnect, large or slow bodies. Denial of service. | Bound parsing, pooled resources, deadlines, body/result memory, retries, concurrent attempts and spend. Use startup validation and bounded drain. | `test_disconnect_and_deadline_release_resources`, `test_proxy_rejects_unsupported_or_unbounded_input`, `test_upstream_output_is_bounded`, operational load/release |
| T9. Faulty model binding or early release of output. Tampering, disclosure. | Authorize the resolved route per attempt; buffer until complete and apply all current checks before output. Scope all response/error metadata. | `test_fallback_needs_its_own_decision`, `test_stream_has_no_output_before_result` |
| T10. Control-plane exposure or hidden unauthorized actions. Elevation, disclosure. | Route allowlists and server scopes, trusted discovery metadata, safe UI fallbacks. | `test_resource_metadata_shape`, `test_models_and_showback_respect_scope_and_tenancy`, browser scope/a11y test |
| T11. Unverified deployment artifact. Tampering. | Final artifact scan with unchanged policy, immutable pins and runtime checks. | A0 inventory and scan logs |

## OWASP items and residual risk

Covers tool misuse and identity/privilege abuse, supply-chain risk, unsafe output handling, resource exhaustion, excessive agency and secret disclosure. The peer can change behavior without changing its definition. Only deployment-approved peers with documented review and bounded authority may be enabled. The generic protocol cannot promise exactly-once external side effects or cancel a call already dispatched. Record uncertainty and require a new explicit action or operator reconciliation. Broader output guardrails and action approval ship in 019. Production identity expansion ships in 020. Product-level penetration testing remains at MG close.
