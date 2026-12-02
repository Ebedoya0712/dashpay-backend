from __future__ import annotations

import uuid
from datetime import UTC, datetime

import httpx
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import _claims_user_id, get_claims, require_owner
from app.core.config import settings
from app.core.errors import AppError, ConflictError, ForbiddenError, NotFoundError
from app.core.security import decode_supabase_token, hash_pin, service_role_token
from app.db.session import get_db
from app.models.enums import Role
from app.models.profile import Profile
from app.schemas.auth import (
    CurrentUserOut,
    PinHashIn,
    PinHashOut,
    SignUpIn,
    SignUpOut,
    TokenClaimsOut,
    TokenVerifyIn,
)

router = APIRouter()


_DUPLICATE_MESSAGE = (
    "Estos datos junto con este usuario ya se encuentra registrado en nuestro sistema."
)


def _supabase_message(response: httpx.Response) -> str:
    try:
        data = response.json()
        if isinstance(data, dict):
            for key in ("msg", "message", "error_description", "error"):
                value = data.get(key)
                if isinstance(value, str) and value:
                    return value
    except ValueError:
        pass
    return response.text or "Error de Supabase Auth"


@router.post(
    "/signup",
    response_model=SignUpOut,
    summary="Registro temporal sin correo de confirmación",
)
async def signup(body: SignUpIn, db: AsyncSession = Depends(get_db)) -> SignUpOut:
    """Crea el usuario ya confirmado y devuelve sesión.

    Esto evita el límite de envío de correos de Supabase mientras el proyecto
    está en development. En production se desactiva y se usa el flujo normal.
    """
    if settings.environment == "production":
        raise ForbiddenError("El registro administrativo está deshabilitado en producción")
    if not settings.supabase_url or not settings.supabase_anon_key:
        raise AppError(
            "Supabase no está configurado para el registro",
            status_code=503,
            code="supabase_not_configured",
        )

    email = body.email.strip().lower()
    metadata: dict[str, str] = {
        "full_name": body.full_name.strip(),
        "role": body.role,
    }
    for key, value in (
        ("document", body.document),
        ("phone", body.phone),
        ("business_name", body.business_name),
    ):
        if value and value.strip():
            metadata[key] = value.strip()

    # Cédula/documento es identificador único de persona. No bloqueamos por nombre
    # porque dos personas distintas pueden llamarse igual; la cédula sí distingue.
    document = metadata.get("document")
    if document:
        normalized_doc = document.upper().replace("-", "").replace(" ", "")
        metadata["document"] = normalized_doc
        existing_doc = await db.scalar(
            select(Profile.id).where(
                func.replace(func.upper(func.coalesce(Profile.document, "")), "-", "")
                == normalized_doc
            )
        )
        if existing_doc is not None:
            raise ConflictError(_DUPLICATE_MESSAGE)

    srv_key = settings.supabase_service_role_key or service_role_token()
    admin_headers = {
        "apikey": settings.supabase_service_role_key or settings.supabase_anon_key,
        "Authorization": f"Bearer {srv_key}",
        "Content-Type": "application/json",
    }
    anon_headers = {
        "apikey": settings.supabase_anon_key,
        "Content-Type": "application/json",
    }
    base_url = settings.supabase_url.rstrip("/")

    async with httpx.AsyncClient(timeout=15.0) as client:
        created = await client.post(
            f"{base_url}/auth/v1/admin/users",
            headers=admin_headers,
            json={
                "email": email,
                "password": body.password,
                "email_confirm": True,
                "user_metadata": metadata,
            },
        )
        if created.status_code >= 400:
            message = _supabase_message(created)
            lowered = message.lower()
            if (
                "already" in lowered
                or "registered" in lowered
                or "exists" in lowered
                or created.status_code == 409
            ):
                raise ConflictError(_DUPLICATE_MESSAGE)
            raise AppError(
                message,
                status_code=created.status_code,
                code="supabase_signup_failed",
            )

        user = created.json()
        session_response = await client.post(
            f"{base_url}/auth/v1/token?grant_type=password",
            headers=anon_headers,
            json={"email": email, "password": body.password},
        )
        if session_response.status_code >= 400:
            raise AppError(
                _supabase_message(session_response),
                status_code=session_response.status_code,
                code="supabase_session_failed",
            )

    session = session_response.json()
    user_id = uuid.UUID(str(user["id"]))
    if body.role == "customer" and await db.get(Profile, user_id) is None:
        db.add(
            Profile(
                id=user_id,
                merchant_id=None,
                full_name=metadata["full_name"][:120],
                email=email,
                document=metadata.get("document"),
                phone=metadata.get("phone"),
                role=Role.customer,
                is_active=True,
            )
        )
        await db.commit()

    return SignUpOut(
        access_token=session["access_token"],
        refresh_token=session["refresh_token"],
        token_type=session.get("token_type", "bearer"),
        expires_in=session.get("expires_in"),
        user_id=user_id,
        email=user.get("email"),
        role=metadata["role"],
        full_name=metadata["full_name"],
    )


@router.post("/verify", response_model=TokenClaimsOut, summary="Validar un JWT de Supabase")
async def verify_token(body: TokenVerifyIn) -> TokenClaimsOut:
    claims = decode_supabase_token(body.token)
    raw_exp = claims.get("exp")
    audience = claims.get("aud")
    return TokenClaimsOut(
        user_id=uuid.UUID(str(claims["sub"])),
        email=claims.get("email"),
        token_role=claims.get("role"),
        expires_at=datetime.fromtimestamp(int(raw_exp), tz=UTC) if raw_exp else None,
        audience=",".join(audience) if isinstance(audience, list) else audience,
    )


@router.get("/me", response_model=CurrentUserOut, summary="Perfil DashPay del usuario autenticado")
async def read_me(
    claims: dict = Depends(get_claims),
    db: AsyncSession = Depends(get_db),
) -> Profile:
    profile = await db.get(Profile, _claims_user_id(claims))
    if profile is None:
        raise NotFoundError(
            "No existe un perfil DashPay para este usuario",
            code="profile_not_found",
        )
    if not profile.is_active:
        raise ForbiddenError("Tu perfil DashPay está desactivado", code="profile_inactive")
    return profile


@router.post("/pin/hash", response_model=PinHashOut, summary="Generar hash de PIN para staff")
async def create_pin_hash(
    body: PinHashIn,
    _owner: Profile = Depends(require_owner),
    _db: AsyncSession = Depends(get_db),
) -> PinHashOut:
    return PinHashOut(pin_hash=hash_pin(body.pin))


@router.get("/claims", response_model=TokenClaimsOut, summary="Claims del token enviado")
async def read_claims(claims: dict = Depends(get_claims)) -> TokenClaimsOut:
    raw_exp = claims.get("exp")
    audience = claims.get("aud")
    return TokenClaimsOut(
        user_id=uuid.UUID(str(claims["sub"])),
        email=claims.get("email"),
        token_role=claims.get("role"),
        expires_at=datetime.fromtimestamp(int(raw_exp), tz=UTC) if raw_exp else None,
        audience=",".join(audience) if isinstance(audience, list) else audience,
    )
