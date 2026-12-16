import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { AuthError } from '../features/auth'
import { createAgent, getAdminTeams } from '../features/admin/api'
import type { TeamOption } from '../features/admin/api'

type Props = { onSessionExpired: (error: Error) => void }

export default function AgentsPage({ onSessionExpired }: Props) {
  const [teams, setTeams] = useState<TeamOption[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [retry, setRetry] = useState(0)
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [teamId, setTeamId] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const pending = useRef(false)
  const active = useRef(false)

  useEffect(() => {
    active.current = true
    return () => { active.current = false }
  }, [])

  useEffect(() => {
    let cancelled = false
    async function loadTeams() {
      try {
        const result = await getAdminTeams()
        if (!cancelled) setTeams(result)
      } catch (cause) {
        if (cancelled) return
        if (cause instanceof AuthError && cause.status === 401) onSessionExpired(cause)
        setLoadError(cause instanceof Error ? cause.message : 'Could not load teams.')
      } finally {
        if (!cancelled) setIsLoading(false)
      }
    }
    void loadTeams()
    return () => { cancelled = true }
  }, [retry, onSessionExpired])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (pending.current) return
    setError('')
    setNotice('')
    if (!fullName.trim() || !email.trim() || !teamId || password.length < 8 || password.length > 1024) {
      setError('Enter a name, valid email, password of 8–1024 characters, and select a team.')
      return
    }
    pending.current = true
    setIsSubmitting(true)
    try {
      const agent = await createAgent({ full_name: fullName, email, password, team_id: teamId })
      if (!active.current) return
      setNotice(`Agent ${agent.full_name} (${agent.email}) created. They can now sign in.`)
      setFullName(''); setEmail(''); setPassword(''); setTeamId('')
    } catch (cause) {
      if (!active.current) return
      if (cause instanceof AuthError && cause.status === 401) onSessionExpired(cause)
      setError(cause instanceof Error ? cause.message : 'Could not create the agent.')
    } finally {
      pending.current = false
      if (active.current) setIsSubmitting(false)
    }
  }

  return <section aria-labelledby="agents-heading">
    <p className="eyebrow">Administration</p><h1 id="agents-heading">Agents</h1>
    <p className="description">Create an agent and assign them to an existing team.</p>
    {isLoading ? <p role="status">Loading teams...</p> : loadError ? <div>
      <p className="error-message" role="alert">{loadError}</p>
      <button className="secondary-button" onClick={() => { setLoadError(''); setIsLoading(true); setRetry(value => value + 1) }}>Try again</button>
    </div> : teams.length === 0 ? <p className="description">No teams are available. A team must exist before creating an agent.</p> : null}
    {notice && <p className="success-message" role="status">{notice}</p>}
    <form onSubmit={submit}>
      <fieldset className="ticket-fields" disabled={isLoading || !!loadError || teams.length === 0 || isSubmitting}>
        <div className="form-field"><label htmlFor="agent-name">Full name</label>
          <input id="agent-name" autoComplete="off" value={fullName} maxLength={255} required onChange={e => setFullName(e.target.value)} /></div>
        <div className="form-field"><label htmlFor="agent-email">Email</label>
          <input id="agent-email" type="email" autoComplete="off" value={email} maxLength={255} required onChange={e => setEmail(e.target.value)} /></div>
        <div className="form-field"><label htmlFor="agent-password">Password</label>
          <input id="agent-password" type="password" autoComplete="new-password" value={password} minLength={8} maxLength={1024} required
            aria-describedby="agent-password-help" onChange={e => setPassword(e.target.value)} />
          <span id="agent-password-help" className="field-help">8–1024 characters.</span></div>
        <div className="form-field"><label htmlFor="agent-team">Team</label>
          <select id="agent-team" value={teamId} required onChange={e => setTeamId(e.target.value)}>
            <option value="">Choose a team</option>
            {teams.map(team => <option key={team.id} value={team.id}>{team.name}</option>)}
          </select></div>
        <button className="primary-button" type="submit">{isSubmitting ? 'Creating agent...' : 'Create agent'}</button>
      </fieldset>
      {error && <p className="error-message" role="alert">{error}</p>}
    </form>
  </section>
}
