from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import AppError
from app.models.exchange_rate import ExchangeRate

logger = logging.getLogger(__name__)

TWOPLACES = Decimal("0.01")
FOURPLACES = Decimal("0.0001")


def round_money(value: Decimal) -> Decimal:
    """Redondeo comercial a 2 decimales (ROUND_HALF_UP)."""
    return Decimal(value).quantize(TWOPLACES, rounding=ROUND_HALF_UP)


def round_rate(value: Decimal) -> Decimal:
    return Decimal(value).quantize(FOURPLACES, rounding=ROUND_HALF_UP)


def to_ves(amount_usd: Decimal, rate: Decimal) -> Decimal:
    return round_money(Decimal(amount_usd) * Decimal(rate))


class BCVService:
    """Obtiene y cachea la tasa oficial USD/VES; la persiste como auditoría."""

    RATE_KEYS = ("usd_to_ves", "rate", "value", "tasa", "price", "venta", "monto", "usd")

    def __init__(self) -> None:
        self._rate: Decimal | None = None
        self._fetched_at: datetime | None = None
        self._lock = asyncio.Lock()

    @staticmethod
    def _extract_rate(payload: object) -> Decimal:
        if isinstance(payload, (dict, list)):
            data = payload
            for key in ("data", "result", "rates", "bcv"):
                if isinstance(data, dict) and key in data and isinstance(data[key], (dict, list)):
                    data = data[key]
                    break
            if isinstance(data, list):
                if not data:
                    raise ValueError("Respuesta BCV vacía")
                data = data[0]
            if isinstance(data, dict):
                for key in BCVService.RATE_KEYS:
                    if key in data and data[key] not in (None, ""):
                        return Decimal(str(data[key]))
            raise ValueError("No se encontró la tasa en la respuesta BCV")
        return Decimal(str(payload))

    async def _fetch_remote(self) -> Decimal:
        url = settings.bcv_rate_api_url
        if not url or "example.com" in url:
            raise AppError("BCV_RATE_API_URL no está configurada", status_code=503, code="bcv_unconfigured")

        async with httpx.AsyncClient(timeout=httpx.Timeout(8.0)) as client:
            response = await client.get(url, headers={"Accept": "application/json"})
            response.raise_for_status()
            rate = self._extract_rate(response.json())

        if rate <= 0 or rate > Decimal("1000000"):
            raise ValueError(f"Tasa BCV fuera de rango: {rate}")
        return round_rate(rate)

    async def get_rate(self) -> tuple[Decimal, bool]:
        """
        Devuelve (tasa, fue_obtenida_en_esta_llamada).
        Ante fallo de la API usa caché reciente o la tasa de fallback configurada.
        """
        async with self._lock:
            now = datetime.now(UTC)
            ttl = timedelta(seconds=settings.bcv_cache_ttl_seconds)
            if self._rate is not None and self._fetched_at and now - self._fetched_at < ttl:
                return self._rate, False

            try:
                rate = await self._fetch_remote()
                self._rate = rate
                self._fetched_at = now
                return rate, True
            except (httpx.HTTPError, ValueError, InvalidOperation, TypeError, AppError) as exc:
                logger.warning("No se pudo obtener tasa BCV remota: %s", exc)
                if self._rate is not None:
                    return self._rate, False
                fallback = round_rate(Decimal(str(settings.bcv_fallback_rate)))
                self._rate = fallback
                self._fetched_at = now
                return fallback, False

    async def record_rate(
        self, db: AsyncSession, rate: Decimal, *, fetched: bool, source: str = "bcv_api"
    ) -> ExchangeRate | None:
        """Solo persiste tasas realmente obtenidas de la fuente oficial."""
        if not fetched:
            return None
        record = ExchangeRate(usd_to_ves=round_rate(rate), source=source[:80], fetched_at=datetime.now(UTC))
        db.add(record)
        await db.flush()
        return record

    async def latest_stored_rate(self, db: AsyncSession) -> Decimal | None:
        result = await db.execute(
            select(ExchangeRate.usd_to_ves).order_by(ExchangeRate.fetched_at.desc()).limit(1)
        )
        return result.scalar_one_or_none()

    def invalidate(self) -> None:
        self._rate = None
        self._fetched_at = None


bcv_service = BCVService()
