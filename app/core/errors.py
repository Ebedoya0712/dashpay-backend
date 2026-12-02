from __future__ import annotations

from typing import Any


class AppError(Exception):
    """Error de dominio con traducción directa a respuesta HTTP."""

    status_code: int = 400
    code: str = "app_error"
    message: str = "Error de aplicación"

    def __init__(
        self,
        message: str | None = None,
        *,
        status_code: int | None = None,
        code: str | None = None,
        details: Any = None,
    ) -> None:
        self.message = message or self.message
        if status_code is not None:
            self.status_code = status_code
        if code is not None:
            self.code = code
        self.details = details
        super().__init__(self.message)


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"
    message = "Recurso no encontrado"


class UnauthorizedError(AppError):
    status_code = 401
    code = "unauthorized"
    message = "Credenciales inválidas o ausentes"


class ForbiddenError(AppError):
    status_code = 403
    code = "forbidden"
    message = "No tienes permisos para esta operación"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"
    message = "El recurso ya existe o está en un estado incompatible"


class OutOfStockError(AppError):
    status_code = 409
    code = "out_of_stock"
    message = "Inventario insuficiente para completar la operación"


class InvalidTicketError(AppError):
    status_code = 422
    code = "invalid_ticket"
    message = "El código QR presentado no es válido"
