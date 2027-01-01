from time import monotonic
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.config import settings
from app.models.ai_suggestion import AISuggestion
from app.models.category import Category
from app.models.team import Team
from app.models.ticket import Ticket, TicketAIStatus, TicketPriority
from app.services.ticket_classification import classify_ticket


async def classify_and_route_ticket(ticket_id: UUID, engine: AsyncEngine) -> None:
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    start = monotonic()

    try:
        async with sessions() as db:
            ticket = await db.get(Ticket, ticket_id)
            if ticket is None or ticket.ai_status != TicketAIStatus.PENDING:
                return

            categories = list(await db.scalars(select(Category).where(Category.is_active.is_(True))))
            choices = [{"id": category.id, "name": category.name, "description": category.description}
                       for category in categories]

        result = await classify_ticket(ticket.subject, ticket.body, choices)

        async with sessions() as db:
            ticket = await db.scalar(select(Ticket).where(Ticket.id == ticket_id).with_for_update())
            if ticket is None or ticket.ai_status != TicketAIStatus.PENDING:
                return

            category = await db.scalar(select(Category).where(Category.id == result.category).with_for_update(key_share=True))
            if category is None or not category.is_active:
                raise ValueError("Selected category is no longer active")

            if result.confidence < settings.AI_CONFIDENCE_THRESHOLD:
                team = await db.scalar(select(Team).where(Team.name == "Customer Support"))
                ticket.team_id = team.id
                ticket.category_id = None
                ticket.priority = TicketPriority.MEDIUM
            else:
                ticket.team_id = category.team_id
                ticket.category_id = category.id
                ticket.priority = result.priority

            ticket.sentiment = result.sentiment
            ticket.ai_summary = result.summary
            ticket.ai_status = TicketAIStatus.DONE

            db.add(AISuggestion(
                ticket_id=ticket.id,
                kind="classification",
                model=settings.OLLAMA_MODEL,
                prompt_version="1",
                output=result.model_dump(mode="json"),
                latency_ms=int((monotonic() - start) * 1000),
            ))
            await db.commit()

    except Exception:
        async with sessions() as db:
            ticket = await db.scalar(select(Ticket).where(Ticket.id == ticket_id).with_for_update())
            if ticket is None or ticket.ai_status != TicketAIStatus.PENDING:
                return

            team = await db.scalar(select(Team).where(Team.name == "Customer Support"))
            ticket.team_id = team.id
            ticket.category_id = None
            ticket.priority = TicketPriority.MEDIUM
            ticket.ai_status = TicketAIStatus.FAILED
            await db.commit()
