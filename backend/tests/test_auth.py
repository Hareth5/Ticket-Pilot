from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import UUID

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def backend():
    with patch.dict("os.environ", {
        "DEBUG": "false", "SQL_ECHO": "false",
        "CORS_ORIGINS": '["http://localhost:5173"]',
        "DATABASE_URL": "sqlite+aiosqlite://",
        "JWT_SECRET": "authentication-test-secret-only-1234567890-long-enough-for-hmac-sha384",
        "JWT_ALGORITHM": "HS256", "ACCESS_TOKEN_EXPIRE_MINUTES": "60",
        "REFRESH_TOKEN_EXPIRE_DAYS": "7",
    }):
        from app.core import security
        from app.database import get_db
        from app.main import app
        from app.models.auth_session import AuthSession, RefreshToken
        from app.models.revoked_token import RevokedToken
        from app.models.team import Team
        from app.models.user import User, UserRole

    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    async with engine.begin() as connection:
        await connection.run_sync(Team.__table__.create)
        await connection.run_sync(User.__table__.create)
        await connection.run_sync(RevokedToken.__table__.create)
        await connection.run_sync(AuthSession.__table__.create)
        await connection.run_sync(RefreshToken.__table__.create)

    user_id = UUID("a2345678-1234-5678-1234-567812345678")

    async with sessions() as db:
        db.add(User(
            id=user_id, email="customer@example.com", full_name="Test Customer",
            password_hash=security.hash_password("correct-password"),
            role=UserRole.CUSTOMER, is_active=True,
        ))
        await db.commit()

    async def override_db():
        async with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = override_db

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test",
        ) as client:
            yield SimpleNamespace(
                client=client, sessions=sessions, User=User, security=security,
                user_id=user_id, app=app, get_db=get_db,
            )
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


async def login(backend, username="customer@example.com", password="correct-password", path="/api/auth/login"):
    return await backend.client.post(path, data={"username": username, "password": password})


async def test_valid_login_and_me(backend):
    response = await login(backend)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    token = response.json()
    assert token["token_type"] == "bearer"
    assert set(token) == {"access_token", "refresh_token", "refresh_expires_at", "token_type"}
    payload = backend.security.decode_access_token(token["access_token"])
    assert payload["sub"] == str(backend.user_id)
    me = await backend.client.get("/api/auth/me", headers={
        "Authorization": f"Bearer {token['access_token']}",
    })
    assert me.status_code == 200
    assert me.json()["id"] == str(backend.user_id)
    assert me.json()["role"] == "customer"
    assert "password_hash" not in me.json()


async def test_validation_errors_combine_fields_without_rejected_inputs(backend):
    response = await backend.client.post("/api/auth/register", json={
        "email": "invalid-email", "full_name": " ", "password": "sh0rt",
    })
    assert response.status_code == 422
    assert set(response.json()) == {"detail"}
    detail = response.json()["detail"]
    assert isinstance(detail, str)

    for field in ("body.email:", "body.full_name:", "body.password:"):
        assert field in detail

    assert "sh0rt" not in detail
    assert "invalid-email" not in detail


async def test_malformed_json_has_string_detail_without_request_body(backend):
    response = await backend.client.post(
        "/api/auth/register", content='{"password":"private-test-value",',
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)
    assert "private-test-value" not in response.text


async def test_validation_error_openapi_contract_matches_response(backend):
    schema = (await backend.client.get("/openapi.json")).json()
    error_schema = schema["paths"]["/api/auth/register"]["post"]["responses"]["422"]["content"]["application/json"]["schema"]
    assert error_schema["properties"]["detail"]["type"] == "string"


async def test_local_http_and_trusted_hosts(backend):
    for host in ("localhost", "127.0.0.1", "test"):
        response = await backend.client.get("/openapi.json", headers={"Host": host})
        assert response.status_code == 200

    response = await backend.client.get("/openapi.json", headers={"Host": "untrusted.example"})
    assert response.status_code == 400


