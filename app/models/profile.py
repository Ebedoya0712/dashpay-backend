from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, func, text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import Role, db_enum


class Profile(Base):
    __tablename__ = "profiles"

    # FK física a auth.users(id) definida en la migración de Supabase.
    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True)
    merchant_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=True, index=True
    )
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    document: Mapped[str | None] = mapped_column(String(30), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    role: Mapped[Role] = mapped_column(db_enum(Role), nullable=False)
    pin_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    assigned_gate: Mapped[str | None] = mapped_column(String(50), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    merchant: Mapped[Merchant | None] = relationship("Merchant", back_populates="profiles")
    owned_sales: Mapped[list[Sale]] = relationship("Sale", back_populates="owner", foreign_keys="Sale.owner_id")
    closed_closures: Mapped[list[CashClosure]] = relationship(
        "CashClosure", back_populates="closed_by", foreign_keys="CashClosure.closed_by_id"
    )
    redeemed_tickets: Mapped[list[Ticket]] = relationship(
        "Ticket", back_populates="redeemed_by_guard", foreign_keys="Ticket.redeemed_by_guard_id"
    )
    scan_logs: Mapped[list[SecurityScanLog]] = relationship(
        "SecurityScanLog", back_populates="guard", foreign_keys="SecurityScanLog.guard_id"
    )
