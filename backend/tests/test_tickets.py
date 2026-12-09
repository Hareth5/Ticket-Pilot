"""Customer ticket API tests; SQLite emulates only PostgreSQL's ticket sequence."""
from datetime import datetime, timedelta
from itertools import count
import os
from uuid import UUID, uuid4

import pytest
from sqlalchemy import MetaData, event, func, select, text, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from test_auth import anyio_backend, backend  # Reuse the isolated DB and real auth flow.


pytestmark = pytest.mark.anyio


@pytest.fixture
async def tickets(backend):
    from app.models.category import Category
    from app.models.team import Team
    from app.models.ticket import Ticket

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

    numbers = count(1)

    def assign_number(mapper, connection, ticket):
        ticket.number = next(numbers)

    event.listen(Ticket, "before_insert", assign_number)
    try:
        async with backend.sessions() as db:
            team = Team(name="Support")
            db.add(team)
            await db.flush()
            category = Category(name="Billing", team_id=team.id, is_active=True)
            db.add(category)
            await db.commit()
            backend.category_id = category.id
            backend.team_id = team.id
        response = await backend.client.post("/api/auth/login", data={
            "username": "customer@example.com", "password": "correct-password",
        })
        assert response.status_code == 200
        backend.headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
        backend.body = {"subject": "Payment failed", "body": "Please help.",
                        "category_id": str(backend.category_id)}
        yield backend
    finally:
        event.remove(Ticket, "before_insert", assign_number)


async def test_create_persists_server_owned_fields_and_detail(tickets):
    from app.models.ticket import Ticket

    response = await tickets.client.post("/api/tickets", headers=tickets.headers, json=tickets.body)
    assert response.status_code == 201
    body = response.json()
    assert body["customer_id"] == str(tickets.user_id)
    assert body["team_id"] == str(tickets.team_id)
    assert body["category_id"] == str(tickets.category_id)
    assert body["status"] == "open" and body["priority"] == "medium"
    assert body["assigned_agent_id"] is None and body["resolved_at"] is None
    assert body["sentiment"] is None and body["ai_summary"] is None
    assert body["ai_status"] == "pending"
    assert body["number"] > 0 and body["created_at"] and body["updated_at"]
    async with tickets.sessions() as db:
        saved = await db.get(Ticket, UUID(body["id"]))
        assert saved.subject == tickets.body["subject"]
        assert saved.customer_id == tickets.user_id
    detail = await tickets.client.get(f"/api/tickets/{body['id']}", headers=tickets.headers)
    assert detail.status_code == 200 and detail.json() == body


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


@pytest.mark.parametrize("category", ["missing", "unknown", "inactive"])
async def test_creation_requires_existing_active_category(tickets, category):
    from app.models.category import Category

    body = dict(tickets.body)
    if category == "missing":
        body.pop("category_id")
    elif category == "unknown":
        body["category_id"] = str(uuid4())
    else:
        async with tickets.sessions() as db:
            await db.execute(update(Category).values(is_active=False))
            await db.commit()
    assert (await tickets.client.post(
        "/api/tickets", headers=tickets.headers, json=body,
    )).status_code == 422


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
                Team, User, Category, Ticket, RevokedToken, AuthSession, RefreshToken,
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
    finally:
        backend.app.dependency_overrides[backend.get_db] = original_override
        await engine.dispose()
        try:
            if created:
                async with control.begin() as connection:
                    await connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        finally:
            await control.dispose()
