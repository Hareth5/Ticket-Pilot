import { useEffect, useRef, useState } from 'react'
import { AuthError } from '../../auth'
import { getTicketEvents, updateTicketStatus } from '../api'
import type { Ticket, TicketEvent } from '../types'

type Props = {
  ticket: Ticket
  agentId: string
  onChanged: (ticket: Ticket) => void
  onRefresh: () => void
  onSessionExpired: (error: Error) => void
}
const PAGE_SIZE = 20

export default function TicketWorkflow({ ticket, agentId, onChanged, onRefresh, onSessionExpired }: Props) {
  const [events, setEvents] = useState<TicketEvent[]>([])
  const [offset, setOffset] = useState(0)
  const [revision, setRevision] = useState(0)
  const [isLoading, setIsLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [isUpdating, setIsUpdating] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const active = useRef(false)
  const pending = useRef(false)
  useEffect(() => {
    active.current = true

    return () => { active.current = false }
  }, [])

  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
        const result = await getTicketEvents(ticket.id, PAGE_SIZE + 1, offset)

        if (!cancelled) { setEvents(result); setLoadError('') }
      } catch (cause) {
        if (cancelled) return

        if (cause instanceof AuthError && cause.status === 401) onSessionExpired(cause)

        setLoadError(cause instanceof Error ? cause.message : 'Could not load history.')
      } finally {
        if (!cancelled) setIsLoading(false)
      }
    }
    void load()

    return () => { cancelled = true }
  }, [ticket.id, ticket.status, ticket.assigned_agent_id, offset, revision, onSessionExpired])

  function reload(page = offset) {
    setLoadError(''); setIsLoading(true); setOffset(page); setRevision(value => value + 1)
  }

  async function changeStatus(status: 'waiting_on_customer' | 'resolved') {
    if (pending.current) return

    pending.current = true
    setIsUpdating(true); setError(''); setNotice('')

    try {
      const result = await updateTicketStatus(ticket.id, status)

      if (!active.current) return

      onChanged(result)
      setNotice(status === 'resolved' ? 'Ticket resolved.' : 'Ticket is waiting on the customer.')
      reload(0)
    } catch (cause) {
      if (!active.current) return

      if (cause instanceof AuthError && cause.status === 401) onSessionExpired(cause)

      setError(cause instanceof Error ? cause.message : 'Could not change status.')

      if (cause instanceof AuthError && [403, 409].includes(cause.status)) onRefresh()
    } finally {
      pending.current = false

      if (active.current) setIsUpdating(false)
    }
  }

  return <section className="ticket-conversation" aria-labelledby="history-heading">
    {ticket.assigned_agent_id === agentId && ticket.status === 'in_progress' && <div>
      <h2>Update status</h2>
      <div className="ticket-form-actions">
        <button className="secondary-button" disabled={isUpdating} onClick={() => void changeStatus('waiting_on_customer')}>Waiting on customer</button>
        <button className="primary-button" disabled={isUpdating} onClick={() => void changeStatus('resolved')}>Resolve ticket</button>
      </div>
    </div>}
    {isUpdating && <p role="status">Updating status...</p>}
    {error && <p className="error-message" role="alert">{error}</p>}
    {notice && <p className="success-message" role="status">{notice}</p>}
    <div className="ticket-toolbar"><h2 id="history-heading">Audit History</h2>
      <button className="secondary-button" disabled={isLoading || isUpdating}
        onClick={() => { reload(); onRefresh() }}>Refresh history</button></div>
    {isLoading ? <p role="status">Loading history...</p> : loadError ? <div>
      <p className="error-message" role="alert">{loadError}</p>
      <button className="secondary-button" onClick={() => reload()}>Try again</button>
    </div> : <>
      {events.length === 0 ? <p className="description">No events on this page.</p> : <ol className="conversation-messages">
        {events.slice(0, PAGE_SIZE).map(event => <li className="conversation-message" key={event.id}>
          <p><strong>{event.event_type.replaceAll('_', ' ')}</strong></p>
          {event.event_type === 'status_changed' && <p>{String(event.old_value).replaceAll('_', ' ')} → {String(event.new_value).replaceAll('_', ' ')}</p>}
          <p className="ticket-meta">{event.actor_name || 'System'} · {new Date(event.created_at).toLocaleString()}</p>
        </li>)}
      </ol>}
      <nav className="ticket-pagination" aria-label="History pages">
        <button className="secondary-button" disabled={offset === 0 || isUpdating} onClick={() => reload(Math.max(0, offset - PAGE_SIZE))}>Newer events</button>
        <span>Page {Math.floor(offset / PAGE_SIZE) + 1}</span>
        <button className="secondary-button" disabled={events.length <= PAGE_SIZE || isUpdating} onClick={() => reload(offset + PAGE_SIZE)}>Older events</button>
      </nav>
    </>}
  </section>
}
