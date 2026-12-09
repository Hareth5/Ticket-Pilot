import { useState } from 'react'
import MyTicketsPage from '../../../pages/MyTicketsPage'
import CreateTicketPage from '../../../pages/CreateTicketPage'
import TicketDetailsPage from '../../../pages/TicketDetailsPage'

type Props = { onSessionExpired: (error: Error) => void }

export default function TicketsWorkspace({ onSessionExpired }: Props) {
  const [screen, setScreen] = useState<'list' | 'create' | 'details'>('list')
  const [offset, setOffset] = useState(0)
  const [ticketId, setTicketId] = useState('')
  const [justCreated, setJustCreated] = useState(false)

  if (screen === 'create') return <CreateTicketPage
    onSessionExpired={onSessionExpired} onCancel={() => setScreen('list')}
    onCreated={id => {
      setTicketId(id); setJustCreated(true); setOffset(0); setScreen('details')
    }} />

  if (screen === 'details') return <TicketDetailsPage key={ticketId} ticketId={ticketId}
    justCreated={justCreated} onSessionExpired={onSessionExpired} onBack={() => setScreen('list')} />

  return <MyTicketsPage key={offset} offset={offset} onPageChange={setOffset}
    onSessionExpired={onSessionExpired} onCreate={() => setScreen('create')}
    onOpen={id => { setTicketId(id); setJustCreated(false); setScreen('details') }} />
}
