from datetime import datetime
from enum import Enum
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, String, func
from sqlalchemy import Enum as SQLEnum
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class UserRole(str, Enum):
    CUSTOMER = "customer"
    AGENT = "agent"
    ADMIN = "admin"


class User(Base):
    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    # Store enum values such as "customer", rather than Python names like CUSTOMER.
    role: Mapped[UserRole] = mapped_column(SQLEnum(UserRole, name="user_role", values_callable=lambda enum: [member.value for member in enum]), nullable=False)
    # Customers can exist without belonging to a support team.
    team_id: Mapped[UUID | None] = mapped_column(ForeignKey("teams.id"), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)

    team: Mapped["Team | None"] = relationship(back_populates="users")
    # Two ticket columns reference users, so each relationship names its own key.
    customer_tickets: Mapped[list["Ticket"]] = relationship(back_populates="customer", foreign_keys="Ticket.customer_id")
    assigned_tickets: Mapped[list["Ticket"]] = relationship(back_populates="assigned_agent", foreign_keys="Ticket.assigned_agent_id")
    ticket_messages: Mapped[list["TicketMessage"]] = relationship(back_populates="author")
    ticket_events: Mapped[list["TicketEvent"]] = relationship(back_populates="actor")
    kb_articles: Mapped[list["KBArticle"]] = relationship(back_populates="creator")
    ai_feedback: Mapped[list["AIFeedback"]] = relationship(back_populates="agent")
