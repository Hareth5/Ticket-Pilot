from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.category import Category
from app.models.user import User
from app.routers.tickets import get_current_customer
from app.schemas.category import CategoryOption

router = APIRouter(prefix="/api/categories", tags=["categories"])


@router.get("", response_model=list[CategoryOption])
@router.get("", response_model=list[CategoryOption])
async def list_active_categories(
    customer: Annotated[User, Depends(get_current_customer)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    # Only expose the fields needed by the customer category selector.
    result = await db.execute(
        select(Category.id, Category.name)
        .where(Category.is_active.is_(True))
        .order_by(Category.name, Category.id)
    )

    return result.mappings().all()
