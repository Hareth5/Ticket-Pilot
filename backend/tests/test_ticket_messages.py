"""Conversation API: real auth/queries against an isolated SQLite database."""
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, func, select, update
from test_tickets import agent_queue, anyio_backend, backend, tickets

pytestmark = pytest.mark.anyio


@pytest.fixture
async def conversation(agent_queue):
    from app.models.ticket import Ticket
    from app.models.ticket_event import TicketEvent
    from app.models.ticket_message import TicketMessage

    state = agent_queue

    async with state.sessions.kw['bind'].begin() as connection:
        await connection.run_sync(TicketMessage.__table__.create)
        await connection.run_sync(TicketEvent.__table__.create)

    response = await state.client.post('/api/tickets', headers=state.headers, json=state.body)
    assert response.status_code == 201
    state.message_ticket_id = response.json()['id']
    state.message_path = f"/api/tickets/{state.message_ticket_id}/messages"

    async with state.sessions() as db:
        await db.execute(update(Ticket).where(Ticket.id == UUID(state.message_ticket_id)).values(
            updated_at=datetime(2000, 1, 1),
        ))
        await db.commit()

    return state


async def test_public_conversation_and_private_notes_with_author_identity(conversation):
    state = conversation

    for headers, data, expected_note, name, role in [
        (state.headers, {'body': 'Customer reply\nSecond line'}, False, 'Test Customer', 'customer'),
        (state.agent_headers, {'body': 'Private investigation', 'is_internal_note': True}, True, 'Agent', 'agent'),
        (state.agent_headers, {'body': 'Public answer'}, False, 'Agent', 'agent'),
    ]:
        response = await state.client.post(state.message_path, headers=headers, json=data)
        assert response.status_code == 201
        message = response.json()
        assert set(message) == {'id', 'ticket_id', 'author_id', 'author_name', 'author_role', 'body', 'is_internal_note', 'created_at'}
        assert message['ticket_id'] == state.message_ticket_id
        assert message['author_id'] == str(state.agent_id if role == 'agent' else state.user_id)
        assert message['author_name'] == name and message['author_role'] == role
        assert message['is_internal_note'] is expected_note
        assert message['body'] == data['body']
        assert 'password' not in message and 'email' not in message
        details = (await state.client.get(f'/api/tickets/{state.message_ticket_id}', headers=state.headers)).json()
        assert details['status'] == 'open' and details['body'] == state.body['body']
        assert details['updated_at'] > '2000-01-01'

    customer = await state.client.get(state.message_path, headers=state.headers)
    agent = await state.client.get(state.message_path, headers=state.agent_headers)
    assert len(customer.json()) == 2 and len(agent.json()) == 3
    assert all(not message['is_internal_note'] for message in customer.json())
    assert 'Private investigation' not in customer.text
    assert 'messages' not in details


@pytest.mark.parametrize('flag', [False, True])
async def test_customer_cannot_submit_note_flag_even_when_false(conversation, flag):
    response = await conversation.client.post(conversation.message_path, headers=conversation.headers, json={
        'body': 'Attempt', 'is_internal_note': flag,
    })
    assert response.status_code == 422
    assert 'body.is_internal_note:' in response.json()['detail']
    assert (await conversation.client.get(conversation.message_path, headers=conversation.agent_headers)).json() == []


@pytest.mark.parametrize('data', [
    {}, {'body': ''}, {'body': ' \n\t'}, {'body': None}, {'body': 123},
    {'body': 'Reply', 'author_id': str(uuid4())},
    {'body': 'Reply', 'ticket_id': str(uuid4())},
    {'body': 'Reply', 'author_name': 'Fake author'},
    {'body': 'Reply', 'created_at': '2000-01-01'},
    {'body': 'Reply', 'unexpected': 'secret-input-marker'},
])
async def test_invalid_message_input_is_rejected_without_writes(conversation, data):
    response = await conversation.client.post(conversation.message_path, headers=conversation.agent_headers, json=data)
    assert response.status_code == 422
    assert isinstance(response.json()['detail'], str)
    assert 'secret-input-marker' not in response.text
    assert (await conversation.client.get(conversation.message_path, headers=conversation.agent_headers)).json() == []
    details = (await conversation.client.get(f'/api/tickets/{conversation.message_ticket_id}', headers=conversation.headers)).json()
    assert details['updated_at'].startswith('2000-01-01')


