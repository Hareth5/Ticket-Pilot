import { useState } from 'react'
import type { FormEvent } from 'react'
import { AuthError } from '../features/auth'
import { createTicket } from '../features/tickets'

type Props = {
  onCreated: (id: string) => void
  onCancel: () => void
  onSessionExpired: (error: Error) => void
}

export default function CreateTicketPage({ onCreated, onCancel, onSessionExpired }: Props) {
  const [subject, setSubject] = useState('')
  const [body, setBody] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [error, setError] = useState('')

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    if (isSubmitting) return

    setError('')

    if (!subject.trim() || !body.trim()) {
      setError('Enter a subject and describe the issue.')
      return
    }

    setIsSubmitting(true)

    try {
      const ticket = await createTicket({ subject: subject.trim(), body: body.trim() })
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
            <label htmlFor="ticket-body">Description</label>
            <textarea id="ticket-body" required rows={7} value={body}
              onChange={event => setBody(event.target.value)} />
          </div>
          {error && <p className="error-message" role="alert">{error}</p>}
          <div className="ticket-form-actions">
            <button type="button" className="secondary-button" onClick={onCancel}>Cancel</button>
            <button className="primary-button" type="submit">
              {isSubmitting ? 'Creating ticket...' : 'Create ticket'}
            </button>
          </div>
        </fieldset>
      </form>
    </section>
  )
}
