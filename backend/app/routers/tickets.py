from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import case, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user
from app.database import get_db
from app.models.team import Team
from app.models.ticket import Ticket, TicketPriority, TicketStatus
from app.models.ticket_event import TicketEvent
from app.models.ticket_message import TicketMessage
from app.models.user import User, UserRole
from app.schemas.ticket import (
    CustomerTicketResponse,
    TicketCreate,
    TicketResponse,
    TicketStatusUpdate,
)
from app.schemas.ticket_event import TicketEventResponse
from app.schemas.ticket_message import (
    AgentTicketMessageCreate,
    TicketMessageCreate,
    TicketMessageResponse,
)
from app.services.ticket_routing import classify_and_route_ticket

router = APIRouter(prefix="/api/tickets", tags=["tickets"])


def get_current_customer(user: Annotated[User, Depends(get_current_user)]) -> User:
    if user.role != UserRole.CUSTOMER:
        raise HTTPException(status_code=403, detail="Customer access required")

    return user


def get_ticket_reader(user: Annotated[User, Depends(get_current_user)]) -> User:
    if user.role not in (UserRole.CUSTOMER, UserRole.AGENT):
        raise HTTPException(status_code=403, detail="Customer or agent access required")

    if user.role == UserRole.AGENT and user.team_id is None:
        raise HTTPException(status_code=403, detail="Your agent account is not assigned to a team. Contact an administrator.")

    return user


def ticket_response(ticket: Ticket, user: User) -> TicketResponse | CustomerTicketResponse:
    if user.role == UserRole.AGENT:
        return TicketResponse.model_validate(ticket)

    return CustomerTicketResponse.model_validate(ticket)


