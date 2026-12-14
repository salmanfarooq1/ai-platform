import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { isApiError } from '@/api/client'
import { api } from '@/api/endpoints'
import type { GatewayTestKey } from '@/api/types'
import { EmptyState, ErrorState, PageHeader, TableSkeleton } from '@/components/governance/states'
import { Button } from '@/components/ui/button'
import { DecisionDetailView } from '@/features/decisions/decision-panel'

export default function GatewayTestPage() {
  const setup = useQuery({ queryKey: ['gateway-clients'], queryFn: api.gatewayClients, retry: false })
  return (
    <>
      <PageHeader title="Gateway Test">Run the configured chat probe and verify its decision receipt.</PageHeader>
      {setup.isLoading ? <TableSkeleton cols={2} /> : null}
      {setup.error ? <ErrorState error={setup.error} onRetry={() => void setup.refetch()} /> : null}
      {setup.data?.test_agent_id
        ? <Probe agent={setup.data.test_agent_id} model={setup.data.test_model} />
        : setup.isSuccess ? <EmptyState title="Gateway Test is unavailable.">No test agent and model are configured for this tenant.</EmptyState> : null}
    </>
  )
}

function Probe({ agent, model }: { agent: string; model: string | null }) {
  const [key, setKey] = useState<GatewayTestKey>()
  const [decision, setDecision] = useState<string>()
  const [error, setError] = useState<unknown>()
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  const action = useRef<AbortController>()
  useEffect(() => {
    const stop = () => {
      action.current?.abort()
      setKey(undefined)
      setBusy(false)
    }
    window.addEventListener('pagehide', stop)
    return () => {
      action.current?.abort()
      window.removeEventListener('pagehide', stop)
    }
  }, [])
  useEffect(() => {
    if (!key) return
    const timer = window.setTimeout(() => {
      setKey(undefined)
      setStatus('Test credential expired.')
    }, Math.max(0, new Date(key.expires_at).valueOf() - Date.now()))
    return () => window.clearTimeout(timer)
  }, [key])

  async function perform(run: (signal: AbortSignal) => Promise<void>) {
    const controller = new AbortController()
    action.current = controller
    setBusy(true)
    setError(undefined)
    setStatus('')
    try {
      await run(controller.signal)
    } catch (e) {
      if (!controller.signal.aborted) setError(e)
    } finally {
      if (!controller.signal.aborted) setBusy(false)
    }
  }

  function issue() {
    void perform(async (signal) => {
      const issued = await api.issueGatewayTestKey(agent, signal)
      if (!signal.aborted) {
        setKey(issued)
        setStatus('Test credential ready.')
      }
    })
  }
  function run() {
    if (!key) return
    setDecision(undefined)
    void perform(async (signal) => {
      try {
        const response = await api.runGatewayTest(key.token, signal)
        setDecision(response.headers.get('X-Decision-ID') ?? undefined)
        setStatus('Probe completed.')
      } catch (e) {
        if (isApiError(e) && e.decisionId) setDecision(e.decisionId)
        throw e
      }
    })
  }
  function revoke() {
    if (!key) return
    void perform(async () => {
      await api.revokeGatewayTestKey(key.id)
      setKey(undefined)
      setStatus('Test credential revoked.')
    })
  }

  return (
    <div className="grid gap-4">
      <p className="text-callout">Model <code className="mono">{model}</code></p>
      <div className="flex flex-wrap gap-2">
        <Button disabled={busy || !!key} onClick={issue}>Create test credential</Button>
        <Button disabled={busy || !key} onClick={run}>Run probe</Button>
        <Button variant="secondary" disabled={busy || !key} onClick={revoke}>Revoke credential</Button>
      </div>
      {status ? <p role="status">{status}</p> : null}
      {error ? <ErrorState error={error} /> : null}
      {decision ? <VerifiedReceipt decision={decision} /> : null}
    </div>
  )
}

function VerifiedReceipt({ decision }: { decision: string }) {
  const result = useQuery({
    queryKey: ['gateway-test-receipt', decision],
    queryFn: async () => {
      const receipt = await api.receipt(decision)
      const verification = await api.verifyReceipt(receipt)
      return { receipt, verification }
    },
    retry: false,
  })
  return (
    <section aria-label="Gateway Test receipt" className="grid gap-3 rounded-md border border-hairline bg-surface p-4">
      <h2>Gateway Test receipt</h2>
      {result.isLoading ? <TableSkeleton cols={2} /> : null}
      {result.error ? <ErrorState error={result.error} title="Receipt unavailable." onRetry={() => void result.refetch()} /> : null}
      {result.data?.verification.valid ? <>
        <p role="status">Receipt verified.</p>
        <DecisionDetailView decision={result.data.receipt.decision} />
      </> : null}
      {result.data && !result.data.verification.valid ? <p role="alert">Receipt verification failed.</p> : null}
    </section>
  )
}
