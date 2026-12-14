# Sprint 016: Test specification

Use repo test fixtures for real Postgres `gap_app` and Valkey, two tenants and recorded adapter calls. Verify the real decisions and signed receipt. Use a controlled issuer and an in-process protocol peer or a disposable allowlisted deployment peer. No real tenant data, paid requests or dependencies on third-party uptime. Leave the existing skip allowlist unchanged. The listed paths are proposed test files.

## WP0: Release blocker

| Case | Tier | Setup and action | Required result |
|---|---|---|---|
| `scripts/supply_chain/check_pins.py` and `scripts/supply_chain/image_scan.sh` | operational, A0/A1 | Build or pull every effective affected service as configured, including init and edge variants, and run the full scanner as shipped. | Every affected artifact has an immutable identity and verification in the scanner inventory. Exit 0. No added scanner exception or policy change. |
| `scripts/verify/ollama.sh`, `scripts/verify/seaweedfs.sh` | live, A0 | Exercise the final pinned artifacts with the existing model digest and storage parity fixtures. | Both verifiers complete with required success markers and no skip. Storage and model semantics remain compatible. |

## WP1: Authority and state

File `tests/integration/test_gateway_proxy_identity.py`, integration. Unless stated, use the new proxy endpoints with otherwise valid credentials and assert zero provider/tool invocations on denied traffic.

| Test | Setup and action | Required result |
|---|---|---|
| `test_modes_mount_distinct_route_sets` | Build embedded and standalone apps with Agents on and off. Probe auth, protocol and internal routes. | Gateway protocol and operator routes work as configured. Local agent/sandbox handlers cannot be used from standalone. Existing embedded contracts still work. A2 |
| `test_wrong_audience_401` | Use expired, wrong-audience and otherwise untrusted credentials; repeat with cookie, ordinary key and run token. | External execution gives generic 401. MCP supplies canonical challenge. No tenant decision is fabricated. A2/A4 |
| `test_agent_binding_and_context_are_enforced` | Use a verified principal with missing context, unknown id, another principal's agent, foreign id and unsupported delegation. | Record the appropriate sanitized deny with the real tenant/principal where available. Caller cannot choose policy, scope or tenant. A2/A-sec |
| `test_stopped_agent_denied` | Register and stop using an admin, including an identical retry, stale write and cross-tenant write. Synchronize stop before the final authoritative admission read. | One durable stop transition and audit trail, conflicts are 409, foreign id is 404. Pending and later admissions deny with `agent_stopped`. A2/A-sec |
| `test_decision_or_registry_failure_prevents_dispatch` | Fail the evidence transaction or the final registry read. | Stable dependency error; zero provider/tool calls; no synthetic decision id when evidence is unavailable. A2/A-sec |
| `test_canonical_action_binding` | Compare canonical actions under equivalent input ordering and changes to arguments, identity, route, purpose or revision. | Same canonical bytes for equivalent inputs. Any changed bound field changes the hash. Ambiguous input is rejected with no dispatch. A2/A-sec |
| `test_registry_and_usage_rows_are_tenant_isolated` | Attempt list/read/write using the other tenant and bypass app filters under the ordinary DB role. | No exposed row or change; FK constraints and forced RLS protect ownership. Fresh migration and upgrade from prior populated schema both succeed. A2/A6/A-sec |

Extend `tests/editions/test_edition_smoke.py` with `test_proxy_preserves_edition_boundaries`, edition smoke/A2. Boot each configured set and assert authenticated M1 proxy routing survives Agents off, while local tool mounts and receipt exposure still follow their module rules.

## WP2: Model protocol and usage

File `tests/integration/test_gateway_proxy_models.py`, integration. SDK tests use a locked version and a real HTTP test endpoint with controlled adapters. Trace test client, decision, attempt and accounting correlations by request id.

