from __future__ import annotations

import math
import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import merchant_scope, require_staff
from app.db.session import get_db
from app.models.enums import FulfillmentStatus
from app.models.profile import Profile
from app.models.ticket import Ticket
from app.schemas.common import Page
from app.schemas.ticket import FulfillmentUpdateIn, TicketOut, TicketScanIn, TicketScanOut
from app.services.qr_security_service import QrSecurityService

router = APIRouter()


@router.post("/scan", response_model=TicketScanOut, summary="Validar QR en salida y redimir de forma atómica")
async def scan_ticket(
    body: TicketScanIn,
    db: AsyncSession = Depends(get_db),
    guard: Profile = Depends(require_staff),
) -> TicketScanOut:
    service = QrSecurityService(db)
    return await service.validate_and_redeem(
        raw_input=body.raw_input,
        guard_id=guard.id,
        merchant_id=guard.merchant_id,
    )


@router.get("", response_model=Page[TicketOut], summary="Listar tickets del comercio")
async def list_tickets(
    db: AsyncSession = Depends(get_db),
    merchant_id: uuid.UUID = Depends(merchant_scope),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
) -> Page[TicketOut]:
    total = int(
        await db.scalar(select(func.count()).select_from(Ticket).where(Ticket.merchant_id == merchant_id)) or 0
    )
    rows = await db.execute(
        select(Ticket)
        .where(Ticket.merchant_id == merchant_id)
        .order_by(Ticket.created_at.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    return Page[TicketOut](
        items=[TicketOut.model_validate(ticket) for ticket in rows.scalars().all()],
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


@router.get("/by-code/{ticket_code}", response_model=TicketOut, summary="Consultar ticket por #DP-XXXX")
async def get_ticket_by_code(
    ticket_code: str,
    db: AsyncSession = Depends(get_db),
    merchant_id: uuid.UUID = Depends(merchant_scope),
) -> Ticket:
    return await QrSecurityService(db).get_ticket(merchant_id=merchant_id, code=ticket_code)


@router.get("/{ticket_id}", response_model=TicketOut, summary="Detalle de ticket")
async def get_ticket(
    ticket_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    merchant_id: uuid.UUID = Depends(merchant_scope),
) -> Ticket:
    return await QrSecurityService(db).get_ticket(merchant_id=merchant_id, ticket_id=ticket_id)


@router.patch("/{ticket_id}/fulfillment", response_model=TicketOut, summary="Actualizar estado de preparación/recogida")
async def update_fulfillment(
    ticket_id: uuid.UUID,
    body: FulfillmentUpdateIn,
    db: AsyncSession = Depends(get_db),
    merchant_id: uuid.UUID = Depends(merchant_scope),
) -> Ticket:
    service = QrSecurityService(db)
    ticket = await service.get_ticket(merchant_id=merchant_id, ticket_id=ticket_id)
    if body.status == FulfillmentStatus.delivered and ticket.status.value == "active":
        from app.core.errors import ConflictError

        raise ConflictError("Un ticket activo no puede marcarse como entregado; debe escanearse en salida")
    return await service.update_fulfillment(ticket=ticket, status=body.status)
