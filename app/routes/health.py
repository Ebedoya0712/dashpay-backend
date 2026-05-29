"""Health check endpoint."""

from fastapi import APIRouter
from datetime import datetime, timezone

router = APIRouter(tags=["Health"])


@router.get("/health")
def health_check():
    """Verifica que la API esté operativa."""
    return {
        "status": "healthy",
        "service": "dashpay-backend",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
