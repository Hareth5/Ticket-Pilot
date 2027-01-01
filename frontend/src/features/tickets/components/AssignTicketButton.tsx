import { useEffect, useRef, useState } from 'react'
import { AuthError } from '../../auth'
import { assignTicketToMe } from '../api'
import type { Ticket } from '../types'

type Props = {
  ticket: Ticket
  onAssigned: (ticket: Ticket) => void
  onSessionExpired: (error: Error) => void
}

export default function AssignTicketButton({ ticket, onAssigned, onSessionExpired }: Props) {
  const [isAssigning, setIsAssigning] = useState(false)
  const [error, setError] = useState('')
  const pending = useRef(false)
  const active = useRef(false)
  useEffect(() => {
    active.current = true

    return () => { active.current = false }
  }, [])

  async function assign() {
    if (pending.current) return

    pending.current = true
    setIsAssigning(true)
    setError('')

    try {
      const result = await assignTicketToMe(ticket.id)

      if (active.current) onAssigned(result)
    } catch (cause) {
      if (!active.current) return

      if (cause instanceof AuthError && cause.status === 401) onSessionExpired(cause)

      setError(cause instanceof Error ? cause.message : 'Could not assign this ticket.')
    } finally {
      pending.current = false

      if (active.current) setIsAssigning(false)
    }
  }

  if (ticket.status !== 'open' || ticket.assigned_agent_id !== null) return null

  return <div className="ticket-claim">
    <button type="button" className="secondary-button" disabled={isAssigning} onClick={assign}>
      {isAssigning ? 'Assigning...' : 'Assign to me'}
    </button>
    {error && <p className="error-message" role="alert">{error}</p>}
  </div>
}
