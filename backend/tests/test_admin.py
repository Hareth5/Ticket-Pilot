from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, func, select, update
from test_ticket_messages import conversation
from test_tickets import agent_queue, anyio_backend, backend, tickets

pytestmark = pytest.mark.anyio


@pytest.fixture
async def admin(conversation):
    from app.models.user import UserRole
    state = conversation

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
    agents = await admin.client.get('/api/admin/users', headers=admin.admin_headers)
    assert agents.status_code == 200
    assert data in agents.json()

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
    assert set(row['id'] for row in queue.json()) == {*admin.queue_ids, admin.message_ticket_id}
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
        assert (await admin.client.get('/api/admin/users', headers=headers)).status_code == expected
        assert (await admin.client.post('/api/admin/users', headers=headers, json=admin.agent_body)).status_code == expected
        assert (await admin.client.patch(f'/api/admin/users/{admin.agent_id}', headers=headers,
            json={'is_active': False})).status_code == expected

    for values in [{'role': UserRole.AGENT}, {'role': UserRole.ADMIN, 'is_active': False}]:
        async with admin.sessions() as db:
            await db.execute(update(admin.User).where(admin.User.id == admin.admin_id).values(**values))
            await db.commit()
        assert (await admin.client.get('/api/admin/teams', headers=admin.admin_headers)).status_code == 403
        assert (await admin.client.get('/api/admin/users', headers=admin.admin_headers)).status_code == 403
        assert (await admin.client.post('/api/admin/users', headers=admin.admin_headers, json=admin.agent_body)).status_code == 403
        assert (await admin.client.patch(f'/api/admin/users/{admin.agent_id}', headers=admin.admin_headers,
            json={'is_active': False})).status_code == 403


async def test_manage_empty_team_and_category_eligibility(admin):
    path = '/api/admin/teams'
    headers = admin.admin_headers
    assert (await admin.client.post(path, headers=headers, json={'name': ' '})).status_code == 422
    created = await admin.client.post(path, headers=headers, json={'name': '   New support team   '})
    assert created.status_code == 201
    team = created.json()
    assert team['name'] == 'New support team'
    item = f"{path}/{team['id']}"
    renamed = await admin.client.patch(item, headers=headers, json={'name': 'Escalations'})
    assert renamed.status_code == 200 and renamed.json() == {**team, 'name': 'Escalations'}
    assert renamed.json() in (await admin.client.get(path, headers=headers)).json()
    eligible = path + '?eligible_for_categories=true'
    assert renamed.json() not in (await admin.client.get(eligible, headers=headers)).json()
    assert (await admin.client.delete(item, headers=headers)).status_code == 204
    assert (await admin.client.delete(item, headers=headers)).status_code == 404
    assert (await admin.client.patch(item, headers=headers, json={'name': 'Missing'})).status_code == 404


async def test_customer_support_team_cannot_be_renamed_or_deleted(admin):
    teams = (await admin.client.get('/api/admin/teams', headers=admin.admin_headers)).json()
    support = next(team for team in teams if team['name'] == 'Customer Support')

    path = f"/api/admin/teams/{support['id']}"
    duplicate = await admin.client.post('/api/admin/teams', headers=admin.admin_headers,
                                        json={'name': 'customer support'})
    renamed = await admin.client.patch(path, headers=admin.admin_headers,
                                       json={'name': 'Other Support'})
    deleted = await admin.client.delete(path, headers=admin.admin_headers)

    assert duplicate.status_code == 409
    assert renamed.status_code == 409
    assert deleted.status_code == 409


async def test_linked_teams_cannot_be_deleted_and_only_active_agents_enable_category_routing(admin):
    path = '/api/admin/teams'
    headers = admin.admin_headers

    for team_id, links in [(admin.team_id, ('accounts', 'categories', 'tickets')), (admin.other_team_id, ('tickets',))]:
        response = await admin.client.delete(f'{path}/{team_id}', headers=headers)
        assert response.status_code == 409
        assert all(link in response.json()['detail'] for link in links)

    created = await admin.client.post(path, headers=headers, json={'name': 'Escalations'})
    team = created.json()
    agent = await admin.client.post('/api/admin/users', headers=headers, json={**admin.agent_body, 'team_id': team['id']})
    assert agent.status_code == 201
    eligible = path + '?eligible_for_categories=true'
    assert team in (await admin.client.get(eligible, headers=headers)).json()

    async with admin.sessions() as db:
        await db.execute(update(admin.User).where(admin.User.id == UUID(agent.json()['id'])).values(is_active=False))
        await db.commit()

    assert team not in (await admin.client.get(eligible, headers=headers)).json()
    assert (await admin.client.delete(f"{path}/{team['id']}", headers=headers)).status_code == 409


