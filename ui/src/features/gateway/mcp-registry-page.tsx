import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '@/api/endpoints'
import type { GatewayCatalog, GatewayTool } from '@/api/types'
import { EmptyState, ErrorState, PageHeader, TableSkeleton } from '@/components/governance/states'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'
import { Select } from '@/components/ui/select'

export default function McpRegistryPage() {
  const qc = useQueryClient()
  const [configuredKey, selectKey] = useState('')
  const [serverId, selectServer] = useState('')
  const servers = useQuery({ queryKey: ['mcp-servers'], queryFn: api.gatewayPeers, retry: false })
  const catalog = useQuery({ queryKey: ['mcp-catalog', serverId], queryFn: () => api.gatewayCatalog(serverId), enabled: !!serverId, retry: false })
  const register = useMutation({
    mutationFn: api.registerGatewayPeer,
    onSuccess: async (server) => {
      await qc.invalidateQueries({ queryKey: ['mcp-servers'] })
      selectServer(server.id)
    },
  })
  const choices = servers.data?.configured_keys.filter((key) => !servers.data.items.some((item) => item.server_key === key))
  return (
    <>
      <PageHeader title="MCP registry">Review and approve the definitions agents can invoke.</PageHeader>
      {servers.error ? <ErrorState error={servers.error} onRetry={() => void servers.refetch()} /> : null}
      {servers.isLoading ? <TableSkeleton cols={2} /> : null}
      {choices?.length ? (
        <form className="mb-4 flex flex-wrap items-end gap-2" onSubmit={(event) => {
          event.preventDefault()
          register.mutate(configuredKey)
        }}>
          <label className="grid gap-1">Configured peer
            <Select value={configuredKey} onChange={(event) => selectKey(event.target.value)} required>
              <option value="">Choose a peer</option>
              {choices.map((key) => <option key={key}>{key}</option>)}
            </Select>
          </label>
          <Button type="submit" disabled={!configuredKey || register.isPending}>Register peer</Button>
        </form>
      ) : null}
      {register.error ? <ErrorState error={register.error} /> : null}
      {servers.data?.items.length ? (
        <label className="mb-4 grid max-w-sm gap-1">Registered peer
          <Select value={serverId} onChange={(event) => selectServer(event.target.value)}>
            <option value="">Choose a peer</option>
            {servers.data.items.map((item) => <option key={item.id} value={item.id}>{item.server_key}</option>)}
          </Select>
        </label>
      ) : null}
      {servers.isSuccess && !servers.data.configured_keys.length && !servers.data.items.length
        ? <EmptyState title="No peers configured.">Configure a peer in the Gateway deployment.</EmptyState> : null}
      {catalog.isLoading ? <TableSkeleton cols={3} /> : null}
      {catalog.error ? <ErrorState error={catalog.error} onRetry={() => void catalog.refetch()} /> : null}
      {catalog.data ? <Definitions key={serverId} catalog={catalog.data} reload={() => catalog.refetch()} /> : null}
    </>
  )
}

function Definitions({ catalog, reload }: { catalog: GatewayCatalog; reload: () => Promise<unknown> }) {
  const [selection, select] = useState<{ tool: GatewayTool; revision: number }>()
  const { id, revision } = catalog.server
  const refresh = useMutation({
    mutationFn: () => api.refreshGatewayPeer(id, revision),
    onSettled: () => reload(),
  })
  const approval = useMutation({
    mutationFn: ({ tool, revision: expectedRevision }: NonNullable<typeof selection>) =>
      api.approveGatewayTool(id, tool.name, tool.digest, expectedRevision),
    onSuccess: () => select(undefined),
    onSettled: () => reload(),
  })

  return (
    <section aria-label="Tool definitions" className="grid gap-4">
      <div><Button variant="secondary" onClick={() => refresh.mutate()} disabled={refresh.isPending}>Refresh definitions</Button></div>
      {refresh.error ? <ErrorState error={refresh.error} /> : null}
      {catalog.items.length ? catalog.items.map((tool) => (
        <article key={tool.name} className="rounded-md border border-hairline bg-surface p-4">
          <h2>{tool.name}</h2>
          <p className="text-callout">{tool.approved_digest === tool.digest ? 'Approved'
            : tool.approved_digest ? 'Definition changed' : 'Awaiting approval'}</p>
          <div className="mt-2 grid min-w-0 gap-4 md:grid-cols-2">
            <Definition label="Previously approved" value={tool.approved_definition} />
            <Definition label="Current candidate" value={tool.definition} />
          </div>
          {tool.approved_digest !== tool.digest ? (
            <Button className="mt-3" onClick={() => { approval.reset(); select({ tool, revision }) }}>
              {tool.approved_digest ? 'Review and reapprove' : 'Review and approve'}
            </Button>
          ) : null}
        </article>
      )) : <EmptyState title="No tool definitions.">Refresh definitions to read the peer’s catalog.</EmptyState>}
      <Dialog open={!!selection} onOpenChange={(open) => { if (!open && !approval.isPending) select(undefined) }}>
        {selection ? (
          <DialogContent>
            <DialogTitle>Approve {selection.tool.name}?</DialogTitle>
            <DialogDescription>Allow this revision to be invoked when tenant policy permits it.</DialogDescription>
            <code className="mono block break-all py-2 text-footnote">{selection.tool.digest}</code>
            {approval.error ? <ErrorState error={approval.error} title="Approval failed. Close this dialog and review the current definition." /> : null}
            <div className="mt-3 flex gap-2">
              <Button variant="secondary" onClick={() => select(undefined)} disabled={approval.isPending}>Cancel</Button>
              <Button onClick={() => approval.mutate(selection)} disabled={approval.isPending || !!approval.error}>Approve definition</Button>
            </div>
          </DialogContent>
        ) : null}
      </Dialog>
    </section>
  )
}

function Definition({ label, value }: { label: string; value: Record<string, unknown> | null }) {
  return (
    <details className="min-w-0">
      <summary className="cursor-pointer text-callout">{label}</summary>
      {value ? <pre className="mono max-h-52 overflow-auto whitespace-pre-wrap break-all rounded-sm bg-muted p-2 text-footnote">
        {JSON.stringify(value, null, 2)}
      </pre> : <p className="text-footnote">No approved definition.</p>}
    </details>
  )
}
