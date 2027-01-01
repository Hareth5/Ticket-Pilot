from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.validators import NonBlankStr, Omittable, RequestModel


class KBArticleCreate(RequestModel):
    title: NonBlankStr = Field(max_length=255)
    content: NonBlankStr
    category_id: UUID
    is_published: bool = False


class KBArticleUpdate(RequestModel):
    title: Omittable[NonBlankStr] = Field(default=None, max_length=255)
    content: Omittable[NonBlankStr] = None
    category_id: Omittable[UUID] = None
    is_published: Omittable[bool] = None


class KBArticleResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    title: str
    content: str
    category_id: UUID
    is_published: bool
    ingestion_status: str
    created_by: UUID
    created_at: datetime
    updated_at: datetime
