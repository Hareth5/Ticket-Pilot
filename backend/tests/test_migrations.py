"""Offline checks plus opt-in migrations on disposable local PostgreSQL databases."""
import asyncio
import io
import os
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool


ROOT = Path(__file__).resolve().parents[1]


def alembic_config(url, output=None):
    config = Config(str(ROOT / "alembic.ini"), output_buffer=output)
    config.attributes["database_url"] = url
    return config


@pytest.fixture(autouse=True)
def migration_settings():
    with patch.dict("os.environ", {
        "DEBUG": "false", "DATABASE_URL": "sqlite+aiosqlite://",
        "JWT_SECRET": "migration-tests-only-secret-1234567890", "CLAUDE_API_KEY": "unused",
    }):
        yield


@pytest.fixture
def temporary_database():
    control_url = os.environ.get("TICKETPILOT_MIGRATION_TEST_URL")
    if not control_url:
        pytest.skip("Set TICKETPILOT_MIGRATION_TEST_URL to run local PostgreSQL migration tests")
    # Never reset the configured database: own a new, randomly named database.
    name = "ticketpilot_migration_test_" + uuid4().hex
    url = make_url(control_url)

    async def administer(statement):
        engine = create_async_engine(url, isolation_level="AUTOCOMMIT", poolclass=NullPool, hide_parameters=True)
        try:
            async with engine.connect() as connection:
                await connection.execute(text(statement))
        finally:
            await engine.dispose()

    asyncio.run(administer(f'CREATE DATABASE "{name}"'))
    test_url = url.set(database=name)
    try:
        yield test_url, alembic_config(test_url)
    finally:
        asyncio.run(administer(f'DROP DATABASE "{name}" WITH (FORCE)'))


def test_offline_sql_creates_dependencies_before_tables():
    output = io.StringIO()
    config = alembic_config("postgresql+asyncpg://unused@localhost/unused", output)
    command.upgrade(config, "head", sql=True)
    sql = output.getvalue()
    assert sql.index("CREATE EXTENSION IF NOT EXISTS vector") < sql.index("CREATE TABLE kb_chunks")
    assert sql.index("CREATE SEQUENCE tickets_number_seq") < sql.index("CREATE TABLE tickets")
    assert sql.count("CREATE TYPE ticket_priority AS ENUM") == 1
    assert "VECTOR(384)" in sql


def test_fresh_database_upgrade_downgrade_and_model_alignment(temporary_database):
    url, config = temporary_database
    command.upgrade(config, "head")
    command.check(config)

    async def verify_schema_and_vector():
        engine = create_async_engine(url, poolclass=NullPool, hide_parameters=True)
        try:
            async with engine.begin() as connection:
                tables = set((await connection.execute(text(
                    "SELECT table_name FROM information_schema.tables WHERE table_schema='public'"
                ))).scalars())
                from app.database import Base
                assert set(Base.metadata.tables) <= tables
                assert await connection.scalar(text("SELECT vector_dims('[1,2,3]'::vector)")) == 3
                dimensions = await connection.scalar(text(
                    "SELECT format_type(atttypid,atttypmod) FROM pg_attribute "
                    "WHERE attrelid='kb_chunks'::regclass AND attname='embedding'"
                ))
                assert dimensions == "vector(384)"
        finally:
            await engine.dispose()

    asyncio.run(verify_schema_and_vector())
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    command.check(config)


def test_existing_logout_records_survive_migration(temporary_database):
    url, config = temporary_database
    token_id = uuid4()

    async def create_legacy_table():
        engine = create_async_engine(url, poolclass=NullPool, hide_parameters=True)
        try:
            async with engine.begin() as connection:
                await connection.execute(text(
                    "CREATE TABLE revoked_tokens (token_id UUID PRIMARY KEY, "
                    "expires_at TIMESTAMPTZ NOT NULL, revoked_at TIMESTAMPTZ NOT NULL DEFAULT now())"
                ))
                await connection.execute(text(
                    "CREATE INDEX ix_revoked_tokens_expires_at ON revoked_tokens(expires_at)"
                ))
                await connection.execute(text(
                    "INSERT INTO revoked_tokens(token_id,expires_at) VALUES (:id,now()+interval '1 hour')"
                ), {"id": token_id})
        finally:
            await engine.dispose()

    asyncio.run(create_legacy_table())
    command.upgrade(config, "head")

    async def check_record():
        engine = create_async_engine(url, poolclass=NullPool, hide_parameters=True)
        try:
            async with engine.connect() as connection:
                assert await connection.scalar(text(
                    "SELECT count(*) FROM revoked_tokens WHERE token_id=:id"
                ), {"id": token_id}) == 1
        finally:
            await engine.dispose()

    asyncio.run(check_record())
    command.check(config)
