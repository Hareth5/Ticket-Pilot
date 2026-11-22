import type { User } from '../features/auth'

type Props = {
  user: User
  action: 'login' | 'register' | 'refresh' | 'logout' | null
  error: string
  onRefresh: () => Promise<void>
  onLogout: () => Promise<void>
}

function HomePage({ user, action, error, onRefresh, onLogout }: Props) {
  return (
    <section className="auth-card" aria-labelledby="profile-heading">
      <p className="eyebrow">Your account</p>
      <h1 id="profile-heading">Welcome, {user.full_name}</h1>
      <p className="description">You’re signed in to TicketPilot.</p>
      <dl className="profile-details">
        <div><dt>Email</dt><dd>{user.email}</dd></div>
        <div><dt>Role</dt><dd className="role-value">{user.role}</dd></div>
      </dl>
      {error && <p className="error-message" role="alert">{error}</p>}
      <div className="profile-actions">
        <button className="secondary-button" type="button" disabled={action !== null} onClick={onRefresh}>
          {action === 'refresh' ? 'Loading profile…' : 'Refresh profile'}
        </button>
        <button className="primary-button" type="button" disabled={action !== null} onClick={onLogout}>
          {action === 'logout' ? 'Signing out…' : 'Sign out'}
        </button>
      </div>
    </section>
  )
}

export default HomePage
