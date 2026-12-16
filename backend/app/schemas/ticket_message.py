from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.models.user import UserRole
from app.schemas.validators import NonBlankStr, Omittable, RequestModel


class TicketMessageCreate(RequestModel):
    """Customer reply; ticket comes from the path and author from authentication."""

    body: NonBlankStr


class TicketMessageUpdate(RequestModel):
    body: Omittable[NonBlankStr] = None

class AgentTicketMessageCreate(TicketMessageCreate):
    """Agent reply or internal note; the route checks role and team access."""

    is_internal_note: bool = False


class AgentTicketMessageUpdate(TicketMessageUpdate):
    is_internal_note: Omittable[bool] = None


class TicketMessageResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    ticket_id: UUID
    author_id: UUID
    author_name: str
    author_role: UserRole
    body: str
    is_internal_note: bool
    created_at: datetime
