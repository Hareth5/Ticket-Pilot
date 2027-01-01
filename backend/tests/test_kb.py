from uuid import UUID

import pytest
from sqlalchemy import select
from test_admin import admin, agent_queue, anyio_backend, backend, conversation, tickets

pytestmark = pytest.mark.anyio


@pytest.fixture
async def kb(admin, monkeypatch):
    from app.models.kb_article import KBArticle
    from app.models.kb_chunk import KBChunk
    from app.services import kb_ingestion

    async def fake_embeddings(texts):
        return [[float(index)] * 384 for index, _ in enumerate(texts)]

    monkeypatch.setattr(kb_ingestion, 'embed_texts', fake_embeddings)

    async with admin.sessions.kw['bind'].begin() as connection:
        await connection.run_sync(KBArticle.__table__.create)
        await connection.run_sync(KBChunk.__table__.create)

    return admin


async def test_article_visibility_edit_and_delete(kb):
    path = '/api/kb/articles'
    payload = {'title': 'Router steps', 'content': 'Restart the router.',
        'category_id': str(kb.category_id)}

    for headers, expected in [(None, 401), (kb.headers, 403), (kb.agent_headers, 403)]:
        assert (await kb.client.post(path, headers=headers, json=payload)).status_code == expected

    assert (await kb.client.post(path, headers=kb.admin_headers,
        json={**payload, 'category_id': str(kb.other_team_id)})).status_code == 422
    created = await kb.client.post(path, headers=kb.admin_headers, json=payload)
    assert created.status_code == 201
    article = created.json()
    assert article['created_by'] == str(kb.admin_id) and not article['is_published']
    assert article['ingestion_status'] == 'pending'
    assert (await kb.client.get(path, headers=kb.agent_headers)).json()[0]['ingestion_status'] == 'ready'
    assert (await kb.client.get(path, headers=kb.headers)).json() == []
    assert len((await kb.client.get(path, headers=kb.agent_headers)).json()) == 1
    item = f"{path}/{article['id']}"
    updated = await kb.client.put(item, headers=kb.admin_headers,
        json={'is_published': True, 'content': 'Restart, then check the light.'})
    assert updated.status_code == 200
    assert updated.json()['ingestion_status'] == 'pending'
    assert updated.json()['category_id'] == str(kb.category_id)
    assert len((await kb.client.get(path, headers=kb.headers)).json()) == 1
    assert (await kb.client.put(item, headers=kb.headers, json={'title': 'No'})).status_code == 403
    assert (await kb.client.delete(item, headers=kb.agent_headers)).status_code == 403
    assert (await kb.client.delete(item, headers=kb.admin_headers)).status_code == 204
    assert (await kb.client.get(path, headers=kb.agent_headers)).json() == []


def test_article_text_cleanup_and_chunk_overlap():
    from app.services.kb_ingestion import split_article

    assert split_article('Router', '<h2>Steps</h2> **Restart** [now](https://example.com)') == [
        'Router\nSteps Restart now']
    body = ''.join(str(index % 10) for index in range(1200))
    chunks = split_article('Router', body)
    assert len(chunks) == 3
    assert [len(chunk.removeprefix('Router\n')) for chunk in chunks] == [600, 600, 200]
    assert chunks[0][-100:] == chunks[1][len('Router\n'):len('Router\n') + 100]


async def test_ingestion_failure_keeps_old_chunks_and_save_retries(kb, monkeypatch):
    from app.models.kb_chunk import KBChunk
    from app.services import kb_ingestion

    path = '/api/kb/articles'
    response = await kb.client.post(path, headers=kb.admin_headers, json={
        'title': 'Router', 'content': 'Restart the router.', 'category_id': str(kb.category_id),
    })
    assert response.status_code == 201
    article_id = UUID(response.json()['id'])

    async with kb.sessions() as db:
        original = list(await db.scalars(select(KBChunk).where(KBChunk.article_id == article_id)))
        assert len(original) == 1
        original_id = original[0].id

    async def broken_embeddings(texts):
        raise RuntimeError('embedding unavailable')

    monkeypatch.setattr(kb_ingestion, 'embed_texts', broken_embeddings)
    response = await kb.client.put(f'{path}/{article_id}', headers=kb.admin_headers,
                                   json={'content': 'Check the power cable.'})
    assert response.status_code == 200
    assert response.json()['ingestion_status'] == 'pending'
    assert (await kb.client.get(path, headers=kb.admin_headers)).json()[0]['ingestion_status'] == 'failed'

    async with kb.sessions() as db:
        rows = list(await db.scalars(select(KBChunk).where(KBChunk.article_id == article_id)))
        assert [row.id for row in rows] == [original_id]

    async def working_embeddings(texts):
        return [[0.1] * 384 for _ in texts]

    monkeypatch.setattr(kb_ingestion, 'embed_texts', working_embeddings)
    response = await kb.client.put(f'{path}/{article_id}', headers=kb.admin_headers, json={})
    assert response.status_code == 200
    assert (await kb.client.get(path, headers=kb.admin_headers)).json()[0]['ingestion_status'] == 'ready'

    async with kb.sessions() as db:
        rows = list(await db.scalars(select(KBChunk).where(KBChunk.article_id == article_id)))
        assert len(rows) == 1 and rows[0].id != original_id
        assert rows[0].content == 'Router\nCheck the power cable.'