@pytest.mark.parametrize('ticket_status', ['open', 'in_progress', 'waiting_on_customer'])
async def test_allowed_statuses_accept_replies_without_transition(conversation, ticket_status):
    from app.models.ticket import Ticket, TicketStatus

    async with conversation.sessions() as db:
        await db.execute(update(Ticket).where(Ticket.id == UUID(conversation.message_ticket_id)).values(status=TicketStatus(ticket_status)))
        await db.commit()

    for headers in (conversation.headers, conversation.agent_headers):
        response = await conversation.client.post(conversation.message_path, headers=headers, json={'body': 'Reply'})
        assert response.status_code == 201

    details = (await conversation.client.get(f'/api/tickets/{conversation.message_ticket_id}', headers=conversation.headers)).json()
    # Customer replies now resume waiting tickets; agent replies alone do not.
    assert details['status'] == ('in_progress' if ticket_status == 'waiting_on_customer' else ticket_status)


@pytest.mark.parametrize('ticket_status', ['resolved', 'closed'])
async def test_final_statuses_reject_public_replies_and_notes_but_allow_reading(conversation, ticket_status):
    from app.models.ticket import Ticket, TicketStatus

    original = await conversation.client.post(conversation.message_path, headers=conversation.headers, json={'body': 'Earlier reply'})
    assert original.status_code == 201

    async with conversation.sessions() as db:
        await db.execute(update(Ticket).where(Ticket.id == UUID(conversation.message_ticket_id)).values(
            status=TicketStatus(ticket_status), updated_at=datetime(2000, 1, 1),
        ))
        await db.commit()

    for headers, data in [
        (conversation.headers, {'body': 'Customer reply'}),
        (conversation.agent_headers, {'body': 'Agent reply'}),
        (conversation.agent_headers, {'body': 'Note', 'is_internal_note': True}),
    ]:
        response = await conversation.client.post(conversation.message_path, headers=headers, json=data)
        assert response.status_code == 409
        listing = await conversation.client.get(conversation.message_path, headers=headers)
        assert listing.status_code == 200 and len(listing.json()) == 1

    details = (await conversation.client.get(f'/api/tickets/{conversation.message_ticket_id}', headers=conversation.headers)).json()
    assert details['updated_at'].startswith('2000-01-01')


async def test_messages_respect_owner_team_current_role_and_account_status(conversation):
    from app.models.user import UserRole

    state = conversation

    for ticket_id, headers in [
        (str(state.foreign_ticket_id), state.agent_headers),
        (state.queue_ids[0], state.headers),
        (str(uuid4()), state.headers),
        (str(uuid4()), state.agent_headers),
    ]:
        for method in ('GET', 'POST'):
            response = await state.client.request(method, f'/api/tickets/{ticket_id}/messages',
                headers=headers, **({'json': {'body': 'Hidden'}} if method == 'POST' else {}))
            assert response.status_code == 404
            assert response.json() == {'detail': 'Ticket not found'}

    for values in ({'team_id': None}, {'role': UserRole.ADMIN}, {'role': UserRole.AGENT, 'is_active': False}):
        async with state.sessions() as db:
            await db.execute(update(state.User).where(state.User.id == state.agent_id).values(**values))
            await db.commit()
        for method in ('GET', 'POST'):
            response = await state.client.request(method, state.message_path, headers=state.agent_headers,
                **({'json': {'body': 'Forbidden'}} if method == 'POST' else {}))
            assert response.status_code == 403

    for method in ('GET', 'POST'):
        response = await state.client.request(method, state.message_path,
            **({'json': {'body': 'Unauthenticated'}} if method == 'POST' else {}))
        assert response.status_code == 401


