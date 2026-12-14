import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '@/api/endpoints'
import { EmptyState, ErrorState, TableSkeleton } from '@/components/governance/states'
import { Button } from '@/components/ui/button'
import { formatNumber } from '@/lib/utils'

export function GatewayShowback({ days }: { days: number }) {
  const [after, setAfter] = useState<string>()
  const q = useQuery({ queryKey: ['gateway-showback', days, after], queryFn: () => api.gatewayShowback(days, after), retry: false })
  return (
    <section aria-label="Cost centres" className="mt-5 grid gap-3 rounded-md border border-hairline bg-surface p-4">
      <h2 className="text-headline">Gateway cost centres</h2>
      {q.isLoading ? <TableSkeleton cols={5} /> : null}
      {q.error ? <ErrorState error={q.error} onRetry={() => void q.refetch()} /> : null}
      {q.data?.items.length === 0 ? <EmptyState title="No model attempts for this period.">Usage appears after a Gateway model attempt.</EmptyState> : null}
      {q.data?.items.length ? (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-callout">
            <caption className="sr-only">Gateway model usage by cost centre</caption>
            <thead><tr>{['Cost centre', 'Settled', 'Pending', 'Unknown', 'Settled cost (USD)'].map((label) =>
              <th key={label} className="p-2" scope="col">{label}</th>)}</tr></thead>
            <tbody>{q.data.items.map((row) => (
              <tr className="border-t border-hairline" key={row.cost_centre ?? ''}>
                <td className="p-2">{row.cost_centre ?? 'Unattributed'}</td>
                <td className="p-2">{formatNumber(row.settled)}</td>
                <td className="p-2">{formatNumber(row.pending)}</td>
                <td className="p-2">{formatNumber(row.unknown)}</td>
                <td className="mono p-2">{row.cost_usd ?? 'Unavailable'}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      ) : null}
      <div className="flex gap-2">
        {after !== undefined ? <Button variant="secondary" onClick={() => setAfter(undefined)}>First cost centre page</Button> : null}
        {q.data?.next_cursor ? <Button variant="secondary"
          onClick={() => setAfter(q.data.next_cursor ?? undefined)}>Next cost centre page</Button> : null}
      </div>
    </section>
  )
}
