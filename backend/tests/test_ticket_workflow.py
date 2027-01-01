from datetime import datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, func, select, update
from test_ticket_messages import (
    agent_queue,
    anyio_backend,
    backend,
    conversation,
    tickets,
)

pytestmark = pytest.mark.anyio


@pytest.fixture
async def workflow(conversation):
    state = conversation
    state.ticket_path = f'/api/tickets/{state.message_ticket_id}'
    result = await state.client.post(state.ticket_path + '/assign-to-me', headers=state.agent_headers)
    assert result.status_code == 200

    return state


async def test_wait_reply_resume_resolve_and_team_history(workflow):
    state = workflow
    response = await state.client.patch(state.ticket_path, headers=state.agent_headers, json={'status': 'waiting_on_customer'})
    assert response.status_code == 200 and response.json()['resolved_at'] is None

    for body in ({'body': 'Public agent reply'}, {'body': 'Agent note', 'is_internal_note': True}):
        assert (await state.client.post(state.message_path, headers=state.agent_headers, json=body)).status_code == 201

    assert (await state.client.get(state.ticket_path, headers=state.agent_headers)).json()['status'] == 'waiting_on_customer'
    assert (await state.client.post(state.message_path, headers=state.headers, json={'body': 'Customer answer'})).status_code == 201
    assert (await state.client.get(state.ticket_path, headers=state.headers)).json()['status'] == 'in_progress'
    resolved = await state.client.patch(state.ticket_path, headers=state.agent_headers, json={'status': 'resolved'})
    assert resolved.status_code == 200
    assert resolved.json()['resolved_at'] == resolved.json()['updated_at']
    events = await state.client.get(state.ticket_path + '/events', headers=state.agent_headers)
    assert events.status_code == 200 and len(events.json()) == 5
    customer_event = next(e for e in events.json() if e['old_value'] == 'waiting_on_customer')
    assert customer_event['actor_id'] == str(state.user_id) and customer_event['actor_name'] == 'Test Customer'
    assert customer_event['new_value'] == 'in_progress'
    assert 'Agent note' not in events.text and 'password' not in events.text
    assert (await state.client.get(state.ticket_path + '/events', headers=state.headers)).status_code == 403
    teammate = await state.client.post('/api/auth/login', data={'username': 'teammate@example.com', 'password': 'correct-password'})
    teammate_headers = {'Authorization': 'Bearer ' + teammate.json()['access_token']}
    assert (await state.client.get(state.ticket_path + '/events', headers=teammate_headers)).status_code == 200
    assert (await state.client.patch(state.ticket_path, headers=teammate_headers, json={'status': 'waiting_on_customer'})).status_code == 403


@pytest.mark.parametrize('old,new', [
    ('open', 'resolved'), ('waiting_on_customer', 'resolved'), ('resolved', 'in_progress'),
    ('resolved', 'closed'), ('closed', 'in_progress'), ('in_progress', 'open'), ('in_progress', 'in_progress'),
])
async def test_unapproved_transitions_are_rejected_without_events(workflow, old, new):
    from app.models.ticket import Ticket, TicketStatus
    from app.models.ticket_event import TicketEvent

    async with workflow.sessions() as db:
        await db.execute(update(Ticket).where(Ticket.id == UUID(workflow.message_ticket_id)).values(status=TicketStatus(old)))
        await db.commit()

    response = await workflow.client.patch(workflow.ticket_path, headers=workflow.agent_headers, json={'status': new})
    assert response.status_code == 409

    async with workflow.sessions() as db:
        assert (await db.get(Ticket, UUID(workflow.message_ticket_id))).status.value == old
        assert await db.scalar(select(func.count()).select_from(TicketEvent)) == 2


@pytest.mark.parametrize('data', [{}, {'status': None}, {'status': 'unknown'},
    {'status': 'resolved', 'priority': 'urgent'}, {'status': 'resolved', 'assigned_agent_id': None}])
async def test_status_schema_is_narrow_and_required(workflow, data):
    response = await workflow.client.patch(workflow.ticket_path, headers=workflow.agent_headers, json=data)
    assert response.status_code == 422 and isinstance(response.json()['detail'], str)


