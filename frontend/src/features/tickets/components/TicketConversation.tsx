import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { AuthError } from '../../auth'
import { getTicketMessages, sendTicketMessage } from '../api'
import type { Ticket, TicketMessage } from '../types'

const PAGE_SIZE = 20
type Props = {
  ticketId: string
  status: Ticket['status']
  isAgent: boolean
  onSessionExpired: (error: Error) => void
  onMessageSent: () => void
}

export default function TicketConversation({ ticketId, status, isAgent, onSessionExpired, onMessageSent }: Props) {
  const [messages, setMessages] = useState<TicketMessage[]>([])
  const [offset, setOffset] = useState(0)
  const [revision, setRevision] = useState(0)
  const [isLoading, setIsLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [body, setBody] = useState('')
  const [isInternalNote, setIsInternalNote] = useState(false)
  const [isSending, setIsSending] = useState(false)
  const [sendError, setSendError] = useState('')
  const [notice, setNotice] = useState('')
  const active = useRef(false)
  const sending = useRef(false)
  const isReadOnly = status === 'resolved' || status === 'closed'

  useEffect(() => {
    active.current = true

    return () => { active.current = false }
  }, [])

  useEffect(() => {
    let cancelled = false
    async function loadMessages() {
      try {
        const result = await getTicketMessages(ticketId, PAGE_SIZE + 1, offset)

        if (!cancelled) setMessages(result)
      } catch (cause) {
        if (cancelled) return

        if (cause instanceof AuthError && cause.status === 401) onSessionExpired(cause)

        setLoadError(cause instanceof Error ? cause.message : 'Could not load the conversation.')
      } finally {
        if (!cancelled) setIsLoading(false)
      }
    }
    void loadMessages()

    return () => { cancelled = true }
  }, [ticketId, offset, revision, onSessionExpired])

  function reload(nextOffset = offset) {
    setLoadError('')
    setIsLoading(true)
    setOffset(nextOffset)
    setRevision(value => value + 1)
  }

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    if (sending.current || isReadOnly) return

    setSendError('')
    setNotice('')

    if (!body.trim()) {
      setSendError('Enter a message before sending.')
      return
    }

    sending.current = true
    setIsSending(true)

    try {
      await sendTicketMessage(ticketId, isAgent ? { body, is_internal_note: isInternalNote } : { body })

      if (!active.current) return

      setBody('')
      setNotice(isAgent && isInternalNote ? 'Internal note added.' : 'Reply sent.')
      reload(0)
      onMessageSent()
    } catch (cause) {
      if (!active.current) return

      if (cause instanceof AuthError && cause.status === 401) onSessionExpired(cause)

      setSendError(cause instanceof Error ? cause.message : 'Could not send this message.')

      // A rejected status may be newer than the details currently on screen.
      if (cause instanceof AuthError && cause.status === 409) onMessageSent()
    } finally {
      sending.current = false

      if (active.current) setIsSending(false)
    }
  }

  return (
    <section className="ticket-conversation" aria-labelledby="conversation-heading">
      <div className="ticket-toolbar">
        <h2 id="conversation-heading">Conversation</h2>
        <button className="secondary-button" onClick={() => reload()} disabled={isLoading || isSending}>Refresh</button>
      </div>
      {isLoading ? <p role="status">Loading messages...</p> : loadError ? (
        <div><p className="error-message" role="alert">{loadError}</p>
          <button className="secondary-button" onClick={() => reload()}>Try again</button></div>
      ) : (
        <>
          {messages.length === 0 ? <p className="description">{offset === 0
            ? 'No replies yet.' : 'No messages on this page. Try a newer page.'}</p> : (
            <ol className="conversation-messages">
              {messages.slice(0, PAGE_SIZE).reverse().map(message => (
                <li key={message.id} className={message.is_internal_note ? 'conversation-message internal-note' : 'conversation-message'}>
                  <p className="ticket-meta"><strong>{message.author_name}</strong> · {message.author_role}
                    {' · '}<time dateTime={message.created_at}>{new Date(message.created_at).toLocaleString()}</time></p>
                  {message.is_internal_note && <p className="note-label">Internal note — visible to your team only</p>}
                  <p className="ticket-body">{message.body}</p>
                </li>
              ))}
            </ol>
          )}
          <nav className="ticket-pagination" aria-label="Message pages">
            <button className="secondary-button" disabled={offset === 0 || isSending}
              onClick={() => reload(Math.max(0, offset - PAGE_SIZE))}>Newer messages</button>
            <span>Page {Math.floor(offset / PAGE_SIZE) + 1}</span>
            <button className="secondary-button" disabled={messages.length <= PAGE_SIZE || isSending}
              onClick={() => reload(offset + PAGE_SIZE)}>Older messages</button>
          </nav>
        </>
      )}
      {notice && <p className="success-message" role="status">{notice}</p>}
      {isReadOnly ? <p className="description">This ticket is {status}. New replies and notes are disabled.</p> : null}
      <form className="conversation-form" onSubmit={send}>
        <fieldset className="ticket-fields" disabled={isSending || isReadOnly}>
          {isAgent && <div className="form-field"><label htmlFor="message-visibility">Message type</label>
            <select id="message-visibility" value={isInternalNote ? 'internal' : 'public'}
              onChange={event => setIsInternalNote(event.target.value === 'internal')}>
              <option value="public">Public reply — visible to the customer</option>
              <option value="internal">Internal note — team only</option>
            </select></div>}
          <div className="form-field"><label htmlFor="message-body">{isAgent && isInternalNote ? 'Internal note' : 'Reply'}</label>
            <textarea id="message-body" rows={5} value={body} required
              aria-invalid={sendError ? true : undefined} aria-describedby={sendError ? 'message-error' : undefined}
              onChange={event => setBody(event.target.value)} /></div>
          <button className="primary-button" type="submit">{isSending ? 'Sending...' : isAgent && isInternalNote ? 'Add internal note' : 'Send reply'}</button>
        </fieldset>
        {sendError && <p id="message-error" className="error-message" role="alert">{sendError}</p>}
      </form>
    </section>
  )
}
