from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "TicketPilot"
    DEBUG: bool = False
    SQL_ECHO: bool = False
    # Control which frontend origins browsers allow to access API responses.
    CORS_ORIGINS: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])

    DATABASE_URL: str

    # SecretStr masks secrets in printed settings; it does not encrypt them.
    JWT_SECRET: SecretStr
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=60, gt=0)
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(default=7, gt=0)

    CLAUDE_API_KEY: SecretStr

    model_config = SettingsConfigDict(
        # Find backend/.env even when the app starts from another directory.
        env_file=Path(__file__).resolve().parents[1] / ".env",
        env_file_encoding="utf-8", extra="ignore",
    )


settings = Settings()
