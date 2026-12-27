import pytest
from test_admin import admin, anyio_backend, backend, tickets, agent_queue, conversation

pytestmark = pytest.mark.anyio


@pytest.fixture
async def kb(admin):
    from app.models.kb_article import KBArticle
    from app.models.kb_chunk import KBChunk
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
    assert (await kb.client.get(path, headers=kb.headers)).json() == []
    assert len((await kb.client.get(path, headers=kb.agent_headers)).json()) == 1
    item = f"{path}/{article['id']}"
    updated = await kb.client.put(item, headers=kb.admin_headers,
        json={'is_published': True, 'content': 'Restart, then check the light.'})
    assert updated.status_code == 200
    assert updated.json()['category_id'] == str(kb.category_id)
    assert len((await kb.client.get(path, headers=kb.headers)).json()) == 1
    assert (await kb.client.put(item, headers=kb.headers, json={'title': 'No'})).status_code == 403
    assert (await kb.client.delete(item, headers=kb.agent_headers)).status_code == 403
    assert (await kb.client.delete(item, headers=kb.admin_headers)).status_code == 204
    assert (await kb.client.get(path, headers=kb.agent_headers)).json() == []