async def test_team_mutations_require_admin(admin):
    path = '/api/admin/teams'

    for headers, code in [(None, 401), (admin.headers, 403), (admin.agent_headers, 403)]:
        assert (await admin.client.post(path, headers=headers, json={'name': 'Forbidden'})).status_code == code
        assert (await admin.client.patch(f'{path}/{admin.team_id}', headers=headers, json={'name': 'Forbidden'})).status_code == code
        assert (await admin.client.delete(f'{path}/{admin.team_id}', headers=headers)).status_code == code


async def test_agent_listing_includes_inactive_agents_across_teams(admin):
    from app.models.user import UserRole
    created = await admin.client.post('/api/admin/users', headers=admin.admin_headers,
        json={**admin.agent_body, 'team_id': str(admin.other_team_id)})
    assert created.status_code == 201

    async with admin.sessions() as db:
        agents = list(await db.scalars(select(admin.User).where(admin.User.role == UserRole.AGENT)))
        assert len({agent.team_id for agent in agents}) > 1
        agents[0].is_active = False
        expected = {
            str(agent.id): (str(agent.team_id) if agent.team_id else None, agent.is_active)
            for agent in agents
        }
        await db.commit()

    response = await admin.client.get('/api/admin/users', headers=admin.admin_headers)
    assert response.status_code == 200
    rows = response.json()
    assert {row['id']: (row['team_id'], row['is_active']) for row in rows} == expected
    assert all(row['role'] == 'agent' and 'password_hash' not in row and 'password' not in row for row in rows)


async def test_empty_team_lookup(backend):
    from app.models.user import UserRole

    async with backend.sessions() as db:
        await db.execute(update(backend.User).values(role=UserRole.ADMIN))
        await db.commit()

    login = await backend.client.post('/api/auth/login', data={'username': 'customer@example.com', 'password': 'correct-password'})
    headers = {'Authorization': 'Bearer ' + login.json()['access_token']}
    assert (await backend.client.get('/api/admin/teams', headers=headers)).json() == []
    agents = await backend.client.get('/api/admin/users', headers=headers)
    assert agents.status_code == 200
    assert agents.json() == []


async def test_agent_profile_edit_validation_and_reactivation(admin):
    path = f'/api/admin/users/{admin.agent_id}'

    for user_id in (admin.user_id, admin.admin_id, uuid4()):
        response = await admin.client.patch(f'/api/admin/users/{user_id}', headers=admin.admin_headers,
            json={'full_name': 'Changed'})
        assert response.status_code == 404

    for payload in ({'team_id': None}, {'team_id': str(uuid4())}, {'is_active': None},
                    {'role': 'admin'}, {'password': 'not-an-edit-field'}, {'full_name': ' '}):
        assert (await admin.client.patch(path, headers=admin.admin_headers, json=payload)).status_code == 422

    assert (await admin.client.patch(path, headers=admin.admin_headers,
        json={'email': 'ADMIN@EXAMPLE.COM'})).status_code == 409
    response = await admin.client.patch(path, headers=admin.admin_headers,
        json={'email': 'UPDATED@example.com', 'full_name': 'Updated Agent', 'is_active': False})
    assert response.status_code == 200
    assert response.json()['email'] == 'updated@example.com'
    assert response.json()['full_name'] == 'Updated Agent'
    assert response.json()['is_active'] is False
    profile = await admin.client.get('/api/auth/me', headers=admin.agent_headers)
    assert profile.status_code == 403
    login = await admin.client.post('/api/auth/login',
        data={'username': 'updated@example.com', 'password': 'correct-password'})
    assert login.status_code == 403
    enabled = await admin.client.patch(path, headers=admin.admin_headers, json={'is_active': True})
    assert enabled.status_code == 200 and enabled.json()['is_active'] is True


