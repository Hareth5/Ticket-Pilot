from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.dependencies import get_current_user
from app.core.security import hash_password
from app.database import get_db
from app.models.team import Team
from app.models.user import User, UserRole
from app.schemas.team import TeamResponse
from app.schemas.user import AgentCreate, UserResponse

router = APIRouter(prefix="/api/admin", tags=["admin"])


def get_current_admin(user: Annotated[User, Depends(get_current_user)]) -> User:
    if user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Admin access required")
    return user


@router.get("/teams", response_model=list[TeamResponse])
async def list_admin_teams(
    admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[Team]:
    # Small predefined dropdown lookup, not a team-management endpoint.
    return list(await db.scalars(select(Team).order_by(Team.name, Team.id)))


@router.post("/users", response_model=UserResponse, status_code=201)
async def create_agent(
    body: AgentCreate,
    admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    if await db.get(Team, body.team_id) is None:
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
