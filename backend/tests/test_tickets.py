"""Customer ticket API tests; SQLite emulates only PostgreSQL's ticket sequence."""
import os
from datetime import datetime, timedelta
from itertools import count
from uuid import UUID, uuid4

import pytest
from sqlalchemy import MetaData, event, func, select, text, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from test_auth import (  # Reuse the isolated DB and real auth flow.
    anyio_backend,
    backend,
)

pytestmark = pytest.mark.anyio


@pytest.fixture
async def tickets(backend, monkeypatch):
    from app.models.ai_suggestion import AISuggestion
    from app.models.category import Category
    from app.models.team import Team
    from app.models.ticket import Ticket, TicketPriority, TicketSentiment
    from app.services import ticket_routing
    from app.services.ticket_classification import Classification

    # Copy the table definition so test-only defaults never change application metadata.
    metadata = MetaData()

    for model in (Team, backend.User, Category, Ticket):
        model.__table__.to_metadata(metadata)

    table = metadata.tables["tickets"]
    table.c.number.default = None
    table.c.number.server_default = None
    engine = backend.sessions.kw["bind"]

    async with engine.begin() as connection:
        await connection.run_sync(Category.__table__.create)
        await connection.run_sync(table.create)
        await connection.run_sync(AISuggestion.__table__.create)

    numbers = count(1)

    def assign_number(mapper, connection, ticket):
        ticket.number = next(numbers)

    event.listen(Ticket, "before_insert", assign_number)

    try:
        async with backend.sessions() as db:
            team = Team(name="Support")
            db.add_all([team, Team(name="Customer Support")])
            await db.flush()
            category = Category(name="Billing", team_id=team.id, is_active=True)
            db.add(category)
            await db.commit()
            backend.category_id = category.id
            backend.team_id = team.id

        async def fake_classification(subject, body, categories):
            return Classification(category=backend.category_id, priority=TicketPriority.MEDIUM,
                                  sentiment=TicketSentiment.NEUTRAL, summary="Payment issue", confidence=0.90)

        monkeypatch.setattr(ticket_routing, "classify_ticket", fake_classification)

        response = await backend.client.post("/api/auth/login", data={
            "username": "customer@example.com", "password": "correct-password",
        })
        assert response.status_code == 200
        backend.headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
        backend.body = {"subject": "Payment failed", "body": "Please help."}
        yield backend
    finally:
        event.remove(Ticket, "before_insert", assign_number)


async def test_create_persists_server_owned_fields_and_detail(tickets):
    from app.models.ticket import Ticket

    response = await tickets.client.post("/api/tickets", headers=tickets.headers, json=tickets.body)
    assert response.status_code == 201
    body = response.json()
    assert body["customer_id"] == str(tickets.user_id)
    assert body["team_id"] is None
    assert body["category_id"] is None
    assert body["status"] == "open" and body["priority"] == "medium"
    assert body["assigned_agent_id"] is None and body["resolved_at"] is None
    assert "sentiment" not in body and "ai_summary" not in body and "ai_status" not in body
    assert body["number"] > 0 and body["created_at"] and body["updated_at"]

    async with tickets.sessions() as db:
        saved = await db.get(Ticket, UUID(body["id"]))
        assert saved.subject == tickets.body["subject"]
        assert saved.customer_id == tickets.user_id
        assert saved.team_id == tickets.team_id
        assert saved.category_id == tickets.category_id

    detail = await tickets.client.get(f"/api/tickets/{body['id']}", headers=tickets.headers)
    assert detail.status_code == 200
    assert detail.json()["team_id"] == str(tickets.team_id)
    assert detail.json()["category_id"] == str(tickets.category_id)
    assert "ai_summary" not in detail.json()


