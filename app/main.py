from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from app import __version__
from app.api.v1.router import api_router
from app.core.config import settings
from app.core.errors import AppError
from app.db.session import close_db, init_db

logging.basicConfig(
    level=logging.INFO if settings.environment == "production" else logging.DEBUG,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        await init_db()
    except Exception as exc:  # La app arranca igual para poder diagnosticar /health.
        logger.error("No se pudo conectar a PostgreSQL durante el arranque: %s", exc)
    yield
    await close_db()


app = FastAPI(
    title="DashPay API",
    description=(
        "Backend Scan & Go: autopago con QR firmado HMAC-SHA256, tasa BCV/VES "
        "y cierres BDV."
    ),
    version=__version__,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_origin_regex=(
        r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$"
        if settings.environment != "production"
        else None
    ),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Requested-With"],
)


@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    body: dict[str, object] = {
        "error": exc.code,
        "message": exc.message,
        "path": request.url.path,
    }
    if exc.details is not None:
        body["details"] = exc.details
    return JSONResponse(status_code=exc.status_code, content=body)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "error": "validation_error",
            "message": "La petición no cumple el esquema esperado",
            "path": request.url.path,
            "details": exc.errors(),
        },
    )


@app.exception_handler(IntegrityError)
async def integrity_error_handler(request: Request, exc: IntegrityError) -> JSONResponse:
    logger.warning("Violación de integridad en %s: %s", request.url.path, exc)
    return JSONResponse(
        status_code=409,
        content={
            "error": "conflict",
            "message": "El registro viola una restricción de base de datos (duplicado o FK)",
            "path": request.url.path,
        },
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Error no controlado en %s", request.url.path, exc_info=exc)
    return JSONResponse(
        status_code=500,
        content={
            "error": "internal_server_error",
            "message": "Error interno del servidor",
            "path": request.url.path,
        },
    )


@app.get("/health", tags=["Operaciones"])
async def healthcheck() -> dict[str, object]:
    return {
        "status": "ok",
        "service": "dashpay-backend",
        "version": __version__,
        "environment": settings.environment,
        "time": datetime.now(UTC).isoformat(),
    }


@app.get("/", tags=["Operaciones"])
async def root() -> dict[str, str]:
    return {"message": "DashPay API", "docs": "/docs", "api": "/api/v1"}


app.include_router(api_router)
