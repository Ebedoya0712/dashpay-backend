from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import merchant_scope, require_owner
from app.core.errors import ConflictError, NotFoundError
from app.db.session import get_db
from app.models.cash_closure import CashClosure
from app.models.enums import SaleStatus, SettlementStatus
from app.models.profile import Profile
from app.models.sale import Sale
from app.schemas.closure import ClosureCloseIn, ClosureOpenIn, ClosureOut, SettlementUpdateIn
from app.schemas.common import Page
from app.services.bcv_service import round_money

router = APIRouter()


async def _closure_out(db: AsyncSession, closure: CashClosure) -> ClosureOut:
    count = await db.scalar(select(func.count()).select_from(Sale).where(Sale.closure_id == closure.id))
    return ClosureOut.model_validate(closure).model_copy(update={"sale_count": int(count or 0)})


async def _closure_or_404(db: AsyncSession, closure_id: uuid.UUID, merchant_id: uuid.UUID) -> CashClosure:
    closure = await db.scalar(
        select(CashClosure).where(CashClosure.id == closure_id, CashClosure.merchant_id == merchant_id)
    )
    if closure is None:
        raise NotFoundError("Cierre no encontrado")
    return closure


@router.post(
    "",
    response_model=ClosureOut,
    status_code=status.HTTP_201_CREATED,
    summary="Abrir turno/cierre de caja (solo un cierre abierto a la vez)",
)
async def open_closure(
    body: ClosureOpenIn,
    db: AsyncSession = Depends(get_db),
    owner: Profile = Depends(require_owner),
) -> ClosureOut:
    existing = await db.scalar(
        select(CashClosure.id).where(
            CashClosure.merchant_id == owner.merchant_id, CashClosure.closed_at.is_(None)
        )
    )
    if existing is not None:
        raise ConflictError("Ya existe un cierre abierto para este comercio")

    closure = CashClosure(
        merchant_id=owner.merchant_id,
        closed_by_id=owner.id,
        opened_at=body.opened_at or datetime.now(UTC),
        settlement_status=SettlementStatus.pending,
    )
    db.add(closure)
    await db.commit()
    await db.refresh(closure)
    return await _closure_out(db, closure)


@router.get("", response_model=Page[ClosureOut], summary="Historial de cierres")
async def list_closures(
    db: AsyncSession = Depends(get_db),
    merchant_id: uuid.UUID = Depends(merchant_scope),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
) -> Page[ClosureOut]:
    total = int(
        await db.scalar(
            select(func.count()).select_from(CashClosure).where(CashClosure.merchant_id == merchant_id)
        ) or 0
    )
    rows = await db.execute(
        select(CashClosure)
        .where(CashClosure.merchant_id == merchant_id)
        .order_by(CashClosure.opened_at.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    closures = [await _closure_out(db, closure) for closure in rows.scalars().all()]
    return Page[ClosureOut](
        items=closures,
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


@router.get("/{closure_id}", response_model=ClosureOut, summary="Detalle de cierre con conteo de ventas")
async def read_closure(
    closure_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    merchant_id: uuid.UUID = Depends(merchant_scope),
) -> ClosureOut:
    return await _closure_out(db, await _closure_or_404(db, closure_id, merchant_id))


@router.post(
    "/{closure_id}/close",
    response_model=ClosureOut,
    summary="Cerrar turno, agregar ventas pagadas y registrar referencia BDV",
)
async def close_closure(
    closure_id: uuid.UUID,
    body: ClosureCloseIn,
    db: AsyncSession = Depends(get_db),
    owner: Profile = Depends(require_owner),
) -> ClosureOut:
    closure = await _closure_or_404(db, closure_id, owner.merchant_id)
    if closure.closed_at is not None:
        raise ConflictError("Este cierre ya fue finalizado")

    totals = await db.execute(
        select(
            func.coalesce(func.sum(Sale.total_usd), 0),
            func.coalesce(func.sum(Sale.total_ves), 0),
        ).where(
            Sale.merchant_id == owner.merchant_id,
            Sale.status == SaleStatus.paid,
            Sale.closure_id.is_(None),
        )
    )
    total_usd, total_ves = totals.one()

    await db.execute(
        update(Sale)
        .where(
            Sale.merchant_id == owner.merchant_id,
            Sale.status == SaleStatus.paid,
            Sale.closure_id.is_(None),
        )
        .values(closure_id=closure.id)
    )

    closure.total_usd = round_money(total_usd)
    closure.total_ves = round_money(total_ves)
    closure.bdv_reference = body.bdv_reference
    closure.settlement_status = body.settlement_status
    closure.closed_by_id = owner.id
    closure.closed_at = datetime.now(UTC)

    await db.commit()
    await db.refresh(closure)
    return await _closure_out(db, closure)


@router.patch(
    "/{closure_id}/settlement",
    response_model=ClosureOut,
    summary="Conciliar depósito BDV / marcar discrepancia",
)
async def update_settlement(
    closure_id: uuid.UUID,
    body: SettlementUpdateIn,
    db: AsyncSession = Depends(get_db),
    owner: Profile = Depends(require_owner),
) -> ClosureOut:
    closure = await _closure_or_404(db, closure_id, owner.merchant_id)
    if closure.closed_at is None:
        raise ConflictError("Solo se puede conciliar un cierre ya finalizado")
    closure.settlement_status = body.settlement_status
    if body.bdv_reference:
        closure.bdv_reference = body.bdv_reference[:60]
    await db.commit()
    await db.refresh(closure)
    return await _closure_out(db, closure)
