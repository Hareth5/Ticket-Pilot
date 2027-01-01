import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { AuthError } from '../auth'
import type { User } from '../auth'
import { updateAgent } from './api'
import type { AgentUpdate, TeamOption } from './api'

type Props = {
  agent: User
  teams: TeamOption[]
  onSaved: (agent: User) => void
  onCancel: () => void
  onSessionExpired: (error: Error) => void
}

export default function AgentEditForm({ agent, teams, onSaved, onCancel, onSessionExpired }: Props) {
  const [teamId, setTeamId] = useState(agent.team_id ?? '')
  const [isActive, setIsActive] = useState(agent.is_active)
  const [isSaving, setIsSaving] = useState(false)
  const [error, setError] = useState('')
  const pending = useRef(false)
  const heading = useRef<HTMLHeadingElement>(null)
  const transferring = teamId !== (agent.team_id ?? '') || (agent.is_active && !isActive)

  useEffect(() => { heading.current?.focus() }, [])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    if (pending.current) return

    setError('')
    const form = new FormData(event.currentTarget)
    const fullName = String(form.get('full_name') ?? '').trim()
    const email = String(form.get('email') ?? '').trim()

    if (!fullName || !email || !teamId) {
      setError('Enter a name and email, and choose an existing team.')
      return
    }

    const changes: AgentUpdate = {}
    if (fullName !== agent.full_name.trim()) changes.full_name = fullName
    if (email !== agent.email) changes.email = email
    if (teamId !== agent.team_id) changes.team_id = teamId
    if (isActive !== agent.is_active) changes.is_active = isActive
    if (Object.keys(changes).length === 0) {
      onCancel()
      return
    }

    pending.current = true
    setIsSaving(true)

    try {
      onSaved(await updateAgent(agent.id, changes))
    } catch (cause) {
      if (cause instanceof AuthError && cause.status === 401) onSessionExpired(cause)

      setError(cause instanceof Error ? cause.message : 'Could not update the agent.')
    } finally {
      pending.current = false
      setIsSaving(false)
    }
  }

  return <section aria-labelledby="agent-edit-heading" className="agent-edit">
    <h2 id="agent-edit-heading" ref={heading} tabIndex={-1}>Edit {agent.full_name}</h2>
    <form onSubmit={submit}>
      <fieldset className="ticket-fields" disabled={isSaving}>
        <div className="form-field">
          <label htmlFor="agent-edit-name">Full name</label>
          <input id="agent-edit-name" name="full_name" defaultValue={agent.full_name} maxLength={255} required />
        </div>
        <div className="form-field">
          <label htmlFor="agent-edit-email">Email</label>
          <input id="agent-edit-email" name="email" type="email" defaultValue={agent.email} maxLength={255} required />
        </div>
        <div className="form-field">
          <label htmlFor="agent-edit-team">Team</label>
          <select id="agent-edit-team" value={teamId} onChange={event => setTeamId(event.target.value)} required>
            <option value="">Choose a team</option>
            {teams.map(team => <option key={team.id} value={team.id}>{team.name}</option>)}
          </select>
        </div>
        <div className="form-field">
          <label htmlFor="agent-edit-status">Account status</label>
          <select id="agent-edit-status" value={isActive ? 'active' : 'inactive'}
            onChange={event => setIsActive(event.target.value === 'active')}>
            <option value="active">Active</option>
            <option value="inactive">Inactive</option>
          </select>
        </div>
        {transferring && <p className="field-help">
          Tickets that are not closed will be reassigned to active agents in their current team.
          A team must keep at least one active agent.
        </p>}
        <div className="ticket-form-actions">
          <button type="submit" className="primary-button">{isSaving ? 'Saving...' : 'Save changes'}</button>
          <button type="button" className="secondary-button" onClick={onCancel}>Cancel</button>
        </div>
      </fieldset>
      {error && <p className="error-message" role="alert">{error}</p>}
    </form>
  </section>
}