async def test_role_team_and_assignment_permissions(workflow):
    from app.models.ticket import Ticket
    from app.models.user import UserRole
    state = workflow
    assert (await state.client.patch(state.ticket_path, headers=state.headers, json={'status': 'resolved'})).status_code == 403
    assert (await state.client.get(state.ticket_path + '/events')).status_code == 401
    assert (await state.client.patch(state.ticket_path, json={'status': 'resolved'})).status_code == 401

    for ticket_id in (state.foreign_ticket_id, uuid4()):
        path = f'/api/tickets/{ticket_id}'
        assert (await state.client.patch(path, headers=state.agent_headers, json={'status': 'resolved'})).status_code == 404
        assert (await state.client.get(path + '/events', headers=state.agent_headers)).status_code == 404

    async with state.sessions() as db:
        await db.execute(update(Ticket).where(Ticket.id == UUID(state.message_ticket_id)).values(assigned_agent_id=None))
        await db.commit()

    assert (await state.client.patch(state.ticket_path, headers=state.agent_headers, json={'status': 'resolved'})).status_code == 403

    for values in ({'team_id': None}, {'role': UserRole.ADMIN}, {'role': UserRole.AGENT, 'is_active': False}):
        async with state.sessions() as db:
            await db.execute(update(state.User).where(state.User.id == state.agent_id).values(**values))
            await db.commit()
        assert (await state.client.patch(state.ticket_path, headers=state.agent_headers, json={'status': 'resolved'})).status_code == 403
        assert (await state.client.get(state.ticket_path + '/events', headers=state.agent_headers)).status_code == 403


@pytest.mark.parametrize('mode', ['patch', 'reply'])
async def test_audit_failure_rolls_back_status_time_and_message(workflow, mode):
    from app.models.ticket import Ticket, TicketStatus
    from app.models.ticket_event import TicketEvent
    from app.models.ticket_message import TicketMessage
    state = workflow
    initial = TicketStatus.WAITING_ON_CUSTOMER if mode == 'reply' else TicketStatus.IN_PROGRESS

    async with state.sessions() as db:
        await db.execute(update(Ticket).where(Ticket.id == UUID(state.message_ticket_id)).values(
            status=initial, updated_at=datetime(2000, 1, 1)))
        await db.commit()

    def fail(*args):
        raise RuntimeError('Deliberate workflow audit failure')
    event.listen(TicketEvent, 'after_insert', fail)

    try:
        with pytest.raises(RuntimeError, match='Deliberate workflow audit failure'):
            if mode == 'reply':
                await state.client.post(state.message_path, headers=state.headers, json={'body': 'Rollback reply'})
            else:
                await state.client.patch(state.ticket_path, headers=state.agent_headers, json={'status': 'resolved'})
    finally:
        event.remove(TicketEvent, 'after_insert', fail)

    async with state.sessions() as db:
        ticket = await db.get(Ticket, UUID(state.message_ticket_id))
        assert ticket.status == initial and ticket.resolved_at is None
        assert ticket.updated_at == datetime(2000, 1, 1)
        assert await db.scalar(select(func.count()).select_from(TicketEvent)) == 2
        assert await db.scalar(select(func.count()).select_from(TicketMessage)) == 0


async def test_history_pagination_stable_order_and_validation(workflow):
    from app.models.ticket_event import TicketEvent
    state = workflow

    async with state.sessions() as db:
        for i in range(25):
            db.add(TicketEvent(id=UUID(int=0xa0000000000000000000000000000000 + i),
                ticket_id=UUID(state.message_ticket_id), actor_id=None, event_type='status_changed',
                old_value='open', new_value='in_progress', created_at=datetime(2030, 1, 1)))
        await db.commit()

    path = state.ticket_path + '/events'
    first = (await state.client.get(path + '?limit=20', headers=state.agent_headers)).json()
    assert len(first) == 20 and first[0]['actor_name'] is None
    assert [e['id'] for e in first] == [str(UUID(int=0xa0000000000000000000000000000000 + i)) for i in range(24, 4, -1)]
    second = (await state.client.get(path + '?limit=20&offset=20', headers=state.agent_headers)).json()
    assert len(second) == 7

    for query in ['limit=0', 'limit=101', 'offset=-1']:
        assert (await state.client.get(path + '?' + query, headers=state.agent_headers)).status_code == 422
