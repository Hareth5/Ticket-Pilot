import { useEffect, useState } from 'react'
import { AuthError, authenticatedRequest } from '../features/auth'

type Stats = {
  by_status: Record<string, number>
  by_category: { id: string; name: string; count: number }[]
  closed_count: number
  average_first_response_seconds: number | null
  average_closure_seconds: number | null
}

function duration(seconds: number | null) {
  if (seconds === null) return 'No completed data'
  if (seconds < 3600) return `${Math.round(seconds / 60)} min`

  return `${(seconds / 3600).toFixed(1)} hours`
}

export default function AdminStatsPage({ onSessionExpired }: { onSessionExpired: (error: Error) => void }) {
  const [stats, setStats] = useState<Stats | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [retry, setRetry] = useState(0)

  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
        const response = await authenticatedRequest('/admin/stats')
        const result = await response.json() as Stats

        if (!cancelled) setStats(result)
      } catch (cause) {
        if (cancelled) return

        if (cause instanceof AuthError && cause.status === 401) onSessionExpired(cause)

        setError(cause instanceof Error ? cause.message : 'Could not load statistics.')
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    void load()

    return () => { cancelled = true }
  }, [retry, onSessionExpired])

  return <section aria-labelledby="stats-heading">
    <h1 id="stats-heading">Dashboard</h1>
    {loading ? <p role="status">Loading statistics...</p> : error ? <div>
      <p className="error-message" role="alert">{error}</p>
      <button className="secondary-button" onClick={() => { setError(''); setLoading(true); setRetry(value => value + 1) }}>Try again</button>
    </div> : stats && <>
      <p>Closed tickets: {stats.closed_count}</p>
      <p>Average first public agent reply: {duration(stats.average_first_response_seconds)}</p>
      <p>Average time from creation to closure: {duration(stats.average_closure_seconds)}</p>
      <h2>Tickets by status</h2>
      <div className="agent-table-scroll"><table className="agent-table"><thead><tr><th scope="col">Status</th><th scope="col">Tickets</th></tr></thead>
        <tbody>{Object.entries(stats.by_status).map(([status, count]) => <tr key={status}><th scope="row">{status.replaceAll('_', ' ')}</th><td>{count}</td></tr>)}</tbody>
      </table></div>
      <h2>Tickets by category</h2>
      <div className="agent-table-scroll"><table className="agent-table"><thead><tr><th scope="col">Category</th><th scope="col">Tickets</th></tr></thead>
        <tbody>{stats.by_category.map(category => <tr key={category.id}><th scope="row">{category.name}</th><td>{category.count}</td></tr>)}</tbody>
      </table></div>
    </>}
  </section>
}
