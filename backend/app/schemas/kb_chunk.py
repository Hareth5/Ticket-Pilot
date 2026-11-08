from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.validators import NonBlankStr, Omittable, RequestModel


class KBChunkCreate(RequestModel):
    article_id: UUID
    content: NonBlankStr
    chunk_index: int = Field(ge=0)
    embedding: list[float] = Field(min_length=384, max_length=384)


class KBChunkUpdate(RequestModel):
    article_id: Omittable[UUID] = None
    content: Omittable[NonBlankStr] = None
    chunk_index: Omittable[int] = Field(default=None, ge=0)
    embedding: Omittable[list[float]] = Field(
        default=None, min_length=384, max_length=384
    )


class KBChunkResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    article_id: UUID
    content: str
    chunk_index: int
    embedding: list[float]
