import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { AuthError } from '../features/auth'
import { createTicket, getCategories } from '../features/tickets'
import type { Category } from '../features/tickets'

type Props = {
  onCreated: (id: string) => void
  onCancel: () => void
  onSessionExpired: (error: Error) => void
}

export default function CreateTicketPage({ onCreated, onCancel, onSessionExpired }: Props) {
  const [subject, setSubject] = useState('')
  const [body, setBody] = useState('')
  const [categoryId, setCategoryId] = useState('')
  const [categories, setCategories] = useState<Category[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [loadError, setLoadError] = useState('')
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)

  useEffect(() => {
    let cancelled = false
    async function loadCategories() {
      try {
        const result = await getCategories()
        if (!cancelled) setCategories(result)
      } catch (cause) {
        if (cancelled) return
        if (cause instanceof AuthError && cause.status === 401) onSessionExpired(cause)
        setLoadError(cause instanceof Error ? cause.message : 'Could not load categories.')
      } finally {
        if (!cancelled) setIsLoading(false)
      }
    }
    void loadCategories()
    return () => { cancelled = true }
  }, [retry, onSessionExpired])

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (isSubmitting) return
    setError('')
    if (!subject.trim() || !body.trim() || !categoryId) {
      setError('Enter a subject, describe the issue, and choose a category.')
      return
    }
    setIsSubmitting(true)
    try {
      const ticket = await createTicket({ subject: subject.trim(), body: body.trim(), category_id: categoryId })
      onCreated(ticket.id)
    } catch (cause) {
      if (cause instanceof AuthError && cause.status === 401) onSessionExpired(cause)
      setError(cause instanceof Error ? cause.message : 'Could not create your ticket.')
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <section aria-labelledby="create-heading">
      <p className="eyebrow">Customer support</p>
      <h1 id="create-heading">New ticket</h1>
      <p className="description">Tell us what happened so the right team can help.</p>
      <form onSubmit={handleSubmit} aria-busy={isSubmitting}>
        <fieldset disabled={isSubmitting} className="ticket-fields">
          <div className="form-field">
            <label htmlFor="ticket-subject">Subject</label>
            <input id="ticket-subject" required maxLength={255} value={subject}
              onChange={event => setSubject(event.target.value)} />
          </div>
          <div className="form-field">
            <label htmlFor="ticket-category">Category</label>
            <select id="ticket-category" required value={categoryId}
              disabled={isLoading || !!loadError || categories.length === 0}
              onChange={event => setCategoryId(event.target.value)}>
              <option value="">Choose a category</option>
              {categories.map(category => <option key={category.id} value={category.id}>{category.name}</option>)}
            </select>
            {isLoading && <span role="status">Loading categories...</span>}
            {!isLoading && !loadError && categories.length === 0 && (
              <span className="field-help">No categories are available yet. Please contact support or try again later.</span>
            )}
          </div>
          {loadError && <div>
            <p className="error-message" role="alert">{loadError}</p>
            <button type="button" className="secondary-button" onClick={() => {
              setLoadError(''); setIsLoading(true); setRetry(retry + 1)
            }}>Reload categories</button>
          </div>}
          <div className="form-field">
            <label htmlFor="ticket-body">Description</label>
            <textarea id="ticket-body" required rows={7} value={body}
              onChange={event => setBody(event.target.value)} />
          </div>
          {error && <p className="error-message" role="alert">{error}</p>}
          <div className="ticket-form-actions">
            <button type="button" className="secondary-button" onClick={onCancel}>Cancel</button>
            <button className="primary-button" type="submit"
              disabled={isLoading || !!loadError || categories.length === 0}>
              {isSubmitting ? 'Creating ticket...' : 'Create ticket'}
            </button>
          </div>
        </fieldset>
      </form>
    </section>
  )
}
