from uuid import UUID, uuid4

from pgvector.sqlalchemy import Vector
from sqlalchemy import ForeignKey, Integer, Text
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class KBChunk(Base):
    __tablename__ = "kb_chunks"

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    article_id: Mapped[UUID] = mapped_column(ForeignKey("kb_articles.id", ondelete="CASCADE"), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # Position of this text chunk within its original article, starting at zero.
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    # The planned all-MiniLM-L6-v2 embedding model produces 384 numbers per chunk.
    embedding: Mapped[list[float]] = mapped_column(Vector(384), nullable=False)

    article: Mapped["KBArticle"] = relationship(back_populates="chunks")
