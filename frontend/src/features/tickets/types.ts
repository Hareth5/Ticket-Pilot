export type Category = { id: string; name: string }

export type TicketEvent = {
  id: string
  ticket_id: string
  actor_id: string | null
  actor_name: string | null
  event_type: string
  old_value: unknown
  new_value: unknown
  created_at: string
}

export type TicketCreate = {
  subject: string
  body: string
  category_id: string
}

export type TicketMessage = {
  id: string
  ticket_id: string
  author_id: string
  author_name: string
  author_role: 'customer' | 'agent' | 'admin'
  body: string
  is_internal_note: boolean
  created_at: string
}

export type Ticket = {
  id: string
  number: number
  customer_id: string
  assigned_agent_id: string | null
  team_id: string
  category_id: string | null
  subject: string
  body: string
  status: 'open' | 'in_progress' | 'waiting_on_customer' | 'resolved' | 'closed'
  priority: 'low' | 'medium' | 'high' | 'urgent'
  sentiment: 'positive' | 'neutral' | 'negative' | null
  ai_summary: string | null
  ai_status: 'pending' | 'done' | 'failed'
  created_at: string
  updated_at: string
  resolved_at: string | null
}
