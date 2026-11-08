from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import settings


# Create an asynchronous PostgreSQL engine.
engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.SQL_ECHO, 
    hide_parameters=True,  # Keep query values, including hashes, out of SQL logs.
    pool_pre_ping=True,  # Check pooled connections before reusing them.
)

# Create a factory for asynchronous database sessions.
# Keep loaded attributes available after commit without an implicit async query.
SessionLocal = async_sessionmaker(bind=engine, expire_on_commit=False)


# Base class inherited by all SQLAlchemy models.
class Base(DeclarativeBase):
    pass


# Provide a database session and close it automatically.
async def get_db() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as db:
        # FastAPI runs the endpoint here, then closes the session on exit.
        yield db
