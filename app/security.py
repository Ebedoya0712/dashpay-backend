"""
Utilidades de seguridad — firma y verificación de tokens JWT para QR de salida.

El QR de salida contiene un JWT firmado con HMAC-SHA256 que incluye:
- transaction_id: ID de la transacción
- transaction_code: Código legible (TXN-XXXXXXXX)
- total: Monto total pagado
- store_id: ID del comercio
- iat / exp: Timestamps de emisión y expiración

Esto previene la falsificación de QR y asegura que solo
transacciones legítimas puedan verificarse en la puerta.
"""

from datetime import datetime, timedelta, timezone
import jwt
from app.config import get_settings


def generate_qr_token(
    transaction_id: str,
    transaction_code: str,
    total: float,
    store_id: str,
) -> str:
    """
    Genera un JWT firmado para el QR de salida.

    Args:
        transaction_id: UUID de la transacción.
        transaction_code: Código corto legible.
        total: Monto total pagado.
        store_id: UUID del comercio.

    Returns:
        Token JWT codificado como string.
    """
    settings = get_settings()
    now = datetime.now(timezone.utc)

    payload = {
        "sub": transaction_id,
        "txn_code": transaction_code,
        "total": total,
        "store_id": store_id,
        "iat": now,
        "exp": now + timedelta(minutes=settings.qr_expiration_minutes),
        "iss": "dashpay-backend",
        "type": "exit_qr",
    }

    return jwt.encode(
        payload,
        settings.qr_secret_key,
        algorithm=settings.qr_algorithm,
    )


def verify_qr_token(token: str) -> dict | None:
    """
    Verifica y decodifica un token JWT del QR de salida.

    Args:
        token: JWT string a verificar.

    Returns:
        Payload decodificado como dict, o None si es inválido/expirado.
    """
    settings = get_settings()

    try:
        payload = jwt.decode(
            token,
            settings.qr_secret_key,
            algorithms=[settings.qr_algorithm],
            issuer="dashpay-backend",
        )

        # Validar que sea un QR de salida
        if payload.get("type") != "exit_qr":
            return None

        return payload

    except jwt.ExpiredSignatureError:
        return None
    except jwt.InvalidTokenError:
        return None
