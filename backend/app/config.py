"""Application configuration using Pydantic Settings."""

from functools import lru_cache

from pydantic import computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central application settings loaded from environment and .env files."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # General
    APP_ENV: str = "development"
    LOG_LEVEL: str = "info"
    TIMEZONE: str = "Asia/Kolkata"

    # Server
    BACKEND_HOST: str = "0.0.0.0"  # noqa: S104
    BACKEND_PORT: int = 8000
    ENABLE_API_DOCS: bool = True
    CORS_ALLOWED_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # PostgreSQL Connection
    POSTGRES_USER: str = "postgres"
    POSTGRES_PASSWORD: str = ""
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "aushadhcheck"
    DATABASE_URL: str | None = None

    # Database Pool Settings
    SQL_ECHO: bool = False
    DATABASE_POOL_SIZE: int = 20
    DATABASE_MAX_OVERFLOW: int = 10

    @computed_field
    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS allowed origins."""
        return [origin.strip() for origin in self.CORS_ALLOWED_ORIGINS.split(",") if origin.strip()]

    @computed_field
    @property
    def async_database_url(self) -> str:
        """Construct or normalize asynchronous PostgreSQL connection URL for asyncpg."""
        if self.DATABASE_URL:
            url = self.DATABASE_URL
            if url.startswith("postgres://"):
                return url.replace("postgres://", "postgresql+asyncpg://", 1)
            if url.startswith("postgresql://"):
                return url.replace("postgresql://", "postgresql+asyncpg://", 1)
            return url

        auth = (
            f"{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            if self.POSTGRES_PASSWORD
            else self.POSTGRES_USER
        )
        return f"postgresql+asyncpg://{auth}@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"

    @computed_field
    @property
    def sync_database_url(self) -> str:
        """Construct synchronous PostgreSQL connection URL for Alembic or sync utilities."""
        async_url = self.async_database_url
        if async_url.startswith("postgresql+asyncpg://"):
            return async_url.replace("postgresql+asyncpg://", "postgresql://", 1)
        return async_url


@lru_cache
def get_settings() -> Settings:
    """Cached singleton settings instance."""
    return Settings()


settings = get_settings()
