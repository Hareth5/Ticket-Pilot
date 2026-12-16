import { authenticatedRequest } from '../auth'
import type { User } from '../auth'

export type TeamOption = { id: string; name: string }
export type AgentCreate = { full_name: string; email: string; password: string; team_id: string }

export async function getAdminTeams(): Promise<TeamOption[]> {
  const response = await authenticatedRequest('/admin/teams')
  return response.json()
}

export async function createAgent(data: AgentCreate): Promise<User> {
  const response = await authenticatedRequest('/admin/users', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...data, email: data.email.trim() }),
  })
  return response.json()
}