@pytest.mark.parametrize("change", [
    {"subject": " "}, {"body": "\t"}, {"subject": "x" * 256},
    {"category_id": None}, {"category_id": "not-a-uuid"},
    {"customer_id": str(uuid4())}, {"team_id": str(uuid4())},
    {"status": "closed"}, {"priority": "urgent"},
    {"assigned_agent_id": str(uuid4())}, {"number": 100}, {"ai_summary": "fake"},
])
async def test_invalid_or_server_owned_input_never_creates_ticket(tickets, change):
    from app.models.ticket import Ticket

    response = await tickets.client.post(
        "/api/tickets", headers=tickets.headers, json={**tickets.body, **change},
    )
    assert response.status_code == 422

    async with tickets.sessions() as db:
        assert await db.scalar(select(func.count()).select_from(Ticket)) == 0


async def test_list_and_details_never_expose_another_customers_ticket(tickets):
    response = await tickets.client.post("/api/tickets", headers=tickets.headers, json=tickets.body)
    ticket_id = response.json()["id"]
    registration = await tickets.client.post("/api/auth/register", json={
        "email": "other@example.com", "full_name": "Other Customer", "password": "other-password",
    })
    assert registration.status_code == 201
    login = await tickets.client.post("/api/auth/login", data={
        "username": "other@example.com", "password": "other-password",
    })
    other_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert (await tickets.client.get("/api/tickets", headers=other_headers)).json() == []
    hidden = await tickets.client.get(f"/api/tickets/{ticket_id}", headers=other_headers)
    missing = await tickets.client.get(f"/api/tickets/{uuid4()}", headers=other_headers)
    assert hidden.status_code == missing.status_code == 404
    assert hidden.json() == missing.json() == {"detail": "Ticket not found"}


async def test_pagination_has_stable_newest_first_order(tickets):
    from app.models.ticket import Ticket

    assert (await tickets.client.get("/api/tickets", headers=tickets.headers)).json() == []
    ids = []

    for _ in range(3):
        response = await tickets.client.post("/api/tickets", headers=tickets.headers, json=tickets.body)
        assert response.status_code == 201
        ids.append(UUID(response.json()["id"]))

    async with tickets.sessions() as db:
        # Two equal timestamps exercise the UUID tie-breaker; the third is newer.
        await db.execute(update(Ticket).values(created_at=datetime(2026, 1, 1)))
        await db.execute(update(Ticket).where(Ticket.id == ids[2]).values(
            created_at=datetime(2026, 1, 1) + timedelta(days=1),
        ))
        await db.commit()

    expected = [str(ids[2]), *sorted(map(str, ids[:2]), reverse=True)]

    for offset, ticket_id in enumerate(expected):
        response = await tickets.client.get(
            f"/api/tickets?limit=1&offset={offset}", headers=tickets.headers,
        )
        assert response.status_code == 200
        assert [item["id"] for item in response.json()] == [ticket_id]

    assert (await tickets.client.get("/api/tickets?offset=3", headers=tickets.headers)).json() == []


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "offset=-1", "limit=abc"])
async def test_invalid_pagination_rejected(tickets, query):
    response = await tickets.client.get(f"/api/tickets?{query}", headers=tickets.headers)
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)
    assert "query." in response.json()["detail"]


@pytest.mark.parametrize("role", ["agent", "admin"])
async def test_noncustomers_cannot_use_customer_ticket_endpoints(tickets, role):
    async with tickets.sessions() as db:
        await db.execute(update(tickets.User).values(role=role))
        await db.commit()

    for method, path, kwargs in [
        ("POST", "/api/tickets", {"json": tickets.body}),
        ("GET", "/api/tickets", {}),
        ("GET", f"/api/tickets/{uuid4()}", {}),
    ]:
        response = await tickets.client.request(method, path, headers=tickets.headers, **kwargs)
        assert response.status_code == 403


