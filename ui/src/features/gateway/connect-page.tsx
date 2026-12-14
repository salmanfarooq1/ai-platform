import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '@/api/endpoints'
import { EmptyState, ErrorState, PageHeader, TableSkeleton } from '@/components/governance/states'
import { Button } from '@/components/ui/button'

export default function ConnectPage() {
  const [copy, setCopy] = useState('')
  const q = useQuery({ queryKey: ['gateway-clients'], queryFn: api.gatewayClients, retry: false })
  const setup = q.data
  const example = setup?.resource_url ? [
    `Issuer: ${setup.issuer}`,
    `OAuth resource and MCP endpoint: ${setup.resource_url}`,
    setup.chat_url ? `Chat: ${setup.chat_url}` : '',
    setup.embeddings_url ? `Embeddings: ${setup.embeddings_url}` : '',
    'Authorization: Bearer <issuer-access-token>',
    'X-Agent-ID: <registered-agent-uuid>',
    'X-Agent-Run-ID: <run-uuid>',
    `X-Agent-Purpose: ${setup.purpose_codes[0] ?? '<configured-purpose>'}`,
    'traceparent: <W3C-trace-context>',
  ].filter(Boolean).join('\n') : ''
  async function copySetup() {
    try {
      await navigator.clipboard.writeText(example)
      setCopy('Client setup copied.')
    } catch {
      setCopy('Clipboard unavailable. Select the setup text to copy it.')
    }
  }
  return (
    <>
      <PageHeader title="Connect clients">Use an access token issued for the Gateway resource and a registered agent ID.</PageHeader>
      {q.isLoading ? <TableSkeleton cols={2} /> : null}
      {q.error ? <ErrorState error={q.error} onRetry={() => void q.refetch()} /> : null}
      {setup && !example ? <EmptyState title="External clients are unavailable.">The deployment has no Gateway resource URL.</EmptyState> : null}
      {example ? (
        <section className="grid gap-3">
          <pre className="mono overflow-auto whitespace-pre-wrap break-all rounded-md border border-hairline bg-surface p-4 text-callout">{example}</pre>
          <p className="text-callout">Purpose codes {setup?.purpose_codes.join(', ')}</p>
          <p className="text-callout">MCP clients use stateless Streamable HTTP with protocol version 2026-07-28.</p>
          <div><Button onClick={() => void copySetup()}>Copy client setup</Button></div>
          {copy ? <p role="status">{copy}</p> : null}
        </section>
      ) : null}
    </>
  )
}
