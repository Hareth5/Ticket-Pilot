export type Category = { id: string; name: string }

export type TicketCreate = {
  subject: string
  body: string
  category_id: string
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
