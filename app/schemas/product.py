from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, computed_field


class ProductBase(BaseModel):
    name: str = Field(min_length=1, max_length=180)
    sku: str = Field(min_length=1, max_length=80)
    barcode: str | None = Field(default=None, max_length=64)
    category: str | None = Field(default=None, max_length=80)
    price_usd: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    stock_quantity: int = Field(default=0, ge=0)
    min_stock_alert: int = Field(default=5, ge=0)
    requires_prescription: bool = False
    is_active: bool = True


class ProductCreate(ProductBase):
    pass


class ProductUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=180)
    barcode: str | None = Field(default=None, max_length=64)
    category: str | None = Field(default=None, max_length=80)
    price_usd: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    min_stock_alert: int | None = Field(default=None, ge=0)
    requires_prescription: bool | None = None
    is_active: bool | None = None


class ProductStockUpdate(BaseModel):
    mode: str = Field(default="delta", pattern=r"^(delta|set)$")
    quantity: int = Field(description="Cantidad positiva; en modo delta admite valores negativos")


class ProductOut(ProductBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    merchant_id: uuid.UUID
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def low_stock(self) -> bool:
        return self.stock_quantity <= self.min_stock_alert
