from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.validators import NonBlankStr, Omittable, RequestModel


SuggestionKind = Literal["classification", "draft_reply"]


class AISuggestionCreate(RequestModel):
    """Internal AI persistence input, not a customer-facing request body."""

    ticket_id: UUID
    kind: SuggestionKind
    model: NonBlankStr = Field(max_length=100)
    prompt_version: NonBlankStr = Field(max_length=20)
    output: dict[str, Any]
    sources: list[Any] | dict[str, Any] | None = None
    # Timing may be unknown, but a recorded duration cannot be negative.
    latency_ms: int | None = Field(default=None, ge=0)


class AISuggestionUpdate(RequestModel):
    ticket_id: Omittable[UUID] = None
    kind: Omittable[SuggestionKind] = None
    model: Omittable[NonBlankStr] = Field(default=None, max_length=100)
    prompt_version: Omittable[NonBlankStr] = Field(default=None, max_length=20)
    output: Omittable[dict[str, Any]] = None
    sources: list[Any] | dict[str, Any] | None = None
    latency_ms: int | None = Field(default=None, ge=0)


class AISuggestionResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    ticket_id: UUID
    kind: SuggestionKind
    model: str
    prompt_version: str
    output: dict[str, Any]
    sources: list[Any] | dict[str, Any] | None
    latency_ms: int | None
    created_at: datetime
