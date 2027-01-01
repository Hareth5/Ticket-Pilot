import { useState } from 'react'
import type { FormEvent } from 'react'
import type { RegisterData } from '../features/auth'

type Props = {
  isSubmitting: boolean
  error: string
  onRegister: (data: RegisterData) => Promise<void>
  onSignIn: () => void
}

function RegisterPage({ isSubmitting, error, onRegister, onSignIn }: Props) {
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [validationError, setValidationError] = useState('')
  const message = validationError || error

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    if (isSubmitting) return

    setValidationError('')

    if (!fullName.trim()) {
      setValidationError('Enter your full name.')
      return
    }

    if (password !== confirmation) {
      setValidationError('Passwords do not match.')
      return
    }

    // Confirmation stays in the browser; the API accepts only these three fields.
    await onRegister({ full_name: fullName, email, password })
  }

  return (
    <section className="auth-card" aria-labelledby="register-heading">
      <p className="eyebrow">Get started</p>
      <h1 id="register-heading">Create your account</h1>
      <p className="description">Sign up to get started with TicketPilot.</p>
      <form onSubmit={handleSubmit} aria-busy={isSubmitting}
        aria-describedby={message ? 'register-error' : undefined}
        onChange={() => setValidationError('')}>
        <div className="form-field">
          <label htmlFor="full-name">Full name</label>
          <input id="full-name" name="full_name" autoComplete="name" required maxLength={255}
            value={fullName} disabled={isSubmitting} onChange={(event) => setFullName(event.target.value)} />
        </div>
        <div className="form-field">
          <label htmlFor="register-email">Email address</label>
          <input id="register-email" name="email" type="email" autoComplete="email" required maxLength={255}
            placeholder="you@example.com" value={email} disabled={isSubmitting}
            onChange={(event) => setEmail(event.target.value)} />
        </div>
        <div className="form-field">
          <label htmlFor="register-password">Password</label>
          <input id="register-password" name="password" type="password" autoComplete="new-password"
            required minLength={8} maxLength={1024} aria-describedby="password-help"
            value={password} disabled={isSubmitting} onChange={(event) => setPassword(event.target.value)} />
          <span id="password-help" className="field-help">Use at least 8 characters.</span>
        </div>
        <div className="form-field">
          <label htmlFor="confirm-password">Confirm password</label>
          <input id="confirm-password" name="confirmation" type="password" autoComplete="new-password"
            required minLength={8} maxLength={1024} value={confirmation} disabled={isSubmitting}
            onChange={(event) => setConfirmation(event.target.value)} />
        </div>
        {message && <p id="register-error" className="error-message" role="alert">{message}</p>}
        <button className="primary-button" type="submit" disabled={isSubmitting}>
          {isSubmitting ? 'Creating account…' : 'Create account'}
        </button>
      </form>
      <p className="form-note">Already have an account?{' '}
        <button className="text-button" type="button" disabled={isSubmitting} onClick={onSignIn}>Sign in</button>
      </p>
    </section>
  )
}

export default RegisterPage
