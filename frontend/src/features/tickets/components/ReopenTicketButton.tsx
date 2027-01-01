import { useEffect, useRef, useState } from 'react'
import { AuthError } from '../../auth'
import { updateTicketStatus } from '../api'
import type { Ticket } from '../types'

type Props = {
  ticket: Ticket
  onReopened: (ticket: Ticket) => void
  onRefresh: () => void
  onSessionExpired: (error: Error) => void
}

export default function ReopenTicketButton({ ticket, onReopened, onRefresh, onSessionExpired }: Props) {
  const [confirming, setConfirming] = useState(false)
  const [isReopening, setIsReopening] = useState(false)
  const [error, setError] = useState('')
  const active = useRef(false)
  const pending = useRef(false)
  useEffect(() => {
    active.current = true

    return () => { active.current = false }
  }, [])

  async function reopen() {
    if (pending.current) return

    pending.current = true
    setIsReopening(true); setError('')

    try {
      const result = await updateTicketStatus(ticket.id, 'in_progress')

      if (active.current) onReopened(result)
    } catch (cause) {
      if (!active.current) return

      if (cause instanceof AuthError && cause.status === 401) onSessionExpired(cause)

      setError(cause instanceof Error ? cause.message : 'Could not reopen this ticket.')

      if (cause instanceof AuthError && [403, 409].includes(cause.status)) onRefresh()
    } finally {
      pending.current = false

      if (active.current) setIsReopening(false)
    }
  }

  if (ticket.status !== 'resolved') return null

  return <div className="ticket-claim">
    {!confirming ? <button type="button" className="secondary-button" onClick={() => setConfirming(true)}>Reopen ticket</button> : (
      <div role="group" aria-label="Confirm ticket reopening">
        <p>Reopen this issue with the same support agent? You can send a reply afterward.</p>
        <div className="ticket-form-actions">
          <button type="button" className="primary-button" disabled={isReopening} onClick={() => void reopen()}>{isReopening ? 'Reopening...' : 'Confirm reopen'}</button>
          <button type="button" className="secondary-button" disabled={isReopening} onClick={() => { setConfirming(false); setError('') }}>Cancel</button>
        </div>
      </div>
    )}
    {error && <p className="error-message" role="alert">{error}</p>}
  </div>
}
