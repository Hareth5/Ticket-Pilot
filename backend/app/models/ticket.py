from datetime import datetime
from enum import Enum
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Enum as SQLEnum, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class TicketStatus(str, Enum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    WAITING_ON_CUSTOMER = "waiting_on_customer"
    RESOLVED = "resolved"
    CLOSED = "closed"


class TicketPriority(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class TicketSentiment(str, Enum):
    POSITIVE = "positive"
    NEUTRAL = "neutral"
    NEGATIVE = "negative"

class TicketAIStatus(str, Enum):
    PENDING = "pending"
    DONE = "done"
    FAILED = "failed"


class Ticket(Base):
    __tablename__ = "tickets"

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    number: Mapped[int] = mapped_column(Integer, autoincrement=True, unique=True, nullable=False)
    customer_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    assigned_agent_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    team_id: Mapped[UUID] = mapped_column(ForeignKey("teams.id"), nullable=False)
    category_id: Mapped[UUID | None] = mapped_column(ForeignKey("categories.id"), nullable=True)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[TicketStatus] = mapped_column(SQLEnum(TicketStatus, name="ticket_status"), nullable=False)
    priority: Mapped[TicketPriority] = mapped_column(SQLEnum(TicketPriority, name="ticket_priority"), nullable=False)
    sentiment: Mapped[TicketSentiment | None] = mapped_column(SQLEnum(TicketSentiment, name="ticket_sentiment"), nullable=True)
    ai_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_status: Mapped[TicketAIStatus] = mapped_column(SQLEnum(TicketAIStatus, name="ticket_ai_status"), default=TicketAIStatus.PENDING, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False) 
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    customer: Mapped["User"] = relationship(back_populates="customer_tickets", foreign_keys=[customer_id])
    assigned_agent: Mapped["User | None"] = relationship(back_populates="assigned_tickets", foreign_keys=[assigned_agent_id])
    team: Mapped["Team"] = relationship(back_populates="tickets")
    category: Mapped["Category | None"] = relationship(back_populates="tickets")
    messages: Mapped[list["TicketMessage"]] = relationship(back_populates="ticket")
    events: Mapped[list["TicketEvent"]] = relationship(back_populates="ticket")
    ai_suggestions: Mapped[list["AISuggestion"]] = relationship(back_populates="ticket", cascade="all, delete-orphan", passive_deletes=True)