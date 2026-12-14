import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { api } from '@/api/endpoints'
import type { RegisteredAgent, Registration } from '@/api/types'
import { useSession } from '@/app/session'
import { EmptyState, ErrorState, PageHeader, TableSkeleton } from '@/components/governance/states'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'

const field = 'rounded-sm border border-hairline bg-surface px-2 py-1.5 text-callout'
const kinds: Registration['kind'][] = ['ours', 'client', 'external']

export default function GatewayAgentsPage() {
  const { can } = useSession()
  if (!can('admin')) return <><PageHeader title="Agents" /><p role="alert">A tenant administrator can open this page.</p></>
  return <Registry />
}

function Registry() {
  const qc = useQueryClient()
  const [confirmation, setConfirmation] = useState<RegisteredAgent>()
  const [after, setAfter] = useState<string>()
  const [principalId, setPrincipalId] = useState('')
  const [kind, setKind] = useState<Registration['kind']>('external')
  const [costCentre, setCostCentre] = useState('')
  const list = useQuery({ queryKey: ['gateway-agents', after], queryFn: () => api.gatewayAgents(after), retry: false })
  const principals = useQuery({ queryKey: ['principals'], queryFn: api.principals, retry: false })
  const refresh = () => qc.invalidateQueries({ queryKey: ['gateway-agents'] })
  const stop = useMutation({
    mutationFn: (agent: RegisteredAgent) => api.stopGatewayAgent(agent.id, {
      expected_revision: agent.revision, stopped: !agent.stopped,
    }),
    onSuccess: async () => {
      setConfirmation(undefined)
      await refresh()
    },
    onError: () => refresh(),
  })
  const create = useMutation({
    mutationFn: api.registerGatewayAgent,
    onSuccess: async () => {
      setPrincipalId('')
      setCostCentre('')
      setAfter(undefined)
      await refresh()
    },
  })
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    create.mutate({ agent_principal_id: principalId, kind, cost_centre: costCentre.trim() || null })
  }

  return (
    <>
      <PageHeader title="Agents">Register service and agent principals and control admission to the Gateway proxy.</PageHeader>
      <form className="mb-6 grid gap-3 rounded-md border border-hairline bg-surface p-4" onSubmit={submit}>
        <h2>Register an agent</h2>
        {principals.error ? <ErrorState error={principals.error} onRetry={() => void principals.refetch()} /> : null}
        <label className="grid gap-1">
          Principal
          <select required className={field} value={principalId} onChange={(e) => setPrincipalId(e.target.value)}>
            <option value="">{principals.isLoading ? 'Loading principals…' : 'Choose a principal'}</option>
            {principals.data?.filter((p) => p.kind === 'service' || p.kind === 'agent').map((p) => (
              <option key={p.id} value={p.id}>{p.name} ({p.kind})</option>
            ))}
          </select>
        </label>
        <label className="grid gap-1">
          Agent kind
          <select className={field} value={kind} onChange={(e) => setKind(e.target.value as Registration['kind'])}>
            {kinds.map((value) => <option key={value} value={value}>{value}</option>)}
          </select>
        </label>
        <label className="grid gap-1">
          Cost centre (optional)
          <input className={field} value={costCentre} onChange={(e) => setCostCentre(e.target.value)} maxLength={64} pattern="[a-z][a-z0-9_\-]{0,63}" />
        </label>
        <div><Button type="submit" disabled={!principalId || create.isPending}>Register agent</Button></div>
        {create.error ? <ErrorState error={create.error} title="Could not register the agent." /> : null}
        {create.isSuccess ? <p role="status">Agent registered.</p> : null}
      </form>
      {list.isLoading ? <TableSkeleton cols={4} /> : null}
      {list.error ? <ErrorState error={list.error} onRetry={() => void list.refetch()} /> : null}
      {list.data?.items.length === 0 ? <EmptyState title="No agents on this page.">Register a principal to give it an agent id.</EmptyState> : null}
      {list.data?.items.length ? (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-callout">
            <caption className="sr-only">Registered gateway agents</caption>
            <thead><tr>{['Agent ID', 'Principal', 'Kind', 'Cost centre', 'Admission', 'Action'].map((title) => <th className="p-2" scope="col" key={title}>{title}</th>)}</tr></thead>
            <tbody>
              {list.data.items.map((agent) => (
                <tr key={agent.id} className="border-t border-hairline">
                  <td className="mono p-2">{agent.id}</td>
                  <td className="p-2">{principals.data?.find((p) => p.id === agent.principal_id)?.name ?? agent.principal_id}</td>
                  <td className="p-2">{agent.kind}</td>
                  <td className="p-2">{agent.cost_centre ?? 'Unattributed'}</td>
                  <td className="p-2">{agent.stopped ? 'Stopped' : 'Enabled'}</td>
                  <td className="p-2"><Button variant="secondary" onClick={() => {
                    stop.reset()
                    setConfirmation(agent)
                  }}>{agent.stopped ? 'Resume agent' : 'Stop agent'}</Button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      <Dialog open={!!confirmation} onOpenChange={(open) => { if (!open && !stop.isPending) setConfirmation(undefined) }}>
        {confirmation ? (
          <DialogContent>
            <DialogTitle>{confirmation.stopped ? 'Resume agent?' : 'Stop agent?'}</DialogTitle>
            <DialogDescription>{confirmation.stopped
              ? 'New Gateway calls can proceed subject to policy.'
              : 'The Gateway will refuse subsequent calls from this agent. Calls already dispatched can finish.'}</DialogDescription>
            {stop.error ? <ErrorState error={stop.error} title="Could not update the agent. Close this dialog to review the current revision." /> : null}
            <div className="mt-4 flex gap-2">
              <Button variant="secondary" onClick={() => setConfirmation(undefined)} disabled={stop.isPending}>Cancel</Button>
              <Button onClick={() => stop.mutate(confirmation)} disabled={stop.isPending || !!stop.error}>
                {confirmation.stopped ? 'Resume agent' : 'Stop agent'}
              </Button>
            </div>
          </DialogContent>
        ) : null}
      </Dialog>
      <div className="mt-3 flex gap-2">
        {after ? <Button variant="secondary" onClick={() => setAfter(undefined)}>First page</Button> : null}
        {list.data?.next_cursor ? <Button variant="secondary" onClick={() => setAfter(list.data?.next_cursor ?? undefined)}>Next page</Button> : null}
      </div>
    </>
  )
}
