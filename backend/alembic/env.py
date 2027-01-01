import asyncio
from logging.config import fileConfig

from pgvector.sqlalchemy import Vector
from sqlalchemy import Enum, pool
from sqlalchemy.ext.asyncio import create_async_engine

import app.models  # Register every table in Base.metadata before migration checks.
from alembic import context
from app.config import settings
from app.database import Base

config = context.config
if config.config_file_name:
    fileConfig(config.config_file_name)
target_metadata = Base.metadata


def render_item(type_, obj, autogen_context):
    """Render custom vector types and shared PostgreSQL enums correctly."""

    if type_ == "type" and isinstance(obj, Vector):
        autogen_context.imports.add("from pgvector.sqlalchemy import Vector")
        return f"Vector({obj.dim})"

    if type_ == "type" and isinstance(obj, Enum):
        autogen_context.imports.add("from sqlalchemy.dialects import postgresql")
        values = ", ".join(repr(value) for value in obj.enums)
        return f"postgresql.ENUM({values}, name={obj.name!r}, create_type=False)"

    return False


def configure(connection=None, **kwargs):
    context.configure(
        connection=connection, target_metadata=target_metadata,
        compare_type=True, compare_server_default=True, render_item=render_item,
        **kwargs,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_online():
    # Tests can pass a separate URL without editing the user's .env.
    url = config.attributes.get("database_url", settings.DATABASE_URL)
    engine = create_async_engine(url, poolclass=pool.NullPool, hide_parameters=True)

    try:
        async with engine.connect() as connection:
            await connection.run_sync(configure)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    configure(
        url=config.attributes.get("database_url", settings.DATABASE_URL),
        literal_binds=True, dialect_opts={"paramstyle": "named"},
    )
else:
    asyncio.run(run_online())
