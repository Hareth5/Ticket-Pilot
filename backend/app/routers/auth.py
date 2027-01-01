from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.dependencies import get_current_user, oauth2_scheme
from app.core.refresh_tokens import (
    create_login_tokens,
    revoke_login_session,
    rotate_refresh_token,
)
from app.core.security import decode_access_token, hash_password, verify_password
from app.database import get_db
from app.models.revoked_token import RevokedToken
from app.models.user import User, UserRole
from app.schemas.auth import RefreshRequest, RegisterRequest, Token
from app.schemas.user import UserResponse

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Do the same expensive password check for unknown emails to reduce timing clues.
_dummy_password_hash = hash_password("ticketpilot-dummy-password")


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register(
    body: RegisterRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    existing = await db.scalar(select(User.id).where(func.lower(User.email) == body.email))
    if existing is not None:
        raise HTTPException(status_code=409, detail="Email is already registered")

    # Public registration sets these account attributes on the server.
    # CPU-heavy hashing runs in a worker thread so other requests can continue.
    user = User(
        email=body.email,
        full_name=body.full_name,
        password_hash=await run_in_threadpool(hash_password, body.password.get_secret_value()),
        role=UserRole.CUSTOMER,
        team_id=None,
        is_active=True,
    )
    db.add(user)

    try:
        await db.commit()
    except IntegrityError as exc:
        # A failed transaction must be rolled back before this session can query.
        await db.rollback()
        # Handle two concurrent registrations of the same email without
        # disguising unrelated integrity errors as duplicate accounts.
        existing = await db.scalar(select(User.id).where(func.lower(User.email) == body.email))
        if existing is not None:
            raise HTTPException(status_code=409, detail="Email is already registered") from exc

        raise

    # Load database-generated fields, such as created_at, for the response.
    await db.refresh(user)

    return user

@router.post("/login", response_model=Token)
async def login(
    response: Response,
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Token:
    """Authenticate using an email in the OAuth2 username field."""
    email = form_data.username.strip().lower()
    user = await db.scalar(select(User).where(func.lower(User.email) == email))
    stored_hash = user.password_hash if user is not None else _dummy_password_hash
    password_valid = await run_in_threadpool(
        verify_password, form_data.password, stored_hash,
    )

    if user is None or not password_valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive user",
        )

    # Tell clients and proxies not to cache the response containing the token.
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"

    return await create_login_tokens(db, user.id)


@router.post("/refresh", response_model=Token)
async def refresh(
    body: RefreshRequest,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Token:
    """Exchange a one-use refresh token for a replacement token pair."""
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"

    return await rotate_refresh_token(db, body.refresh_token.get_secret_value())


@router.get("/me", response_model=UserResponse)
async def current_user(user: Annotated[User, Depends(get_current_user)]) -> User:
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    user: Annotated[User, Depends(get_current_user)],
    token: Annotated[str, Depends(oauth2_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    """Revoke this login session and access token, leaving other logins active."""
    try:
        payload = decode_access_token(token)
    except ValueError as exc:
        # The token may expire after the authentication dependency checked it.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    token_id = UUID(payload["jti"])
    if "sid" in payload:
        await revoke_login_session(db, UUID(payload["sid"]), user.id)

    db.add(RevokedToken(
        token_id=token_id,
        expires_at=datetime.fromtimestamp(payload["exp"], tz=UTC),
    ))

    try:
        await db.commit()
    except IntegrityError:
        # Two concurrent logout requests may attempt to revoke the same token.
        await db.rollback()
        if await db.get(RevokedToken, token_id) is None:
            raise

    return Response(status_code=status.HTTP_204_NO_CONTENT)

