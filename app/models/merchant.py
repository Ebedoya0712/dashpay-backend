from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import CHAR, Boolean, CheckConstraint, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


class Merchant(TimestampMixin, Base):
    __tablename__ = "merchants"
    __table_args__ = (
        CheckConstraint(
            "bdv_account_number ~ '^[0-9]{20}$'", name="ck_merchants_bdv_account_number"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    business_name: Mapped[str] = mapped_column(String(150), nullable=False)
    rif: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    bdv_account_number: Mapped[str] = mapped_column(CHAR(20), nullable=False)
    settings: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))

    profiles: Mapped[list[Profile]] = relationship("Profile", back_populates="merchant", cascade="all, delete-orphan")
    products: Mapped[list[Product]] = relationship("Product", back_populates="merchant", cascade="all, delete-orphan")
    cash_closures: Mapped[list[CashClosure]] = relationship(
        "CashClosure", back_populates="merchant", cascade="all, delete-orphan"
    )
    sales: Mapped[list[Sale]] = relationship("Sale", back_populates="merchant", cascade="all, delete-orphan")
    tickets: Mapped[list[Ticket]] = relationship("Ticket", back_populates="merchant", cascade="all, delete-orphan")
    security_scan_logs: Mapped[list[SecurityScanLog]] = relationship(
        "SecurityScanLog", back_populates="merchant", cascade="all, delete-orphan"
    )