async def test_token_alias_is_removed(backend):
    assert (await login(backend, path="/api/auth/token")).status_code == 404
    schema = (await backend.client.get("/openapi.json")).json()
    assert "/api/auth/token" not in schema["paths"]


@pytest.mark.parametrize("role", ["customer", "agent", "admin"])
async def test_login_refresh_and_me_preserve_the_users_role(backend, role):
    from app.models.user import UserRole

    async with backend.sessions() as db:
        await db.execute(update(backend.User).where(
            backend.User.id == backend.user_id,
        ).values(role=UserRole(role)))
        await db.commit()

    pair = (await login(backend)).json()
    response = await backend.client.post("/api/auth/refresh", json={
        "refresh_token": pair["refresh_token"],
    })
    assert response.status_code == 200

    for access_token in (pair["access_token"], response.json()["access_token"]):
        me = await backend.client.get("/api/auth/me", headers={
            "Authorization": f"Bearer {access_token}",
        })
        assert me.status_code == 200
        assert me.json()["role"] == role


@pytest.mark.parametrize("algorithm,wrong_secret", [("HS256", True), ("HS384", False)])
async def test_access_rejects_wrong_signature_or_algorithm(backend, algorithm, wrong_secret):
    import jwt

    from app.config import settings

    pair = (await login(backend)).json()
    payload = backend.security.decode_access_token(pair["access_token"])
    secret = "wrong-signing-secret-for-tests-only-1234567890" if wrong_secret else settings.JWT_SECRET.get_secret_value()
    forged = jwt.encode(payload, secret, algorithm=algorithm)
    response = await backend.client.get("/api/auth/me", headers={
        "Authorization": f"Bearer {forged}",
    })
    assert response.status_code == 401


async def test_wrong_password_and_unknown_email_have_same_error(backend):
    wrong = await login(backend, password="wrong-password")
    unknown = await login(backend, username="missing@example.com")

    for response in (wrong, unknown):
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"

    assert wrong.json() == unknown.json()


async def test_inactive_user_cannot_login_or_access_me(backend):
    token = backend.security.create_access_token(str(backend.user_id))

    async with backend.sessions() as db:
        await db.execute(update(backend.User).values(is_active=False))
        await db.commit()

    assert (await login(backend)).status_code == 403
    response = await backend.client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 403


async def test_missing_credentials_rejected(backend):
    assert (await backend.client.post("/api/auth/login", data={})).status_code == 422
    assert (await backend.client.get("/api/auth/me")).status_code == 401


async def test_default_and_custom_expiration(backend):
    for delta, seconds in ((None, 3600), (timedelta(minutes=5), 300)):
        token = backend.security.create_access_token(str(backend.user_id), delta)
        payload = backend.security.decode_access_token(token)
        assert payload["exp"] - payload["iat"] == seconds


async def test_zero_and_negative_expiration_are_not_defaulted(backend):
    for delta in (timedelta(0), timedelta(seconds=-1)):
        token = backend.security.create_access_token(str(backend.user_id), delta)
        with pytest.raises(ValueError):
            backend.security.decode_access_token(token)


async def test_invalid_expired_and_deleted_user_tokens_rejected(backend):
    expired = backend.security.create_access_token(str(backend.user_id), timedelta(seconds=-1))
    missing_user = backend.security.create_access_token("b2345678-1234-5678-1234-567812345678")
    invalid_subject = backend.security.create_access_token("not-a-uuid")

    for token in ("invalid-token", expired, missing_user, invalid_subject):
        response = await backend.client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"


async def test_openapi_login_contract(backend):
    schema = (await backend.client.get("/openapi.json")).json()

    for path in ("/api/auth/login", "/api/auth/register", "/api/auth/refresh", "/api/auth/me", "/api/auth/logout", "/health"):
        assert path in schema["paths"]

    flow = schema["components"]["securitySchemes"]["OAuth2PasswordBearer"]
    assert flow["flows"]["password"]["tokenUrl"] == "/api/auth/login"


