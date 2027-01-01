import { authenticatedRequest } from '../auth'

export type Article = {
  id: string
  title: string
  content: string
  category_id: string
  is_published: boolean
  ingestion_status: 'pending' | 'ready' | 'failed'
  created_by: string
  created_at: string
  updated_at: string
}

export type ArticleInput = Pick<Article, 'title' | 'content' | 'category_id' | 'is_published'>

export async function listArticles(): Promise<Article[]> {
  return (await authenticatedRequest('/kb/articles')).json()
}

export async function saveArticle(input: ArticleInput, id?: string): Promise<Article> {
  return (await authenticatedRequest(id ? `/kb/articles/${id}` : '/kb/articles', {
    method: id ? 'PUT' : 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })).json()
}

export async function deleteArticle(id: string): Promise<void> {
  await authenticatedRequest(`/kb/articles/${id}`, { method: 'DELETE' })
}
