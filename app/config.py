"""
Configuración centralizada del backend DashPay.

Carga variables de entorno desde .env y las expone como un
objeto tipado con validación via Pydantic Settings.
"""

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuración de la aplicación cargada desde variables de entorno."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # ── Supabase ─────────────────────────────────────
    supabase_url: str
    supabase_service_key: str

    # ── JWT / QR Signing ─────────────────────────────
    qr_secret_key: str = "dashpay-change-this-in-production"
    qr_algorithm: str = "HS256"
    qr_expiration_minutes: int = 1440  # 24 horas

    # ── App ──────────────────────────────────────────
    app_env: str = "development"
    app_debug: bool = True
    allowed_origins: str = "http://localhost:3000,http://localhost:8080"

    # ── Bancaribe Simulation ─────────────────────────
    bancaribe_webhook_secret: str = "bancaribe-webhook-secret-key"

    @property
    def cors_origins(self) -> list[str]:
        """Parsea la lista de orígenes CORS desde string CSV."""
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


@lru_cache
def get_settings() -> Settings:
    """Singleton cacheado de la configuración."""
    return Settings()
