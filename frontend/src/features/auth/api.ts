import type { RegisterData, TokenPair, User } from './types'

const API_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/+$/, '')

export const TOKEN_STORAGE_KEY = 'ticketpilot.tokens'
let refreshPromise: Promise<void> | null = null

export class AuthError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export function clearSession() {
  localStorage.removeItem(TOKEN_STORAGE_KEY)
}

export function getStoredTokens(): TokenPair | null {
  const stored = localStorage.getItem(TOKEN_STORAGE_KEY)

  if (!stored) return null

  try {
    const value = JSON.parse(stored)

    if (value && typeof value.access_token === 'string' && typeof value.refresh_token === 'string'
      && typeof value.refresh_expires_at === 'string' && value.token_type === 'bearer') {
      return value as TokenPair
    }
  } catch {
    // Discard malformed saved data instead of breaking the login screen.
  }

  clearSession()

  return null
}

function saveTokens(tokens: TokenPair) {
  localStorage.setItem(TOKEN_STORAGE_KEY, JSON.stringify(tokens))
}

async function request(path: string, options: RequestInit = {}): Promise<Response> {
  let response: Response

  try {
    response = await fetch(`${API_URL}/api${path}`, { ...options, cache: 'no-store' })
  } catch {
    throw new Error('Could not reach the server. Check your connection and try again.')
  }

  if (!response.ok) {
    const body = await response.json().catch(() => null)
    const message = typeof body?.detail === 'string'
      ? body.detail
      : response.status === 422
        ? 'Please check the form fields and try again.'
        : 'The server could not complete the request. Please try again.'
    throw new AuthError(response.status, message)
  }

  return response
}

async function refreshAccessToken(expiredAccessToken: string): Promise<void> {
  // Share one refresh request: reusing the same refresh token revokes the session.
  if (!refreshPromise) {
    const renew = async () => {
      const current = getStoredTokens()

      if (!current) throw new AuthError(401, 'Please sign in again.')

      // Another request may already have refreshed while we waited.
      if (current.access_token !== expiredAccessToken) return

      try {
        const response = await request('/auth/refresh', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ refresh_token: current.refresh_token }),
        })
        const replacement = await response.json() as TokenPair

        // Do not restore credentials if logout or another login happened meanwhile.
        if (getStoredTokens()?.refresh_token === current.refresh_token) saveTokens(replacement)
      } catch {
        // A lost response may mean the old token was consumed. Never replay it.
        clearSession()
        throw new AuthError(401, 'Your session could not be renewed. Please sign in again.')
      }
    }
    refreshPromise = renew().finally(() => { refreshPromise = null })
  }

  await refreshPromise
}

export async function authenticatedRequest(path: string, options: RequestInit = {}): Promise<Response> {
  const tokens = getStoredTokens()

  if (!tokens) throw new AuthError(401, 'Please sign in again.')

  const accessToken = tokens.access_token
  const headers = new Headers(options.headers)
  headers.set('Authorization', `Bearer ${accessToken}`)

  try {
    return await request(path, {
      ...options,
      headers,
    })
  } catch (error) {
    if (!(error instanceof AuthError) || error.status !== 401) throw error
  }

  // Another request may already have replaced this access token.
  await refreshAccessToken(accessToken)
  const latest = getStoredTokens()

  if (!latest) throw new AuthError(401, 'Please sign in again.')

  headers.set('Authorization', `Bearer ${latest.access_token}`)

  // Retry once only. A 403 or network failure never starts this refresh flow.
  return request(path, {
    ...options,
    headers,
  })
}

export async function register(data: RegisterData): Promise<User> {
  const response = await request('/auth/register', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...data, email: data.email.trim() }),
  })

  return response.json() as Promise<User>
}

export async function login(email: string, password: string): Promise<User> {
  const response = await request('/auth/login', {
    method: 'POST',
    // FastAPI's login endpoint expects form fields, with email named username.
    body: new URLSearchParams({ username: email.trim(), password }),
  })

  try {
    saveTokens(await response.json() as TokenPair)

    return await getCurrentUser()
  } catch (error) {
    clearSession()
    throw error
  }
}

export async function getCurrentUser(): Promise<User> {
  const response = await authenticatedRequest('/auth/me')

  return response.json() as Promise<User>
}

export async function logout(): Promise<void> {
  try {
    await authenticatedRequest('/auth/logout', { method: 'POST' })
  } catch (error) {
    // Already invalid credentials cannot keep the user signed in locally.
    if (!(error instanceof AuthError) || ![401, 403].includes(error.status)) throw error
  }

  clearSession()
  // Logout returns 204: there is no JSON body to parse.
}