@pytest.fixture
async def agent_queue(tickets):
    from app.models.team import Team
    from app.models.ticket import Ticket, TicketPriority, TicketStatus
    from app.models.user import UserRole

    async with tickets.sessions() as db:
        other_team = Team(name="Other team")
        db.add(other_team)
        await db.flush()
        agent = tickets.User(
            email="agent@example.com", full_name="Agent", role=UserRole.AGENT,
            team_id=tickets.team_id, is_active=True,
            password_hash=tickets.security.hash_password("correct-password"),
        )
        teammate = tickets.User(
            email="teammate@example.com", full_name="Teammate", role=UserRole.AGENT,
            team_id=tickets.team_id, is_active=True, password_hash=agent.password_hash,
        )
        other_customer = tickets.User(
            email="second@example.com", full_name="Second Customer", role=UserRole.CUSTOMER,
            is_active=True, password_hash=agent.password_hash,
        )
        db.add_all([agent, teammate, other_customer])
        await db.flush()
        rows = []
        # Deliberately mix priorities, ages, owners, and assignment states.
        for index, (priority, days) in enumerate([
            (TicketPriority.LOW, 0), (TicketPriority.URGENT, 2),
            (TicketPriority.HIGH, 1), (TicketPriority.URGENT, 1),
            (TicketPriority.MEDIUM, 0), (TicketPriority.URGENT, 1),
        ]):
            ticket = Ticket(
                customer_id=tickets.user_id if index % 2 else other_customer.id,
                team_id=tickets.team_id, category_id=tickets.category_id,
                subject=f"Team ticket {index}", body="Queue test",
                status=TicketStatus.OPEN if index != 3 else TicketStatus.RESOLVED,
                priority=priority, created_at=datetime(2026, 1, 1) + timedelta(days=days),
                assigned_agent_id=teammate.id if index == 3 else agent.id if index == 1 else None,
            )
            db.add(ticket)
            rows.append(ticket)
        foreign_ticket = Ticket(
            customer_id=tickets.user_id, team_id=other_team.id,
            subject="Other team secret", body="Not for this agent",
            status=TicketStatus.OPEN, priority=TicketPriority.URGENT,
            created_at=datetime(2025, 1, 1),
        )
        db.add(foreign_ticket)
        await db.commit()
        tickets.agent_id = agent.id
        tickets.other_team_id = other_team.id
        tickets.foreign_ticket_id = foreign_ticket.id
        tickets.queue_ids = [str(row.id) for row in rows]

    login = await tickets.client.post("/api/auth/login", data={
        "username": "agent@example.com", "password": "correct-password",
    })
    assert login.status_code == 200
    tickets.agent_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    return tickets


async def test_agent_team_scope_order_pagination_and_details(agent_queue):
    backend = agent_queue
    ids = backend.queue_ids
    expected = [*sorted([ids[3], ids[5]]), ids[1], ids[2], ids[4], ids[0]]
    response = await backend.client.get("/api/tickets", headers=backend.agent_headers)
    assert response.status_code == 200
    assert [row["id"] for row in response.json()] == expected

    for offset in range(0, 6, 2):
        page = await backend.client.get(
            f"/api/tickets?limit=2&offset={offset}", headers=backend.agent_headers,
        )
        assert [row["id"] for row in page.json()] == expected[offset:offset + 2]

    assert (await backend.client.get(
        "/api/tickets?offset=6", headers=backend.agent_headers,
    )).json() == []

    for ticket_id in ids:
        detail = await backend.client.get(f"/api/tickets/{ticket_id}", headers=backend.agent_headers)
        assert detail.status_code == 200
        assert detail.json()["id"] == ticket_id

    for ticket_id in (backend.foreign_ticket_id, uuid4()):
        detail = await backend.client.get(f"/api/tickets/{ticket_id}", headers=backend.agent_headers)
        assert detail.status_code == 404
        assert detail.json() == {"detail": "Ticket not found"}

    assert (await backend.client.post(
        "/api/tickets", headers=backend.agent_headers, json=backend.body,
    )).status_code == 403


