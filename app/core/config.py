from __future__ import annotations

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuración central cargada desde variables de entorno / .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    environment: str = "development"

    database_url: str = "postgresql://postgres:postgres@localhost:5432/dashpay"
    direct_url: str | None = None

    supabase_url: str | None = None
    supabase_anon_key: str | None = None
    supabase_service_role_key: str | None = None
    supabase_jwt_secret: str = "dev-supabase-jwt-secret-change-me"
    supabase_jwt_audience: str = "authenticated"

    qr_hmac_secret_key: str = "dev-qr-secret-change-me-before-production"



    bcv_rate_api_url: str = "https://api.example.com/v1/usd-ves"
    bcv_cache_ttl_seconds: int = 900
    bcv_fallback_rate: float = 36.50

    # Se guarda como texto para aceptar tanto "a,b" como un JSON '["a","b"]'.
    cors_origins_raw: str = Field(
        default="http://localhost:3000,http://localhost:19006,http://127.0.0.1:8000",
        validation_alias="CORS_ORIGINS",
    )
    db_pool_size: int = 5
    db_max_overflow: int = 10

    @field_validator("database_url", mode="before")
    @classmethod
    def _force_async_driver(cls, value: str) -> str:
        """Supabase entrega postgresql://; SQLAlchemy necesita postgresql+asyncpg://."""
        url = str(value)
        if "+asyncpg" in url:
            return url
        if url.startswith("postgres://"):
            return "postgresql+asyncpg://" + url[len("postgres://") :]
        if url.startswith("postgresql://"):
            return "postgresql+asyncpg://" + url[len("postgresql://") :]
        return url

    @property
    def cors_origins(self) -> list[str]:
        raw = self.cors_origins_raw.strip()
        if raw.startswith("["):
            try:
                import json

                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    return [str(origin).strip() for origin in parsed if str(origin).strip()]
            except ValueError:
                pass
        return [origin.strip() for origin in raw.split(",") if origin.strip()]

    @field_validator("qr_hmac_secret_key")
    @classmethod
    def _warn_short_secret(cls, value: str) -> str:
        if len(value) < 16:
            raise ValueError("QR_HMAC_SECRET_KEY debe tener al menos 16 caracteres")
        return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
