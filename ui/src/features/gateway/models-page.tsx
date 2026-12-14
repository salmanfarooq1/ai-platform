import { useQuery } from '@tanstack/react-query'
import { api } from '@/api/endpoints'
import { EmptyState, ErrorState, PageHeader, TableSkeleton } from '@/components/governance/states'

export default function ModelsPage() {
  const q = useQuery({ queryKey: ['gateway-model-routes'], queryFn: api.gatewayModels, retry: false })
  const states = { closed: 'Closed', open: 'Open', trial_available: 'Trial available', trial_in_progress: 'Trial in progress', unavailable: 'Unavailable' }
  return (
    <>
      <PageHeader title="Models and providers">Configured routing order and the latest circuit breaker state.</PageHeader>
      {q.isLoading ? <TableSkeleton cols={6} /> : null}
      {q.error ? <ErrorState error={q.error} onRetry={() => void q.refetch()} /> : null}
      {q.data?.length === 0 ? <EmptyState title="No model routes configured.">Add a public model route to the Gateway deployment.</EmptyState> : null}
      {q.data?.length ? (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-callout">
            <caption className="sr-only">Public model routes</caption>
            <thead><tr>{['Public model', 'Use', 'Order', 'Target', 'Provider', 'Region', 'Breaker'].map((name) =>
              <th key={name} scope="col" className="p-2">{name}</th>)}</tr></thead>
            <tbody>
              {q.data.map((route) => (
                <tr key={`${route.public_model}/${route.use}/${route.priority}`} className="border-t border-hairline">
                  {[route.public_model, route.use, route.priority, route.target, route.provider ?? 'Unavailable',
                    route.region ?? 'Unavailable', states[route.state]].map((value, index) =>
                    <td key={index} className="p-2">{value}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </>
  )
}
