from __future__ import annotations

import logging
from collections.abc import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings

logger = logging.getLogger(__name__)

# DATABASE_URL apunta al Transaction pooler (6543) de Supabase: con PgBouncer en modo
# transaction no se pueden reutilizar prepared statements, por eso se desactiva la caché.
engine = create_async_engine(
    settings.database_url,
    echo=False,
    pool_pre_ping=True,
    pool_size=settings.db_pool_size,
    max_overflow=settings.db_max_overflow,
    connect_args={"statement_cache_size": 0},
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Dependencia FastAPI: una sesión por request, con rollback automático."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def init_db() -> None:
    """Verifica conectividad. El esquema se gestiona con Prisma/SQL de Supabase."""
    import app.models  # noqa: F401  (registra todos los mappers)

    async with engine.begin() as conn:
        await conn.execute(text("SELECT 1"))
    logger.info("Conexión a PostgreSQL verificada")


async def close_db() -> None:
    await engine.dispose()
    logger.info("Pool de conexiones cerrado")
