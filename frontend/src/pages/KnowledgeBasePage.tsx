import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { AuthError } from '../features/auth'
import { getAdminCategories } from '../features/admin/api'
import type { Category } from '../features/admin/api'
import { deleteArticle, listArticles, saveArticle } from '../features/admin/kbApi'
import type { Article } from '../features/admin/kbApi'

export default function KnowledgeBasePage({ onSessionExpired }: { onSessionExpired: (error: Error) => void }) {
  const [articles, setArticles] = useState<Article[]>([])
  const [categories, setCategories] = useState<Category[]>([])
  const [editing, setEditing] = useState<Article | null>(null)
  const [deleting, setDeleting] = useState<Article | null>(null)
  const [title, setTitle] = useState('')
  const [content, setContent] = useState('')
  const [categoryId, setCategoryId] = useState('')
  const [published, setPublished] = useState(false)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [retry, setRetry] = useState(0)
  const pending = useRef(false)

  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
        const [rows, options] = await Promise.all([listArticles(), getAdminCategories()])

        if (cancelled) return

        setArticles(rows)
        setCategories(options)
      } catch (cause) {
        if (cancelled) return

        if (cause instanceof AuthError && cause.status === 401) onSessionExpired(cause)

        setError(cause instanceof Error ? cause.message : 'Could not load articles.')
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    void load()

    return () => { cancelled = true }
  }, [retry, onSessionExpired])

  function select(article: Article | null) {
    setEditing(article)
    setDeleting(null)
    setTitle(article?.title ?? '')
    setContent(article?.content ?? '')
    setCategoryId(article?.category_id ?? '')
    setPublished(article?.is_published ?? false)
    setError('')
  }

  async function submit(event: FormEvent) {
    event.preventDefault()

    if (pending.current) return

    pending.current = true
    setSaving(true)
    setError('')
    setNotice('')

    try {
      const saved = await saveArticle({ title: title.trim(), content: content.trim(),
        category_id: categoryId, is_published: published }, editing?.id)
      setArticles(current => [saved, ...current.filter(article => article.id !== saved.id)])
      select(null)
      setNotice(`Article ${saved.title} saved.`)
    } catch (cause) {
      if (cause instanceof AuthError && cause.status === 401) onSessionExpired(cause)

      setError(cause instanceof Error ? cause.message : 'Could not save article.')
    } finally {
      pending.current = false
      setSaving(false)
    }
  }

  async function remove() {
    if (!deleting || pending.current) return

    pending.current = true
    setSaving(true)
    setError('')

    try {
      await deleteArticle(deleting.id)
      setArticles(current => current.filter(article => article.id !== deleting.id))
      setNotice(`Article ${deleting.title} deleted.`)

      if (editing?.id === deleting.id) select(null)

      setDeleting(null)
    } catch (cause) {
      if (cause instanceof AuthError && cause.status === 401) onSessionExpired(cause)

      setError(cause instanceof Error ? cause.message : 'Could not delete article.')
    } finally {
      pending.current = false
      setSaving(false)
    }
  }

  return <section aria-labelledby="kb-heading">
    <h1 id="kb-heading">Knowledge base</h1>
    {loading ? <p role="status">Loading articles...</p> : <>
      {error && <p className="error-message" role="alert">{error}</p>}
      {error && articles.length === 0 && <button className="secondary-button"
        onClick={() => { setError(''); setLoading(true); setRetry(value => value + 1) }}>Try again</button>}
      {notice && <p className="success-message" role="status">{notice}</p>}
      <h2>{editing ? 'Edit article' : 'New article'}</h2>
      <form onSubmit={submit}>
        <fieldset className="ticket-fields" disabled={saving || categories.length === 0}>
          <div className="form-field"><label htmlFor="article-title">Title</label>
            <input id="article-title" value={title} maxLength={255} required onChange={event => setTitle(event.target.value)} /></div>
          <div className="form-field"><label htmlFor="article-content">Content</label>
            <textarea id="article-content" value={content} required onChange={event => setContent(event.target.value)} /></div>
          <div className="form-field"><label htmlFor="article-category">Category</label>
            <select id="article-category" value={categoryId} required onChange={event => setCategoryId(event.target.value)}>
              <option value="">Choose a category</option>
              {categories.map(category => <option key={category.id} value={category.id}>{category.name}</option>)}
            </select></div>
          <div className="form-field"><label htmlFor="article-published">Visibility</label>
            <select id="article-published" value={published ? 'published' : 'draft'}
              onChange={event => setPublished(event.target.value === 'published')}>
              <option value="draft">Draft</option><option value="published">Published</option>
            </select></div>
          <div className="ticket-form-actions"><button className="primary-button" type="submit">{saving ? 'Saving...' : 'Save article'}</button>
            {editing && <button className="secondary-button" type="button" onClick={() => select(null)}>Cancel</button>}</div>
        </fieldset>
      </form>
      {categories.length === 0 && <p>Add a category before creating an article.</p>}
      {articles.length === 0 ? <p>No articles yet.</p> : articles.map(article => <section key={article.id} className="agent-edit">
        <h2>{article.title}</h2>
        <p>{categories.find(category => category.id === article.category_id)?.name ?? 'Category unavailable'} · {article.is_published ? 'Published' : 'Draft'}</p>
        <p>Embedding: {article.ingestion_status === 'ready' ? 'Ready' :
          article.ingestion_status === 'failed' ? 'Failed. Save this article again to retry.' : 'Processing'}</p>
        <p style={{ whiteSpace: 'pre-wrap' }}>{article.content}</p>
        <div className="ticket-form-actions">
          <button className="secondary-button" disabled={saving} onClick={() => select(article)}>Edit</button>
          <button className="secondary-button" disabled={saving} onClick={() => setDeleting(article)}>Delete</button>
        </div>
        {deleting?.id === article.id && <div role="group" aria-label="Confirm article deletion">
          <p>Delete this article?</p>
          <div className="ticket-form-actions">
            <button className="primary-button" disabled={saving} onClick={() => void remove()}>Confirm delete</button>
            <button className="secondary-button" disabled={saving} onClick={() => setDeleting(null)}>Cancel</button>
          </div>
        </div>}
      </section>)}
    </>}
  </section>
}
