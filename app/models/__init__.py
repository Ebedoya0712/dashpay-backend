"""Modelos SQLAlchemy 2.0. Importar este módulo registra todas las tablas."""

from app.models.cash_closure import CashClosure
from app.models.enums import (
    FulfillmentStatus,
    FulfillmentType,
    PaymentMethod,
    Role,
    SaleChannel,
    SaleStatus,
    ScanResult,
    SettlementStatus,
    TicketStatus,
)
from app.models.exchange_rate import ExchangeRate
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.profile import Profile
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.security_scan_log import SecurityScanLog
from app.models.ticket import Ticket

__all__ = [
    "CashClosure",
    "ExchangeRate",
    "FulfillmentStatus",
    "FulfillmentType",
    "Merchant",
    "PaymentMethod",
    "Product",
    "Profile",
    "Role",
    "Sale",
    "SaleChannel",
    "SaleItem",
    "SaleStatus",
    "ScanResult",
    "SecurityScanLog",
    "SettlementStatus",
    "Ticket",
    "TicketStatus",
]
