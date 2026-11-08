from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.schemas.validators import NonBlankStr, Omittable, RequestModel


class TicketMessageCreate(RequestModel):
    """Customer reply; ticket comes from the path and author from authentication."""

    body: NonBlankStr


class TicketMessageUpdate(RequestModel):
    body: Omittable[NonBlankStr] = None

class AgentTicketMessageCreate(TicketMessageCreate):
    """For future protected agent endpoints; no route exposes this yet."""

    is_internal_note: bool = False


class AgentTicketMessageUpdate(TicketMessageUpdate):
    is_internal_note: Omittable[bool] = None


class TicketMessageResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    ticket_id: UUID
    author_id: UUID
    body: str
    is_internal_note: bool
    created_at: datetime
