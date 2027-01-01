from datetime import datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, func, select, update
from test_ticket_workflow import (
    agent_queue,
    anyio_backend,
    backend,
    conversation,
    tickets,
    workflow,
)

pytestmark = pytest.mark.anyio


@pytest.fixture
async def resolved_ticket(workflow):
    result = await workflow.client.patch(workflow.ticket_path, headers=workflow.agent_headers, json={'status': 'resolved'})
    assert result.status_code == 200
    workflow.resolution = result.json()['resolved_at']

    return workflow


async def test_customer_closes_owned_resolved_ticket_and_closed_is_final(resolved_ticket):
    state = resolved_ticket
    response = await state.client.patch(state.ticket_path, headers=state.headers, json={'status': 'closed'})
    assert response.status_code == 200
    closed = response.json()
    assert closed['status'] == 'closed' and closed['resolved_at'] == state.resolution
    assert datetime.fromisoformat(closed['updated_at']) >= datetime.fromisoformat(state.resolution)
    history = (await state.client.get(state.ticket_path + '/events', headers=state.agent_headers)).json()
    assert len(history) == 4
    closure = next(e for e in history if e['new_value'] == 'closed')
    assert closure['actor_id'] == str(state.user_id)
    assert closure['old_value'] == 'resolved' and closure['event_type'] == 'status_changed'
    assert (await state.client.patch(state.ticket_path, headers=state.headers, json={'status': 'closed'})).status_code == 409

    for headers in (state.headers, state.agent_headers):
        assert (await state.client.post(state.message_path, headers=headers, json={'body': 'No replies'})).status_code == 409
        assert (await state.client.patch(state.ticket_path, headers=headers, json={'status': 'in_progress'})).status_code in (403, 409)

    assert (await state.client.post(state.ticket_path + '/assign-to-me', headers=state.agent_headers)).status_code == 409
    assert (await state.client.get(state.ticket_path + '/events', headers=state.headers)).status_code == 403


@pytest.mark.parametrize('old', ['open', 'in_progress', 'waiting_on_customer', 'closed'])
async def test_customer_cannot_close_other_statuses(resolved_ticket, old):
    from app.models.ticket import Ticket, TicketStatus
    from app.models.ticket_event import TicketEvent
    state = resolved_ticket

    async with state.sessions() as db:
        await db.execute(update(Ticket).where(Ticket.id == UUID(state.message_ticket_id)).values(status=TicketStatus(old)))
        await db.commit()

    assert (await state.client.patch(state.ticket_path, headers=state.headers, json={'status': 'closed'})).status_code == 409

    async with state.sessions() as db:
        assert (await db.get(Ticket, UUID(state.message_ticket_id))).status.value == old
        assert await db.scalar(select(func.count()).select_from(TicketEvent)) == 3


async def test_closure_ownership_role_and_narrow_input(resolved_ticket):
    from app.models.user import UserRole
    state = resolved_ticket
    assert (await state.client.patch(state.ticket_path, json={'status': 'closed'})).status_code == 401

    for ticket_id in (state.queue_ids[0], str(uuid4())):
        response = await state.client.patch(f'/api/tickets/{ticket_id}', headers=state.headers, json={'status': 'closed'})
        assert response.status_code == 404

    assert (await state.client.patch(state.ticket_path, headers=state.agent_headers, json={'status': 'closed'})).status_code == 409

    for data in [{'status': 'closed', 'customer_id': str(state.user_id)}, {'status': 'closed', 'priority': 'urgent'}, {'status': None}]:
        response = await state.client.patch(state.ticket_path, headers=state.headers, json=data)
        assert response.status_code == 422 and isinstance(response.json()['detail'], str)

    for target in ['open', 'in_progress', 'waiting_on_customer', 'resolved']:
        # in_progress is now the approved owner-reopening transition.
        if target != 'in_progress':
            assert (await state.client.patch(state.ticket_path, headers=state.headers, json={'status': target})).status_code == 403

    async with state.sessions() as db:
        await db.execute(update(state.User).where(state.User.id == state.agent_id).values(role=UserRole.ADMIN))
        await db.commit()

    assert (await state.client.patch(state.ticket_path, headers=state.agent_headers, json={'status': 'closed'})).status_code == 403


async def test_closure_audit_failure_rolls_back_state_and_activity(resolved_ticket):
    from app.models.ticket import Ticket
    from app.models.ticket_event import TicketEvent
    state = resolved_ticket

    async with state.sessions() as db:
        await db.execute(update(Ticket).where(Ticket.id == UUID(state.message_ticket_id)).values(updated_at=datetime(2000, 1, 1)))
        await db.commit()

    def fail(*args):
        raise RuntimeError('Deliberate closure audit failure')
    event.listen(TicketEvent, 'after_insert', fail)

    try:
        with pytest.raises(RuntimeError, match='Deliberate closure audit failure'):
            await state.client.patch(state.ticket_path, headers=state.headers, json={'status': 'closed'})
    finally:
        event.remove(TicketEvent, 'after_insert', fail)

    async with state.sessions() as db:
        ticket = await db.get(Ticket, UUID(state.message_ticket_id))
        assert ticket.status.value == 'resolved'
        assert ticket.updated_at == datetime(2000, 1, 1)
        assert ticket.resolved_at == datetime.fromisoformat(state.resolution)
        assert await db.scalar(select(func.count()).select_from(TicketEvent)) == 3