| Test | Setup and action | Required result |
|---|---|---|
| `test_openai_client_roundtrip` | Use the supported SDK with issuer bearer JWT, endpoint and required metadata. Send text chat and embeddings. | SDK parses valid shapes, keys and indices; physical attempts record resolved model and route; usage settles. A3/A6 |
| `test_stream_has_no_output_before_result` | Delay the adapter result, then complete it. Repeat with pre-dispatch deny and provider failure. | No SSE payload before a complete bounded result and mandatory settlement. On success client sees ordered chunks plus terminal marker; denial is JSON with zero inference. A3/A-sec |
| `test_disconnect_and_deadline_release_resources` | Cancel during provider execution and during buffered response; inject timeout. | Leases and bounded memory are released; no hidden retry, leaked task, or fabricated settlement. A3/A6/A-sec |
| `test_fallback_needs_its_own_decision` | Force a known eligible pre-execution failure on one candidate; deny the next candidate. | Distinct evidence with target identity and ordered decisions. Denied target receives zero calls. Ambiguous failure also makes no retry. A3/A-sec |
| `test_proxy_rejects_unsupported_or_unbounded_input` | Submit fields outside the supported contract, over-limit requests and unsupported dimensions. | Stable 4xx envelope before provider invocation. A3/A-sec |
| `test_attempt_usage_is_durable_and_idempotent` | Replay settlement, inject a post-call store failure and test incomplete usage window. Attempt caller-supplied cost attribution. | One immutable settlement per decision. Real configured centre wins. Unsettled spend stays pending/unknown, never a zero charge or duplicate. A6/A-sec |

## WP3: MCP protocol and upstream

File `tests/integration/test_gateway_proxy_mcp.py`, integration. Bind deterministic peer tool descriptions, input schemas and valid per-server credentials to controlled fixtures, with an observable outbound call count and credential-boundary capture.

| Test | Setup and action | Required result |
|---|---|---|
| `test_stateless_client_tools_call` | A locked SDK client lists and calls a permitted tool across requests routed to separate replicas. | Correct MCP shapes, approved-only listing, authenticated execution, caller trace correlation and no session dependency. A4 |
| `test_header_mismatch_denied_and_recorded` | Send well-formed authenticated protocol requests with differing method/name/mirrored parameter and duplicate header cases. | HTTP 400 and JSON-RPC -32020, recorded reason, zero tool calls. A4/A-sec |
| `test_missing_header_rejected` | Omit headers required for the selected method. Exercise conditional name, malformed encoding, body cap and unsupported version separately. | Required mirrors use protocol error; invalid/oversized bodies/version receive documented protocol status. No downgrade or downstream tool call. A4/A-sec |
| `test_resource_metadata_shape` | Fetch discovery without auth for canonical deployment settings and check Host/Origin handling. | Correct RFC 9728 shape and path-based link. Unexpected host/origin does not select resource or reach a tool. A4/A-sec |
| `test_no_token_passthrough` | Use a distinct incoming token and separately provisioned peer credential. Rotate or remove the latter. | Only the registered destination receives its own scoped credential. Missing or wrong binding denies. No bearer material appears in responses, logs or evidence. A4/A-sec |
| `test_changed_description_blocked` | Approve a definition, change its description and then its schema. Exercise bad arguments and foreign approval. | Only the unchanged approved action runs. Changed pins require reapproval; invalid arguments and foreign approval do not invoke. A4/A-sec |
| `test_reapproval_restores` | Independently fetch the candidate, then approve at an expected revision; repeat with stale and simultaneous requests. | Exactly one effective revision change. Subsequent authorized call uses only that revision; stale update cannot overwrite it. A4/A-sec |
| `test_app_lifespans_isolate_mcp_state` | Start two app factories at once with distinct fixtures; interleave modern and enabled legacy calls, and shut one down. | Each request uses its own app, principal and adapter. Disabling legacy removes its routes. Closing one app leaves the other intact. A2/A4/A-sec |
| `test_upstream_output_is_bounded` | Peer exceeds output envelope or timeout for a valid admitted call. | Controlled error, no oversized data returned, no automatic retry. A4/A-sec |

