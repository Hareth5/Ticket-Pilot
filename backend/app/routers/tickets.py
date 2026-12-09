from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user
from app.database import get_db
from app.models.category import Category
from app.models.ticket import Ticket, TicketPriority, TicketStatus
from app.models.user import User, UserRole
from app.schemas.ticket import TicketCreate, TicketResponse


router = APIRouter(prefix="/api/tickets", tags=["tickets"])


def get_current_customer(user: Annotated[User, Depends(get_current_user)]) -> User:
    if user.role != UserRole.CUSTOMER:
        raise HTTPException(status_code=403, detail="Customer access required")
    return user


@router.post("", response_model=TicketResponse, status_code=status.HTTP_201_CREATED)
async def create_ticket(
    body: TicketCreate,
    customer: Annotated[User, Depends(get_current_customer)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Ticket:
    category = await db.get(Category, body.category_id)
    if category is None or not category.is_active:
        raise HTTPException(status_code=422, detail="Choose an active category")

    # Identity and routing come from trusted server data, not client-supplied IDs.
    ticket = Ticket(
        customer_id=customer.id,
        team_id=category.team_id,
        category_id=category.id,
        subject=body.subject,
        body=body.body,
        status=TicketStatus.OPEN,
        priority=TicketPriority.MEDIUM,
    )
    db.add(ticket)
    await db.commit()
    await db.refresh(ticket)
    return ticket


@router.get("", response_model=list[TicketResponse])
async def list_my_tickets(
    customer: Annotated[User, Depends(get_current_customer)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[Ticket]:
    result = await db.scalars(
        select(Ticket)
        .where(Ticket.customer_id == customer.id)
        # The ID breaks ties when tickets have the same creation timestamp.
        .order_by(Ticket.created_at.desc(), Ticket.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(result)


@router.get("/{ticket_id}", response_model=TicketResponse)
async def get_ticket(
    ticket_id: UUID,
    customer: Annotated[User, Depends(get_current_customer)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Ticket:
    ticket = await db.scalar(select(Ticket).where(
        Ticket.id == ticket_id,
        Ticket.customer_id == customer.id,
    ))
    # Missing and unowned tickets share a response to avoid disclosing other tickets.
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    return ticket