async def test_teammate_can_reply_and_team_changes_apply_to_existing_token(conversation):
    from app.models.ticket import Ticket, TicketStatus

    state = conversation
    # queue_ids[3] belongs to this customer but is assigned to the other agent.
    ticket_id = UUID(state.queue_ids[3])

    async with state.sessions() as db:
        await db.execute(update(Ticket).where(Ticket.id == ticket_id).values(status=TicketStatus.OPEN))
        await db.commit()

    response = await state.client.post(f'/api/tickets/{ticket_id}/messages', headers=state.agent_headers, json={'body': 'Helping my teammate'})
    assert response.status_code == 201

    async with state.sessions() as db:
        await db.execute(update(state.User).where(state.User.id == state.agent_id).values(team_id=state.other_team_id))
        await db.commit()

    for method in ('GET', 'POST'):
        response = await state.client.request(method, f'/api/tickets/{ticket_id}/messages', headers=state.agent_headers,
            **({'json': {'body': 'No longer allowed'}} if method == 'POST' else {}))
        assert response.status_code == 404


async def test_visibility_is_applied_before_pagination_with_stable_ties(conversation):
    from app.models.ticket_message import TicketMessage

    state = conversation
    public_ids = []

    async with state.sessions() as db:
        for index in range(50):
            # Include a hex letter so SQLite does not coerce the UUID into a number.
            message_id = UUID(int=0xa0000000000000000000000000000000 + index)
            is_note = index % 2 == 1
            if not is_note:
                public_ids.append(str(message_id))
            db.add(TicketMessage(id=message_id, ticket_id=UUID(state.message_ticket_id),
                author_id=state.agent_id, body='Private marker' if is_note else f'Public {index}',
                is_internal_note=is_note, created_at=datetime(2026, 1, 1) + timedelta(days=index // 10)))
        await db.commit()

    response = await state.client.get(state.message_path, headers=state.headers)
    assert response.status_code == 200 and len(response.json()) == 20
    assert [row['id'] for row in response.json()] == public_ids[::-1][:20]
    assert 'Private marker' not in response.text
    page2 = await state.client.get(state.message_path + '?limit=20&offset=20', headers=state.headers)
    assert [row['id'] for row in page2.json()] == public_ids[::-1][20:]
    assert (await state.client.get(state.message_path + '?offset=25', headers=state.headers)).json() == []
    agent = await state.client.get(state.message_path + '?limit=100', headers=state.agent_headers)
    assert len(agent.json()) == 50


@pytest.mark.parametrize('query', ['limit=0', 'limit=101', 'offset=-1', 'offset=abc'])
async def test_invalid_message_pagination_returns_string_detail(conversation, query):
    response = await conversation.client.get(conversation.message_path + '?' + query, headers=conversation.headers)
    assert response.status_code == 422
    assert isinstance(response.json()['detail'], str)


async def test_malformed_message_path_and_json_are_rejected(conversation):
    for method in ('GET', 'POST'):
        response = await conversation.client.request(method, '/api/tickets/not-a-uuid/messages', headers=conversation.headers,
            **({'json': {'body': 'Reply'}} if method == 'POST' else {}))
        assert response.status_code == 422
        assert 'path.ticket_id:' in response.json()['detail']

    response = await conversation.client.post(conversation.message_path, headers={**conversation.headers, 'Content-Type': 'application/json'},
        content='{"body":"private-invalid-json",')
    assert response.status_code == 422
    assert 'private-invalid-json' not in response.text


async def test_failed_message_insert_rolls_back_ticket_activity(conversation):
    from app.models.ticket import Ticket
    from app.models.ticket_message import TicketMessage

    def fail_insert(*args):
        raise RuntimeError('Deliberate test failure after insert')

    event.listen(TicketMessage, 'after_insert', fail_insert)

    try:
        with pytest.raises(RuntimeError, match='Deliberate test failure'):
            await conversation.client.post(conversation.message_path, headers=conversation.headers, json={'body': 'Rolled back'})
    finally:
        event.remove(TicketMessage, 'after_insert', fail_insert)

    async with conversation.sessions() as db:
        assert await db.scalar(select(func.count()).select_from(TicketMessage)) == 0
        ticket = await db.get(Ticket, UUID(conversation.message_ticket_id))
        assert ticket.updated_at == datetime(2000, 1, 1)