File `tests/contracts/test_mcp_upstream.py`, contract. `test_outbound_policy_applies_to_actual_connection` drives resolver and dial policy using synthetic allowed and disallowed outcomes and a trusted TLS fixture. Assert only configured connections can be established and errors disclose no destination credentials. `test_peer_contract` runs metadata, listing, call and classified timeout/uncertain outcomes against the fake and production adapter. A4/A-sec.

## WP4: Console and evidence

File `tests/integration/test_gateway_proxy_console.py`, integration.

| Test | Setup and action | Required result |
|---|---|---|
| `test_test_key_cannot_escape_its_scope` | Mint under an admin session with CSRF, then use the key on a permitted test target and on admin/proxy paths or after expiry/revocation. | Only configured tenant/agent/target succeeds. Key is disclosed once, stored as a digest and excluded from logs. Valid test calls have real decisions. A5/A-sec |
| `test_gateway_context_verifies_offline` | Export signed proxy allow and deny receipts; compare fields to the actual request path and mutate one extension in the verifier fixture. | Genuine receipts verify; mutation invalidates verification; no raw input or secret marker in serialized evidence, telemetry or events. Existing receipts still verify. A6/A-sec |
| `test_models_and_showback_respect_scope_and_tenancy` | Load with appropriate and insufficient scope, two tenants, breaker unavailable and pending/unknown cost. | Bounded responses expose only allowed metadata; unavailable breaker remains unknown; only settled costs contribute to numeric totals. A5/A6 |

| Browser file and test | Setup and action | Required result |
|---|---|---|
| `ui/e2e/mcp-registry.spec.ts`, `admin approves and reapproves an upstream tool` | Real API, controlled peer, candidate drift and expected revision. Operate via keyboard. | Correct approval/candidate states and real restored execution; competing stale revision surfaces conflict. A5 |
| `ui/e2e/gateway-proxy.spec.ts`, `operator registers stops and inspects a governed test request` | Browser operator in sold Gateway edition. Run allow, stop, run deny, inspect evidence and cost view, copy setup. | Signed stages match UI; stop affects subsequent call; secret is absent from browser persistence; unknown spend is visible. A5/A6 |
| `ui/e2e/gateway-proxy.spec.ts`, `proxy navigation and states honor permissions and accessibility` | Insufficient scopes and a permitted user with empty/error fixtures. Traverse sidebar, palette, deep links and dialogs in both themes with reduced motion. | Names and focus work, no serious/critical axe findings; server denies unauthorized direct access; honest empty/loading/error states. A5/A-sec |

## WP5: Operational verification

Implement `scripts/verify/gateway_proxy.sh smoke|egress|load|release`. Every mode returns nonzero for a missing fixture, failed assertion or absent required result. Use an isolated data set, approved in-process/test peers, real Postgres/Valkey and an image built for the reference host.

- **Smoke (A2–A4/A6):** exercise the documented clients, allowed/denied cases and model/tool outcome. Verify offline receipt and usage/attempt reconciliation. Capture client versions.
- **Egress (A4/A-sec):** verify the deployed allow policy from the API network boundary against controlled permitted and blocked test destinations. Prove denied requests never enter the tool peer and the destination TLS identity is checked. No real third-party targets.
- **Load (A7):** compare equivalent direct fixture, embedded and standalone HTTP runs on the same topology. Warm up separately, run at least three measured samples for each profile over at least 1,000 completed requests per sample. Capture p50/p95/p99, concurrency, rates, timeouts, DB lock/pool wait, process memory and per-request decision/count checks. Include 1, 8 and 32 concurrency and single-tenant and split-tenant samples. These dimensions distinguish chain contention from pool, network and adapter overhead.
- **Release (A7):** upgrade a disposable copy from the baseline schema, test health without inference and graceful bounded drain, then verify the documented previous-image compatibility or recover the pre-upgrade backup. Preserve tenant rows, usage state and chain verification. Capture the command output.
