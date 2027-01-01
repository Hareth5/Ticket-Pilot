from datetime import datetime
from enum import Enum
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Integer, Sequence, String, Text, func
from sqlalchemy import Enum as SQLEnum
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

# PostgreSQL assigns readable ticket numbers separately from the UUID identifier.
ticket_number_sequence = Sequence("tickets_number_seq", metadata=Base.metadata)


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
    number: Mapped[int] = mapped_column(
        Integer, ticket_number_sequence,
        server_default=ticket_number_sequence.next_value(), unique=True, nullable=False
    )
    customer_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    # NULL means the ticket has not been assigned to an agent yet.
    assigned_agent_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    team_id: Mapped[UUID | None] = mapped_column(ForeignKey("teams.id"), nullable=True)
    category_id: Mapped[UUID | None] = mapped_column(ForeignKey("categories.id"), nullable=True)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[TicketStatus] = mapped_column(SQLEnum(TicketStatus, name="ticket_status", values_callable=lambda enum: [member.value for member in enum]), nullable=False)
    priority: Mapped[TicketPriority] = mapped_column(SQLEnum(TicketPriority, name="ticket_priority", values_callable=lambda enum: [member.value for member in enum]), nullable=False)
    # AI results stay NULL until available; unknown sentiment is not "neutral".
    sentiment: Mapped[TicketSentiment | None] = mapped_column(SQLEnum(TicketSentiment, name="ticket_sentiment", values_callable=lambda enum: [member.value for member in enum]), nullable=True)
    ai_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_status: Mapped[TicketAIStatus] = mapped_column(SQLEnum(TicketAIStatus, name="ticket_ai_status", values_callable=lambda enum: [member.value for member in enum]), default=TicketAIStatus.PENDING, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False) 
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    customer: Mapped["User"] = relationship(back_populates="customer_tickets", foreign_keys=[customer_id])
    assigned_agent: Mapped["User | None"] = relationship(back_populates="assigned_tickets", foreign_keys=[assigned_agent_id])
    team: Mapped["Team | None"] = relationship(back_populates="tickets")
    category: Mapped["Category | None"] = relationship(back_populates="tickets")
    # delete-orphan removes detached children; passive_deletes lets PostgreSQL
    # cascade ticket deletion without first loading every child into Python.
    messages: Mapped[list["TicketMessage"]] = relationship(back_populates="ticket", cascade="all, delete-orphan", passive_deletes=True)
    events: Mapped[list["TicketEvent"]] = relationship(back_populates="ticket", cascade="all, delete-orphan", passive_deletes=True)
    ai_suggestions: Mapped[list["AISuggestion"]] = relationship(back_populates="ticket", cascade="all, delete-orphan", passive_deletes=True)
    
