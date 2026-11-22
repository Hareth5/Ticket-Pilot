export type RegisterData = {
  full_name: string
  email: string
  password: string
}

export type TokenPair = {
  access_token: string
  refresh_token: string
  refresh_expires_at: string
  token_type: 'bearer'
}

export type User = {
  id: string
  email: string
  full_name: string
  role: 'customer' | 'agent' | 'admin'
  team_id: string | null
  is_active: boolean
  created_at: string
}