async def test_last_active_agent_cannot_be_disabled_or_moved(admin):
    async with admin.sessions() as db:
        await db.execute(update(admin.User).where(admin.User.email == 'teammate@example.com').values(is_active=False))
        await db.commit()

    path = f'/api/admin/users/{admin.agent_id}'

    for change in ({'is_active': False}, {'team_id': str(admin.other_team_id)}):
        response = await admin.client.patch(path, headers=admin.admin_headers, json=change)
        assert response.status_code == 409
        assert 'at least one active agent' in response.json()['detail']

    assert (await admin.client.delete(path, headers=admin.admin_headers)).status_code == 405

    async with admin.sessions() as db:
        agent = await db.get(admin.User, admin.agent_id)
        assert agent.is_active and agent.team_id == admin.team_id


@pytest.mark.parametrize('move_team', [False, True])
async def test_agent_departure_redistributes_nonclosed_tickets_and_records_history(admin, move_team):
    from app.models.ticket import Ticket, TicketStatus
    from app.models.ticket_event import TicketEvent

    created = await admin.client.post('/api/admin/users', headers=admin.admin_headers, json=admin.agent_body)
    assert created.status_code == 201
    newer_id = UUID(created.json()['id'])
    night = datetime(2026, 1, 1)

    async with admin.sessions() as db:
        older = await db.scalar(select(admin.User).where(admin.User.email == 'teammate@example.com'))
        older_id = older.id
        older.created_at = night
        (await db.get(admin.User, newer_id)).created_at = night + timedelta(days=1)
        states = [
            (TicketStatus.IN_PROGRESS, admin.agent_id),
            (TicketStatus.WAITING_ON_CUSTOMER, admin.agent_id),
            (TicketStatus.RESOLVED, admin.agent_id),
            (TicketStatus.RESOLVED, newer_id),
            (TicketStatus.CLOSED, older_id),
            (TicketStatus.CLOSED, admin.agent_id),
        ]
        tickets = []
        for index, (ticket_id, (status, assignee)) in enumerate(zip(admin.queue_ids, states, strict=True)):
            ticket = await db.get(Ticket, UUID(ticket_id))
            ticket.created_at = night + timedelta(hours=index)
            ticket.resolved_at = night if status in (TicketStatus.RESOLVED, TicketStatus.CLOSED) else None
            ticket.status = status
            ticket.assigned_agent_id = assignee
            tickets.append(ticket)
        await db.commit()

    path = f'/api/admin/users/{admin.agent_id}'
    payload = {'team_id': str(admin.other_team_id)} if move_team else {'is_active': False}
    response = await admin.client.patch(path, headers=admin.admin_headers, json=payload)
    assert response.status_code == 200
    assert response.json()['is_active'] is move_team
    assert response.json()['team_id'] == str(admin.other_team_id if move_team else admin.team_id)
    assert (await admin.client.patch(path, headers=admin.admin_headers, json=payload)).status_code == 200

    async with admin.sessions() as db:
        expected = [older_id, older_id, newer_id, newer_id, older_id, admin.agent_id]
        saved = [await db.get(Ticket, ticket.id) for ticket in tickets]
        assert [ticket.assigned_agent_id for ticket in saved] == expected
        assert [ticket.status for ticket in saved] == [status for status, _ in states]
        assert [ticket.resolved_at for ticket in saved] == [ticket.resolved_at for ticket in tickets]
        assert all(ticket.team_id == admin.team_id for ticket in saved)
        events = list(await db.scalars(select(TicketEvent)))
        assert len(events) == 3
        assert all(e.event_type == 'reassigned' and e.actor_id == admin.admin_id for e in events)
        assert all(e.old_value == str(admin.agent_id) for e in events)
        assert {e.ticket_id: e.new_value for e in events} == {ticket.id: str(ticket.assigned_agent_id) for ticket in saved[:3]}


async def test_agent_update_rolls_back_if_transfer_history_fails(admin):
    from app.models.ticket import Ticket
    from app.models.ticket_event import TicketEvent

    async with admin.sessions() as db:
        ticket_id = await db.scalar(select(Ticket.id).where(Ticket.assigned_agent_id == admin.agent_id))

    def fail(*args):
        raise RuntimeError('Deliberate reassignment audit failure')

    event.listen(TicketEvent, 'before_insert', fail)

    try:
        with pytest.raises(RuntimeError, match='Deliberate reassignment audit failure'):
            await admin.client.patch(f'/api/admin/users/{admin.agent_id}', headers=admin.admin_headers,
                json={'is_active': False})
    finally:
        event.remove(TicketEvent, 'before_insert', fail)

    async with admin.sessions() as db:
        assert (await db.get(admin.User, admin.agent_id)).is_active
        assert (await db.get(Ticket, ticket_id)).assigned_agent_id == admin.agent_id
        assert await db.scalar(select(func.count()).select_from(TicketEvent)) == 0

