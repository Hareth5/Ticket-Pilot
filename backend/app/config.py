from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    # Application
    APP_NAME: str = "TicketPilot"
    DEBUG: bool = True

    # Database
    DATABASE_URL: str

    # JWT
    JWT_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    # Claude
    CLAUDE_API_KEY: str

    # Load variables from .env
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()