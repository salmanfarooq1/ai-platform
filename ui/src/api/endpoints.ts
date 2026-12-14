import { get, request, type ApiResult } from './client'
import type {
  GatewayCatalog, GatewayClientSetup, GatewayPeer, GatewayPeerList, GatewayRouteStatus, GatewayShowback, GatewayTestKey, StopUpdate,
  AgentPage, RegisteredAgent, Registration, AgentAccepted, AgentRequest, AgentResponse, AgentRun, AgentRunDetail, AgentRunPage, DecisionDetail, DecisionFilters, DecisionPage, DocumentRow, HealthResponse, JobAccepted, JobPage,
  ModuleList, PlatformConfig, PolicyList, ReasonCode, Receipt, ReceiptKey, TrustSummary, VerifyResult, RequestDetail, RequestFilters, RequestPage, Overview, PolicyVersion, PrincipalSummary, SearchRequest, SearchResponse, SessionInfo, UsageSummary,
} from './types'

export const api = {
  // Web edge
  getSession: () => get<SessionInfo>('/v1/session'),
  signIn: async (apiKey: string) => (await request<SessionInfo>('/v1/session', { method: 'POST', json: { api_key: apiKey } })).data,
  startPreview: async () => (await request<SessionInfo>('/v1/session/preview', { method: 'POST' })).data,
  signOut: async () => { await request<void>('/v1/session', { method: 'DELETE' }) },
  health: () => get<HealthResponse>('/v1/health'),
  config: () => get<PlatformConfig>('/v1/config'),
  modules: () => get<ModuleList>('/v1/system/modules'),

  // Console reads
  decisions: (filters: DecisionFilters, cursor?: string, limit = 50) =>
    get<DecisionPage>('/v1/decisions', { ...filters, cursor, limit }),
  decision: (id: string) => get<DecisionDetail>(`/v1/decisions/${encodeURIComponent(id)}`),
  policies: () => get<PolicyList>('/v1/policies'),
  policy: (version: number) => get<PolicyVersion>(`/v1/policies/${version}`),
  gatewayAgents: (after?: string) => get<AgentPage>('/v1/agent/registry', { after }),
  registerGatewayAgent: async (json: Registration) =>
    (await request<RegisteredAgent>('/v1/agent/registry', { method: 'POST', json })).data,
  stopGatewayAgent: async (id: string, json: StopUpdate) =>
    (await request<RegisteredAgent>(`/v1/agent/registry/${encodeURIComponent(id)}/stop`, { method: 'PUT', json })).data,
  gatewayClients: () => get<GatewayClientSetup>('/v1/gateway/clients'),
  gatewayModels: () => get<GatewayRouteStatus[]>('/v1/gateway/models'),
  gatewayShowback: (days: number, after?: string) => get<GatewayShowback>('/v1/gateway/showback', { days, after }),
  gatewayPeers: () => get<GatewayPeerList>('/v1/gateway/mcp/servers'),
  registerGatewayPeer: async (key: string) =>
    (await request<GatewayPeer>('/v1/gateway/mcp/servers', { method: 'POST', json: { server_key: key } })).data,
  gatewayCatalog: (id: string) => get<GatewayCatalog>(`/v1/gateway/mcp/servers/${encodeURIComponent(id)}`),
  refreshGatewayPeer: async (id: string, expected_revision: number) =>
    (await request<GatewayPeer>(`/v1/gateway/mcp/servers/${encodeURIComponent(id)}/refresh`,
      { method: 'POST', json: { expected_revision } })).data,
  approveGatewayTool: async (id: string, name: string, digest: string, expected_revision: number) =>
    (await request<GatewayPeer>(`/v1/gateway/mcp/servers/${encodeURIComponent(id)}/tools/${encodeURIComponent(name)}/approval`,
      { method: 'PUT', json: { digest, expected_revision } })).data,
  issueGatewayTestKey: async (agent_id: string, signal: AbortSignal) =>
    (await request<GatewayTestKey>('/v1/gateway/test/keys', { method: 'POST', json: { agent_id }, signal })).data,
  revokeGatewayTestKey: async (id: string) => {
    await request<void>(`/v1/gateway/test/keys/${encodeURIComponent(id)}`, { method: 'DELETE' })
  },
  runGatewayTest: (bearer: string, signal: AbortSignal) =>
    request<unknown>('/v1/gateway/test', { method: 'POST', json: {}, bearer, signal }),
  principals: () => get<PrincipalSummary[]>('/v1/principals'),
  overview: (days = 7) => get<Overview>('/v1/overview', { days }),
  requests: (filters: RequestFilters, cursor?: string, limit = 50) =>
    get<RequestPage>('/v1/requests', { ...filters, cursor, limit }),
  requestDetail: (id: string) => get<RequestDetail>(`/v1/requests/${encodeURIComponent(id)}`),
  reasonCodes: () => get<ReasonCode[]>('/v1/reason-codes'),
  usage: (days = 7) => get<UsageSummary>('/v1/usage/summary', { days }),

  // Trust (Sprint 008): signed receipts, their verification, retention and the eval gate. All need audit:read.
  receipt: (decisionId: string) => get<Receipt>(`/v1/receipts/${encodeURIComponent(decisionId)}`),
  receiptKeys: () => get<ReceiptKey[]>('/v1/receipts/keys'),
  verifyReceipt: async (receipt: unknown) =>
    (await request<VerifyResult>('/v1/receipts/verify', { method: 'POST', json: receipt })).data,
  trustSummary: () => get<TrustSummary>('/v1/trust/summary'),

  // Workspace
  feedback: async (body: { request_id: string; endpoint: string; rating: 'up' | 'down' }) => {
    await request<{ status: string }>('/v1/feedback', { method: 'POST', json: body })
  },
  search: (body: Partial<SearchRequest> & Pick<SearchRequest, 'query'>): Promise<ApiResult<SearchResponse>> =>
    request<SearchResponse>('/v1/search', { method: 'POST', json: body }),
  // 200 with the answer, or 202 with the run's ids when the worker is still busy after the sync wait.
  agent: (body: Partial<AgentRequest> & Pick<AgentRequest, 'question'>): Promise<ApiResult<AgentResponse | AgentAccepted>> =>
    request<AgentResponse | AgentAccepted>('/v1/agent/query', { method: 'POST', json: body }),
  agentRun: (executionId: string) => get<AgentRun>(`/v1/agent/runs/${encodeURIComponent(executionId)}`),
  /** The same route with the run's sandbox events and its decisions merged by time. */
  agentRunDetail: (executionId: string) => get<AgentRunDetail>(`/v1/agent/runs/${encodeURIComponent(executionId)}`),
  agentRuns: (cursor?: string, limit = 50) => get<AgentRunPage>('/v1/agent/runs', { cursor, limit }),
  jobs: (filters: { kind?: 'ingest' | 'agent_run'; status?: string } = {}, cursor?: string, limit = 100) =>
    get<JobPage>('/v1/jobs', { ...filters, cursor, limit }),
  documents: async (namespace: string) =>
    (await get<{ documents: DocumentRow[]; count: number }>('/v1/documents', { namespace })).documents,
  ingest: async (file: File, namespace: string) => {
    const form = new FormData()
    form.append('file', file)
    // 202: the file is stored and a worker ingests it. The answer names the job; the Library follows it.
    return (await request<JobAccepted>('/v1/ingest', { method: 'POST', query: { namespace }, form })).data
  },
}
