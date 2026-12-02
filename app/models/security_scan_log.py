from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Text, func, text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import ScanResult, db_enum


class SecurityScanLog(Base):
    __tablename__ = "security_scan_logs"

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    merchant_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    guard_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("profiles.id", ondelete="SET NULL"), nullable=True
    )
    ticket_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("tickets.id", ondelete="SET NULL"), nullable=True
    )
    raw_input: Mapped[str] = mapped_column(Text, nullable=False)
    scan_result: Mapped[ScanResult] = mapped_column(db_enum(ScanResult), nullable=False)
    scanned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    merchant: Mapped[Merchant] = relationship("Merchant", back_populates="security_scan_logs")
    guard: Mapped[Profile | None] = relationship(
        "Profile", back_populates="scan_logs", foreign_keys=[guard_id]
    )
    ticket: Mapped[Ticket | None] = relationship("Ticket", back_populates="scan_logs")
