from datetime import datetime
from enum import Enum
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Text, func
from sqlalchemy import Enum as SQLEnum
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.ticket import TicketPriority


class TicketDecision(str, Enum):
    ACCEPTED = "accepted"
    EDITED = "edited"
    REJECTED = "rejected"


class AIFeedback(Base):
    __tablename__ = "ai_feedback"

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    suggestion_id: Mapped[UUID] = mapped_column(ForeignKey("ai_suggestions.id", ondelete="CASCADE"), nullable=False)
    agent_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    decision: Mapped[TicketDecision] = mapped_column(SQLEnum(TicketDecision, name="ticket_ai_decision", values_callable=lambda enum: [member.value for member in enum]), nullable=False)
    final_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    # NULL corrections mean the agent did not provide a replacement value.
    corrected_category_id: Mapped[UUID | None] = mapped_column(ForeignKey("categories.id"), nullable=True)
    corrected_priority: Mapped[TicketPriority | None] = mapped_column(SQLEnum(TicketPriority, name="ticket_priority", values_callable=lambda enum: [member.value for member in enum]), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)

    suggestion: Mapped["AISuggestion"] = relationship(back_populates="feedback")
    agent: Mapped["User"] = relationship(back_populates="ai_feedback")
    corrected_category: Mapped["Category | None"] = relationship(
        back_populates="corrected_feedback"
    )
