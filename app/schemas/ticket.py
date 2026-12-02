from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import FulfillmentStatus, FulfillmentType, ScanResult, TicketStatus


class QRPayload(BaseModel):
    """Contenido del QR: compacto y autocontenido para validación offline del guardia."""

    t: str = "DP"
    c: str = Field(description="ticket_code, ej. #DP-8492")
    s: str = Field(description="Firma HMAC-SHA256 en base64url")
    m: uuid.UUID = Field(description="merchant_id")
    i: uuid.UUID = Field(description="sale_id")


class QRCodeOut(BaseModel):
    ticket_code: str
    qr_signature: str
    payload: str = Field(description="Texto exacto a renderizar como QR")
    merchant_id: uuid.UUID
    sale_id: uuid.UUID


class TicketOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    sale_id: uuid.UUID
    merchant_id: uuid.UUID
    ticket_code: str
    qr_signature: str
    status: TicketStatus
    fulfillment_type: FulfillmentType
    fulfillment_status: FulfillmentStatus
    redeemed_at: datetime | None
    redeemed_by_guard_id: uuid.UUID | None
    created_at: datetime


class TicketScanIn(BaseModel):
    raw_input: str = Field(min_length=3, max_length=4096, description="Contenido leído del QR")


class TicketScanOut(BaseModel):
    scan_id: uuid.UUID
    result: ScanResult
    valid: bool
    ticket_code: str | None
    sale_id: uuid.UUID | None
    message: str
    redeemed_at: datetime | None = None


class FulfillmentUpdateIn(BaseModel):
    status: FulfillmentStatus
