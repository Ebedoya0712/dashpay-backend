from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import AppError, ConflictError, NotFoundError, OutOfStockError
from app.models.cash_closure import CashClosure
from app.models.enums import FulfillmentType, PaymentMethod, SaleChannel, SaleStatus, TicketStatus
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.ticket import Ticket
from app.schemas.sale import CheckoutResult, SaleItemIn, SaleItemOut, SaleOut
from app.schemas.ticket import TicketOut
from app.services.bcv_service import bcv_service, round_money, to_ves
from app.services.qr_security_service import QrSecurityService


class CheckoutService:
    """Checkout atómico: inventario, totales USD/VES, venta y ticket QR firmado."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.bcv = bcv_service
        self.qr = QrSecurityService(db)

    async def _load_sale(self, sale_id: uuid.UUID, merchant_id: uuid.UUID) -> Sale:
        result = await self.db.execute(
            select(Sale)
            .where(Sale.id == sale_id, Sale.merchant_id == merchant_id)
            .options(selectinload(Sale.items))
        )
        sale = result.scalar_one_or_none()
        if sale is None:
            raise NotFoundError("Venta no encontrada")
        return sale

    async def checkout(
        self,
        *,
        merchant_id: uuid.UUID,
        owner_id: uuid.UUID | None,
        items: list[SaleItemIn],
        payment_method: PaymentMethod,
        bank_reference: str | None,
        channel: SaleChannel,
    ) -> CheckoutResult:
        product_ids = [item.product_id for item in items]
        if len(product_ids) != len(set(product_ids)):
            raise AppError("Hay productos repetidos en el carrito; agrupa las cantidades", status_code=422)

        # Bloqueo determinista de filas para evitar ventas cruzadas sobre el mismo stock.
        stmt = (
            select(Product)
            .where(Product.id.in_(product_ids), Product.merchant_id == merchant_id)
            .order_by(Product.id)
            .with_for_update()
        )
        products = {p.id: p for p in (await self.db.execute(stmt)).scalars().all()}
        if len(products) != len(product_ids):
            raise NotFoundError("Uno o más productos no pertenecen a este comercio")

        for product in products.values():
            if not product.is_active:
                raise ConflictError(f"El producto {product.name} no está disponible")
            if channel == SaleChannel.self_checkout_qr and product.requires_prescription:
                raise ConflictError(
                    f"{product.name} requiere validación farmacéutica; usa el canal merchant_assisted"
                )

        rate, fetched_now = await self.bcv.get_rate()
        await self.bcv.record_rate(self.db, rate, fetched=fetched_now, source="bcv_api")

        lines: list[tuple[Product, int, Decimal]] = []
        for item in items:
            product = products[item.product_id]
            if product.stock_quantity < item.quantity:
                raise OutOfStockError(
                    f"Stock insuficiente para {product.name}: hay {product.stock_quantity}, se piden {item.quantity}"
                )
            lines.append((product, item.quantity, round_money(product.price_usd * item.quantity)))

        subtotal_usd = round_money(sum((line[2] for line in lines), Decimal("0")))
        total_usd = subtotal_usd  # Sin impuestos configurados en merchant.settings por ahora.
        total_ves = to_ves(total_usd, rate)

        sale = Sale(
            merchant_id=merchant_id,
            owner_id=owner_id,
            closure_id=None,
            channel=channel,
            payment_method=payment_method,
            bank_reference=bank_reference,
            subtotal_usd=subtotal_usd,
            total_usd=total_usd,
            total_ves=total_ves,
            bcv_rate_used=rate,
            status=SaleStatus.pending,
        )
        self.db.add(sale)
        await self.db.flush()

        created_items: list[SaleItem] = []
        for product, quantity, subtotal in lines:
            created_items.append(
                SaleItem(
                    sale_id=sale.id,
                    product_id=product.id,
                    product_name_snapshot=product.name,
                    quantity=quantity,
                    unit_price_usd=product.price_usd,
                    subtotal_usd=subtotal,
                )
            )
            # Doble barrera: la fila ya está bloqueada y el UPDATE exige stock suficiente.
            await self.db.execute(
                update(Product)
                .where(Product.id == product.id, Product.stock_quantity >= quantity)
                .values(stock_quantity=Product.stock_quantity - quantity)
            )
        self.db.add_all(created_items)
        await self.db.flush()

        fulfillment_type = (
            FulfillmentType.self_scan
        )
        ticket = await self.qr.issue_ticket(
            sale=sale, merchant_id=merchant_id, fulfillment_type=fulfillment_type
        )

        sale_out = SaleOut(
            id=sale.id,
            merchant_id=sale.merchant_id,
            owner_id=sale.owner_id,
            closure_id=sale.closure_id,
            channel=sale.channel,
            payment_method=sale.payment_method,
            bank_reference=sale.bank_reference,
            subtotal_usd=sale.subtotal_usd,
            total_usd=sale.total_usd,
            total_ves=sale.total_ves,
            bcv_rate_used=sale.bcv_rate_used,
            status=sale.status,
            created_at=sale.created_at,
            items=[
                SaleItemOut(
                    id=item.id,
                    product_id=item.product_id,
                    product_name_snapshot=item.product_name_snapshot,
                    quantity=item.quantity,
                    unit_price_usd=item.unit_price_usd,
                    subtotal_usd=item.subtotal_usd,
                )
                for item in created_items
            ],
        )

        await self.db.commit()
        return CheckoutResult(
            sale=sale_out,
            ticket=TicketOut.model_validate(ticket),
            qr=self.qr.qr_out(ticket),
        )

    async def mark_paid(
        self,
        *,
        sale_id: uuid.UUID,
        merchant_id: uuid.UUID,
        bank_reference: str | None = None,
        closure_id: uuid.UUID | None = None,
    ) -> SaleOut:
        sale = await self._load_sale(sale_id, merchant_id)
        if sale.status == SaleStatus.cancelled:
            raise ConflictError("No se puede cobrar una venta cancelada")
        if sale.status == SaleStatus.paid:
            raise ConflictError("La venta ya está marcada como pagada")

        if closure_id is not None:
            closure = await self.db.scalar(
                select(CashClosure).where(CashClosure.id == closure_id, CashClosure.merchant_id == merchant_id)
            )
            if closure is None:
                raise NotFoundError("Cierre no encontrado para este comercio")
            if closure.closed_at is not None:
                raise ConflictError("El cierre ya fue finalizado")
            sale.closure_id = closure_id

        sale.status = SaleStatus.paid
        if bank_reference:
            sale.bank_reference = bank_reference[:80]
        await self.db.commit()
        await self.db.refresh(sale, attribute_names=["status", "closure_id", "bank_reference"])
        return SaleOut.model_validate(sale)

    async def cancel(self, *, sale_id: uuid.UUID, merchant_id: uuid.UUID) -> SaleOut:
        sale = await self._load_sale(sale_id, merchant_id)
        if sale.status == SaleStatus.cancelled:
            raise ConflictError("La venta ya estaba cancelada")
        if sale.closure_id is not None:
            raise ConflictError("No se puede cancelar una venta ya incluida en un cierre")

        for item in sale.items:
            await self.db.execute(
                update(Product)
                .where(Product.id == item.product_id)
                .values(stock_quantity=Product.stock_quantity + item.quantity)
            )
        await self.db.execute(
            update(Ticket)
            .where(Ticket.sale_id == sale.id, Ticket.status == TicketStatus.active)
            .values(status=TicketStatus.voided)
        )
        sale.status = SaleStatus.cancelled
        await self.db.commit()
        await self.db.refresh(sale, attribute_names=["status"])
        return SaleOut.model_validate(sale)
