"""
DashPay Backend — Entry Point

API REST con FastAPI para el MVP de Retail Tech.
Gestiona transacciones, pagos simulados con Bancaribe,
y verificación de QR de salida firmados con JWT.

Ejecutar:
    uvicorn main:app --reload --port 8000
"""

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.routes.health import router as health_router
from app.routes.products import router as products_router
from app.routes.payments import router as payments_router
from app.routes.dashboards import router as dashboards_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup/shutdown events."""
    settings = get_settings()
    print(f"🚀 DashPay Backend iniciando en modo '{settings.app_env}'")
    print(f"📡 Supabase URL: {settings.supabase_url}")
    print(f"🔒 QR Token expira en: {settings.qr_expiration_minutes} minutos")
    yield
    print("👋 DashPay Backend cerrando...")


app = FastAPI(
    title="DashPay API",
    description=(
        "Backend del MVP de Retail Tech para Shark Bank. "
        "Gestiona checkout, pagos con Bancaribe y verificación de QR de salida."
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# ── CORS ─────────────────────────────────────────────
settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routers ──────────────────────────────────────────
app.include_router(health_router)
app.include_router(products_router)
app.include_router(payments_router)
app.include_router(dashboards_router)


@app.get("/", tags=["Root"])
def root():
    """Endpoint raíz con información de la API."""
    return {
        "name": "DashPay API",
        "version": "1.0.0",
        "description": "Retail Tech MVP — Shark Bank",
        "docs": "/docs",
        "health": "/health",
    }
