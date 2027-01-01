from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
from jwt.exceptions import InvalidTokenError
from pwdlib import PasswordHash
from pwdlib.exceptions import UnknownHashError

from app.config import settings

# pwdlib's recommended hasher creates Argon2id hashes with a random salt.
password_hash = PasswordHash.recommended()

def hash_password(password: str) -> str:
    """Hash a plaintext password before storing it in the database."""

    return password_hash.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Check whether a plaintext password matches a stored hash."""

    try:
        return password_hash.verify(plain_password, hashed_password)
    except (UnknownHashError, ValueError):
        return False


def create_access_token(
    subject: str, expires_delta: timedelta | None = None, *, session_id: str | None = None,
    max_expires_at: datetime | None = None,
) -> str:
    """Create and sign a JWT access token."""
    now = datetime.now(UTC)

    # A zero-length duration is intentional and must not use the default expiry.
    if expires_delta is not None:
        expire = now + expires_delta
    else:
        expire = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

    if max_expires_at is not None:
        expire = min(expire, max_expires_at)

    # sub identifies the user; iat is the issue time; exp is the expiry time.
    # JWT contents are readable by clients, so never put passwords in this payload.
    payload = {
        "sub": subject,
        "iat": now,
        "exp": expire,
        # Unique even when the same user logs in twice in the same second.
        "jti": str(uuid4()),
    }

    if session_id is not None:
        payload["sid"] = session_id

    return jwt.encode(payload, settings.JWT_SECRET.get_secret_value(), algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    """Decode and validate a JWT access token."""

    try:
        return jwt.decode(
            token,
            settings.JWT_SECRET.get_secret_value(),
            # Trust the server's algorithm setting, not a token's claimed algorithm.
            algorithms=[settings.JWT_ALGORITHM],
            options={"require": ["sub", "iat", "exp", "jti"]},
        )
    except InvalidTokenError as exc:
        raise ValueError("Invalid or expired token") from exc
