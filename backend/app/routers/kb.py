from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user
from app.database import get_db
from app.models.category import Category
from app.models.kb_article import KBArticle
from app.models.kb_chunk import KBChunk
from app.models.user import User, UserRole
from app.schemas.kb_article import KBArticleCreate, KBArticleResponse, KBArticleUpdate
from app.routers.admin import get_current_admin

router = APIRouter(prefix="/api/kb/articles", tags=["knowledge base"])


@router.get("", response_model=list[KBArticleResponse])
async def list_articles(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    query = select(KBArticle).order_by(KBArticle.updated_at.desc(), KBArticle.id.desc())
    if user.role == UserRole.CUSTOMER:
        query = query.where(KBArticle.is_published.is_(True))
    return list(await db.scalars(query))


@router.post("", response_model=KBArticleResponse, status_code=201)
async def create_article(
    body: KBArticleCreate,
    admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    if await db.get(Category, body.category_id) is None:
        raise HTTPException(status_code=422, detail="Choose an existing category")
    article = KBArticle(**body.model_dump(), created_by=admin.id)
    db.add(article)
    await db.commit()
    await db.refresh(article)
    return article


@router.put("/{article_id}", response_model=KBArticleResponse)
async def update_article(
    article_id: UUID,
    body: KBArticleUpdate,
    admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    article = await db.scalar(select(KBArticle).where(KBArticle.id == article_id).with_for_update())
    if article is None:
        raise HTTPException(status_code=404, detail="Article not found")
    if body.category_id is not None and await db.get(Category, body.category_id) is None:
        raise HTTPException(status_code=422, detail="Choose an existing category")
    changes = body.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(article, field, value)
    if any(field in changes for field in ("title", "content", "category_id")):
        await db.execute(delete(KBChunk).where(KBChunk.article_id == article.id))
    article.updated_at = datetime.now(UTC).replace(tzinfo=None)
    await db.commit()
    return article


@router.delete("/{article_id}", status_code=204)
async def delete_article(
    article_id: UUID,
    admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    article = await db.scalar(select(KBArticle).where(KBArticle.id == article_id).with_for_update())
    if article is None:
        raise HTTPException(status_code=404, detail="Article not found")
    await db.delete(article)
    await db.commit()
    return Response(status_code=204)
