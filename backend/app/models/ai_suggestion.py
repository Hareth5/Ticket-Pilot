from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class AISuggestion(Base):
    __tablename__ = "ai_suggestions"

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    ticket_id: Mapped[UUID] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    # Keep the prompt version so AI quality can be compared after prompt changes.
    prompt_version: Mapped[str] = mapped_column(String(20), nullable=False)
    output: Mapped[dict] = mapped_column(JSONB, nullable=False)
    sources: Mapped[list | dict | None] = mapped_column(JSONB, nullable=True)
    # NULL means timing was not recorded; zero means a recorded zero milliseconds.
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)

    ticket: Mapped["Ticket"] = relationship(back_populates="ai_suggestions")
    feedback: Mapped[list["AIFeedback"]] = relationship(back_populates="suggestion", cascade="all, delete-orphan", passive_deletes=True)
