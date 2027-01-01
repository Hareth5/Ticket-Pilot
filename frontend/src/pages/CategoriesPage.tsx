import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { AuthError } from '../features/auth'
import { getAdminCategories, getAdminTeams, getCategoryTeams, saveCategory } from '../features/admin/api'
import type { Category, TeamOption } from '../features/admin/api'

export default function CategoriesPage({ onSessionExpired }: { onSessionExpired: (error: Error) => void }) {
  const [categories, setCategories] = useState<Category[]>([])
  const [teams, setTeams] = useState<TeamOption[]>([])
  const [eligible, setEligible] = useState<TeamOption[]>([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [retry, setRetry] = useState(0)
  const [editing, setEditing] = useState<Category | null>(null)
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [teamId, setTeamId] = useState('')
  const [isActive, setIsActive] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const pending = useRef(false)
  const nameInput = useRef<HTMLInputElement>(null)

  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
        const [rows, allTeams, staffed] = await Promise.all([getAdminCategories(), getAdminTeams(), getCategoryTeams()])

        if (cancelled) return

        setCategories(rows)
        setTeams(allTeams)
        setEligible(staffed)
      } catch (cause) {
        if (cancelled) return

        if (cause instanceof AuthError && cause.status === 401) onSessionExpired(cause)

        setLoadError(cause instanceof Error ? cause.message : 'Could not load categories.')
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    void load()

    return () => { cancelled = true }
  }, [retry, onSessionExpired])

  function edit(category: Category | null) {
    setEditing(category)
    setName(category?.name ?? '')
    setDescription(category?.description ?? '')
    setTeamId(category?.team_id ?? '')
    setIsActive(category?.is_active ?? true)
    setError('')
    nameInput.current?.focus()
  }

  async function submit(event: FormEvent) {
    event.preventDefault()

    if (pending.current) return

    setError('')
    setNotice('')

    if (!name.trim() || !teamId) {
      setError('Enter a category name and select a team.')
      return
    }

    pending.current = true
    setSaving(true)

    try {
      const data = { name: name.trim(), description: description || null, is_active: isActive }
      const saved = await saveCategory(editing ? data : { ...data, team_id: teamId }, editing?.id)
      setCategories(current => [...current.filter(category => category.id !== saved.id), saved]
        .sort((first, second) => first.name.localeCompare(second.name)))
      edit(null)
      setNotice(`Category ${saved.name} saved.`)
    } catch (cause) {
      if (cause instanceof AuthError && cause.status === 401) onSessionExpired(cause)

      setError(cause instanceof Error ? cause.message : 'Could not save category.')
    } finally {
      pending.current = false
      setSaving(false)
    }
  }

  return <section aria-labelledby="categories-heading">
    <h1 id="categories-heading">Categories</h1>
    {loading ? <p role="status">Loading categories...</p> : loadError ? <div>
      <p role="alert" className="error-message">{loadError}</p>
      <button className="secondary-button" onClick={() => { setLoadError(''); setLoading(true); setRetry(value => value + 1) }}>Try again</button>
    </div> : <>
      {notice && <p role="status" className="success-message">{notice}</p>}
      <h2>{editing ? 'Edit category' : 'Create category'}</h2>
      {!editing && eligible.length === 0 && <p>Add an active agent to a team before creating a category.</p>}
      <form onSubmit={submit}>
        <fieldset className="ticket-fields" disabled={saving || (!editing && eligible.length === 0)}>
          <div className="form-field"><label htmlFor="category-name">Name</label>
            <input ref={nameInput} id="category-name" value={name} onChange={event => setName(event.target.value)} maxLength={255} required /></div>
          <div className="form-field"><label htmlFor="category-description">Description</label>
            <textarea id="category-description" value={description} onChange={event => setDescription(event.target.value)} /></div>
          <div className="form-field"><label htmlFor="category-team">Team</label>
            <select id="category-team" value={teamId} disabled={!!editing} required onChange={event => setTeamId(event.target.value)}>
              <option value="">Choose a team</option>
              {(editing ? teams : eligible).map(team => <option key={team.id} value={team.id}>{team.name}</option>)}
            </select></div>
          <div className="form-field"><label htmlFor="category-status">Status</label>
            <select id="category-status" value={isActive ? 'active' : 'inactive'} onChange={event => setIsActive(event.target.value === 'active')}>
              <option value="active">Active</option><option value="inactive">Inactive</option>
            </select></div>
          <div className="ticket-form-actions">
            <button className="primary-button" type="submit">{saving ? 'Saving...' : editing ? 'Save changes' : 'Create category'}</button>
            {editing && <button className="secondary-button" type="button" onClick={() => edit(null)}>Cancel</button>}
          </div>
        </fieldset>
        {error && <p role="alert" className="error-message">{error}</p>}
      </form>
      {categories.length === 0 ? <p>No categories yet.</p> : <div className="agent-table-scroll">
        <table className="agent-table"><thead><tr><th>Name</th><th>Description</th><th>Team</th><th>Status</th><th>Actions</th></tr></thead>
          <tbody>{categories.map(category => <tr key={category.id}>
            <th scope="row">{category.name}</th><td>{category.description}</td>
            <td>{teams.find(team => team.id === category.team_id)?.name ?? 'Unavailable'}</td>
            <td>{category.is_active ? 'Active' : 'Inactive'}</td>
            <td><button className="secondary-button" disabled={saving} onClick={() => { setNotice(''); edit(category) }} aria-label={`Edit ${category.name}`}>Edit</button></td>
          </tr>)}</tbody>
        </table>
      </div>}
    </>}
  </section>
}
