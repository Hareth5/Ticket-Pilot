from typing import Literal

from pydantic import BaseModel

from app.schemas.user import UserCreate
from app.schemas.validators import NonBlankStr, Password


class RegisterRequest(UserCreate):
    # Keep the raw password out of profile schemas and response schemas.
    password: Password


class Token(BaseModel):
    access_token: NonBlankStr
    token_type: Literal["bearer"] = "bearer"