@router.post("", response_model=CustomerTicketResponse, status_code=status.HTTP_201_CREATED)
async def create_ticket(
    body: TicketCreate,
    background_tasks: BackgroundTasks,
    customer: Annotated[User, Depends(get_current_customer)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CustomerTicketResponse:
    ticket = Ticket(
        customer_id=customer.id,
        team_id=None,
        category_id=None,
        subject=body.subject,
        body=body.body,
        status=TicketStatus.OPEN,
        priority=TicketPriority.MEDIUM,
    )
    db.add(ticket)
    await db.commit()
    await db.refresh(ticket)

    background_tasks.add_task(classify_and_route_ticket, ticket.id, db.bind)
    return CustomerTicketResponse.model_validate(ticket)


@router.get("", response_model=list[TicketResponse | CustomerTicketResponse])
async def list_my_tickets(
    user: Annotated[User, Depends(get_ticket_reader)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    ticket_status: Annotated[TicketStatus | None, Query(alias="status")] = None,
    priority: TicketPriority | None = None,
) -> list[TicketResponse | CustomerTicketResponse]:
    if user.role == UserRole.AGENT:
        query = select(Ticket).where(Ticket.team_id == user.team_id)
        # Explicit ranks work with both PostgreSQL enums and SQLite test values.
        priority_order = case(
            (Ticket.priority == TicketPriority.URGENT, 0),
            (Ticket.priority == TicketPriority.HIGH, 1),
            (Ticket.priority == TicketPriority.MEDIUM, 2),
            else_=3,
        )
        query = query.order_by(priority_order, Ticket.created_at.asc(), Ticket.id.asc())

    else:
        query = select(Ticket).where(Ticket.customer_id == user.id)
        query = query.order_by(Ticket.created_at.desc(), Ticket.id.desc())

    # Optional filters narrow the authorised scope; they never replace it.
    if ticket_status is not None:
        query = query.where(Ticket.status == ticket_status)
    if priority is not None:
        query = query.where(Ticket.priority == priority)

    result = await db.scalars(query.limit(limit).offset(offset))

    return [ticket_response(ticket, user) for ticket in result]


@router.get("/{ticket_id}", response_model=TicketResponse | CustomerTicketResponse)
async def get_ticket(
    ticket_id: UUID,
    user: Annotated[User, Depends(get_ticket_reader)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TicketResponse | CustomerTicketResponse:
    query = select(Ticket).where(Ticket.id == ticket_id)
    if user.role == UserRole.AGENT:
        query = query.where(Ticket.team_id == user.team_id)
    else:
        query = query.where(Ticket.customer_id == user.id)

    ticket = await db.scalar(query)

    # Missing and unowned tickets share a response to avoid disclosing other tickets.
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")

    return ticket_response(ticket, user)


@router.get("/{ticket_id}/messages", response_model=list[TicketMessageResponse])
async def list_ticket_messages(
    ticket: Annotated[TicketResponse | CustomerTicketResponse, Depends(get_ticket)],
    user: Annotated[User, Depends(get_ticket_reader)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    query = select(
        *TicketMessage.__table__.c,
        User.full_name.label("author_name"), User.role.label("author_role"),
    ).join(User, TicketMessage.author_id == User.id).where(TicketMessage.ticket_id == ticket.id)

    if user.role == UserRole.CUSTOMER:
        # Filter before pagination: hidden notes never affect a customer's pages.
        query = query.where(TicketMessage.is_internal_note.is_(False))

    result = await db.execute(query.order_by(
        TicketMessage.created_at.desc(), TicketMessage.id.desc(),
    ).limit(limit).offset(offset))

    return result.mappings().all()


@router.post("/{ticket_id}/messages", response_model=TicketMessageResponse, status_code=201)
async def create_ticket_message(
    ticket_id: UUID,
    body: TicketMessageCreate | AgentTicketMessageCreate,
    user: Annotated[User, Depends(get_ticket_reader)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TicketMessageResponse:
    query = select(Ticket).where(Ticket.id == ticket_id)
    if user.role == UserRole.AGENT:
        query = query.where(Ticket.team_id == user.team_id)
    else:
        query = query.where(Ticket.customer_id == user.id)

    # Keep the status check, message insert and activity timestamp in one transaction.
    ticket = await db.scalar(query.with_for_update())
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    if user.role == UserRole.CUSTOMER and "is_internal_note" in body.model_fields_set:
        raise HTTPException(status_code=422, detail="body.is_internal_note: Extra inputs are not permitted")
    if ticket.status in (TicketStatus.RESOLVED, TicketStatus.CLOSED):
        raise HTTPException(status_code=409, detail="Messages cannot be added to resolved or closed tickets")

    message = TicketMessage(
        ticket_id=ticket.id, author_id=user.id, body=body.body,
        is_internal_note=isinstance(body, AgentTicketMessageCreate) and body.is_internal_note,
    )

    # This column stores UTC as timestamp without time zone, so asyncpg needs
    # a naive value. Compute UTC first; do not use the machine's local time.
    ticket.updated_at = datetime.now(UTC).replace(tzinfo=None)
    if user.role == UserRole.CUSTOMER and ticket.status == TicketStatus.WAITING_ON_CUSTOMER:
        ticket.status = TicketStatus.IN_PROGRESS
        db.add(TicketEvent(
            ticket_id=ticket.id, actor_id=user.id, event_type="status_changed",
            old_value="waiting_on_customer", new_value="in_progress", created_at=ticket.updated_at,
        ))

    db.add(message)
    await db.commit()
    await db.refresh(message)

    return TicketMessageResponse(
        id=message.id, ticket_id=message.ticket_id, author_id=message.author_id,
        author_name=user.full_name, author_role=user.role, body=message.body,
        is_internal_note=message.is_internal_note, created_at=message.created_at,
    )


@router.post("/{ticket_id}/assign-to-me", response_model=TicketResponse)
async def assign_ticket_to_me(
    ticket_id: UUID,
    user: Annotated[User, Depends(get_ticket_reader)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Ticket:
    if user.role != UserRole.AGENT:
        raise HTTPException(status_code=403, detail="Agent access required")

    team_id = user.team_id
    await db.scalar(select(Team.id).where(Team.id == team_id).with_for_update(key_share=True))

    # A claim that waited for an admin account change must use the current account.
    await db.refresh(user, attribute_names=["role", "is_active", "team_id"])
    if not user.is_active or user.role != UserRole.AGENT or user.team_id != team_id:
        raise HTTPException(status_code=403, detail="Your agent account or team changed. Refresh the queue and try again.")

    # The lock makes concurrent claims wait and recheck the committed state.
    ticket = await db.scalar(select(Ticket).where(
        Ticket.id == ticket_id, Ticket.team_id == team_id,
    ).with_for_update())
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    if ticket.assigned_agent_id is not None:
        raise HTTPException(status_code=409, detail="Ticket is already assigned")
    if ticket.status != TicketStatus.OPEN:
        raise HTTPException(status_code=409, detail="Only open tickets can be assigned to you")

    now = datetime.now(UTC).replace(tzinfo=None)
    ticket.assigned_agent_id = user.id
    ticket.status = TicketStatus.IN_PROGRESS
    ticket.updated_at = now

    db.add_all([
        TicketEvent(ticket_id=ticket.id, actor_id=user.id, event_type="assigned",
                    old_value=None, new_value=str(user.id), created_at=now),
        TicketEvent(ticket_id=ticket.id, actor_id=user.id, event_type="status_changed",
                    old_value="open", new_value="in_progress", created_at=now),
    ])
    await db.commit()
    await db.refresh(ticket)

    return ticket


@router.patch("/{ticket_id}", response_model=TicketResponse | CustomerTicketResponse)
async def update_ticket_status(
    ticket_id: UUID,
    body: TicketStatusUpdate,
    user: Annotated[User, Depends(get_ticket_reader)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TicketResponse | CustomerTicketResponse:
    query = select(Ticket).where(Ticket.id == ticket_id)
    if user.role == UserRole.CUSTOMER:
        query = query.where(Ticket.customer_id == user.id)
    else:
        query = query.where(Ticket.team_id == user.team_id)

    ticket = await db.scalar(query.with_for_update())
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")

    if user.role == UserRole.CUSTOMER:
        if body.status not in (TicketStatus.CLOSED, TicketStatus.IN_PROGRESS):
            raise HTTPException(status_code=403, detail="Customers may only close or reopen their resolved tickets")
        if ticket.status != TicketStatus.RESOLVED:
            raise HTTPException(status_code=409, detail="Only resolved tickets can be closed or reopened")
        if body.status == TicketStatus.IN_PROGRESS:
            assignee = None if ticket.assigned_agent_id is None else await db.scalar(
                select(User).where(User.id == ticket.assigned_agent_id).with_for_update())
            if (assignee is None or not assignee.is_active or assignee.role != UserRole.AGENT
                    or assignee.team_id != ticket.team_id):
                raise HTTPException(status_code=409, detail="Cannot reopen: an active assigned agent in this team is required")

    else:
        if ticket.assigned_agent_id != user.id:
            raise HTTPException(status_code=403, detail="Only the assigned agent can change ticket status")
        if ticket.status != TicketStatus.IN_PROGRESS or body.status not in (
            TicketStatus.WAITING_ON_CUSTOMER, TicketStatus.RESOLVED,
        ):
            raise HTTPException(status_code=409, detail="Only in-progress tickets can move to waiting on customer or resolved")

    now = datetime.now(UTC).replace(tzinfo=None)
    old_status = ticket.status.value
    ticket.status = body.status
    ticket.updated_at = now

    if body.status == TicketStatus.RESOLVED:
        ticket.resolved_at = now
    elif user.role == UserRole.CUSTOMER and body.status == TicketStatus.IN_PROGRESS:
        ticket.resolved_at = None

    db.add(TicketEvent(ticket_id=ticket.id, actor_id=user.id, event_type="status_changed",
        old_value=old_status, new_value=body.status.value, created_at=now))
    await db.commit()
    await db.refresh(ticket)

    return ticket_response(ticket, user)


@router.get("/{ticket_id}/events", response_model=list[TicketEventResponse])
async def list_ticket_events(
    ticket_id: UUID,
    user: Annotated[User, Depends(get_ticket_reader)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    if user.role != UserRole.AGENT:
        raise HTTPException(status_code=403, detail="Agent access required")

    ticket = await db.scalar(select(Ticket.id).where(Ticket.id == ticket_id, Ticket.team_id == user.team_id))
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")

    result = await db.execute(select(*TicketEvent.__table__.c, User.full_name.label("actor_name"))
        .outerjoin(User, TicketEvent.actor_id == User.id).where(TicketEvent.ticket_id == ticket_id)
        .order_by(TicketEvent.created_at.desc(), TicketEvent.id.desc()).limit(limit).offset(offset))

    return result.mappings().all()
