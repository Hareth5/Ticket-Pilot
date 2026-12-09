import { authenticatedRequest } from '../auth'
import type { Category, Ticket, TicketCreate } from './types'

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
