from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.validators import NonBlankStr, Omittable, RequestModel


class CategoryCreate(RequestModel):
    name: NonBlankStr = Field(max_length=255)
    team_id: UUID
    description: str | None = None
    is_active: bool = True


class CategoryUpdate(RequestModel):
    name: Omittable[NonBlankStr] = Field(default=None, max_length=255)
    team_id: Omittable[UUID] = None
    description: str | None = None
    is_active: Omittable[bool] = None


class CategoryResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    name: str
    description: str | None
    is_active: bool
    team_id: UUID


class AdminCategoryUpdate(RequestModel):
    name: Omittable[NonBlankStr] = Field(default=None, max_length=255)
    description: str | None = None
    is_active: Omittable[bool] = None


class CategoryOption(BaseModel):
    """Public fields needed by the customer ticket form."""

    id: UUID
    name: str
