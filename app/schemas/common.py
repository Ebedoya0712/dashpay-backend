"""Schemas de respuesta compartidos."""

from pydantic import BaseModel


class ApiResponse(BaseModel):
    """Respuesta genérica de la API."""
    success: bool
    message: str
    data: dict | list | None = None


class ErrorResponse(BaseModel):
    """Respuesta de error estándar."""
    success: bool = False
    error: str
    detail: str | None = None
