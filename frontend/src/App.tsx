import { useEffect, useState } from 'react'
import { AuthError, clearSession, getCurrentUser, getStoredTokens, login, logout, register } from './features/auth'
import type { RegisterData, User } from './features/auth'
import HomePage from './pages/HomePage'
import LoginPage from './pages/LoginPage'
import RegisterPage from './pages/RegisterPage'
import './styles/App.css'

function App() {
  const [user, setUser] = useState<User | null>(null)
  const [action, setAction] = useState<'login' | 'register' | 'refresh' | 'logout' | null>(null)
  const [screen, setScreen] = useState<'login' | 'register'>('login')
  const [loginEmail, setLoginEmail] = useState('')
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [isCheckingSession, setIsCheckingSession] = useState(true)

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
    <main className="auth-shell">
      <div className="brand"><span className="brand-mark" aria-hidden="true">TP</span>TicketPilot</div>
      {isCheckingSession ? (
        <section className="auth-card" role="status">Checking your session...</section>
      ) : user ? (
        <HomePage user={user} action={action} error={error} onRefresh={handleRefresh} onLogout={handleLogout} />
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