async def test_agent_filters_narrow_team_scope_and_combine_with_and(agent_queue):
    backend = agent_queue

    for query, expected in [
        ("priority=urgent", [*sorted([backend.queue_ids[3], backend.queue_ids[5]]), backend.queue_ids[1]]),
        ("status=resolved", [backend.queue_ids[3]]),
        ("status=open&priority=urgent", [backend.queue_ids[5], backend.queue_ids[1]]),
        ("status=closed&priority=low", []),
        ("priority=urgent&limit=1&offset=1", [max(backend.queue_ids[3], backend.queue_ids[5])]),
    ]:
        response = await backend.client.get(f"/api/tickets?{query}", headers=backend.agent_headers)
        assert response.status_code == 200
        assert [row["id"] for row in response.json()] == expected

    for query in ("status=unknown", "priority=invalid", "limit=101", "offset=-1"):
        response = await backend.client.get(f"/api/tickets?{query}", headers=backend.agent_headers)
        assert response.status_code == 422
        assert isinstance(response.json()["detail"], str)


async def test_current_team_role_and_active_status_are_checked_on_every_read(agent_queue):
    backend = agent_queue
    from app.models.user import UserRole

    async def change(**values):
        async with backend.sessions() as db:
            await db.execute(update(backend.User).where(backend.User.id == backend.agent_id).values(**values))
            await db.commit()

    await change(team_id=None)

    for path in ("/api/tickets", f"/api/tickets/{backend.queue_ids[0]}"):
        response = await backend.client.get(path, headers=backend.agent_headers)
        assert response.status_code == 403
        assert "not assigned to a team" in response.json()["detail"]

    await change(team_id=backend.other_team_id)
    response = await backend.client.get("/api/tickets", headers=backend.agent_headers)
    assert [row["id"] for row in response.json()] == [str(backend.foreign_ticket_id)]
    assert (await backend.client.get(
        f"/api/tickets/{backend.queue_ids[0]}", headers=backend.agent_headers,
    )).status_code == 404
    await change(role=UserRole.ADMIN)

    for path in ("/api/tickets", f"/api/tickets/{backend.foreign_ticket_id}"):
        assert (await backend.client.get(path, headers=backend.agent_headers)).status_code == 403

    await change(role=UserRole.AGENT, is_active=False)

    for path in ("/api/tickets", f"/api/tickets/{backend.foreign_ticket_id}"):
        assert (await backend.client.get(path, headers=backend.agent_headers)).status_code == 403

    await change(is_active=True)
    logout = await backend.client.post("/api/auth/logout", headers=backend.agent_headers)
    assert logout.status_code == 204

    for path in ("/api/tickets", f"/api/tickets/{backend.foreign_ticket_id}"):
        assert (await backend.client.get(path, headers=backend.agent_headers)).status_code == 401


async def test_customer_filters_still_respect_ownership_and_newest_order(agent_queue):
    backend = agent_queue
    response = await backend.client.get(
        "/api/tickets?status=open&priority=urgent", headers=backend.headers,
    )
    assert response.status_code == 200
    assert [row["id"] for row in response.json()] == [backend.queue_ids[1], backend.queue_ids[5], str(backend.foreign_ticket_id)]
    assert (await backend.client.get(
        f"/api/tickets/{backend.queue_ids[0]}", headers=backend.headers,
    )).status_code == 404


async def test_authentication_and_account_status_apply_to_all_ticket_endpoints(tickets):
    paths = [("POST", "/api/tickets", {"json": tickets.body}),
             ("GET", "/api/tickets", {}), ("GET", f"/api/tickets/{uuid4()}", {})]

    for method, path, kwargs in paths:
        assert (await tickets.client.request(method, path, **kwargs)).status_code == 401

    async with tickets.sessions() as db:
        await db.execute(update(tickets.User).values(is_active=False))
        await db.commit()

    for method, path, kwargs in paths:
        response = await tickets.client.request(method, path, headers=tickets.headers, **kwargs)
        assert response.status_code == 403


