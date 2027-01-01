import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { AuthError } from '../features/auth'
import { deleteTeam, getAdminTeams, saveTeam } from '../features/admin/api'
import type { TeamOption } from '../features/admin/api'

type Props = { onSessionExpired: (error: Error) => void }
type Selection = { action: 'rename' | 'delete'; team: TeamOption }

export default function TeamsPage({ onSessionExpired }: Props) {
  const [teams, setTeams] = useState<TeamOption[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [retry, setRetry] = useState(0)
  const [selection, setSelection] = useState<Selection | null>(null)
  const [name, setName] = useState('')
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [isSaving, setIsSaving] = useState(false)
  const pending = useRef(false)
  const form = useRef<HTMLFormElement>(null)

  useEffect(() => {
    let cancelled = false
    async function load() {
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
    void load()

    return () => { cancelled = true }
  }, [retry, onSessionExpired])

  function choose(next: Selection | null) {
    setSelection(next)
    setName(next?.action === 'rename' ? next.team.name : '')
    setError('')
    setNotice('')

    if (next) form.current?.scrollIntoView({ block: 'nearest' })

    if (next?.action === 'rename') form.current?.querySelector('input')?.focus()
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    if (pending.current) return

    setError('')
    setNotice('')

    if (selection?.action !== 'delete' && !name.trim()) {
      setError('Enter a team name.')
      return
    }

    pending.current = true
    setIsSaving(true)

    try {
      if (selection?.action === 'delete') {
        await deleteTeam(selection.team.id)
        setTeams(current => current.filter(team => team.id !== selection.team.id))
        setNotice(`Team ${selection.team.name} deleted.`)
      } else {
        const saved = await saveTeam(name.trim(), selection?.team.id)
        setTeams(current => [...current.filter(team => team.id !== saved.id), saved]
          .sort((first, second) => first.name.localeCompare(second.name) || first.id.localeCompare(second.id)))
        setNotice(`Team ${saved.name} ${selection ? 'renamed' : 'created'}.`)
      }

      setSelection(null)
      setName('')
    } catch (cause) {
      if (cause instanceof AuthError && cause.status === 401) onSessionExpired(cause)

      setError(cause instanceof Error ? cause.message : 'Could not save the team change.')
    } finally {
      pending.current = false
      setIsSaving(false)
    }
  }

  return <section aria-labelledby="teams-heading">
    <h1 id="teams-heading">Teams</h1>
    {isLoading && <p role="status">Loading teams...</p>}
    {loadError && <div>
      <p className="error-message" role="alert">{loadError}</p>
      <button className="secondary-button" onClick={() => {
        setLoadError('')
        setIsLoading(true)
        setRetry(value => value + 1)
      }}>Retry loading teams</button>
    </div>}
    {!isLoading && !loadError && <>
      {notice && <p className="success-message" role="status">{notice}</p>}
      <form ref={form} onSubmit={submit}>
        <fieldset className="ticket-fields" disabled={isSaving}>
          {selection?.action === 'delete' ? <p>Delete {selection.team.name}? Only teams without linked accounts, categories or tickets can be deleted.</p>
            : <div className="form-field">
              <label htmlFor="team-name">{selection ? 'New team name' : 'Team name'}</label>
              <input id="team-name" value={name} onChange={event => setName(event.target.value)} maxLength={100} required />
            </div>}
          <div className="ticket-form-actions">
            <button className="primary-button" type="submit">
              {isSaving ? 'Saving...' : selection?.action === 'delete' ? 'Confirm delete' : selection ? 'Save name' : 'Create team'}
            </button>
            {selection && <button type="button" className="secondary-button" onClick={() => choose(null)}>Cancel</button>}
          </div>
        </fieldset>
        {error && <p className="error-message" role="alert">{error}</p>}
      </form>
      {teams.length === 0 ? <p className="description">No teams yet.</p> : <div className="agent-table-scroll">
        <table className="agent-table" aria-labelledby="teams-heading">
          <thead><tr><th scope="col">Name</th><th scope="col">Actions</th></tr></thead>
          <tbody>{teams.map(team => <tr key={team.id}>
            <th scope="row">{team.name}</th>
            <td><div className="ticket-form-actions">
              <button className="secondary-button" disabled={isSaving} aria-label={`Rename ${team.name}`}
                onClick={() => choose({ action: 'rename', team })}>Rename</button>
              <button className="secondary-button" disabled={isSaving} aria-label={`Delete ${team.name}`}
                onClick={() => choose({ action: 'delete', team })}>Delete</button>
            </div></td>
          </tr>)}</tbody>
        </table>
      </div>}
    </>}
  </section>
}
