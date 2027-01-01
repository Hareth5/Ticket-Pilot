from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, func, select, update
from test_ticket_closure import (
    agent_queue,
    anyio_backend,
    backend,
    conversation,
    resolved_ticket,
    tickets,
    workflow,
)

pytestmark = pytest.mark.anyio


async def test_owner_reopens_keeps_assignment_and_can_reply(resolved_ticket):
    state = resolved_ticket
    original = (await state.client.get(state.ticket_path, headers=state.headers)).json()
    before = datetime.now(UTC).replace(tzinfo=None)
    response = await state.client.patch(state.ticket_path, headers=state.headers, json={'status': 'in_progress'})
    after = datetime.now(UTC).replace(tzinfo=None)
    assert response.status_code == 200
    reopened = response.json()
    assert reopened['status'] == 'in_progress' and reopened['resolved_at'] is None
    assert reopened['team_id'] == original['team_id']
    assert reopened['assigned_agent_id'] == original['assigned_agent_id']
    assert before <= datetime.fromisoformat(reopened['updated_at']) <= after
    history = (await state.client.get(state.ticket_path + '/events', headers=state.agent_headers)).json()
    assert len(history) == 4
    entry = next(e for e in history if e['old_value'] == 'resolved')
    assert entry['new_value'] == 'in_progress' and entry['actor_id'] == str(state.user_id)
    assert (await state.client.post(state.message_path, headers=state.headers, json={'body': 'The issue persists'})).status_code == 201
    again = await state.client.patch(state.ticket_path, headers=state.agent_headers, json={'status': 'resolved'})
    assert again.status_code == 200 and again.json()['resolved_at'] >= state.resolution


@pytest.mark.parametrize('old', ['open', 'in_progress', 'waiting_on_customer', 'closed'])
async def test_only_resolved_can_reopen(resolved_ticket, old):
    from app.models.ticket import Ticket, TicketStatus
    from app.models.ticket_event import TicketEvent
    state = resolved_ticket

    async with state.sessions() as db:
        await db.execute(update(Ticket).where(Ticket.id == UUID(state.message_ticket_id)).values(status=TicketStatus(old)))
        await db.commit()

    assert (await state.client.patch(state.ticket_path, headers=state.headers, json={'status': 'in_progress'})).status_code == 409

    async with state.sessions() as db:
        assert (await db.get(Ticket, UUID(state.message_ticket_id))).status.value == old
        assert await db.scalar(select(func.count()).select_from(TicketEvent)) == 3


@pytest.mark.parametrize('invalid', ['unassigned', 'missing', 'inactive', 'wrong_role', 'wrong_team'])
async def test_invalid_assignee_blocks_reopening_without_writes(resolved_ticket, invalid):
    from app.models.ticket import Ticket
    from app.models.ticket_event import TicketEvent
    from app.models.user import UserRole
    state = resolved_ticket

    async with state.sessions() as db:
        if invalid in ('unassigned', 'missing'):
            # SQLite permits a missing referenced row; production FKs normally prevent it.
            await db.execute(update(Ticket).where(Ticket.id == UUID(state.message_ticket_id)).values(
                assigned_agent_id=None if invalid == 'unassigned' else uuid4(), updated_at=datetime(2000, 1, 1)))
        else:
            values = {'is_active': False} if invalid == 'inactive' else {'role': UserRole.CUSTOMER} if invalid == 'wrong_role' else {'team_id': state.other_team_id}
            await db.execute(update(state.User).where(state.User.id == state.agent_id).values(**values))
            await db.execute(update(Ticket).where(Ticket.id == UUID(state.message_ticket_id)).values(updated_at=datetime(2000, 1, 1)))
        await db.commit()

    response = await state.client.patch(state.ticket_path, headers=state.headers, json={'status': 'in_progress'})
    assert response.status_code == 409
    assert 'active assigned agent' in response.json()['detail']

    async with state.sessions() as db:
        ticket = await db.get(Ticket, UUID(state.message_ticket_id))
        assert ticket.status.value == 'resolved' and ticket.resolved_at == datetime.fromisoformat(state.resolution)
        assert ticket.updated_at == datetime(2000, 1, 1)
        assert await db.scalar(select(func.count()).select_from(TicketEvent)) == 3


async def test_reopening_permissions_and_payload(resolved_ticket):
    from app.models.user import UserRole
    state = resolved_ticket
    assert (await state.client.patch(state.ticket_path, json={'status': 'in_progress'})).status_code == 401

    for ticket_id in (str(uuid4()), state.queue_ids[0]):
        assert (await state.client.patch(f'/api/tickets/{ticket_id}', headers=state.headers, json={'status': 'in_progress'})).status_code == 404

    assert (await state.client.patch(state.ticket_path, headers=state.agent_headers, json={'status': 'in_progress'})).status_code == 409

    for data in [{'status': 'in_progress', 'assigned_agent_id': str(state.agent_id)}, {'status': 'in_progress', 'resolved_at': None}]:
        assert (await state.client.patch(state.ticket_path, headers=state.headers, json=data)).status_code == 422

    async with state.sessions() as db:
        await db.execute(update(state.User).where(state.User.id == state.agent_id).values(role=UserRole.ADMIN))
        await db.commit()

    assert (await state.client.patch(state.ticket_path, headers=state.agent_headers, json={'status': 'in_progress'})).status_code == 403

    async with state.sessions() as db:
        await db.execute(update(state.User).where(state.User.id == state.user_id).values(is_active=False))
        await db.commit()

    assert (await state.client.patch(state.ticket_path, headers=state.headers, json={'status': 'in_progress'})).status_code == 403


async def test_reopening_audit_failure_preserves_resolution(resolved_ticket):
    from app.models.ticket import Ticket
    from app.models.ticket_event import TicketEvent
    state = resolved_ticket

    async with state.sessions() as db:
        await db.execute(update(Ticket).where(Ticket.id == UUID(state.message_ticket_id)).values(updated_at=datetime(2000, 1, 1)))
        await db.commit()

    def fail(*args):
        raise RuntimeError('Deliberate reopening audit failure')
    event.listen(TicketEvent, 'after_insert', fail)

    try:
        with pytest.raises(RuntimeError, match='Deliberate reopening audit failure'):
            await state.client.patch(state.ticket_path, headers=state.headers, json={'status': 'in_progress'})
    finally:
        event.remove(TicketEvent, 'after_insert', fail)

    async with state.sessions() as db:
        ticket = await db.get(Ticket, UUID(state.message_ticket_id))
        assert ticket.status.value == 'resolved' and ticket.resolved_at == datetime.fromisoformat(state.resolution)
        assert ticket.updated_at == datetime(2000, 1, 1) and ticket.assigned_agent_id == state.agent_id
        assert await db.scalar(select(func.count()).select_from(TicketEvent)) == 3
