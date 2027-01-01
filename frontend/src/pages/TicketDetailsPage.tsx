import { useEffect, useState } from 'react'
import { AuthError } from '../features/auth'
import { getTicket } from '../features/tickets'
import type { Ticket } from '../features/tickets'
import TicketConversation from '../features/tickets/components/TicketConversation'
import AssignTicketButton from '../features/tickets/components/AssignTicketButton'
import TicketWorkflow from '../features/tickets/components/TicketWorkflow'
import CloseTicketButton from '../features/tickets/components/CloseTicketButton'
import ReopenTicketButton from '../features/tickets/components/ReopenTicketButton'

type Props = {
  ticketId: string
  justCreated: boolean
  onBack: () => void
  onSessionExpired: (error: Error) => void
  isAgent?: boolean
  agentId?: string
}

export default function TicketDetailsPage({ ticketId, justCreated, onBack, onSessionExpired, isAgent = false, agentId }: Props) {
  const [ticket, setTicket] = useState<Ticket | null>(null)
  const [error, setError] = useState('')
  const [isLoading, setIsLoading] = useState(true)
  const [retry, setRetry] = useState(0)
  const [activityRevision, setActivityRevision] = useState(0)
  const [activityError, setActivityError] = useState('')
  const [assignmentNotice, setAssignmentNotice] = useState('')
  const [closureNotice, setClosureNotice] = useState('')
  const [reopenNotice, setReopenNotice] = useState('')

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

  useEffect(() => {
    if (activityRevision === 0) return

    let cancelled = false
    async function reloadDetails() {
      try {
        const result = await getTicket(ticketId)

        if (!cancelled) { setTicket(result); setActivityError('') }
      } catch (cause) {
        if (cancelled) return

        if (cause instanceof AuthError && cause.status === 401) onSessionExpired(cause)

        setActivityError('Could not refresh ticket details.')
      }
    }
    void reloadDetails()

    return () => { cancelled = true }
  }, [activityRevision, ticketId, onSessionExpired])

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
          {closureNotice && <p className="success-message" role="status">{closureNotice}</p>}
          {reopenNotice && <p className="success-message" role="status">{reopenNotice}</p>}
          {!isAgent && <ReopenTicketButton ticket={ticket} onSessionExpired={onSessionExpired}
            onReopened={reopened => { setTicket(reopened); setClosureNotice(''); setReopenNotice('Ticket reopened. You can reply below.') }}
            onRefresh={() => setActivityRevision(value => value + 1)} />}
          {!isAgent && <CloseTicketButton ticket={ticket} onSessionExpired={onSessionExpired}
            onClosed={closed => { setTicket(closed); setReopenNotice(''); setClosureNotice('Ticket closed.') }}
            onRefresh={() => setActivityRevision(value => value + 1)} />}
          {assignmentNotice && <p className="success-message" role="status">{assignmentNotice}</p>}
          {isAgent && <AssignTicketButton ticket={ticket} onSessionExpired={onSessionExpired}
            onAssigned={assigned => { setTicket(assigned); setAssignmentNotice('Ticket assigned to you.') }} />}
          <dl className="profile-details ticket-details">
            <div><dt>Status</dt><dd>{ticket.status.replaceAll('_', ' ')}</dd></div>
            <div><dt>Priority</dt><dd>{ticket.priority}</dd></div>
            <div><dt>Created</dt><dd>{new Date(ticket.created_at).toLocaleString()}</dd></div>
            <div><dt>Updated</dt><dd>{new Date(ticket.updated_at).toLocaleString()}</dd></div>
            {ticket.resolved_at && <div><dt>Resolved</dt><dd>{new Date(ticket.resolved_at).toLocaleString()}</dd></div>}
          </dl>
          <h2>Description</h2>
          <p className="ticket-body">{ticket.body}</p>
          {isAgent && agentId && <TicketWorkflow ticket={ticket} agentId={agentId} onChanged={setTicket}
            onRefresh={() => setActivityRevision(value => value + 1)} onSessionExpired={onSessionExpired} />}
          {activityError && <div><p className="error-message" role="alert">{activityError}</p>
            <button className="secondary-button" onClick={() => setActivityRevision(value => value + 1)}>Retry ticket details</button></div>}
          <TicketConversation ticketId={ticket.id} status={ticket.status} isAgent={isAgent}
            onSessionExpired={onSessionExpired} onMessageSent={() => setActivityRevision(value => value + 1)} />
        </>
      )}
    </section>
  )
}
