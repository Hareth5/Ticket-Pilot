import { useEffect, useState } from 'react'
import { AuthError } from '../features/auth'
import { getTeamTickets } from '../features/tickets'
import type { Ticket } from '../features/tickets'
import AssignTicketButton from '../features/tickets/components/AssignTicketButton'

const PAGE_SIZE = 20

type Props = {
  offset: number
  status: Ticket['status'] | ''
  priority: Ticket['priority'] | ''
  onPageChange: (offset: number) => void
  onStatusChange: (status: Ticket['status'] | '') => void
  onPriorityChange: (priority: Ticket['priority'] | '') => void
  onOpen: (id: string) => void
  onSessionExpired: (error: Error) => void
}

export default function AgentQueuePage({ offset, status, priority, onPageChange,
  onStatusChange, onPriorityChange, onOpen, onSessionExpired }: Props) {
  const [tickets, setTickets] = useState<Ticket[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState('')
  const [refresh, setRefresh] = useState(0)
  const [notice, setNotice] = useState('')

  useEffect(() => {
    let cancelled = false
    async function loadQueue() {
      try {
        const result = await getTeamTickets(PAGE_SIZE + 1, offset, status, priority)

        if (!cancelled) setTickets(result)
      } catch (cause) {
        if (cancelled) return

        if (cause instanceof AuthError && cause.status === 401) onSessionExpired(cause)

        setError(cause instanceof Error ? cause.message : 'Could not load the team queue.')
      } finally {
        if (!cancelled) setIsLoading(false)
      }
    }
    void loadQueue()

    return () => { cancelled = true }
  }, [offset, status, priority, refresh, onSessionExpired])

  function reload() {
    setError('')
    setIsLoading(true)
    setRefresh(value => value + 1)
  }

  return (
    <section aria-labelledby="queue-heading">
      <div className="ticket-toolbar">
        <div><p className="eyebrow">Agent support</p><h1 id="queue-heading">Team Queue</h1></div>
        <button className="secondary-button" onClick={reload} disabled={isLoading}>Refresh</button>
      </div>
      <p className="description">Your team's tickets, highest priority first, then oldest first.</p>
      {notice && <p className="success-message" role="status">{notice}</p>}
      <div className="queue-filters">
        <div className="form-field">
          <label htmlFor="queue-status">Status</label>
          <select id="queue-status" value={status}
            onChange={event => onStatusChange(event.target.value as Props['status'])}>
            <option value="">All statuses</option>
            <option value="open">Open</option><option value="in_progress">In progress</option>
            <option value="waiting_on_customer">Waiting on customer</option>
            <option value="resolved">Resolved</option><option value="closed">Closed</option>
          </select>
        </div>
        <div className="form-field">
          <label htmlFor="queue-priority">Priority</label>
          <select id="queue-priority" value={priority}
            onChange={event => onPriorityChange(event.target.value as Props['priority'])}>
            <option value="">All priorities</option>
            <option value="urgent">Urgent</option><option value="high">High</option>
            <option value="medium">Medium</option><option value="low">Low</option>
          </select>
        </div>
      </div>
      {isLoading ? <p role="status">Loading team tickets...</p> : error ? (
        <div><p className="error-message" role="alert">{error}</p>
          <button className="secondary-button" onClick={reload}>Try again</button></div>
      ) : (
        <>
          {tickets.length === 0 ? <p className="description">{offset > 0
            ? 'No tickets on this page. Go back to the previous page.'
            : status || priority ? 'No team tickets match these filters.' : 'No tickets in your team queue yet.'}</p> : (
            <ul className="ticket-list">
              {tickets.slice(0, PAGE_SIZE).map(ticket => (
                <li key={ticket.id}><button className="ticket-row" onClick={() => onOpen(ticket.id)}>
                  <span className="ticket-meta">#{ticket.number} · {ticket.status.replaceAll('_', ' ')} · {ticket.priority}</span>
                  <span className="ticket-subject">{ticket.subject}</span>
                  <span className="ticket-meta">Created: {new Date(ticket.created_at).toLocaleString()}</span>
                  <span className="ticket-meta">Last updated: {new Date(ticket.updated_at).toLocaleString()}</span>
                </button>
                  <AssignTicketButton ticket={ticket} onSessionExpired={onSessionExpired}
                    onAssigned={() => { setNotice('Ticket assigned to you.'); reload() }} />
                </li>
              ))}
            </ul>
          )}
          <nav className="ticket-pagination" aria-label="Team queue pages">
            <button className="secondary-button" disabled={offset === 0}
              onClick={() => onPageChange(Math.max(0, offset - PAGE_SIZE))}>Previous</button>
            <span>Page {Math.floor(offset / PAGE_SIZE) + 1}</span>
            <button className="secondary-button" disabled={tickets.length <= PAGE_SIZE}
              onClick={() => onPageChange(offset + PAGE_SIZE)}>Next</button>
          </nav>
        </>
      )}
    </section>
  )
}
