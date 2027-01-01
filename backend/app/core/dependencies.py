from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.refresh_tokens import as_utc, utc_now
from app.core.security import decode_access_token
from app.database import get_db
from app.models.auth_session import AuthSession
from app.models.revoked_token import RevokedToken
from app.models.user import User

# tokenUrl tells OpenAPI/Swagger where a client can obtain an access token.
# This dependency extracts the Bearer token; get_current_user validates it below.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


async def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    """Extract the Bearer token, validate it, and load the current user."""

    try:
        payload = decode_access_token(token)
        # JWT subjects are strings, while the database stores UUID user IDs.
        user_id = UUID(payload["sub"])
        token_id = UUID(payload["jti"])
        session_id = UUID(payload["sid"]) if "sid" in payload else None
    except (ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Persisted revocations work across server restarts and multiple workers.
    if await db.get(RevokedToken, token_id) is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has been logged out",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Session revocation also invalidates earlier access tokens from this login.
    # Older, unexpired access-only tokens without sid remain supported.
    if session_id is not None:
        session = await db.get(AuthSession, session_id)
        if (
            session is None or session.user_id != user_id
            or session.revoked_at is not None or as_utc(session.expires_at) <= utc_now()
        ):
            raise HTTPException(
                status_code=401, detail="Login session expired or revoked",
                headers={"WWW-Authenticate": "Bearer"},
            )

    # Read the user on each request so deletion or deactivation takes effect now.
    user = await db.scalar(select(User).where(User.id == user_id))

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Inactive user")

    return user
