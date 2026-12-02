from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import SettlementStatus


class ClosureOpenIn(BaseModel):
    opened_at: datetime | None = Field(
        default=None, description="Por defecto now(); útil para cuadrar turnos manualmente"
    )


class ClosureOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    merchant_id: uuid.UUID
    closed_by_id: uuid.UUID | None
    total_usd: Decimal
    total_ves: Decimal
    bdv_reference: str | None
    settlement_status: SettlementStatus
    opened_at: datetime
    closed_at: datetime | None
    sale_count: int = 0


class ClosureCloseIn(BaseModel):
    bdv_reference: str = Field(min_length=4, max_length=60, description="Número de referencia del depósito BDV")
    settlement_status: SettlementStatus = SettlementStatus.pending


class SettlementUpdateIn(BaseModel):
    settlement_status: SettlementStatus
    bdv_reference: str | None = Field(default=None, max_length=60)
