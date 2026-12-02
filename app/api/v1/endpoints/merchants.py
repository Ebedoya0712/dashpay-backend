from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_claims, require_owner, require_staff
from app.core.errors import ConflictError, NotFoundError
from app.db.session import get_db
from app.models.enums import Role, SaleStatus
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.profile import Profile
from app.models.sale import Sale
from app.schemas.auth import CurrentUserOut
from app.schemas.merchant import MerchantCreate, MerchantOut, MerchantUpdate
from app.services.bcv_service import bcv_service, round_money, to_ves

router = APIRouter()


async def _merchant_or_404(db: AsyncSession, merchant_id: uuid.UUID) -> Merchant:
    merchant = await db.get(Merchant, merchant_id)
    if merchant is None:
        raise NotFoundError("Comercio no encontrado")
    return merchant


@router.post(
    "",
    response_model=MerchantOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear comercio y perfil owner",
)
async def create_merchant(
    body: MerchantCreate,
    db: AsyncSession = Depends(get_db),
    claims: dict = Depends(get_claims),
) -> Merchant:
    """Bootstrap: un usuario Supabase sin perfil crea su comercio y queda como owner."""
    user_id = uuid.UUID(str(claims["sub"]))
    existing_profile = await db.get(Profile, user_id)
    if existing_profile is not None and existing_profile.merchant_id is not None:
        raise ConflictError("Este usuario ya pertenece a un comercio")

    rif = body.rif.strip().upper()
    if await db.scalar(select(Merchant.id).where(Merchant.rif == rif)) is not None:
        raise ConflictError("Ya existe un comercio registrado con ese RIF")

    settings = dict(body.settings or {})
    settings.update(
        {
            k: v
            for k, v in {
                "commerce_type": body.commerce_type,
                "representative_name": body.representative_name,
                "business_phone": body.business_phone,
                "corporate_email": body.corporate_email,
                "bank_name": body.bank_name,
                "payout_id": body.payout_id,
                "payout_phone": body.payout_phone,
            }.items()
            if v not in (None, "")
        }
    )

    merchant = Merchant(
        business_name=body.business_name.strip(),
        rif=rif,
        address=body.address,
        bdv_account_number=body.bdv_account_number or "00000000000000000000",
        settings=settings,
        is_active=True,
    )
    db.add(merchant)
    await db.flush()

    metadata = claims.get("user_metadata") or {}
    full_name = (
        body.representative_name
        or metadata.get("full_name")
        or metadata.get("name")
        or "Owner DashPay"
    )
    if existing_profile is None:
        db.add(
            Profile(
                id=user_id,
                merchant_id=merchant.id,
                full_name=str(full_name)[:120],
                email=body.corporate_email or claims.get("email"),
                phone=body.business_phone,
                role=Role.owner,
                is_active=True,
            )
        )
    else:
        existing_profile.merchant_id = merchant.id
        existing_profile.full_name = str(full_name)[:120]
        existing_profile.email = body.corporate_email or existing_profile.email
        existing_profile.phone = body.business_phone or existing_profile.phone
        existing_profile.role = Role.owner
    await db.commit()
    await db.refresh(merchant)
    return merchant


@router.get("/me", response_model=MerchantOut, summary="Datos del comercio de la sesión")
async def read_my_merchant(
    db: AsyncSession = Depends(get_db),
    profile: Profile = Depends(require_staff),
) -> Merchant:
    return await _merchant_or_404(db, profile.merchant_id)


@router.patch("/me", response_model=MerchantOut, summary="Actualizar configuración del comercio (owner)")
async def update_my_merchant(
    body: MerchantUpdate,
    db: AsyncSession = Depends(get_db),
    profile: Profile = Depends(require_owner),
) -> Merchant:
    merchant = await _merchant_or_404(db, profile.merchant_id)
    for field, value in body.model_dump(exclude_unset=True).items():
        if field == "settings" and isinstance(value, dict):
            merged = dict(merchant.settings or {})
            merged.update(value)
            merchant.settings = merged
        else:
            setattr(merchant, field, value)
    await db.commit()
    await db.refresh(merchant)
    return merchant


@router.get("/me/dashboard", summary="Resumen diario del comercio")
async def read_my_dashboard(
    db: AsyncSession = Depends(get_db),
    profile: Profile = Depends(require_staff),
) -> dict[str, object]:
    start_of_day = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    sales_row = await db.execute(
        select(
            func.coalesce(func.sum(Sale.total_usd), 0),
            func.coalesce(func.sum(Sale.total_ves), 0),
            func.count(Sale.id),
        ).where(
            Sale.merchant_id == profile.merchant_id,
            Sale.status == SaleStatus.paid,
            Sale.created_at >= start_of_day,
        )
    )
    usd_sum, ves_sum, ticket_count = sales_row.one()
    rate, _ = await bcv_service.get_rate()
    low_stock_count = int(
        await db.scalar(
            select(func.count())
            .select_from(Product)
            .where(
                Product.merchant_id == profile.merchant_id,
                Product.is_active.is_(True),
                Product.stock_quantity <= Product.min_stock_alert,
            )
        )
        or 0
    )
    today_usd = round_money(usd_sum)
    today_ves = round_money(ves_sum) if ves_sum else to_ves(today_usd, rate)
    return {
        "today_sales_usd": float(today_usd),
        "today_sales_ves": float(today_ves),
        "bcv_rate": float(rate),
        "ticket_count": int(ticket_count or 0),
        "low_stock_count": low_stock_count,
    }


@router.get("/me/staff", response_model=list[CurrentUserOut], summary="Listar equipo de mi comercio")
async def list_my_staff(
    db: AsyncSession = Depends(get_db),
    profile: Profile = Depends(require_owner),
) -> list[Profile]:
    result = await db.execute(
        select(Profile).where(Profile.merchant_id == profile.merchant_id).order_by(Profile.created_at)
    )
    return list(result.scalars().all())


@router.get("/{merchant_id}/staff", response_model=list[CurrentUserOut], summary="Listar equipo del comercio")
async def list_staff(
    merchant_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    profile: Profile = Depends(require_owner),
) -> list[Profile]:
    if profile.merchant_id != merchant_id:
        raise ConflictError("Solo puedes consultar el equipo de tu propio comercio")
    result = await db.execute(
        select(Profile).where(Profile.merchant_id == merchant_id).order_by(Profile.created_at)
    )
    return list(result.scalars().all())


@router.get("/{merchant_id}", response_model=MerchantOut, summary="Detalle de un comercio")
async def read_merchant(
    merchant_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    profile: Profile = Depends(require_staff),
) -> Merchant:
    if profile.merchant_id != merchant_id:
        raise ConflictError("Este comercio no corresponde a tu sesión")
    return await _merchant_or_404(db, merchant_id)
