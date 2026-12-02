from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Numeric, String, func, text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import PaymentMethod, SaleChannel, SaleStatus, db_enum


class Sale(Base):
    __tablename__ = "sales"

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    merchant_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("profiles.id", ondelete="SET NULL"), nullable=True
    )
    closure_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("cash_closures.id", ondelete="SET NULL"), nullable=True, index=True
    )
    channel: Mapped[SaleChannel] = mapped_column(db_enum(SaleChannel), nullable=False)
    payment_method: Mapped[PaymentMethod] = mapped_column(db_enum(PaymentMethod), nullable=False)
    bank_reference: Mapped[str | None] = mapped_column(String(80), nullable=True)
    subtotal_usd: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    total_usd: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    total_ves: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    bcv_rate_used: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    status: Mapped[SaleStatus] = mapped_column(
        db_enum(SaleStatus), nullable=False, default=SaleStatus.pending, server_default="pending", index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    merchant: Mapped[Merchant] = relationship("Merchant", back_populates="sales")
    owner: Mapped[Profile | None] = relationship("Profile", back_populates="owned_sales", foreign_keys=[owner_id])
    closure: Mapped[CashClosure | None] = relationship("CashClosure", back_populates="sales")
    items: Mapped[list[SaleItem]] = relationship("SaleItem", back_populates="sale", cascade="all, delete-orphan")
    ticket: Mapped[Ticket | None] = relationship("Ticket", back_populates="sale", uselist=False)

