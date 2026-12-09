"""Add local demo tickets: python -m scripts.seed_demo_tickets --email <customer-email>."""
import argparse
import asyncio
from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select

from app.database import SessionLocal, engine
from app.models.category import Category
from app.models.team import Team
from app.models.ticket import Ticket, TicketPriority, TicketStatus
from app.models.user import User, UserRole


# Category index, subject and description. No AI calls or generated results.
EXAMPLES = [
    (0, "Payment declined at checkout", "My card payment was declined twice. Please check whether any charge went through."),
    (1, "Cannot sign in on my phone", "I can sign in on my laptop, but my phone shows an error after entering my password."),
    (2, "Dashboard loads slowly", "The dashboard takes about 20 seconds to load, especially in the morning."),
    (0, "Request a copy of my invoice", "Please send me a copy of the invoice for my latest payment."),
    (1, "Update my account email", "I would like to update the email address associated with my account."),
    (2, "Attachment upload fails", "Uploading a PDF shows an error.\nThe file is 2 MB and opens normally on my computer."),
    (0, "Charged twice for one purchase", "My bank statement shows two charges for the same purchase. Please investigate."),
    (1, "Password reset email not received", "I requested a password reset but have not received an email, including in spam."),
    (2, "Notifications are not arriving", "I no longer receive notifications when a support ticket is updated."),
    (0, "Question about subscription renewal", "When will my subscription renew, and where can I review the next payment?"),
    (1, "Change my display name", "I need help changing the name displayed on my account."),
    (2, "Page becomes blank after refresh", "Refreshing the dashboard sometimes leaves a blank page until I reopen the browser."),
    (0, "Refund status inquiry", "A refund was approved several days ago. Could you check its current status?"),
    (1, "Account appears inactive", "My account says it is inactive. Please explain what I need to do to regain access."),
    (2, "Search results do not update", "After changing my search text, the results still show the previous search."),
    (0, "Incorrect billing address", "The address on my latest invoice is outdated. Can it be corrected?"),
    (1, "Unexpected sign-out", "I was signed out while working. Please help me understand whether my account is okay."),
    (2, "Mobile layout overlaps", "On a small phone screen, the action buttons overlap the ticket description."),
    (0, "Need payment confirmation", "I completed a bank transfer and would like confirmation that it was received."),
    (1, "Help accessing an older account", "I have an older account and need guidance on recovering access to it."),
    (2, "Download button does nothing", "Clicking Download has no visible effect. I tried again in another browser."),
    (0, "Clarify an invoice item", "There is a charge on my invoice that I do not recognize. Please explain it."),
    (1, "Check account contact details", "Please tell me how to review and correct the contact details on my account."),
    (2, "Error while saving changes", "Saving my changes shows an error.\nI would like help completing the update."),
    (2, "Service unavailable message", "I am seeing a service unavailable message and cannot continue my work."),
]


async def seed(email: str):
    try:
        async with SessionLocal() as db:
            user = await db.scalar(select(User).where(User.email == email.strip().lower()))
            if user is None or user.role != UserRole.CUSTOMER or not user.is_active:
                raise ValueError("Choose an existing active customer account.")

            team_id = uuid5(NAMESPACE_URL, "ticketpilot:demo:support-team")
            team = await db.get(Team, team_id)
            if team is None:
                team = Team(id=team_id, name="Customer Support")
                db.add(team)
                await db.flush()

            categories = []
            for name in ("Billing", "Account Access", "Technical Support"):
                category_id = uuid5(NAMESPACE_URL, f"ticketpilot:demo:category:{name}")
                category = await db.get(Category, category_id)
                if category is None:
                    category = Category(id=category_id, name=name, team_id=team.id, is_active=True)
                    db.add(category)
                categories.append(category)
            await db.flush()

            statuses = list(TicketStatus)
            priorities = list(TicketPriority)
            now = datetime.now(UTC).replace(tzinfo=None)  # Ticket columns store UTC without a timezone.
            added = 0
            for index, (category_index, subject, description) in enumerate(EXAMPLES):
                # Stable IDs make rerunning the script safe without duplicating sample tickets.
                ticket_id = uuid5(NAMESPACE_URL, f"ticketpilot:demo:{user.id}:{index}")
                if await db.get(Ticket, ticket_id) is not None:
                    continue
                category = categories[category_index]
                status = statuses[index % len(statuses)]
                created_at = now - timedelta(days=index + 1)
                updated_at = created_at + timedelta(hours=2)
                db.add(Ticket(
                    id=ticket_id, customer_id=user.id, team_id=category.team_id,
                    category_id=category.id, subject=subject, body=description,
                    status=status, priority=priorities[index % len(priorities)],
                    created_at=created_at, updated_at=updated_at,
                    resolved_at=updated_at if status in (TicketStatus.RESOLVED, TicketStatus.CLOSED) else None,
                ))
                added += 1
            await db.commit()
            print(f"Added {added} demo tickets for {user.full_name}.")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True, help="Existing customer email")
    args = parser.parse_args()
    asyncio.run(seed(args.email))
