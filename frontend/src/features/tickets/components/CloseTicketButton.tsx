import { useEffect, useRef, useState } from 'react'
import { AuthError } from '../../auth'
import { updateTicketStatus } from '../api'
import type { Ticket } from '../types'

type Props = {
  ticket: Ticket
  onClosed: (ticket: Ticket) => void
  onRefresh: () => void
  onSessionExpired: (error: Error) => void
}

export default function CloseTicketButton({ ticket, onClosed, onRefresh, onSessionExpired }: Props) {
  const [confirming, setConfirming] = useState(false)
  const [isClosing, setIsClosing] = useState(false)
  const [error, setError] = useState('')
  const pending = useRef(false)
  const active = useRef(false)
  useEffect(() => {
    active.current = true

    return () => { active.current = false }
  }, [])

  async function close() {
    if (pending.current) return

    pending.current = true
    setIsClosing(true); setError('')

    try {
      const result = await updateTicketStatus(ticket.id, 'closed')

      if (active.current) onClosed(result)
    } catch (cause) {
      if (!active.current) return

      if (cause instanceof AuthError && cause.status === 401) onSessionExpired(cause)

      setError(cause instanceof Error ? cause.message : 'Could not close this ticket.')

      if (cause instanceof AuthError && [403, 409].includes(cause.status)) onRefresh()
    } finally {
      pending.current = false

      if (active.current) setIsClosing(false)
    }
  }

  if (ticket.status !== 'resolved') return null

  return <div className="ticket-claim">
    {!confirming ? <button type="button" className="secondary-button" onClick={() => setConfirming(true)}>Close ticket</button> : (
      <div role="group" aria-label="Confirm ticket closure">
        <p>Confirm that your issue is solved. Closing is final; replies and reopening will be unavailable.</p>
        <div className="ticket-form-actions">
          <button type="button" className="primary-button" disabled={isClosing} onClick={() => void close()}>{isClosing ? 'Closing...' : 'Confirm close'}</button>
          <button type="button" className="secondary-button" disabled={isClosing} onClick={() => { setConfirming(false); setError('') }}>Cancel</button>
        </div>
      </div>
    )}
    {error && <p className="error-message" role="alert">{error}</p>}
  </div>
}