async def test_register_customer_then_login(backend):
    response = await backend.client.post("/api/auth/register", json={
        "email": "New.Customer@Example.com", "full_name": "New Customer",
        "password": "new-password-123",
    })
    assert response.status_code == 201
    result = response.json()
    assert result["email"] == "new.customer@example.com"
    assert result["role"] == "customer"
    assert result["team_id"] is None
    assert result["is_active"] is True
    assert "password" not in result and "password_hash" not in result

    async with backend.sessions() as db:
        user = await db.scalar(select(backend.User).where(backend.User.email == result["email"]))
        assert user.password_hash.startswith("$argon2id$")
        assert user.password_hash != "new-password-123"

    assert (await login(backend, username="NEW.CUSTOMER@EXAMPLE.COM", password="new-password-123")).status_code == 200


async def test_duplicate_email_returns_conflict(backend):
    response = await backend.client.post("/api/auth/register", json={
        "email": "CUSTOMER@example.com", "full_name": "Duplicate", "password": "password123",
    })
    assert response.status_code == 409


@pytest.mark.parametrize("extra", [{"role": "admin"}, {"team_id": "a2345678-1234-5678-1234-567812345678"}, {"is_active": False}])
async def test_registration_rejects_administrative_fields(backend, extra):
    response = await backend.client.post("/api/auth/register", json={
        "email": "new@example.com", "full_name": "Customer", "password": "password123", **extra,
    })
    assert response.status_code == 422


@pytest.mark.parametrize("password", ["short", "a" * 1025])
async def test_registration_rejects_invalid_password_lengths(backend, password):
    response = await backend.client.post("/api/auth/register", json={
        "email": "new@example.com", "full_name": "Customer", "password": password,
    })
    assert response.status_code == 422


async def test_incorrect_long_password_login_is_rejected_without_server_error(backend):
    assert (await login(backend, password="a" * 73)).status_code == 401


async def test_existing_argon2id_hash_is_verified_without_modification(backend):
    from argon2.low_level import Type
    from pwdlib.hashers.argon2 import Argon2Hasher
    legacy_hash = Argon2Hasher(
        type=Type.ID, time_cost=1, memory_cost=8192, parallelism=1,
    ).hash("legacy-password")

    async with backend.sessions() as db:
        await db.execute(update(backend.User).values(password_hash=legacy_hash))
        await db.commit()

    assert (await login(backend, password="legacy-password")).status_code == 200

    async with backend.sessions() as db:
        user = await db.get(backend.User, backend.user_id)
        assert user.password_hash.startswith("$argon2id$")
        assert user.password_hash == legacy_hash

    assert (await login(backend, password="legacy-password")).status_code == 200


async def test_unrecognized_stored_password_hash_is_rejected(backend):
    async with backend.sessions() as db:
        await db.execute(update(backend.User).values(password_hash="unsupported-password-hash"))
        await db.commit()

    assert (await login(backend)).status_code == 401


@pytest.mark.parametrize("password", ["a" * 100, "\u00e9" * 100])
async def test_argon2id_long_password_registration_and_login(backend, password):
    response = await backend.client.post("/api/auth/register", json={
        "email": "long-password@example.com", "full_name": "Customer", "password": password,
    })
    assert response.status_code == 201
    assert (await login(backend, username="long-password@example.com", password=password)).status_code == 200


async def test_health_checks_database(backend):
    response = await backend.client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_health_returns_sanitized_unavailable_response(backend):
    async def unavailable_db():
        db = AsyncMock()
        db.execute.side_effect = SQLAlchemyError("private-connection-details")
        yield db
    backend.app.dependency_overrides[backend.get_db] = unavailable_db
    response = await backend.client.get("/health")
    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}


