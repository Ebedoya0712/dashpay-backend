"""
Schemas Pydantic para el flujo de pagos y dashboards de DashPay.

Define la estructura de datos para:
- Request de checkout desde la app de facturación
- Webhook de Bancaribe (simulado)
- Respuestas de transacciones
- Verificación de QR
- Respuestas de métricas para los Dashboards de Tienda y Cliente
"""

from decimal import Decimal
from pydantic import BaseModel, Field, field_serializer, model_validator
from datetime import datetime
from enum import Enum
from typing import Any, List, Optional


# ── Enums ────────────────────────────────────────────

class TransactionStatus(str, Enum):
    """Estados posibles de una transacción."""
    PENDING = "PENDING"
    PAID = "PAID"
    REFUNDED = "REFUNDED"
    VERIFIED_EXIT = "VERIFIED_EXIT"


# ── Checkout Request (Flutter → Backend) ─────────────

class CheckoutItem(BaseModel):
    """Un producto individual dentro del checkout."""
    product_id: str = Field(..., description="UUID del producto")
    name: str = Field(..., description="Nombre del producto")
    barcode: str = Field(default="", description="Código de barras")
    price: float = Field(..., ge=0, description="Precio unitario")
    quantity: int = Field(..., ge=1, description="Cantidad")

    @model_validator(mode="before")
    @classmethod
    def check_product_id(cls, data: Any) -> Any:
        """Soporta recibir tanto 'id' como 'product_id' desde la app de facturación."""
        if isinstance(data, dict):
            if "id" in data and "product_id" not in data:
                data["product_id"] = data["id"]
            if "barcode" not in data:
                data["barcode"] = ""
        return data

    @property
    def line_total(self) -> float:
        return round(self.price * self.quantity, 2)


class CheckoutRequest(BaseModel):
    """Request de intención de pago enviado desde la app de facturación."""
    customer_id: str = Field(..., description="UUID del cliente")
    store_id: str = Field(..., description="UUID del comercio")
    items: List[CheckoutItem] = Field(..., min_length=1, description="Lista de productos")
    payment_method: str = Field(default="bancaribe", description="Método de pago")

    @property
    def subtotal(self) -> float:
        return round(sum(item.line_total for item in self.items), 2)

    @property
    def item_count(self) -> int:
        return sum(item.quantity for item in self.items)


class CheckoutResponse(BaseModel):
    """Respuesta tras crear la orden en PENDING."""
    success: bool = True
    transaction_id: str
    transaction_code: str
    status: TransactionStatus
    subtotal: float
    tax_amount: float
    total: float
    item_count: int
    message: str = "Orden creada. Esperando confirmación de pago."

    @field_serializer("subtotal", "tax_amount", "total")
    def serialize_decimal(self, val: Any) -> float:
        """Fuerza la serialización de valores numéricos como floats para evitar errores de casteo en Flutter."""
        return float(val)


class TransactionResponse(CheckoutResponse):
    """Esquema de respuesta de transacción genérica."""
    pass


# ── Bancaribe Webhook (Banco → Backend) ──────────────

class BancaribeWebhookRequest(BaseModel):
    """Simulación del webhook que enviaría Bancaribe al confirmar pago."""
    transaction_id: Optional[str] = Field(default=None, description="ID de la transacción")
    transaction_code: str = Field(..., description="Código de la transacción DashPay")
    bank_reference: str = Field(..., description="Referencia bancaria")
    authorization_code: str = Field(..., description="Código de autorización del banco")
    amount: float = Field(..., ge=0, description="Monto confirmado por el banco")
    status: str = Field(default="approved", description="Estado del pago en el banco")
    webhook_secret: str = Field(..., description="Secret para autenticar el webhook")


class BancaribeWebhookResponse(BaseModel):
    """Respuesta tras procesar el webhook de Bancaribe."""
    success: bool
    transaction_id: str
    transaction_code: str
    status: TransactionStatus
    qr_token: Optional[str] = None
    message: str


# ── Verificación QR (Guardia → Backend) ──────────────

class QrVerifyResponse(BaseModel):
    """Respuesta tras verificar el QR de salida."""
    success: bool
    transaction_id: str
    transaction_code: str
    status: TransactionStatus
    total: float
    item_count: int
    store_name: Optional[str] = None
    customer_name: Optional[str] = None
    paid_at: Optional[datetime] = None
    verified_at: Optional[datetime] = None
    message: str

    @field_serializer("total")
    def serialize_total(self, val: Any) -> float:
        return float(val)


# ── Dashboards (BI & Métricas) ───────────────────────

class StoreDashboardResponse(BaseModel):
    """Métricas del Rol de Tienda / Comercio."""
    total_earnings: float = Field(..., description="Suma total de ganancias confirmadas")
    product_count: int = Field(..., description="Número de productos en el catálogo de esta tienda")
    today_sales: float = Field(..., description="Ventas totales cobradas en el día de hoy")

    @field_serializer("total_earnings", "today_sales")
    def serialize_decimal(self, val: Any) -> float:
        return float(val)


class CustomerDashboardResponse(BaseModel):
    """Métricas del Rol de Cliente."""
    total_spent: float = Field(..., description="Total acumulado gastado")
    unique_stores: int = Field(..., description="Cantidad de comercios diferentes visitados")
    last_transaction: Optional[dict] = Field(default=None, description="Detalles de la última transacción")

    @field_serializer("total_spent")
    def serialize_decimal(self, val: Any) -> float:
        return float(val)
