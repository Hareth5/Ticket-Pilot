"""Issue and rotate opaque refresh tokens with database-backed reuse detection."""

import re
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.security import create_access_token
from app.models.auth_session import AuthSession, RefreshToken
from app.models.user import User
from app.schemas.auth import Token


def utc_now() -> datetime:
    return datetime.now(UTC)


def as_utc(value: datetime) -> datetime:
    # SQLite test databases omit timezone metadata; PostgreSQL retains it.
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def hash_refresh_token(raw: str) -> str:
    # Fast hashing is suitable here because tokens have 384 random bits, unlike
    # human passwords. Only the digest is stored in the database.
    return sha256(raw.encode("utf-8")).hexdigest()


def invalid_refresh() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired refresh token",
        headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"},
    )


def create_token_pair(db: AsyncSession, session: AuthSession) -> Token:
    """Prepare both tokens and stage the refresh hash; the caller commits."""
    raw_refresh_token = token_urlsafe(48)
    db.add(RefreshToken(
        token_hash=hash_refresh_token(raw_refresh_token), session_id=session.id,
    ))
    expires_at = as_utc(session.expires_at)
    # JWT creation applies the normal access lifetime and the session deadline.
    access_token = create_access_token(
        str(session.user_id), session_id=str(session.id), max_expires_at=expires_at,
    )

    return Token(
        access_token=access_token,
        refresh_token=raw_refresh_token,
        refresh_expires_at=expires_at,
    )


async def create_login_tokens(db: AsyncSession, user_id: UUID) -> Token:
    now = utc_now()
    session = AuthSession(
        id=uuid4(), user_id=user_id,
        expires_at=now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )
    db.add(session)
    await db.flush()
    result = create_token_pair(db, session)
    await db.commit()

    return result


async def rotate_refresh_token(db: AsyncSession, raw: str) -> Token:
    # Reject malformed opaque tokens before encoding or querying. This also
    # handles invalid Unicode supplied through escaped JSON strings safely.
    if re.fullmatch(r"[A-Za-z0-9_-]{64}", raw) is None:
        raise invalid_refresh()

    digest = hash_refresh_token(raw)
    # Read only the session ID before locking, avoiding stale ORM token state.
    session_id = await db.scalar(select(RefreshToken.session_id).where(
        RefreshToken.token_hash == digest,
    ))

    if session_id is None:
        raise invalid_refresh()

    # All rotations and logout for one login serialize on the session row.
    session = await db.scalar(select(AuthSession).where(
        AuthSession.id == session_id,
    ).with_for_update().execution_options(populate_existing=True))
    now = utc_now()

    if session is None or session.revoked_at is not None or as_utc(session.expires_at) <= now:
        raise invalid_refresh()

    record = await db.get(RefreshToken, digest, populate_existing=True)

    if record is None:
        raise invalid_refresh()

    if record.used_at is not None:
        # Commit revocation before raising; otherwise request rollback would
        # undo reuse detection and leave the replacement token usable.
        session.revoked_at = now
        await db.commit()
        raise invalid_refresh()

    user = await db.get(User, session.user_id)

    if user is None:
        raise invalid_refresh()

    if not user.is_active:
        session.revoked_at = now
        await db.commit()
        raise HTTPException(status_code=403, detail="Inactive user", headers={"Cache-Control": "no-store"})

    record.used_at = now
    result = create_token_pair(db, session)
    await db.commit()

    return result


async def revoke_login_session(db: AsyncSession, session_id: UUID, user_id: UUID) -> None:
    session = await db.scalar(select(AuthSession).where(
        AuthSession.id == session_id, AuthSession.user_id == user_id,
    ).with_for_update().execution_options(populate_existing=True))

    if session is None or session.revoked_at is not None:
        raise HTTPException(status_code=401, detail="Invalid or expired token", headers={"WWW-Authenticate": "Bearer"})

    session.revoked_at = utc_now()
    # The caller commits this together with access-token revocation.
