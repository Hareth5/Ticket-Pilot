import { useCallback, useEffect, useState } from 'react'
import { AuthError, clearSession, getCurrentUser, getStoredTokens, login, logout, register } from './features/auth'
import type { RegisterData, User } from './features/auth'
import HomePage from './pages/HomePage'
import LoginPage from './pages/LoginPage'
import RegisterPage from './pages/RegisterPage'
import TicketsWorkspace from './features/tickets/components/TicketsWorkspace'
import AgentWorkspace from './features/tickets/components/AgentWorkspace'
import AgentsPage from './pages/AgentsPage'
import TeamsPage from './pages/TeamsPage'
import CategoriesPage from './pages/CategoriesPage'
import KnowledgeBasePage from './pages/KnowledgeBasePage'
import AdminStatsPage from './pages/AdminStatsPage'
import './styles/App.css'

function App() {
  const [user, setUser] = useState<User | null>(null)
  const [action, setAction] = useState<'login' | 'register' | 'refresh' | 'logout' | null>(null)
  const [screen, setScreen] = useState<'login' | 'register'>('login')
  const [loginEmail, setLoginEmail] = useState('')
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [isCheckingSession, setIsCheckingSession] = useState(true)
  const [signedInScreen, setSignedInScreen] = useState<'tickets' | 'account' | 'teams' | 'categories' | 'kb' | 'stats'>('tickets')
  const [ticketsVisit, setTicketsVisit] = useState(0)

  const handleSessionExpired = useCallback((cause: Error) => {
    clearSession()
    setUser(null)
    setScreen('login')
    setError(cause.message)
  }, [])

  useEffect(() => {
    let check = 0

    async function restoreSession() {
      const currentCheck = ++check

      try {
        // Always validate the saved credentials with the server before showing a profile.
        const restoredUser = await (getStoredTokens() ? getCurrentUser() : Promise.resolve(null))

        if (currentCheck !== check) return

        setUser(restoredUser)
        setError('')
      } catch (cause) {
        if (currentCheck !== check) return

        if (cause instanceof AuthError && [401, 403].includes(cause.status)) clearSession()

        setUser(null)
        setError(cause instanceof Error ? cause.message : 'Could not restore your session.')
      } finally {
        if (currentCheck === check) setIsCheckingSession(false)
      }
    }

    void restoreSession()

    return () => {
      check++ // Ignore responses from an older check or an unmounted component.
    }
  }, [])

  function changeScreen(next: 'login' | 'register') {
    setError('')
    setNotice('')
    setScreen(next)
  }

  async function handleRegister(data: RegisterData) {
    setAction('register')
    setError('')

    try {
      const account = await register(data)
      // Registration creates an account, not tokens. Sign in through /login next.
      setLoginEmail(account.email)
      setNotice('Account created. Sign in with your new email and password.')
      setScreen('login')
    } catch (cause) {
      showError(cause)
    } finally {
      setAction(null)
    }
  }

  function showError(cause: unknown) {
    setError(cause instanceof Error ? cause.message : 'Something went wrong. Please try again.')

    if (cause instanceof AuthError && [401, 403].includes(cause.status)) {
      clearSession()
      setUser(null)
    }
  }

  async function handleLogin(email: string, password: string) {
    setAction('login')
    setError('')
    setNotice('')

    try {
      setUser(await login(email, password))
      setSignedInScreen('tickets')
    } catch (cause) {
      showError(cause)
    } finally {
      setAction(null)
    }
  }

  async function handleRefresh() {
    setAction('refresh')
    setError('')

    try {
      setUser(await getCurrentUser())
    } catch (cause) {
      showError(cause)
    } finally {
      setAction(null)
    }
  }

  async function handleLogout() {
    setAction('logout')
    setError('')

    try {
      await logout()
      setUser(null)
      setScreen('login')
    } catch (cause) {
      showError(cause)
    } finally {
      setAction(null)
    }
  }

  return (
    <main className={`auth-shell${user ? ' customer-shell' : ''}`}>
      <div className="brand"><span className="brand-mark" aria-hidden="true">TP</span>TicketPilot</div>
      {isCheckingSession ? (
        <section className="auth-card" role="status">Checking your session...</section>
      ) : user ? (
        <div className="ticket-shell">
          <nav className="ticket-navigation" aria-label="Account navigation">
            <button className="secondary-button" aria-current={signedInScreen === 'tickets' ? 'page' : undefined}
              onClick={() => {
                setSignedInScreen('tickets')
                // Reset the ticket view even when already inside its details or form.
                setTicketsVisit(visit => visit + 1)
              }}>{user.role === 'admin' ? 'Agents' : user.role === 'agent' ? 'Team queue' : 'My tickets'}</button>
            {user.role === 'admin' && <button className="secondary-button"
              aria-current={signedInScreen === 'teams' ? 'page' : undefined}
              onClick={() => setSignedInScreen('teams')}>Teams</button>}
            {user.role === 'admin' && <button className="secondary-button"
              aria-current={signedInScreen === 'categories' ? 'page' : undefined}
              onClick={() => setSignedInScreen('categories')}>Categories</button>}
            {user.role === 'admin' && <button className="secondary-button"
              aria-current={signedInScreen === 'kb' ? 'page' : undefined}
              onClick={() => setSignedInScreen('kb')}>Knowledge base</button>}
            {user.role === 'admin' && <button className="secondary-button"
              aria-current={signedInScreen === 'stats' ? 'page' : undefined}
              onClick={() => setSignedInScreen('stats')}>Dashboard</button>}
            <button className="secondary-button" aria-current={signedInScreen === 'account' ? 'page' : undefined}
              onClick={() => setSignedInScreen('account')}>My account</button>
          </nav>
          {signedInScreen === 'tickets' ? (
            <div className="ticket-card">{user.role === 'admin'
              ? <AgentsPage key={`${user.id}-${ticketsVisit}`} onSessionExpired={handleSessionExpired} />
              : user.role === 'agent'
              ? <AgentWorkspace key={`${user.id}-${ticketsVisit}`} agentId={user.id} onSessionExpired={handleSessionExpired} />
              : <TicketsWorkspace key={`${user.id}-${ticketsVisit}`} onSessionExpired={handleSessionExpired} />}</div>
          ) : signedInScreen === 'teams' && user.role === 'admin'
            ? <div className="ticket-card"><TeamsPage key={user.id} onSessionExpired={handleSessionExpired} /></div>
            : signedInScreen === 'categories' && user.role === 'admin'
            ? <div className="ticket-card"><CategoriesPage key={user.id} onSessionExpired={handleSessionExpired} /></div>
            : signedInScreen === 'kb' && user.role === 'admin'
            ? <div className="ticket-card"><KnowledgeBasePage key={user.id} onSessionExpired={handleSessionExpired} /></div>
            : signedInScreen === 'stats' && user.role === 'admin'
            ? <div className="ticket-card"><AdminStatsPage key={user.id} onSessionExpired={handleSessionExpired} /></div>
            : <HomePage user={user} action={action} error={error} onRefresh={handleRefresh} onLogout={handleLogout} />}
        </div>
      ) : screen === 'register' ? (
        <RegisterPage isSubmitting={action === 'register'} error={error}
          onRegister={handleRegister} onSignIn={() => changeScreen('login')} />
      ) : (
        <LoginPage isSubmitting={action === 'login'} error={error} notice={notice}
          initialEmail={loginEmail} onLogin={handleLogin} onRegister={() => changeScreen('register')} />
      )}
    </main>
  )
}

export default App
