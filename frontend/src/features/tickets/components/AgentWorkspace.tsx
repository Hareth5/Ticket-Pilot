import { useState } from 'react'
import AgentQueuePage from '../../../pages/AgentQueuePage'
import TicketDetailsPage from '../../../pages/TicketDetailsPage'
import type { Ticket } from '../types'

type Props = { agentId: string; onSessionExpired: (error: Error) => void }

export default function AgentWorkspace({ agentId, onSessionExpired }: Props) {
  const [ticketId, setTicketId] = useState<string | null>(null)
  const [offset, setOffset] = useState(0)
  const [status, setStatus] = useState<Ticket['status'] | ''>('')
  const [priority, setPriority] = useState<Ticket['priority'] | ''>('')

  if (ticketId) return <TicketDetailsPage key={ticketId} ticketId={ticketId}
    justCreated={false} isAgent agentId={agentId} onBack={() => setTicketId(null)} onSessionExpired={onSessionExpired} />

  return <AgentQueuePage key={`${status}-${priority}-${offset}`} offset={offset}
    status={status} priority={priority} onPageChange={setOffset}
    onStatusChange={value => { setStatus(value); setOffset(0) }}
    onPriorityChange={value => { setPriority(value); setOffset(0) }}
    onOpen={setTicketId} onSessionExpired={onSessionExpired} />
}
