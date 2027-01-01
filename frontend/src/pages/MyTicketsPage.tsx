import { useEffect, useState } from 'react'
import { AuthError } from '../features/auth'
import { getMyTickets } from '../features/tickets'
import type { Ticket } from '../features/tickets'

const PAGE_SIZE = 20

type Props = {
  offset: number
  onPageChange: (offset: number) => void
  onOpen: (id: string) => void
  onCreate: () => void
  onSessionExpired: (error: Error) => void
}

export default function MyTicketsPage({ offset, onPageChange, onOpen, onCreate, onSessionExpired }: Props) {
  const [tickets, setTickets] = useState<Ticket[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)

  useEffect(() => {
    let cancelled = false
    async function loadTickets() {
      try {
        // One extra record tells us whether a next page exists, without a total count.
        const result = await getMyTickets(PAGE_SIZE + 1, offset)

        if (!cancelled) setTickets(result)
      } catch (cause) {
        if (cancelled) return

        if (cause instanceof AuthError && cause.status === 401) onSessionExpired(cause)

        setError(cause instanceof Error ? cause.message : 'Could not load tickets.')
      } finally {
        if (!cancelled) setIsLoading(false)
      }
    }
    void loadTickets()

    return () => { cancelled = true }
  }, [offset, retry, onSessionExpired])

  return (
    <section aria-labelledby="tickets-heading">
      <div className="ticket-toolbar">
        <div><p className="eyebrow">Customer support</p><h1 id="tickets-heading">My Tickets</h1></div>
        <button className="primary-button" onClick={onCreate}>New ticket</button>
      </div>
      {isLoading ? <p role="status">Loading tickets...</p> : error ? (
        <div>
          <p className="error-message" role="alert">{error}</p>
          <button className="secondary-button" onClick={() => {
            setError(''); setIsLoading(true); setRetry(retry + 1)
          }}>Try again</button>
        </div>
      ) : (
        <>
          {tickets.length === 0 ? <p className="description">{offset === 0
            ? 'No tickets yet. Create a ticket when you need help.'
            : 'No tickets on this page. Go back to see earlier results.'}</p> : (
            <ul className="ticket-list">
              {tickets.slice(0, PAGE_SIZE).map(ticket => (
                <li key={ticket.id}>
                  <button className="ticket-row" onClick={() => onOpen(ticket.id)}>
                    <span className="ticket-meta">#{ticket.number} · {ticket.status.replaceAll('_', ' ')} · {ticket.priority}</span>
                    <span className="ticket-subject">{ticket.subject}</span>
                    <span className="ticket-meta">Last updated: {new Date(ticket.updated_at).toLocaleString()}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          <nav className="ticket-pagination" aria-label="Ticket pages">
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