async def test_malformed_ticket_id_rejected(tickets):
    response = await tickets.client.get("/api/tickets/not-a-uuid", headers=tickets.headers)
    assert response.status_code == 422
    assert "path.ticket_id:" in response.json()["detail"]


async def test_category_options_are_active_sorted_and_customer_only(tickets):
    from app.models.category import Category

    async with tickets.sessions() as db:
        db.add_all([
            Category(name="Account", team_id=tickets.team_id, is_active=True),
            Category(name="Hidden", team_id=tickets.team_id, is_active=False),
        ])
        await db.commit()

    response = await tickets.client.get("/api/categories", headers=tickets.headers)
    assert response.status_code == 200
    assert [item["name"] for item in response.json()] == ["Account", "Billing"]
    assert all(set(item) == {"id", "name"} for item in response.json())
    assert (await tickets.client.get("/api/categories")).status_code == 401

    for role in ("agent", "admin"):
        async with tickets.sessions() as db:
            await db.execute(update(tickets.User).values(role=role))
            await db.commit()
        assert (await tickets.client.get("/api/categories", headers=tickets.headers)).status_code == 403


async def test_postgresql_generates_ticket_numbers(backend):
    url = os.environ.get("TICKETPILOT_TICKET_TEST_URL")

    if not url:
        pytest.skip("Set TICKETPILOT_TICKET_TEST_URL for isolated PostgreSQL ticket checks")

    from app.database import Base
    from app.models.auth_session import AuthSession, RefreshToken
    from app.models.category import Category
    from app.models.revoked_token import RevokedToken
    from app.models.team import Team
    from app.models.ticket import Ticket
    from app.models.ticket_event import TicketEvent
    from app.models.ticket_message import TicketMessage
    from app.models.user import User, UserRole

    # Own a random schema, never create/drop tables in the application's public schema.
    schema = "ticket_test_" + uuid4().hex
    control = create_async_engine(url, hide_parameters=True)
    engine = create_async_engine(url, hide_parameters=True, connect_args={
        "server_settings": {"search_path": schema},
    })
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    original_override = backend.app.dependency_overrides[backend.get_db]

    async def override_db():
        async with sessions() as db:
            yield db

    created = False

    try:
        async with control.begin() as connection:
            await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
            created = True
        async with engine.begin() as connection:
            tables = [model.__table__ for model in (
                Team, User, Category, Ticket, TicketMessage, TicketEvent, RevokedToken, AuthSession, RefreshToken,
            )]
            await connection.run_sync(lambda conn: Base.metadata.create_all(conn, tables=tables))
        async with sessions() as db:
            team = Team(name="Support")
            db.add(team)
            await db.flush()
            category = Category(name="Billing", team_id=team.id)
            db.add_all([category, User(
                email="pg@example.com", full_name="PG Customer", role=UserRole.CUSTOMER,
                password_hash=backend.security.hash_password("pg-password"), is_active=True,
            ), User(
                email="pg-agent@example.com", full_name="PG Agent", role=UserRole.AGENT,
                team_id=team.id, password_hash=backend.security.hash_password("pg-password"), is_active=True,
            )])
            await db.commit()
            category_id, team_id = str(category.id), str(team.id)
        backend.app.dependency_overrides[backend.get_db] = override_db
        login = await backend.client.post("/api/auth/login", data={
            "username": "pg@example.com", "password": "pg-password",
        })
        assert login.status_code == 200
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        results = []
        for _ in range(2):
            response = await backend.client.post("/api/tickets", headers=headers, json={
                "subject": "PostgreSQL check", "body": "Sequence and routing",
                "category_id": category_id,
            })
            assert response.status_code == 201
            assert response.json()["team_id"] == team_id
            results.append(response.json())
        assert results[1]["number"] > results[0]["number"] > 0
        listing = await backend.client.get("/api/tickets", headers=headers)
        assert listing.status_code == 200 and len(listing.json()) == 2
        detail = await backend.client.get(f"/api/tickets/{results[0]['id']}", headers=headers)
        assert detail.status_code == 200 and detail.json() == results[0]
        agent_login = await backend.client.post("/api/auth/login", data={
            "username": "pg-agent@example.com", "password": "pg-password",
        })
        assert agent_login.status_code == 200
        agent_headers = {"Authorization": f"Bearer {agent_login.json()['access_token']}"}
        # SQLite accepts aware values for naive columns; asyncpg rejects them.
        # Exercise the actual message write and check UTC wall time, not local time.
        from datetime import UTC
        path = f"/api/tickets/{results[0]['id']}/messages"
        for sender, payload in [
            (headers, {"body": "PostgreSQL customer reply"}),
            (agent_headers, {"body": "PostgreSQL agent reply"}),
            (agent_headers, {"body": "PostgreSQL private note", "is_internal_note": True}),
        ]:
            before = datetime.now(UTC)
            response = await backend.client.post(path, headers=sender, json=payload)
            after = datetime.now(UTC)
            assert response.status_code == 201
            assert response.json()["body"] == payload["body"]
            current = (await backend.client.get(f"/api/tickets/{results[0]['id']}", headers=headers)).json()
            updated_at = datetime.fromisoformat(current["updated_at"])
            assert updated_at.tzinfo is None
            assert before <= updated_at.replace(tzinfo=UTC) <= after
            assert current["status"] == "open"
        customer_messages = (await backend.client.get(path, headers=headers)).json()
        agent_messages = (await backend.client.get(path, headers=agent_headers)).json()
        assert len(customer_messages) == 2 and len(agent_messages) == 3
        assert all(not message["is_internal_note"] for message in customer_messages)
        # Concurrent same-team claims must produce one winner and one event pair.
        from asyncio import gather
        async with sessions() as db:
            test_admin = User(email="pg-admin@example.com", full_name="PG Admin",
                role=UserRole.ADMIN, is_active=True,
                password_hash=backend.security.hash_password("pg-password"))
            db.add(test_admin)
            await db.commit()
        admin_login = await backend.client.post("/api/auth/login", data={
            "username": "pg-admin@example.com", "password": "pg-password",
        })
        assert admin_login.status_code == 200
        admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}
        team_options = await backend.client.get("/api/admin/teams", headers=admin_headers)
        assert team_options.status_code == 200
        assert team_options.json() == [{"id": team_id, "name": "Support"}]
        new_agent = await backend.client.post("/api/admin/users", headers=admin_headers, json={
            "email": "pg-agent2@example.com", "full_name": "PG Agent 2",
            "password": "pg-password", "team_id": team_id,
        })
        assert new_agent.status_code == 201
        assert new_agent.json()["role"] == "agent" and new_agent.json()["team_id"] == team_id
        second_login = await backend.client.post("/api/auth/login", data={
            "username": "pg-agent2@example.com", "password": "pg-password",
        })
        assert second_login.status_code == 200
        second_headers = {"Authorization": f"Bearer {second_login.json()['access_token']}"}
        claim_path = f"/api/tickets/{results[1]['id']}/assign-to-me"
        claims = await gather(
            backend.client.post(claim_path, headers=agent_headers),
            backend.client.post(claim_path, headers=second_headers),
        )
        assert sorted(r.status_code for r in claims) == [200, 409]
        winner = next(r.json() for r in claims if r.status_code == 200)
        assert winner["status"] == "in_progress"
        async with sessions() as db:
            events = list(await db.scalars(select(TicketEvent).where(TicketEvent.ticket_id == UUID(results[1]['id']))))
        assert len(events) == 2
        assert {e.event_type for e in events} == {"assigned", "status_changed"}
        assert all(str(e.actor_id) == winner["assigned_agent_id"] for e in events)
        winner_headers = agent_headers if claims[0].status_code == 200 else second_headers
        workflow_path = f"/api/tickets/{results[1]['id']}"
        waiting = await backend.client.patch(workflow_path, headers=winner_headers, json={"status": "waiting_on_customer"})
        assert waiting.status_code == 200 and waiting.json()["resolved_at"] is None
        reply = await backend.client.post(workflow_path + "/messages", headers=headers, json={"body": "Requested information"})
        assert reply.status_code == 201
        assert (await backend.client.get(workflow_path, headers=headers)).json()["status"] == "in_progress"
        resolved = await backend.client.patch(workflow_path, headers=winner_headers, json={"status": "resolved"})
        assert resolved.status_code == 200 and resolved.json()["resolved_at"] == resolved.json()["updated_at"]
        history = await backend.client.get(workflow_path + "/events", headers=winner_headers)
        assert history.status_code == 200 and len(history.json()) == 5
        assert (await backend.client.get(workflow_path + "/events", headers=headers)).status_code == 403
        reopenings = await gather(
            backend.client.patch(workflow_path, headers=headers, json={"status": "in_progress"}),
            backend.client.patch(workflow_path, headers=headers, json={"status": "in_progress"}),
        )
        assert sorted(r.status_code for r in reopenings) == [200, 409]
        reopened = next(r.json() for r in reopenings if r.status_code == 200)
        assert reopened["resolved_at"] is None
        assert reopened["assigned_agent_id"] == winner["assigned_agent_id"]
        assert reopened["team_id"] == team_id
        assert (await backend.client.post(workflow_path + "/messages", headers=headers, json={"body": "Still needs help"})).status_code == 201
        resolved = await backend.client.patch(workflow_path, headers=winner_headers, json={"status": "resolved"})
        assert resolved.status_code == 200 and resolved.json()["resolved_at"] is not None
        closures = await gather(
            backend.client.patch(workflow_path, headers=headers, json={"status": "closed"}),
            backend.client.patch(workflow_path, headers=headers, json={"status": "closed"}),
        )
        assert sorted(r.status_code for r in closures) == [200, 409]
        closed = next(r.json() for r in closures if r.status_code == 200)
        assert closed["resolved_at"] == resolved.json()["resolved_at"]
        history = (await backend.client.get(workflow_path + "/events", headers=winner_headers)).json()
        assert len(history) == 8
        closure_events = [e for e in history if e["new_value"] == "closed"]
        assert len(closure_events) == 1 and closure_events[0]["actor_id"] == results[1]["customer_id"]

        # A waiting claim cannot leave a ticket with a now-inactive agent.
        agent_id = (await backend.client.get("/api/auth/me", headers=agent_headers)).json()["id"]
        second_id = new_agent.json()["id"]
        open_path = f"/api/tickets/{results[0]['id']}"
        first_change, second_change, late_claim = await gather(
            backend.client.patch(f"/api/admin/users/{agent_id}", headers=admin_headers, json={"is_active": False}),
            backend.client.patch(f"/api/admin/users/{second_id}", headers=admin_headers, json={"is_active": False}),
            backend.client.post(open_path + "/assign-to-me", headers=agent_headers),
        )
        assert sorted(r.status_code for r in (first_change, second_change)) == [200, 409]
        assert late_claim.status_code in (200, 403)
        remaining_id = second_id if first_change.status_code == 200 else agent_id
        agents = (await backend.client.get("/api/admin/users", headers=admin_headers)).json()
        assert [agent["id"] for agent in agents if agent["is_active"]] == [remaining_id]
        current = (await backend.client.get(open_path, headers=headers)).json()
        if late_claim.status_code == 200:
            assert current["assigned_agent_id"] == remaining_id
        else:
            assert current["assigned_agent_id"] is None
        assert (await backend.client.get(workflow_path, headers=headers)).json()["assigned_agent_id"] == closed["assigned_agent_id"]
    finally:
        backend.app.dependency_overrides[backend.get_db] = original_override
        await engine.dispose()
        try:
            if created:
                async with control.begin() as connection:
                    await connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        finally:
            await control.dispose()
