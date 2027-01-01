import { useState } from 'react'
import type { FormEvent } from 'react'

type Props = {
  isSubmitting: boolean
  error: string
  notice: string
  initialEmail: string
  onLogin: (email: string, password: string) => Promise<void>
  onRegister: () => void
}

function LoginPage({ isSubmitting, error, notice, initialEmail, onLogin, onRegister }: Props) {
  const [email, setEmail] = useState(initialEmail)
  const [password, setPassword] = useState('')

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    if (!isSubmitting) await onLogin(email, password)
  }

  return (
    <section className="auth-card" aria-labelledby="login-heading">
      <p className="eyebrow">Welcome back</p>
      <h1 id="login-heading">Sign in to your account</h1>
      <p className="description">Enter your details to continue to TicketPilot.</p>
      {notice && <p className="success-message" role="status">{notice}</p>}
      <form onSubmit={handleSubmit} aria-busy={isSubmitting} aria-describedby={error ? 'login-error' : undefined}>
        <div className="form-field">
          <label htmlFor="email">Email address</label>
          <input id="email" name="email" type="email" autoComplete="username" required
            placeholder="you@example.com" value={email} disabled={isSubmitting}
            onChange={(event) => setEmail(event.target.value)} />
        </div>
        <div className="form-field">
          <label htmlFor="password">Password</label>
          <input id="password" name="password" type="password" autoComplete="current-password" required
            value={password} disabled={isSubmitting}
            onChange={(event) => setPassword(event.target.value)} />
        </div>
        {error && <p id="login-error" className="error-message" role="alert">{error}</p>}
        <button className="primary-button" type="submit" disabled={isSubmitting}>
          {isSubmitting ? 'Signing in…' : 'Sign in'}
        </button>
      </form>
      <p className="form-note">New to TicketPilot?{' '}
        <button className="text-button" type="button" disabled={isSubmitting} onClick={onRegister}>
          Create an account
        </button>
      </p>
    </section>
  )
}

export default LoginPage