async def test_cors_allows_configured_frontend_and_rejects_other_origins(backend):
    headers = {"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "authorization"}
    allowed = await backend.client.options("/api/auth/me", headers=headers)
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    headers["Origin"] = "https://unlisted.example"
    denied = await backend.client.options("/api/auth/me", headers=headers)
    assert denied.status_code == 400
    assert "access-control-allow-origin" not in denied.headers


async def test_logout_revokes_token_and_rejects_reuse(backend):
    token = (await login(backend)).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert (await backend.client.get("/api/auth/me", headers=headers)).status_code == 200
    response = await backend.client.post("/api/auth/logout", headers=headers)
    assert response.status_code == 204
    assert response.content == b""
    response = await backend.client.get("/api/auth/me", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert (await backend.client.post("/api/auth/logout", headers=headers)).status_code == 401


async def test_logout_leaves_other_logins_and_new_login_working(backend):
    first = (await login(backend)).json()["access_token"]
    second = (await login(backend)).json()["access_token"]
    assert first != second
    assert (await backend.client.post("/api/auth/logout", headers={"Authorization": f"Bearer {first}"})).status_code == 204
    assert (await backend.client.get("/api/auth/me", headers={"Authorization": f"Bearer {second}"})).status_code == 200
    third = (await login(backend)).json()["access_token"]
    assert (await backend.client.get("/api/auth/me", headers={"Authorization": f"Bearer {third}"})).status_code == 200


async def test_logout_persists_revocation_in_database(backend):
    from app.models.revoked_token import RevokedToken
    token = (await login(backend)).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert (await backend.client.post("/api/auth/logout", headers=headers)).status_code == 204

    async with backend.sessions() as db:
        records = list((await db.scalars(select(RevokedToken))).all())
        assert len(records) == 1
        assert str(records[0].token_id) == backend.security.decode_access_token(token)["jti"]

    # A fresh client and request-scoped DB session must still reject the token.
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=backend.app), base_url="http://test") as client:
        assert (await client.get("/api/auth/me", headers=headers)).status_code == 401


