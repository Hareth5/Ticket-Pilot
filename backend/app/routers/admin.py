from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.dependencies import get_current_user
from app.core.security import hash_password
from app.database import get_db
from app.models.category import Category
from app.models.team import Team
from app.models.ticket import Ticket, TicketStatus
from app.models.ticket_event import TicketEvent
from app.models.ticket_message import TicketMessage
from app.models.user import User, UserRole
from app.schemas.category import AdminCategoryUpdate, CategoryCreate, CategoryResponse
from app.schemas.team import TeamCreate, TeamResponse, TeamUpdate
from app.schemas.user import AgentCreate, AgentUpdate, UserResponse

router = APIRouter(prefix="/api/admin", tags=["admin"])


def get_current_admin(user: Annotated[User, Depends(get_current_user)]) -> User:
    if user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Admin access required")

    return user


@router.get("/stats")
async def get_admin_stats(
    admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    status_rows = (await db.execute(select(Ticket.status, func.count(Ticket.id))
        .group_by(Ticket.status))).all()
    category_rows = (await db.execute(select(Category.id, Category.name, func.count(Ticket.id))
        .outerjoin(Ticket, Ticket.category_id == Category.id)
        .group_by(Category.id, Category.name).order_by(Category.name, Category.id))).all()
    uncategorized = await db.scalar(select(func.count(Ticket.id)).where(Ticket.category_id.is_(None)))

    closed = (await db.execute(select(Ticket.id, Ticket.created_at).where(
        Ticket.status == TicketStatus.CLOSED))).all()
    closed_ids = [ticket_id for ticket_id, _ in closed]
    response_seconds = []
    closure_seconds = []

    if closed_ids:
        first_replies = dict((await db.execute(select(TicketMessage.ticket_id, func.min(TicketMessage.created_at))
            .join(User, User.id == TicketMessage.author_id)
            .where(TicketMessage.ticket_id.in_(closed_ids), TicketMessage.is_internal_note.is_(False),
                   User.role == UserRole.AGENT).group_by(TicketMessage.ticket_id))).all())
        closure_events = (await db.execute(select(TicketEvent.ticket_id, TicketEvent.created_at, TicketEvent.new_value)
            .where(TicketEvent.ticket_id.in_(closed_ids), TicketEvent.event_type == "status_changed",
            ))).all()

        closures = {}
        for ticket_id, closed_at, value in closure_events:
            if value == "closed" and (ticket_id not in closures or closed_at > closures[ticket_id]):
                closures[ticket_id] = closed_at

        for ticket_id, created_at in closed:
            if ticket_id in first_replies:
                response_seconds.append((first_replies[ticket_id] - created_at).total_seconds())
            if ticket_id in closures:
                closure_seconds.append((closures[ticket_id] - created_at).total_seconds())

    return {
        "by_status": {status.value: count for status, count in status_rows},
        "by_category": [{"id": str(category_id), "name": name, "count": count}
                        for category_id, name, count in category_rows]
                       + ([{"id": None, "name": "Uncategorized", "count": uncategorized}] if uncategorized else []),
        "closed_count": len(closed),
        "average_first_response_seconds": sum(response_seconds) / len(response_seconds) if response_seconds else None,
        "average_closure_seconds": sum(closure_seconds) / len(closure_seconds) if closure_seconds else None,
    }


@router.get("/categories", response_model=list[CategoryResponse])
async def list_categories(
    admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    return list(await db.scalars(select(Category).order_by(Category.name, Category.id)))


@router.post("/categories", response_model=CategoryResponse, status_code=201)
async def create_category(
    body: CategoryCreate,
    admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    team = await db.scalar(select(Team.id).where(Team.id == body.team_id).with_for_update(key_share=True))
    staffed = await db.scalar(select(User.id).where(
        User.team_id == team, User.role == UserRole.AGENT, User.is_active.is_(True),
    ).limit(1)) if team is not None else None

    if staffed is None:
        raise HTTPException(status_code=422, detail="Choose a team with an active agent")

    category = Category(**body.model_dump())
    db.add(category)
    await db.commit()

    return category


@router.patch("/categories/{category_id}", response_model=CategoryResponse)
async def update_category(
    category_id: UUID,
    body: AdminCategoryUpdate,
    admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    category = await db.scalar(select(Category).where(Category.id == category_id).with_for_update())
    if category is None:
        raise HTTPException(status_code=404, detail="Category not found")

    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(category, field, value)

    await db.commit()

    return category


@router.get("/teams", response_model=list[TeamResponse])
async def list_admin_teams(
    admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    eligible_for_categories: bool = False,
) -> list[Team]:
    query = select(Team).order_by(Team.name, Team.id)
    if eligible_for_categories:
        query = query.where(select(User.id).where(
            User.team_id == Team.id, User.role == UserRole.AGENT, User.is_active.is_(True),
        ).exists())

    return list(await db.scalars(query))


@router.post("/teams", response_model=TeamResponse, status_code=201)
async def create_team(
    body: TeamCreate,
    admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Team:
    name = body.name.strip()
    existing = await db.scalar(select(Team.id).where(func.lower(Team.name) == name.lower()))
    if existing is not None:
        raise HTTPException(status_code=409, detail="Team name is already in use")

    team = Team(name=name)
    db.add(team)

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        existing = await db.scalar(select(Team.id).where(func.lower(Team.name) == name.lower()))
        if existing is not None:
            raise HTTPException(status_code=409, detail="Team name is already in use") from exc

        raise

    return team


@router.patch("/teams/{team_id}", response_model=TeamResponse)
async def update_team(
    team_id: UUID,
    body: TeamUpdate,
    admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Team:
    team = await db.scalar(select(Team).where(Team.id == team_id).with_for_update(key_share=True))
    if team is None:
        raise HTTPException(status_code=404, detail="Team not found")

    if body.name is not None:
        name = body.name.strip()
        if team.name == "Customer Support" and name != team.name:
            raise HTTPException(status_code=409, detail="Customer Support team cannot be renamed")

        existing = await db.scalar(select(Team.id).where(
            func.lower(Team.name) == name.lower(), Team.id != team.id,
        ))
        if existing is not None:
            raise HTTPException(status_code=409, detail="Team name is already in use")

        team.name = name

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        existing = await db.scalar(select(Team.id).where(
            func.lower(Team.name) == name.lower(), Team.id != team_id,
        )) if body.name is not None else None
        if existing is not None:
            raise HTTPException(status_code=409, detail="Team name is already in use") from exc

        raise

    return team


@router.delete("/teams/{team_id}", status_code=204)
async def delete_team(
    team_id: UUID,
    admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    # A full row lock also conflicts with PostgreSQL's foreign-key checks.
    team = await db.scalar(select(Team).where(Team.id == team_id).with_for_update())
    if team is None:
        raise HTTPException(status_code=404, detail="Team not found")

    if team.name == "Customer Support":
        raise HTTPException(status_code=409, detail="Customer Support team cannot be deleted")

    linked = (await db.execute(select(
        select(User.id).where(User.team_id == team_id).exists(),
        select(Category.id).where(Category.team_id == team_id).exists(),
        select(Ticket.id).where(Ticket.team_id == team_id).exists(),
    ))).one()
    reasons = [label for label, used in zip(("accounts", "categories", "tickets"), linked, strict=True) if used]

    if reasons:
        raise HTTPException(status_code=409, detail=f"Team is linked to {', '.join(reasons)} and cannot be deleted")

    # Delete only the team row. The database keeps its foreign-key protection.
    await db.execute(delete(Team).where(Team.id == team_id))
    await db.commit()

    return Response(status_code=204)


@router.get("/users", response_model=list[UserResponse])
async def list_agents(
    admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[User]:
    query = select(User).where(User.role == UserRole.AGENT).order_by(User.created_at.desc(), User.id.desc())

    return list(await db.scalars(query))


@router.post("/users", response_model=UserResponse, status_code=201)
async def create_agent(
    body: AgentCreate,
    admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    team_id = await db.scalar(select(Team.id).where(
        Team.id == body.team_id,
    ).with_for_update(read=True, key_share=True))

    if team_id is None:
        raise HTTPException(status_code=422, detail="Choose an existing team")

    existing = await db.scalar(select(User.id).where(func.lower(User.email) == body.email))
    if existing is not None:
        raise HTTPException(status_code=409, detail="Email is already registered")

    agent = User(
        email=body.email, full_name=body.full_name, team_id=body.team_id,
        password_hash=await run_in_threadpool(hash_password, body.password.get_secret_value()),
        role=UserRole.AGENT, is_active=True,
    )
    db.add(agent)

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        # Handle a concurrent signup without hiding other constraint failures.
        existing = await db.scalar(select(User.id).where(func.lower(User.email) == body.email))
        if existing is not None:
            raise HTTPException(status_code=409, detail="Email is already registered") from exc

        raise

    await db.refresh(agent)

    return agent


async def reassign_tickets(db: AsyncSession, agent: User, admin_id: UUID) -> None:
    assigned = select(Ticket).where(
        Ticket.assigned_agent_id == agent.id,
        Ticket.status != TicketStatus.CLOSED,
    )
    if agent.team_id is None:
        if await db.scalar(assigned.with_only_columns(Ticket.id).limit(1)) is not None:
            raise HTTPException(status_code=409, detail="The assigned tickets require an active replacement in their team")
        return

    replacements = list(await db.scalars(select(User.id).where(
        User.team_id == agent.team_id,
        User.role == UserRole.AGENT,
        User.is_active.is_(True),
        User.id != agent.id,
    ).order_by(User.created_at, User.id)))
    if agent.is_active and not replacements:
        raise HTTPException(status_code=409, detail="This team must keep at least one active agent")

    tickets = list(await db.scalars(assigned.order_by(Ticket.created_at, Ticket.id).with_for_update()))
    if not tickets:
        return

    if not replacements or any(ticket.team_id != agent.team_id for ticket in tickets):
        raise HTTPException(status_code=409, detail="The assigned tickets require an active replacement in their team")

    counts = dict((await db.execute(select(Ticket.assigned_agent_id, func.count()).where(
        Ticket.team_id == agent.team_id,
        Ticket.assigned_agent_id.in_(replacements),
        Ticket.status != TicketStatus.CLOSED,
    ).group_by(Ticket.assigned_agent_id))).all())
    now = datetime.now(UTC).replace(tzinfo=None)

    for ticket in tickets:
        # Replacements are in account creation order, so min keeps the oldest on ties.
        replacement = min(replacements, key=lambda candidate: counts.get(candidate, 0))

        ticket.assigned_agent_id = replacement
        ticket.updated_at = now
        counts[replacement] = counts.get(replacement, 0) + 1
        db.add(TicketEvent(ticket_id=ticket.id, actor_id=admin_id, event_type="reassigned",
                           old_value=str(agent.id), new_value=str(replacement), created_at=now))


@router.patch("/users/{agent_id}", response_model=UserResponse)
async def update_agent(
    agent_id: UUID,
    body: AgentUpdate,
    admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    query = select(User).where(User.id == agent_id, User.role == UserRole.AGENT)
    agent = await db.scalar(query)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")

    original_team = agent.team_id
    team_ids = {team_id for team_id in (original_team, body.team_id) if team_id is not None}
    if team_ids:
        # Serialize departures and claims within each team. A stable order also
        # prevents two admins moving agents between the same teams from deadlocking.
        locked_ids = set(await db.scalars(select(Team.id).where(
            Team.id.in_(team_ids),
        ).order_by(Team.id).with_for_update(key_share=True)))
        if body.team_id is not None and body.team_id not in locked_ids:
            raise HTTPException(status_code=422, detail="Choose an existing team")

    # Teamless legacy agents cannot claim tickets. Lock their account directly
    # to serialize requests trying to assign them to different teams.
    if original_team is None:
        query = query.with_for_update(key_share=True)
    agent = await db.scalar(query.execution_options(populate_existing=True))
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")

    if agent.team_id != original_team:
        raise HTTPException(status_code=409, detail="The agent's team changed. Reload the agent list and try again.")

    changes = body.model_dump(exclude_unset=True)
    moving = changes.get("team_id", original_team) != original_team
    deactivating = agent.is_active and body.is_active is False

    if body.is_active is True and changes.get("team_id", original_team) is None:
        raise HTTPException(status_code=422, detail="Choose an existing team")
    if body.email is not None:
        duplicate = select(User.id).where(User.id != agent.id, func.lower(User.email) == body.email)
        if await db.scalar(duplicate) is not None:
            raise HTTPException(status_code=409, detail="Email is already registered")

    if moving or deactivating:
        await reassign_tickets(db, agent, admin.id)

    for field, value in changes.items():
        setattr(agent, field, value)

    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        if body.email is not None and await db.scalar(duplicate) is not None:
            raise HTTPException(status_code=409, detail="Email is already registered")
        raise
    return agent