async def test_admin_category_lifecycle_and_fixed_team(admin):
    path = '/api/admin/categories'
    payload = {'name': 'Connection', 'team_id': str(admin.team_id)}

    for headers, status in [(None, 401), (admin.headers, 403), (admin.agent_headers, 403)]:
        assert (await admin.client.get(path, headers=headers)).status_code == status
        assert (await admin.client.post(path, headers=headers, json=payload)).status_code == status
        assert (await admin.client.patch(f'{path}/{admin.category_id}', headers=headers, json={'name': 'X'})).status_code == status

    invalid = await admin.client.post(path, headers=admin.admin_headers,
        json={**payload, 'team_id': str(admin.other_team_id)})
    assert invalid.status_code == 422
    response = await admin.client.post(path, headers=admin.admin_headers, json=payload)
    assert response.status_code == 201
    category = response.json()
    item = f"{path}/{category['id']}"
    assert category in (await admin.client.get(path, headers=admin.admin_headers)).json()
    assert (await admin.client.patch(item, headers=admin.admin_headers,
        json={'team_id': str(admin.other_team_id)})).status_code == 422
    admin.category_id = UUID(category['id'])
    ticket = await admin.client.post('/api/tickets', headers=admin.headers,
        json=admin.body)
    assert ticket.status_code == 201
    changed = await admin.client.patch(item, headers=admin.admin_headers,
        json={'name': 'Connectivity', 'description': 'Connection problems', 'is_active': False})
    assert changed.status_code == 200 and changed.json()['team_id'] == str(admin.team_id)
    options = (await admin.client.get('/api/categories', headers=admin.headers)).json()
    assert category['id'] not in [row['id'] for row in options]
    fallback = await admin.client.post('/api/tickets', headers=admin.headers, json=admin.body)
    assert fallback.status_code == 201
    fallback_detail = await admin.client.get(f"/api/tickets/{fallback.json()['id']}", headers=admin.headers)
    assert fallback_detail.json()['category_id'] is None
    existing = await admin.client.get(f"/api/tickets/{ticket.json()['id']}", headers=admin.headers)
    assert existing.status_code == 200 and existing.json()['category_id'] == category['id']
    enabled = await admin.client.patch(item, headers=admin.admin_headers,
        json={'description': None, 'is_active': True})
    assert enabled.status_code == 200 and enabled.json()['description'] is None
    assert (await admin.client.patch(f'{path}/{uuid4()}', headers=admin.admin_headers,
        json={'name': 'Missing'})).status_code == 404

async def test_admin_stats_count_only_closed_tickets_for_averages(admin):
    from datetime import timedelta

    from app.models.ticket import Ticket, TicketStatus
    from app.models.ticket_event import TicketEvent
    from app.models.ticket_message import TicketMessage

    path = '/api/admin/stats'

    for headers, expected in [(None, 401), (admin.headers, 403), (admin.agent_headers, 403)]:
        assert (await admin.client.get(path, headers=headers)).status_code == expected

    ticket_id = UUID(admin.queue_ids[0])
    created = datetime(2026, 1, 1)

    async with admin.sessions() as db:
        ticket = await db.get(Ticket, ticket_id)
        ticket.status = TicketStatus.CLOSED
        ticket.created_at = created
        db.add(TicketEvent(ticket_id=ticket_id, actor_id=admin.user_id,
            event_type='status_changed', old_value='resolved', new_value='closed',
            created_at=created + timedelta(hours=5)))
        db.add(TicketMessage(ticket_id=ticket_id, author_id=admin.agent_id,
            body='Public answer', is_internal_note=False,
            created_at=created + timedelta(hours=2)))
        db.add(TicketMessage(ticket_id=ticket_id, author_id=admin.agent_id,
            body='Internal note', is_internal_note=True,
            created_at=created + timedelta(hours=1)))
        await db.commit()

    response = await admin.client.get(path, headers=admin.admin_headers)
    assert response.status_code == 200
    data = response.json()
    assert data['closed_count'] == 1
    assert data['average_first_response_seconds'] == 7200
    assert data['average_closure_seconds'] == 18000
    assert data['by_status']['closed'] == 1
    assert sum(row['count'] for row in data['by_category']) == sum(data['by_status'].values())
