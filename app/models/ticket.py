from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, func, text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import FulfillmentStatus, FulfillmentType, TicketStatus, db_enum


class Ticket(Base):
    __tablename__ = "tickets"

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    sale_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("sales.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    merchant_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ticket_code: Mapped[str] = mapped_column(String(16), nullable=False, unique=True)
    qr_signature: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[TicketStatus] = mapped_column(
        db_enum(TicketStatus), nullable=False, default=TicketStatus.active, server_default="active", index=True
    )
    fulfillment_type: Mapped[FulfillmentType] = mapped_column(
        db_enum(FulfillmentType),
        nullable=False,
        default=FulfillmentType.self_scan,
        server_default="self_scan",
    )
    fulfillment_status: Mapped[FulfillmentStatus] = mapped_column(
        db_enum(FulfillmentStatus),
        nullable=False,
        default=FulfillmentStatus.not_required,
        server_default="not_required",
    )
    redeemed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    redeemed_by_guard_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("profiles.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    sale: Mapped[Sale] = relationship("Sale", back_populates="ticket")
    merchant: Mapped[Merchant] = relationship("Merchant", back_populates="tickets")
    redeemed_by_guard: Mapped[Profile | None] = relationship(
        "Profile", back_populates="redeemed_tickets", foreign_keys=[redeemed_by_guard_id]
    )
    scan_logs: Mapped[list[SecurityScanLog]] = relationship("SecurityScanLog", back_populates="ticket")
