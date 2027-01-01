from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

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

    @model_validator(mode="after")
    def require_agent_team(self) -> "AdminUserCreate":
        if self.role == UserRole.AGENT and self.team_id is None:
            raise ValueError("A team is required when creating an agent")

        return self


class AdminUserUpdate(UserUpdate):
    role: Omittable[UserRole] = None
    team_id: UUID | None = None
    is_active: Omittable[bool] = None


class AgentCreate(UserCreate):
    """Admin input for creating an agent; role and active status are server-owned."""

    password: Password
    team_id: UUID


class AgentUpdate(UserUpdate):
    team_id: Omittable[UUID] = None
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
