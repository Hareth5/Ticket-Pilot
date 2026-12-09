import { useEffect, useState } from 'react'
import { AuthError } from '../features/auth'
import { getTicket } from '../features/tickets'
import type { Ticket } from '../features/tickets'

type Props = {
  ticketId: string
  justCreated: boolean
  onBack: () => void
  onSessionExpired: (error: Error) => void
}

export default function TicketDetailsPage({ ticketId, justCreated, onBack, onSessionExpired }: Props) {
  const [ticket, setTicket] = useState<Ticket | null>(null)
  const [error, setError] = useState('')
  const [isLoading, setIsLoading] = useState(true)
  const [retry, setRetry] = useState(0)

  useEffect(() => {
    let cancelled = false
    async function loadTicket() {
      try {
        const result = await getTicket(ticketId)
        if (!cancelled) setTicket(result)
      } catch (cause) {
        if (cancelled) return
        if (cause instanceof AuthError && cause.status === 401) onSessionExpired(cause)
        setError(cause instanceof AuthError && cause.status === 404
          ? 'This ticket was not found or is not available to your account.'
          : cause instanceof Error ? cause.message : 'Could not load this ticket.')
      } finally {
        if (!cancelled) setIsLoading(false)
      }
    }
    void loadTicket()
    return () => { cancelled = true }
  }, [ticketId, retry, onSessionExpired])

  return (
    <section aria-labelledby="detail-heading">
      <button type="button" className="secondary-button ticket-back" onClick={onBack}>
        Back
      </button>
      {justCreated && <p className="success-message" role="status">Ticket created successfully.</p>}
      {isLoading ? <p role="status">Loading ticket...</p> : error ? (
        <div>
          <h1 id="detail-heading">Ticket unavailable</h1>
          <p className="error-message" role="alert">{error}</p>
          <button className="secondary-button" onClick={() => {
            setError(''); setIsLoading(true); setRetry(retry + 1)
          }}>Try again</button>
        </div>
      ) : ticket && (
        <>
          <p className="eyebrow">Ticket #{ticket.number}</p>
          <h1 id="detail-heading">{ticket.subject}</h1>
          <dl className="profile-details ticket-details">
            <div><dt>Status</dt><dd>{ticket.status.replaceAll('_', ' ')}</dd></div>
            <div><dt>Priority</dt><dd>{ticket.priority}</dd></div>
            <div><dt>Created</dt><dd>{new Date(ticket.created_at).toLocaleString()}</dd></div>
            <div><dt>Updated</dt><dd>{new Date(ticket.updated_at).toLocaleString()}</dd></div>
          </dl>
          <h2>Description</h2>
          <p className="ticket-body">{ticket.body}</p>
        </>
      )}
    </section>
  )
}
