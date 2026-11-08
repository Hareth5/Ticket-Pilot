from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.validators import NonBlankStr, Omittable, RequestModel


class TeamCreate(RequestModel):
    name: NonBlankStr = Field(max_length=100)


class TeamUpdate(RequestModel):
    name: Omittable[NonBlankStr] = Field(default=None, max_length=100)


class TeamResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    name: str
