from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, update

from test_tickets import agent_queue, anyio_backend, backend, tickets

pytestmark = pytest.mark.anyio


@pytest.fixture
async def admin(agent_queue):
    from app.models.user import UserRole
    state = agent_queue
    async with state.sessions() as db:
        user = state.User(email='admin@example.com', full_name='Admin', role=UserRole.ADMIN,
            password_hash=state.security.hash_password('admin-password'), is_active=True)
        db.add(user)
        await db.commit()
        state.admin_id = user.id
    login = await state.client.post('/api/auth/login', data={'username': 'admin@example.com', 'password': 'admin-password'})
    assert login.status_code == 200
    state.admin_headers = {'Authorization': 'Bearer ' + login.json()['access_token']}
    state.agent_body = {'email': 'NewAgent@example.com', 'full_name': 'New Agent',
        'password': 'agent-password', 'team_id': str(state.team_id)}
    return state


async def test_create_agent_then_login_and_team_queue(admin):
    from app.models.team import Team
    before = (await admin.client.get('/api/admin/teams', headers=admin.admin_headers)).json()
    assert [row['name'] for row in before] == sorted(row['name'] for row in before)
    assert all(set(row) == {'id', 'name'} for row in before)
    response = await admin.client.post('/api/admin/users', headers=admin.admin_headers, json=admin.agent_body)
    assert response.status_code == 201
    data = response.json()
    assert data['role'] == 'agent' and data['is_active'] is True
    assert data['email'] == 'newagent@example.com' and data['team_id'] == str(admin.team_id)
    assert 'password' not in data and 'password_hash' not in data
    async with admin.sessions() as db:
        saved = await db.get(admin.User, UUID(data['id']))
        assert saved.password_hash.startswith('$argon2id$')
        assert admin.security.verify_password('agent-password', saved.password_hash)
        assert await db.scalar(select(func.count()).select_from(Team)) == len(before)
    login = await admin.client.post('/api/auth/login', data={'username': data['email'], 'password': 'agent-password'})
    assert login.status_code == 200
    agent_headers = {'Authorization': 'Bearer ' + login.json()['access_token']}
    profile = (await admin.client.get('/api/auth/me', headers=agent_headers)).json()
    assert profile['role'] == 'agent' and profile['team_id'] == str(admin.team_id)
    queue = await admin.client.get('/api/tickets', headers=agent_headers)
    assert queue.status_code == 200
    assert set(row['id'] for row in queue.json()) == set(admin.queue_ids)
    assert (await admin.client.get(f'/api/tickets/{admin.foreign_ticket_id}', headers=agent_headers)).status_code == 404
    assert (await admin.client.get('/api/auth/me', headers=admin.admin_headers)).json()['role'] == 'admin'
    assert (await admin.client.get('/api/admin/teams', headers=admin.admin_headers)).json() == before


@pytest.mark.parametrize('change', [
    {'role': 'admin'}, {'role': 'agent'}, {'is_active': False}, {'id': str(uuid4())},
    {'team_id': None}, {'team_id': 'invalid'}, {'team_id': str(uuid4())},
    {'full_name': ' '}, {'email': 'invalid'}, {'password': 'short'}, {'password': 'x' * 1025},
])
async def test_invalid_or_server_owned_agent_input_is_rejected(admin, change):
    async with admin.sessions() as db:
        before = await db.scalar(select(func.count()).select_from(admin.User))
    response = await admin.client.post('/api/admin/users', headers=admin.admin_headers, json={**admin.agent_body, **change})
    assert response.status_code == 422
    assert isinstance(response.json()['detail'], str)
    assert 'agent-password' not in response.text
    async with admin.sessions() as db:
        assert await db.scalar(select(func.count()).select_from(admin.User)) == before


@pytest.mark.parametrize('field', ['team_id', 'password', 'email', 'full_name'])
async def test_agent_creation_requires_all_fields(admin, field):
    data = dict(admin.agent_body)
    data.pop(field)
    response = await admin.client.post('/api/admin/users', headers=admin.admin_headers, json=data)
    assert response.status_code == 422


async def test_duplicate_email_normalisation_and_admin_session_survives(admin):
    assert (await admin.client.post('/api/admin/users', headers=admin.admin_headers, json=admin.agent_body)).status_code == 201
    for email in ['NEWAGENT@EXAMPLE.COM', 'customer@example.com', 'ADMIN@EXAMPLE.COM']:
        response = await admin.client.post('/api/admin/users', headers=admin.admin_headers, json={**admin.agent_body, 'email': email})
        assert response.status_code == 409
    response = await admin.client.post('/api/admin/users', headers=admin.admin_headers,
        json={**admin.agent_body, 'email': 'another-agent@example.com'})
    assert response.status_code == 201
    assert (await admin.client.get('/api/auth/me', headers=admin.admin_headers)).json()['id'] == str(admin.admin_id)


async def test_admin_permissions_apply_on_each_request(admin):
    from app.models.user import UserRole
    for headers, expected in [(None, 401), (admin.headers, 403), (admin.agent_headers, 403)]:
        assert (await admin.client.get('/api/admin/teams', headers=headers)).status_code == expected
        assert (await admin.client.post('/api/admin/users', headers=headers, json=admin.agent_body)).status_code == expected
    for values in [{'role': UserRole.AGENT}, {'role': UserRole.ADMIN, 'is_active': False}]:
        async with admin.sessions() as db:
            await db.execute(update(admin.User).where(admin.User.id == admin.admin_id).values(**values))
            await db.commit()
        assert (await admin.client.get('/api/admin/teams', headers=admin.admin_headers)).status_code == 403
        assert (await admin.client.post('/api/admin/users', headers=admin.admin_headers, json=admin.agent_body)).status_code == 403


async def test_team_lookup_has_no_management_methods(admin):
    for method in ['POST', 'PATCH', 'PUT', 'DELETE']:
        assert (await admin.client.request(method, '/api/admin/teams', headers=admin.admin_headers, json={'name': 'Not allowed'})).status_code == 405
    assert (await admin.client.get('/api/admin/users', headers=admin.admin_headers)).status_code == 405


async def test_empty_team_lookup(backend):
    from app.models.user import UserRole
    async with backend.sessions() as db:
        await db.execute(update(backend.User).values(role=UserRole.ADMIN))
        await db.commit()
    login = await backend.client.post('/api/auth/login', data={'username': 'customer@example.com', 'password': 'correct-password'})
    headers = {'Authorization': 'Bearer ' + login.json()['access_token']}
    assert (await backend.client.get('/api/admin/teams', headers=headers)).json() == []
