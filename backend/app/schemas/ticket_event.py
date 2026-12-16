from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.validators import NonBlankStr, Omittable, RequestModel


class TicketEventCreate(RequestModel):
    """Internal audit event input; actor is supplied by the backend."""

    ticket_id: UUID
    event_type: NonBlankStr = Field(max_length=50)
    actor_id: UUID | None = None
    old_value: dict[str, Any] | list[Any] | str | int | bool | None = None
    new_value: dict[str, Any] | list[Any] | str | int | bool | None = None


class TicketEventUpdate(RequestModel):
    ticket_id: Omittable[UUID] = None
    actor_id: UUID | None = None
    event_type: Omittable[NonBlankStr] = Field(default=None, max_length=50)
    old_value: dict[str, Any] | list[Any] | str | int | bool | None = None
    new_value: dict[str, Any] | list[Any] | str | int | bool | None = None


class TicketEventResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    ticket_id: UUID
    actor_id: UUID | None
    actor_name: str | None = None
    event_type: str
    old_value: dict[str, Any] | list[Any] | str | int | bool | None
    new_value: dict[str, Any] | list[Any] | str | int | bool | None
    created_at: datetime
