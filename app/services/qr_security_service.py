from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, ForbiddenError
from app.core.security import generate_ticket_code, sign_message, verify_message
from app.models.enums import FulfillmentStatus, FulfillmentType, ScanResult, TicketStatus
from app.models.sale import Sale
from app.models.security_scan_log import SecurityScanLog
from app.models.ticket import Ticket
from app.schemas.ticket import QRCodeOut, TicketScanOut

MESSAGES = {
    ScanResult.valid_approved: "Ticket válido: acceso aprobado",
    ScanResult.already_redeemed: "Ticket ya fue canjeado en una salida anterior",
    ScanResult.invalid_signature: "Firma QR inválida o ticket inactivo",
    ScanResult.not_found: "Ticket no encontrado para este comercio",
}


class QrSecurityService:
    """Emite, firma y redime tickets con verificación HMAC y auditoría atómica."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    @staticmethod
    def canonical_message(ticket_code: str, sale_id: uuid.UUID, merchant_id: uuid.UUID) -> str:
        return f"{ticket_code}|{sale_id}|{merchant_id}"

    def build_qr_payload(self, ticket: Ticket) -> str:
        payload = {
            "t": "DP",
            "c": ticket.ticket_code,
            "s": ticket.qr_signature,
            "m": str(ticket.merchant_id),
            "i": str(ticket.sale_id),
        }
        return json.dumps(payload, separators=(",", ":"), sort_keys=True)

    def qr_out(self, ticket: Ticket) -> QRCodeOut:
        return QRCodeOut(
            ticket_code=ticket.ticket_code,
            qr_signature=ticket.qr_signature,
            payload=self.build_qr_payload(ticket),
            merchant_id=ticket.merchant_id,
            sale_id=ticket.sale_id,
        )

    @staticmethod
    def parse_raw(raw: str) -> tuple[str | None, str | None]:
        """Acepta el JSON del QR, 'codigo|firma' o un código simple (sin firma)."""
        text = raw.strip()
        try:
            data = json.loads(text)
            if isinstance(data, dict):
                code = data.get("c") or data.get("ticket_code") or data.get("code")
                signature = data.get("s") or data.get("qr_signature") or data.get("signature")
                return (str(code) if code else None, str(signature) if signature else None)
        except (json.JSONDecodeError, TypeError):
            pass

        parts = [part.strip() for part in text.split("|")]
        if len(parts) >= 2:
            return parts[0], parts[1]
        if text.startswith("#DP-"):
            return text, None
        return None, None

    async def issue_ticket(
        self,
        *,
        sale: Sale,
        merchant_id: uuid.UUID,
        fulfillment_type: FulfillmentType = FulfillmentType.self_scan,
    ) -> Ticket:
        for _ in range(12):
            code = generate_ticket_code()
            duplicate = await self.db.scalar(select(Ticket.id).where(Ticket.ticket_code == code))
            if duplicate is not None:
                continue

            ticket = Ticket(
                sale_id=sale.id,
                merchant_id=merchant_id,
                ticket_code=code,
                qr_signature="",
                status=TicketStatus.active,
                fulfillment_type=fulfillment_type,
                fulfillment_status=FulfillmentStatus.not_required,
            )
            self.db.add(ticket)
            await self.db.flush()

            ticket.qr_signature = sign_message(
                self.canonical_message(ticket.ticket_code, sale.id, merchant_id)
            )
            await self.db.flush()
            return ticket

        raise ConflictError("No fue posible generar un código #DP-XXXX único")

    def _append_log(
        self,
        *,
        merchant_id: uuid.UUID,
        guard_id: uuid.UUID | None,
        ticket_id: uuid.UUID | None,
        raw_input: str,
        result: ScanResult,
    ) -> SecurityScanLog:
        log = SecurityScanLog(
            merchant_id=merchant_id,
            guard_id=guard_id,
            ticket_id=ticket_id,
            raw_input=raw_input[:4096],
            scan_result=result,
            scanned_at=datetime.now(UTC),
        )
        self.db.add(log)
        return log

    async def validate_and_redeem(
        self, *, raw_input: str, guard_id: uuid.UUID, merchant_id: uuid.UUID
    ) -> TicketScanOut:
        """
        Valida la firma y redime el ticket en una sola transacción:
        el UPDATE condicional garantiza que un segundo escaneo no pueda reutilizarlo.
        Toda tentativa (inclusive fallida) queda registrada.
        """
        code, signature = self.parse_raw(raw_input)

        if not code:
            log = self._append_log(
                merchant_id=merchant_id, guard_id=guard_id, ticket_id=None,
                raw_input=raw_input, result=ScanResult.not_found,
            )
            await self.db.commit()
            return TicketScanOut(
                scan_id=log.id, result=ScanResult.not_found, valid=False, ticket_code=None,
                sale_id=None, message=MESSAGES[ScanResult.not_found],
            )

        result = await self.db.execute(
            select(Ticket)
            .where(Ticket.ticket_code == code, Ticket.merchant_id == merchant_id)
            .with_for_update()
        )
        ticket = result.scalar_one_or_none()

        if ticket is None:
            log = self._append_log(
                merchant_id=merchant_id, guard_id=guard_id, ticket_id=None,
                raw_input=raw_input, result=ScanResult.not_found,
            )
            await self.db.commit()
            return TicketScanOut(
                scan_id=log.id, result=ScanResult.not_found, valid=False, ticket_code=None,
                sale_id=None, message=MESSAGES[ScanResult.not_found],
            )

        expected_message = self.canonical_message(ticket.ticket_code, ticket.sale_id, ticket.merchant_id)
        if not signature or not verify_message(expected_message, signature):
            log = self._append_log(
                merchant_id=merchant_id, guard_id=guard_id, ticket_id=ticket.id,
                raw_input=raw_input, result=ScanResult.invalid_signature,
            )
            await self.db.commit()
            return TicketScanOut(
                scan_id=log.id, result=ScanResult.invalid_signature, valid=False,
                ticket_code=ticket.ticket_code, sale_id=ticket.sale_id,
                message=MESSAGES[ScanResult.invalid_signature],
            )

        if ticket.status == TicketStatus.redeemed:
            log = self._append_log(
                merchant_id=merchant_id, guard_id=guard_id, ticket_id=ticket.id,
                raw_input=raw_input, result=ScanResult.already_redeemed,
            )
            await self.db.commit()
            return TicketScanOut(
                scan_id=log.id, result=ScanResult.already_redeemed, valid=False,
                ticket_code=ticket.ticket_code, sale_id=ticket.sale_id,
                message=MESSAGES[ScanResult.already_redeemed], redeemed_at=ticket.redeemed_at,
            )

        if ticket.status != TicketStatus.active:
            log = self._append_log(
                merchant_id=merchant_id, guard_id=guard_id, ticket_id=ticket.id,
                raw_input=raw_input, result=ScanResult.invalid_signature,
            )
            await self.db.commit()
            return TicketScanOut(
                scan_id=log.id, result=ScanResult.invalid_signature, valid=False,
                ticket_code=ticket.ticket_code, sale_id=ticket.sale_id,
                message="Ticket voided/cancelado",
            )

        update_result = await self.db.execute(
            update(Ticket)
            .where(Ticket.id == ticket.id, Ticket.status == TicketStatus.active)
            .values(
                status=TicketStatus.redeemed,
                redeemed_at=func.now(),
                redeemed_by_guard_id=guard_id,
                fulfillment_status=ticket.fulfillment_status,
            )
            .returning(Ticket.redeemed_at)
        )
        redeemed_at = update_result.scalar_one_or_none()

        if redeemed_at is None:
            log = self._append_log(
                merchant_id=merchant_id, guard_id=guard_id, ticket_id=ticket.id,
                raw_input=raw_input, result=ScanResult.already_redeemed,
            )
            await self.db.commit()
            return TicketScanOut(
                scan_id=log.id, result=ScanResult.already_redeemed, valid=False,
                ticket_code=ticket.ticket_code, sale_id=ticket.sale_id,
                message=MESSAGES[ScanResult.already_redeemed],
            )

        log = self._append_log(
            merchant_id=merchant_id, guard_id=guard_id, ticket_id=ticket.id,
            raw_input=raw_input, result=ScanResult.valid_approved,
        )
        await self.db.commit()
        return TicketScanOut(
            scan_id=log.id, result=ScanResult.valid_approved, valid=True,
            ticket_code=ticket.ticket_code, sale_id=ticket.sale_id,
            message=MESSAGES[ScanResult.valid_approved], redeemed_at=redeemed_at,
        )

    async def get_ticket(
        self,
        *,
        merchant_id: uuid.UUID,
        ticket_id: uuid.UUID | None = None,
        code: str | None = None,
    ) -> Ticket:
        conditions = [Ticket.merchant_id == merchant_id]
        if ticket_id is not None:
            conditions.append(Ticket.id == ticket_id)
        if code is not None:
            conditions.append(Ticket.ticket_code == code)
        ticket = (await self.db.execute(select(Ticket).where(*conditions))).scalar_one_or_none()
        if ticket is None:
            from app.core.errors import NotFoundError

            raise NotFoundError("Ticket no encontrado")
        return ticket

    async def update_fulfillment(
        self, *, ticket: Ticket, status: FulfillmentStatus
    ) -> Ticket:
        ticket.fulfillment_status = status
        await self.db.commit()
        await self.db.refresh(ticket)
        return ticket

    def assert_guard(self, role: str) -> None:
        if role not in ("guard", "owner"):
            raise ForbiddenError("Solo el personal de seguridad puede escanear tickets")
