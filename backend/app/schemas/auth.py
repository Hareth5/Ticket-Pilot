from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, SecretStr

from app.schemas.user import UserCreate
from app.schemas.validators import NonBlankStr, Password, RequestModel


class RegisterRequest(UserCreate):
    # Keep the raw password out of profile schemas and response schemas.
    password: Password


class Token(BaseModel):
    access_token: NonBlankStr
    refresh_token: NonBlankStr
    refresh_expires_at: datetime
    token_type: Literal["bearer"] = "bearer"


class RefreshRequest(RequestModel):
    refresh_token: SecretStr = Field(min_length=1, max_length=1024)
