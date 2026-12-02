from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class MerchantBase(BaseModel):
    business_name: str = Field(min_length=2, max_length=150)
    rif: str = Field(min_length=4, max_length=20)
    address: str | None = Field(default=None, max_length=500)
    bdv_account_number: str = Field(default="00000000000000000000", pattern=r"^\d{20}$")
    settings: dict[str, Any] = Field(default_factory=dict)
    is_active: bool = True


class MerchantCreate(BaseModel):
    business_name: str = Field(min_length=2, max_length=150)
    rif: str = Field(min_length=4, max_length=20)
    address: str | None = Field(default=None, max_length=500)
    commerce_type: str | None = Field(default=None, max_length=50)
    representative_name: str | None = Field(default=None, max_length=120)
    business_phone: str | None = Field(default=None, max_length=30)
    corporate_email: str | None = Field(default=None, max_length=255)
    bank_name: str | None = Field(default=None, max_length=80)
    payout_id: str | None = Field(default=None, max_length=30)
    payout_phone: str | None = Field(default=None, max_length=30)
    bdv_account_number: str | None = Field(default=None, max_length=20)
    settings: dict[str, Any] = Field(default_factory=dict)

    @field_validator("bdv_account_number")
    @classmethod
    def normalize_bdv(cls, value: str | None) -> str:
        digits = "".join(ch for ch in (value or "") if ch.isdigit())
        return digits.zfill(20)[-20:] if digits else "00000000000000000000"


class MerchantUpdate(BaseModel):
    business_name: str | None = Field(default=None, min_length=2, max_length=150)
    address: str | None = Field(default=None, max_length=500)
    bdv_account_number: str | None = Field(default=None, pattern=r"^\d{20}$")
    settings: dict[str, Any] | None = None
    is_active: bool | None = None


class MerchantOut(MerchantBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
    updated_at: datetime
