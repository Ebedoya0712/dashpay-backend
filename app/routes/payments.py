"""
Endpoints de pagos — flujo completo de checkout a verificación de DashPay.

Endpoints:
    POST /api/v1/payments/checkout          → Crear orden PENDING con validación de stock
    POST /api/v1/payments/bancaribe-webhook → Confirmar pago → PAID, actualiza inventario y genera QR
    GET  /api/v1/payments/verify-qr/{id}    → Verificar QR en salida → VERIFIED_EXIT
"""

from fastapi import APIRouter, HTTPException, Query

from app.config import get_settings
from app.security import verify_qr_token
from app.services import payment_service
from app.schemas.payment import (
    CheckoutRequest,
    CheckoutResponse,
    BancaribeWebhookRequest,
    BancaribeWebhookResponse,
    QrVerifyResponse,
)

router = APIRouter(prefix="/api/v1/payments", tags=["Pagos"])


# ── 1. Checkout ──────────────────────────────────────

@router.post(
    "/checkout",
    response_model=CheckoutResponse,
    status_code=201,
    summary="Crear orden de pago (PENDING)",
    description=(
        "Recibe la intención de pago desde la app de facturación con los productos. "
        "Valida la disponibilidad de stock, calcula subtotal, IVA (16%) y total. "
        "Registra la transacción en Supabase con estado PENDING."
    ),
)
def create_checkout(request: CheckoutRequest):
    """
    **Flujo:** App presiona 'Pagar con Bancaribe' → POST aquí.

    Crea la transacción en estado PENDING validando stock en tiempo real.
    """
    try:
        return payment_service.create_checkout(request)
    except ValueError as ve:
        raise HTTPException(
            status_code=400,
            detail=str(ve),
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error creando la orden: {str(e)}",
        )


# ── 2. Webhook de Bancaribe (Simulado) ───────────────

@router.post(
    "/bancaribe-webhook",
    response_model=BancaribeWebhookResponse,
    summary="Webhook de confirmación de Bancaribe",
    description=(
        "Simula el webhook que Bancaribe enviaría al confirmar un pago. "
        "Valida el secret, busca la transacción, verifica el monto, descuenta el stock "
        "físico de la tienda, actualiza a PAID y genera el QR de salida firmado con JWT."
    ),
)
def bancaribe_webhook(request: BancaribeWebhookRequest):
    """
    **Flujo:** Pasarela de pago confirma transacción exitosa.
    
    1. Valida el secret del webhook.
    2. Busca la transacción y la marca como PAID.
    3. Descuenta del inventario las cantidades vendidas de los productos.
    4. Genera el token QR de salida.
    """
    # Validar webhook secret
    settings = get_settings()
    if request.webhook_secret != settings.bancaribe_webhook_secret:
        raise HTTPException(
            status_code=401,
            detail="Webhook secret inválido. Acceso denegado.",
        )

    # Validar estado del pago en el banco
    if request.status != "approved":
        raise HTTPException(
            status_code=400,
            detail=f"El banco reportó estado '{request.status}', no 'approved'.",
        )

    result = payment_service.process_bancaribe_webhook(request)

    if not result.success:
        raise HTTPException(status_code=400, detail=result.message)

    return result


# ── 3. Verificación de QR de Salida ──────────────────

@router.get(
    "/verify-qr/{transaction_id}",
    response_model=QrVerifyResponse,
    summary="Verificar QR de salida (Guardia)",
    description=(
        "Endpoint que usa el guardia de seguridad para escanear el QR de salida. "
        "Valida el JWT del QR. Si la transacción está PAID, la marca como VERIFIED_EXIT."
    ),
)
def verify_exit_qr(
    transaction_id: str,
    qr_token: str | None = Query(
        default=None,
        description="JWT del QR para validación criptográfica (opcional)",
    ),
    guard_id: str | None = Query(
        default=None,
        description="UUID del guardia que verifica (opcional)",
    ),
):
    """
    **Flujo final:** Guardia escanea el QR en la puerta → GET aquí → VERIFIED_EXIT.
    """
    # Si se provee token, verificar firma criptográfica
    if qr_token:
        payload = verify_qr_token(qr_token)
        if payload is None:
            raise HTTPException(
                status_code=401,
                detail="QR inválido o expirado. Posible falsificación.",
            )

        # Verificar que el token corresponda a la transacción correcta
        if payload.get("sub") != transaction_id:
            raise HTTPException(
                status_code=401,
                detail="El QR no corresponde a esta transacción.",
            )

    result = payment_service.verify_exit_qr(transaction_id, guard_id)

    if not result.success:
        raise HTTPException(status_code=400, detail=result.message)

    return result