async def test_logout_requires_valid_unexpired_token(backend):
    assert (await backend.client.post("/api/auth/logout")).status_code == 401
    expired = backend.security.create_access_token(str(backend.user_id), timedelta(seconds=-1))

    for token in ("invalid-token", expired):
        assert (await backend.client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"})).status_code == 401


async def test_logout_handles_expiry_between_validation_steps(backend):
    token = (await login(backend)).json()["access_token"]

    with patch("app.routers.auth.decode_access_token", side_effect=ValueError("Invalid or expired token")):
        response = await backend.client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401


async def test_register_login_logout_end_to_end(backend):
    response = await backend.client.post("/api/auth/register", json={
        "email": "logout-check@example.com", "full_name": "Logout Check", "password": "test-password123",
    })
    assert response.status_code == 201
    response = await login(backend, username="logout-check@example.com", password="test-password123")
    assert response.status_code == 200
    headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
    assert (await backend.client.get("/api/auth/me", headers=headers)).status_code == 200
    assert (await backend.client.post("/api/auth/logout", headers=headers)).status_code == 204
    assert (await backend.client.get("/api/auth/me", headers=headers)).status_code == 401


async def refresh(backend, token):
    return await backend.client.post("/api/auth/refresh", json={"refresh_token": token})


async def test_login_issues_seven_day_hashed_refresh_token(backend):
    from app.core.refresh_tokens import hash_refresh_token
    from app.models.auth_session import AuthSession, RefreshToken

    before = datetime.now(UTC)
    result = (await login(backend)).json()
    after = datetime.now(UTC)
    expiry = datetime.fromisoformat(result["refresh_expires_at"])
    assert before + timedelta(days=7) <= expiry <= after + timedelta(days=7)
    assert len(result["refresh_token"]) == 64
    payload = backend.security.decode_access_token(result["access_token"])
    assert payload["exp"] - payload["iat"] == 3600

    async with backend.sessions() as db:
        session = await db.get(AuthSession, UUID(payload["sid"]))
        assert session.user_id == backend.user_id
        record = await db.get(RefreshToken, hash_refresh_token(result["refresh_token"]))
        assert record.session_id == session.id
        assert record.used_at is None
        assert record.token_hash != result["refresh_token"]
        assert len(record.token_hash) == 64


async def test_refresh_rotates_tokens_without_extending_absolute_expiry(backend):
    from app.core.refresh_tokens import hash_refresh_token
    from app.models.auth_session import RefreshToken

    first = (await login(backend)).json()
    response = await refresh(backend, first["refresh_token"])
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["pragma"] == "no-cache"
    second = response.json()
    assert second["access_token"] != first["access_token"]
    assert second["refresh_token"] != first["refresh_token"]
    assert second["refresh_expires_at"] == first["refresh_expires_at"]
    assert backend.security.decode_access_token(second["access_token"])["sid"] == backend.security.decode_access_token(first["access_token"])["sid"]

    async with backend.sessions() as db:
        consumed = await db.get(RefreshToken, hash_refresh_token(first["refresh_token"]))
        assert consumed.used_at is not None

    assert (await backend.client.get("/api/auth/me", headers={
        "Authorization": f"Bearer {second['access_token']}",
    })).status_code == 200
    assert (await refresh(backend, second["refresh_token"])).status_code == 200


async def test_refresh_works_after_access_expiry_without_bearer_header(backend):
    pair = (await login(backend)).json()
    payload = backend.security.decode_access_token(pair["access_token"])
    expired = backend.security.create_access_token(
        str(backend.user_id), timedelta(seconds=-1), session_id=payload["sid"],
    )
    assert (await backend.client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"})).status_code == 401
    assert (await refresh(backend, pair["refresh_token"])).status_code == 200


async def test_reusing_refresh_token_revokes_its_entire_login_but_not_other_logins(backend):
    first = (await login(backend)).json()
    independent = (await login(backend)).json()
    rotated = (await refresh(backend, first["refresh_token"])).json()
    assert (await refresh(backend, first["refresh_token"])).status_code == 401
    assert (await refresh(backend, rotated["refresh_token"])).status_code == 401

    for pair in (first, rotated):
        assert (await backend.client.get("/api/auth/me", headers={
            "Authorization": f"Bearer {pair['access_token']}",
        })).status_code == 401

    assert (await refresh(backend, independent["refresh_token"])).status_code == 200


async def test_logout_revokes_rotated_and_original_session_tokens(backend):
    original = (await login(backend)).json()
    rotated = (await refresh(backend, original["refresh_token"])).json()
    # Logging out with an older, still-valid access token revokes the session.
    assert (await backend.client.post("/api/auth/logout", headers={
        "Authorization": f"Bearer {original['access_token']}",
    })).status_code == 204

    for pair in (original, rotated):
        assert (await refresh(backend, pair["refresh_token"])).status_code == 401
        assert (await backend.client.get("/api/auth/me", headers={
            "Authorization": f"Bearer {pair['access_token']}",
        })).status_code == 401


async def test_refresh_expiration_boundary_and_access_session_expiry(backend):
    from app.core.refresh_tokens import utc_now
    from app.models.auth_session import AuthSession

    pair = (await login(backend)).json()
    expiry = utc_now()

    async with backend.sessions() as db:
        await db.execute(update(AuthSession).values(expires_at=expiry))
        await db.commit()

    with patch("app.core.refresh_tokens.utc_now", return_value=expiry):
        assert (await refresh(backend, pair["refresh_token"])).status_code == 401

    assert (await backend.client.get("/api/auth/me", headers={
        "Authorization": f"Bearer {pair['access_token']}",
    })).status_code == 401


async def test_refresh_access_lifetime_cannot_exceed_remaining_session_time(backend):
    from app.models.auth_session import AuthSession

    pair = (await login(backend)).json()
    expiry = datetime.now(UTC) + timedelta(minutes=2)

    async with backend.sessions() as db:
        await db.execute(update(AuthSession).values(expires_at=expiry))
        await db.commit()

    response = await refresh(backend, pair["refresh_token"])
    assert response.status_code == 200
    payload = backend.security.decode_access_token(response.json()["access_token"])
    assert payload["exp"] <= int(expiry.timestamp())
    assert 0 < payload["exp"] - payload["iat"] <= 120


async def test_disabled_user_cannot_refresh_and_session_stays_revoked_after_reactivation(backend):
    pair = (await login(backend)).json()

    async with backend.sessions() as db:
        await db.execute(update(backend.User).values(is_active=False))
        await db.commit()

    assert (await refresh(backend, pair["refresh_token"])).status_code == 403

    async with backend.sessions() as db:
        await db.execute(update(backend.User).values(is_active=True))
        await db.commit()

    assert (await refresh(backend, pair["refresh_token"])).status_code == 401


async def test_deleted_user_cannot_refresh(backend):
    from sqlalchemy import delete

    pair = (await login(backend)).json()

    async with backend.sessions() as db:
        await db.execute(delete(backend.User).where(backend.User.id == backend.user_id))
        await db.commit()

    assert (await refresh(backend, pair["refresh_token"])).status_code == 401


async def test_access_and_refresh_tokens_cannot_be_used_interchangeably(backend):
    pair = (await login(backend)).json()
    assert (await refresh(backend, pair["access_token"])).status_code == 401
    assert (await backend.client.get("/api/auth/me", headers={
        "Authorization": f"Bearer {pair['refresh_token']}",
    })).status_code == 401
    response = await refresh(backend, "invalid-token")
    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"
    assert "invalid-token" not in response.text


@pytest.mark.parametrize("body", [{}, {"refresh_token": ""}, {"refresh_token": None}, {"refresh_token": "a" * 1025}, {"refresh_token": "unused", "user_id": "forbidden"}])
async def test_refresh_rejects_invalid_request_shapes(backend, body):
    assert (await backend.client.post("/api/auth/refresh", json=body)).status_code == 422


async def test_refresh_persists_across_clients_and_sessions(backend):
    pair = (await login(backend)).json()

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=backend.app), base_url="http://test") as client:
        response = await client.post("/api/auth/refresh", json={"refresh_token": pair["refresh_token"]})

    assert response.status_code == 200


@pytest.mark.parametrize("raw", ["x" * 64, " " * 64, chr(0xD800) * 64])
async def test_unknown_and_malformed_refresh_values_fail_safely(backend, raw):
    import json

    response = await backend.client.post(
        "/api/auth/refresh", content=json.dumps({"refresh_token": raw}),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid or expired refresh token"}


async def test_invalid_or_mismatched_access_session_ids_are_rejected(backend):
    from uuid import uuid4

    from app.models.auth_session import AuthSession

    pair = (await login(backend)).json()
    session_id = UUID(backend.security.decode_access_token(pair["access_token"])["sid"])

    for sid in ("not-a-uuid", str(uuid4())):
        bad = backend.security.create_access_token(str(backend.user_id), session_id=sid)
        assert (await backend.client.get("/api/auth/me", headers={"Authorization": f"Bearer {bad}"})).status_code == 401

    async with backend.sessions() as db:
        # Simulate an inconsistent session owner in SQLite's isolated test DB.
        await db.execute(update(AuthSession).where(AuthSession.id == session_id).values(user_id=uuid4()))
        await db.commit()

    assert (await backend.client.get("/api/auth/me", headers={
        "Authorization": f"Bearer {pair['access_token']}",
    })).status_code == 401

