from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import PaymentMethod, SaleChannel, SaleStatus
from app.schemas.ticket import QRCodeOut, TicketOut


class SaleItemIn(BaseModel):
    product_id: uuid.UUID
    quantity: int = Field(ge=1, le=999)


class CheckoutRequest(BaseModel):
    merchant_id: uuid.UUID | None = Field(
        default=None, description="Obligatorio cuando el checkout es anónimo (autopago del cliente)"
    )
    items: list[SaleItemIn] = Field(min_length=1, max_length=100)
    payment_method: PaymentMethod
    bank_reference: str | None = Field(default=None, max_length=80)
    channel: SaleChannel = SaleChannel.self_checkout_qr


class SaleItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    product_name_snapshot: str
    quantity: int
    unit_price_usd: Decimal
    subtotal_usd: Decimal


class SaleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    merchant_id: uuid.UUID
    owner_id: uuid.UUID | None
    closure_id: uuid.UUID | None
    channel: SaleChannel
    payment_method: PaymentMethod
    bank_reference: str | None
    subtotal_usd: Decimal
    total_usd: Decimal
    total_ves: Decimal
    bcv_rate_used: Decimal
    status: SaleStatus
    created_at: datetime
    items: list[SaleItemOut] = Field(default_factory=list)


class CheckoutResult(BaseModel):
    """Respuesta atómica del checkout: venta, ítems, ticket y payload del QR."""

    sale: SaleOut
    ticket: TicketOut
    qr: QRCodeOut


class SalePayIn(BaseModel):
    bank_reference: str | None = Field(default=None, max_length=80)
    closure_id: uuid.UUID | None = None


class SaleCancelIn(BaseModel):
    reason: str | None = Field(default=None, max_length=200)
