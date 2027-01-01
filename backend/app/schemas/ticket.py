from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.ticket import (
    TicketAIStatus,
    TicketPriority,
    TicketSentiment,
    TicketStatus,
)
from app.schemas.validators import NonBlankStr, Omittable, RequestModel


class TicketCreate(RequestModel):
    """Customer input; identity, workflow, routing and AI values are server-owned."""

    subject: NonBlankStr = Field(max_length=255)
    body: NonBlankStr


class TicketUpdate(RequestModel):
    """Workflow input for future agent/admin endpoints."""

    # Explicit null clears an assignment/category; omission leaves it unchanged.
    # Apply partial updates with model_dump(exclude_unset=True).
    assigned_agent_id: UUID | None = None
    category_id: UUID | None = None
    status: Omittable[TicketStatus] = None
    priority: Omittable[TicketPriority] = None


class TicketStatusUpdate(RequestModel):
    """Status-only input; the route enforces role-specific transitions."""

    status: TicketStatus


class CustomerTicketResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    number: int
    customer_id: UUID
    assigned_agent_id: UUID | None
    team_id: UUID | None
    category_id: UUID | None
    subject: str
    body: str
    status: TicketStatus
    priority: TicketPriority
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None


class TicketResponse(CustomerTicketResponse):
    sentiment: TicketSentiment | None
    ai_summary: str | None
    ai_status: TicketAIStatus
