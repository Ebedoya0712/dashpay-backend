from __future__ import annotations

from enum import Enum

from sqlalchemy import Enum as SAEnum


class Role(str, Enum):
    owner = "owner"
    guard = "guard"
    customer = "customer"


class SettlementStatus(str, Enum):
    pending = "pending"
    settled = "settled"
    discrepancy = "discrepancy"


class SaleChannel(str, Enum):
    self_checkout_qr = "self_checkout_qr"
    merchant_assisted = "merchant_assisted"


class PaymentMethod(str, Enum):
    pago_movil_bdv = "pago_movil_bdv"
    transfer_bdv = "transfer_bdv"
    cash_usd = "cash_usd"
    usdt = "usdt"


class SaleStatus(str, Enum):
    pending = "pending"
    paid = "paid"
    cancelled = "cancelled"


class TicketStatus(str, Enum):
    active = "active"
    redeemed = "redeemed"
    voided = "voided"


class FulfillmentType(str, Enum):
    self_scan = "self_scan"


class FulfillmentStatus(str, Enum):
    not_required = "not_required"
    preparing = "preparing"
    ready = "ready"
    delivered = "delivered"


class ScanResult(str, Enum):
    valid_approved = "valid_approved"
    already_redeemed = "already_redeemed"
    invalid_signature = "invalid_signature"
    not_found = "not_found"


def db_enum(enum_cls: type[Enum]) -> SAEnum:
    """Enum nativo de PostgreSQL con el mismo nombre que en Prisma y en el SQL."""
    return SAEnum(
        enum_cls,
        name=enum_cls.__name__,
        values_callable=lambda values: [item.value for item in values],
        native_enum=True,
        create_constraint=False,
    )
