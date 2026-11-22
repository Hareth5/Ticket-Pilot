"""Register all models so SQLAlchemy can resolve their relationships."""

from app.models.ai_feedback import AIFeedback
from app.models.ai_suggestion import AISuggestion
from app.models.auth_session import AuthSession, RefreshToken
from app.models.category import Category
from app.models.kb_article import KBArticle
from app.models.kb_chunk import KBChunk
from app.models.revoked_token import RevokedToken
from app.models.team import Team
from app.models.ticket import Ticket
from app.models.ticket_event import TicketEvent
from app.models.ticket_message import TicketMessage
from app.models.user import User

__all__ = [
    "AIFeedback",
    "AISuggestion",
    "AuthSession",
    "Category",
    "KBArticle",
    "KBChunk",
    "RevokedToken",
    "RefreshToken",
    "Team",
    "Ticket",
    "TicketEvent",
    "TicketMessage",
    "User",
]
