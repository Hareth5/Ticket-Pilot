import { authenticatedRequest } from '../auth'
import type { Category, Ticket, TicketCreate, TicketMessage, TicketEvent } from './types'

export async function getCategories(): Promise<Category[]> {
  const response = await authenticatedRequest('/categories')

  return response.json()
}

export async function createTicket(data: TicketCreate): Promise<Ticket> {
  const response = await authenticatedRequest('/tickets', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })

  return response.json()
}

export async function getMyTickets(limit: number, offset: number): Promise<Ticket[]> {
  const response = await authenticatedRequest(`/tickets?limit=${limit}&offset=${offset}`)

  return response.json()
}

export async function getTicket(id: string): Promise<Ticket> {
  const response = await authenticatedRequest(`/tickets/${encodeURIComponent(id)}`)

  return response.json()
}

export async function getTeamTickets(
  limit: number, offset: number, status: Ticket['status'] | '', priority: Ticket['priority'] | '',
): Promise<Ticket[]> {
  const query = new URLSearchParams({ limit: String(limit), offset: String(offset) })

  if (status) query.set('status', status)

  if (priority) query.set('priority', priority)

  const response = await authenticatedRequest(`/tickets?${query}`)

  return response.json()
}

export async function getTicketMessages(id: string, limit: number, offset: number): Promise<TicketMessage[]> {
  const response = await authenticatedRequest(`/tickets/${encodeURIComponent(id)}/messages?limit=${limit}&offset=${offset}`)

  return response.json()
}

export async function sendTicketMessage(
  id: string, data: { body: string; is_internal_note?: boolean },
): Promise<TicketMessage> {
  const response = await authenticatedRequest(`/tickets/${encodeURIComponent(id)}/messages`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
  })

  return response.json()
}

export async function assignTicketToMe(id: string): Promise<Ticket> {
  const response = await authenticatedRequest(`/tickets/${encodeURIComponent(id)}/assign-to-me`, { method: 'POST' })

  return response.json()
}

export async function updateTicketStatus(id: string, status: 'waiting_on_customer' | 'resolved' | 'closed' | 'in_progress'): Promise<Ticket> {
  const response = await authenticatedRequest(`/tickets/${encodeURIComponent(id)}`, {
    method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ status }),
  })

  return response.json()
}

export async function getTicketEvents(id: string, limit: number, offset: number): Promise<TicketEvent[]> {
  const response = await authenticatedRequest(`/tickets/${encodeURIComponent(id)}/events?limit=${limit}&offset=${offset}`)

  return response.json()
}
