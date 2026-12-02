from __future__ import annotations

import uuid
from collections.abc import Callable

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, ForbiddenError, UnauthorizedError
from app.core.security import decode_supabase_token
from app.db.session import get_db
from app.models.enums import Role
from app.models.profile import Profile

bearer_scheme = HTTPBearer(
    auto_error=False,
    scheme_name="SupabaseJWT",
    description="Access token JWT de Supabase Auth",
)


async def get_claims(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("Se requiere el header Authorization: Bearer <token>")
    return decode_supabase_token(credentials.credentials)


async def get_optional_claims(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict | None:
    """Para flujos públicos (autopago): sin token devuelve None; con token inválido falla."""
    if credentials is None:
        return None
    return decode_supabase_token(credentials.credentials)


def _claims_user_id(claims: dict) -> uuid.UUID:
    try:
        return uuid.UUID(str(claims["sub"]))
    except (ValueError, KeyError) as exc:
        raise UnauthorizedError("El JWT no contiene un UUID de usuario válido") from exc


async def get_current_profile(
    db: AsyncSession = Depends(get_db),
    claims: dict = Depends(get_claims),
) -> Profile:
    profile = await db.get(Profile, _claims_user_id(claims))
    if profile is None or not profile.is_active:
        raise ForbiddenError("No existe un perfil DashPay activo para este usuario")
    return profile


async def get_optional_profile(
    db: AsyncSession = Depends(get_db),
    claims: dict | None = Depends(get_optional_claims),
) -> Profile | None:
    if claims is None:
        return None
    profile = await db.get(Profile, _claims_user_id(claims))
    if profile is None or not profile.is_active:
        return None
    return profile


def require_roles(*roles: Role) -> Callable[..., object]:
    """Fábrica de dependencias de autorización por rol."""

    async def _guard(profile: Profile = Depends(get_current_profile)) -> Profile:
        if profile.role not in roles:
            expected = ", ".join(role.value for role in roles)
            raise ForbiddenError(f"Rol insuficiente: se requiere {expected}")
        return profile

    return _guard


require_owner = require_roles(Role.owner)
require_staff = require_roles(Role.owner, Role.guard)


async def merchant_scope(profile: Profile = Depends(require_staff)) -> uuid.UUID:
    if profile.merchant_id is None:
        raise ForbiddenError("Este usuario no pertenece a un comercio")
    return profile.merchant_id


def resolve_merchant_id(
    profile: Profile | None, requested: uuid.UUID | None
) -> uuid.UUID:
    """El comercio siempre lo impone la sesión del staff; clientes y anónimos lo envían en el body."""
    if profile is not None and profile.merchant_id is not None:
        return profile.merchant_id
    if requested is None:
        raise AppError(
            "merchant_id es obligatorio cuando la petición no está autenticada", status_code=400
        )
    return requested


__all__ = [
    "bearer_scheme",
    "get_claims",
    "get_optional_claims",
    "get_current_profile",
    "get_optional_profile",
    "merchant_scope",
    "require_owner",
    "require_staff",
    "resolve_merchant_id",
]
