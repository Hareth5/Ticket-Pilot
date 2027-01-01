"""Pydantic v2 schemas for TicketPilot's models."""

from app.schemas.ai_feedback import (
    AIFeedbackCreate,
    AIFeedbackResponse,
    AIFeedbackUpdate,
)
from app.schemas.ai_suggestion import (
    AISuggestionCreate,
    AISuggestionResponse,
    AISuggestionUpdate,
)
from app.schemas.category import CategoryCreate, CategoryResponse, CategoryUpdate
from app.schemas.kb_article import KBArticleCreate, KBArticleResponse, KBArticleUpdate
from app.schemas.kb_chunk import KBChunkCreate, KBChunkResponse, KBChunkUpdate
from app.schemas.team import TeamCreate, TeamResponse, TeamUpdate
from app.schemas.ticket import TicketCreate, TicketResponse, TicketUpdate
from app.schemas.ticket_event import (
    TicketEventCreate,
    TicketEventResponse,
    TicketEventUpdate,
)
from app.schemas.ticket_message import (
    AgentTicketMessageCreate,
    AgentTicketMessageUpdate,
    TicketMessageCreate,
    TicketMessageResponse,
    TicketMessageUpdate,
)
from app.schemas.user import (
    AdminUserCreate,
    AdminUserUpdate,
    UserCreate,
    UserResponse,
    UserUpdate,
)

__all__ = [
    "AdminUserCreate",
    "AdminUserUpdate",
    "AgentTicketMessageCreate",
    "AgentTicketMessageUpdate",
    "AIFeedbackCreate",
    "AIFeedbackResponse",
    "AIFeedbackUpdate",
    "AISuggestionCreate",
    "AISuggestionResponse",
    "AISuggestionUpdate",
    "CategoryCreate",
    "CategoryResponse",
    "CategoryUpdate",
    "KBArticleCreate",
    "KBArticleResponse",
    "KBArticleUpdate",
    "KBChunkCreate",
    "KBChunkResponse",
    "KBChunkUpdate",
    "TeamCreate",
    "TeamResponse",
    "TeamUpdate",
    "TicketCreate",
    "TicketResponse",
    "TicketUpdate",
    "TicketEventCreate",
    "TicketEventResponse",
    "TicketEventUpdate",
    "TicketMessageCreate",
    "TicketMessageResponse",
    "TicketMessageUpdate",
    "UserCreate",
    "UserResponse",
    "UserUpdate",
]
