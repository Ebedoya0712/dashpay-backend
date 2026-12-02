from __future__ import annotations

import math
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.v1.deps import (
    get_optional_profile,
    merchant_scope,
    require_owner,
    require_staff,
    resolve_merchant_id,
)
from app.core.errors import NotFoundError
from app.db.session import get_db
from app.models.enums import SaleStatus
from app.models.profile import Profile
from app.models.sale import Sale
from app.schemas.common import Page
from app.schemas.sale import (
    CheckoutRequest,
    CheckoutResult,
    SaleCancelIn,
    SaleOut,
    SalePayIn,
)
from app.services.checkout_service import CheckoutService

router = APIRouter()


async def _sale_or_404(db: AsyncSession, sale_id: uuid.UUID, merchant_id: uuid.UUID) -> Sale:
    sale = await db.scalar(
        select(Sale)
        .where(Sale.id == sale_id, Sale.merchant_id == merchant_id)
        .options(selectinload(Sale.items))
    )
    if sale is None:
        raise NotFoundError("Venta no encontrada")
    return sale


@router.post(
    "/checkout",
    response_model=CheckoutResult,
    status_code=status.HTTP_201_CREATED,
    summary="Checkout Scan & Go: descuenta stock y emite ticket QR",
)
async def checkout(
    body: CheckoutRequest,
    db: AsyncSession = Depends(get_db),
    profile: Profile | None = Depends(get_optional_profile),
) -> CheckoutResult:
    merchant_id = resolve_merchant_id(profile, body.merchant_id)
    service = CheckoutService(db)
    return await service.checkout(
        merchant_id=merchant_id,
        owner_id=profile.id if profile is not None else None,
        items=body.items,
        payment_method=body.payment_method,
        bank_reference=body.bank_reference,
        channel=body.channel,
    )


@router.get("", response_model=Page[SaleOut], summary="Listar ventas del comercio")
async def list_sales(
    db: AsyncSession = Depends(get_db),
    merchant_id: uuid.UUID = Depends(merchant_scope),
    status_filter: SaleStatus | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
) -> Page[SaleOut]:
    conditions = [Sale.merchant_id == merchant_id]
    if status_filter is not None:
        conditions.append(Sale.status == status_filter)

    total = int(await db.scalar(select(func.count()).select_from(Sale).where(*conditions)) or 0)
    rows = await db.execute(
        select(Sale)
        .where(*conditions)
        .options(selectinload(Sale.items))
        .order_by(Sale.created_at.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    return Page[SaleOut](
        items=[SaleOut.model_validate(sale) for sale in rows.scalars().all()],
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


@router.get("/{sale_id}", response_model=SaleOut, summary="Detalle de una venta con sus ítems")
async def read_sale(
    sale_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    merchant_id: uuid.UUID = Depends(merchant_scope),
) -> Sale:
    return await _sale_or_404(db, sale_id, merchant_id)


@router.post(
    "/{sale_id}/pay",
    response_model=SaleOut,
    summary="Confirmar pago (Pago Móvil, transferencia, efectivo o USDT)",
)
async def pay_sale(
    sale_id: uuid.UUID,
    body: SalePayIn,
    db: AsyncSession = Depends(get_db),
    profile: Profile = Depends(require_staff),
) -> SaleOut:
    service = CheckoutService(db)
    return await service.mark_paid(
        sale_id=sale_id,
        merchant_id=profile.merchant_id,
        bank_reference=body.bank_reference,
        closure_id=body.closure_id,
    )


@router.post("/{sale_id}/cancel", response_model=SaleOut, summary="Cancelar venta y reponer inventario (owner)")
async def cancel_sale(
    sale_id: uuid.UUID,
    body: SaleCancelIn,
    db: AsyncSession = Depends(get_db),
    profile: Profile = Depends(require_owner),
) -> SaleOut:
    _ = body.reason  # Se acepta para auditoría del cliente; la reposición la hace el servicio.
    service = CheckoutService(db)
    return await service.cancel(sale_id=sale_id, merchant_id=profile.merchant_id)
