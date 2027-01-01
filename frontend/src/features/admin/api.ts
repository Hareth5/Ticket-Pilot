import { authenticatedRequest } from '../auth'
import type { User } from '../auth'

export type TeamOption = { id: string; name: string }
export type Category = { id: string; name: string; description: string | null; team_id: string; is_active: boolean }

export async function getAdminCategories(): Promise<Category[]> {
  return (await authenticatedRequest('/admin/categories')).json()
}

export async function getCategoryTeams(): Promise<TeamOption[]> {
  return (await authenticatedRequest('/admin/teams?eligible_for_categories=true')).json()
}

export async function saveCategory(data: { name: string; description: string | null; is_active: boolean; team_id?: string }, id?: string): Promise<Category> {
  return (await authenticatedRequest(id ? `/admin/categories/${id}` : '/admin/categories', {
    method: id ? 'PATCH' : 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })).json()
}
export type AgentCreate = { full_name: string; email: string; password: string; team_id: string }
export type AgentUpdate = Partial<Omit<AgentCreate, 'password'> & { is_active: boolean }>

export async function getAdminTeams(): Promise<TeamOption[]> {
  const response = await authenticatedRequest('/admin/teams')
  return response.json()
}

export async function saveTeam(name: string, id?: string): Promise<TeamOption> {
  const response = await authenticatedRequest(id ? `/admin/teams/${id}` : '/admin/teams', {
    method: id ? 'PATCH' : 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name }),
  })

  return response.json()
}

export async function deleteTeam(id: string): Promise<void> {
  await authenticatedRequest(`/admin/teams/${id}`, { method: 'DELETE' })
}

export async function getAdminAgents(): Promise<User[]> {
  const response = await authenticatedRequest('/admin/users')
  return response.json()
}

export async function createAgent(data: AgentCreate): Promise<User> {
  const response = await authenticatedRequest('/admin/users', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...data, email: data.email.trim() }),
  })

  return response.json()
}

export async function updateAgent(id: string, data: AgentUpdate): Promise<User> {
  const response = await authenticatedRequest(`/admin/users/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })

  return response.json()
}
