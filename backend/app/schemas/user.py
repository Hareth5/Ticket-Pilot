from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.models.user import UserRole
from app.schemas.validators import NonBlankStr, Omittable, Password, RequestModel


class UserCreate(RequestModel):
    """Public profile fields; credentials belong to the registration schema."""

    email: EmailStr = Field(max_length=255)
    full_name: NonBlankStr = Field(max_length=255)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.lower()


class UserUpdate(RequestModel):
    """Profile updates; administrative attributes have a separate schema."""

    # Omit unchanged fields; explicit nulls or blank names are still rejected.
    email: Omittable[EmailStr] = Field(default=None, max_length=255)
    full_name: Omittable[NonBlankStr] = Field(default=None, max_length=255)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.lower()


class AdminUserCreate(UserCreate):
    """Prepared for a future protected admin endpoint; no route exposes this yet."""

    password: Password
    role: UserRole
    team_id: UUID | None = None
    is_active: bool = True


class AdminUserUpdate(UserUpdate):
    role: Omittable[UserRole] = None
    team_id: UUID | None = None
    is_active: Omittable[bool] = None


class UserResponse(BaseModel):
    # Read values from SQLAlchemy objects, not only from dictionaries.
    model_config = {"from_attributes": True}

    id: UUID
    email: EmailStr
    full_name: str
    role: UserRole
    team_id: UUID | None
    is_active: bool
    created_at: datetime
