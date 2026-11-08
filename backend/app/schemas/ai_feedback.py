from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.models.ai_feedback import TicketDecision
from app.models.ticket import TicketPriority
from app.schemas.validators import Omittable, RequestModel


class AIFeedbackCreate(RequestModel):
    """Suggestion comes from the path and agent from the authenticated user."""

    decision: TicketDecision
    final_text: str | None = None
    corrected_category_id: UUID | None = None
    corrected_priority: TicketPriority | None = None


class AIFeedbackUpdate(RequestModel):
    decision: Omittable[TicketDecision] = None
    final_text: str | None = None
    corrected_category_id: UUID | None = None
    corrected_priority: TicketPriority | None = None


class AIFeedbackResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    suggestion_id: UUID
    agent_id: UUID
    decision: TicketDecision
    final_text: str | None
    corrected_category_id: UUID | None
    corrected_priority: TicketPriority | None
    created_at: datetime
