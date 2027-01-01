from datetime import datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, select, update
from test_tickets import agent_queue, anyio_backend, backend, tickets

pytestmark = pytest.mark.anyio


@pytest.fixture
async def assignment(agent_queue):
    from app.models.ticket_event import TicketEvent

    async with agent_queue.sessions.kw['bind'].begin() as conn:
        await conn.run_sync(TicketEvent.__table__.create)

    agent_queue.claim_id = UUID(agent_queue.queue_ids[0])
    agent_queue.claim_path = f'/api/tickets/{agent_queue.claim_id}/assign-to-me'

    return agent_queue


async def test_claim_updates_ticket_and_records_two_events(assignment):
    from app.models.ticket_event import TicketEvent
    state = assignment
    response = await state.client.post(state.claim_path, headers=state.agent_headers)
    assert response.status_code == 200
    assert response.json()['assigned_agent_id'] == str(state.agent_id)
    assert response.json()['status'] == 'in_progress'

    async with state.sessions() as db:
        events = list(await db.scalars(select(TicketEvent)))

    assert len(events) == 2
    assert all(e.actor_id == state.agent_id and e.ticket_id == state.claim_id for e in events)
    by_type = {e.event_type: e for e in events}
    assert by_type['assigned'].old_value is None
    assert by_type['assigned'].new_value == str(state.agent_id)
    assert by_type['status_changed'].old_value == 'open'
    assert by_type['status_changed'].new_value == 'in_progress'
    # Repeated claims must not add another event pair.
    assert (await state.client.post(state.claim_path, headers=state.agent_headers)).status_code == 409

    async with state.sessions() as db:
        assert len(list(await db.scalars(select(TicketEvent)))) == 2


@pytest.mark.parametrize('status', ['in_progress', 'waiting_on_customer', 'resolved', 'closed'])
async def test_only_open_tickets_can_be_claimed(assignment, status):
    from app.models.ticket import Ticket, TicketStatus
    from app.models.ticket_event import TicketEvent

    async with assignment.sessions() as db:
        await db.execute(update(Ticket).where(Ticket.id == assignment.claim_id).values(status=TicketStatus(status)))
        await db.commit()

    response = await assignment.client.post(assignment.claim_path, headers=assignment.agent_headers)
    assert response.status_code == 409

    async with assignment.sessions() as db:
        assert (await db.get(Ticket, assignment.claim_id)).assigned_agent_id is None
        assert list(await db.scalars(select(TicketEvent))) == []


@pytest.mark.parametrize('assignee', ['self', 'other'])
async def test_existing_assignment_cannot_be_taken_over(assignment, assignee):
    from app.models.ticket import Ticket
    from app.models.ticket_event import TicketEvent

    async with assignment.sessions() as db:
        user_id = assignment.agent_id if assignee == 'self' else await db.scalar(
            select(assignment.User.id).where(assignment.User.email == 'teammate@example.com'))
        await db.execute(update(Ticket).where(Ticket.id == assignment.claim_id).values(assigned_agent_id=user_id))
        await db.commit()

    assert (await assignment.client.post(assignment.claim_path, headers=assignment.agent_headers)).status_code == 409

    async with assignment.sessions() as db:
        ticket = await db.get(Ticket, assignment.claim_id)
        assert ticket.assigned_agent_id == user_id and ticket.status.value == 'open'
        assert list(await db.scalars(select(TicketEvent))) == []


async def test_claim_permissions_and_current_team(assignment):
    from app.models.user import UserRole
    state = assignment
    assert (await state.client.post(state.claim_path)).status_code == 401
    assert (await state.client.post(state.claim_path, headers=state.headers)).status_code == 403

    for ticket_id in (state.foreign_ticket_id, uuid4()):
        response = await state.client.post(f'/api/tickets/{ticket_id}/assign-to-me', headers=state.agent_headers)
        assert response.status_code == 404 and response.json() == {'detail': 'Ticket not found'}

    for values, expected in [
        ({'team_id': state.other_team_id}, 404),
        ({'team_id': None}, 403),
        ({'team_id': state.team_id, 'role': UserRole.ADMIN}, 403),
        ({'role': UserRole.AGENT, 'is_active': False}, 403),
    ]:
        async with state.sessions() as db:
            await db.execute(update(state.User).where(state.User.id == state.agent_id).values(**values))
            await db.commit()
        assert (await state.client.post(state.claim_path, headers=state.agent_headers)).status_code == expected


async def test_audit_failure_rolls_back_entire_claim(assignment):
    from app.models.ticket import Ticket
    from app.models.ticket_event import TicketEvent

    async with assignment.sessions() as db:
        await db.execute(update(Ticket).where(Ticket.id == assignment.claim_id).values(updated_at=datetime(2000, 1, 1)))
        await db.commit()

    def fail(*args):
        raise RuntimeError('Deliberate audit failure')
    event.listen(TicketEvent, 'after_insert', fail)

    try:
        with pytest.raises(RuntimeError, match='Deliberate audit failure'):
            await assignment.client.post(assignment.claim_path, headers=assignment.agent_headers)
    finally:
        event.remove(TicketEvent, 'after_insert', fail)

    async with assignment.sessions() as db:
        ticket = await db.get(Ticket, assignment.claim_id)
        assert ticket.status.value == 'open' and ticket.assigned_agent_id is None
        assert ticket.updated_at == datetime(2000, 1, 1)
        assert list(await db.scalars(select(TicketEvent))) == []
