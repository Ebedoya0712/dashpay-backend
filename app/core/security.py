from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from datetime import timedelta

import httpx
from jose import JWTError, jwt

from app.core.config import settings
from app.core.errors import UnauthorizedError

PBKDF2_ITERATIONS = 120_000
_jwks_cache: dict[str, dict] = {}


def _get_jwk_for_kid(kid: str | None) -> dict | None:
    if not settings.supabase_url or not kid:
        return None
    if kid in _jwks_cache:
        return _jwks_cache[kid]
    url = f"{settings.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"
    try:
        response = httpx.get(url, timeout=5.0)
        response.raise_for_status()
        keys = response.json().get("keys", [])
        for key in keys:
            key_id = key.get("kid")
            if isinstance(key_id, str):
                _jwks_cache[key_id] = key
    except (httpx.HTTPError, ValueError, TypeError):
        return None
    return _jwks_cache.get(kid)


# ---------------------------------------------------------------------------
# JWT de Supabase Auth
# ---------------------------------------------------------------------------
def decode_supabase_token(token: str) -> dict:
    """Valida firma HS256 o JWKS (ES256/RS256), audiencia y expiración del JWT."""
    try:
        header = jwt.get_unverified_header(token)
        alg = str(header.get("alg") or "HS256")
        if alg == "HS256":
            key: str | dict = settings.supabase_jwt_secret
        else:
            jwk = _get_jwk_for_kid(header.get("kid"))
            if jwk is None:
                raise UnauthorizedError("No se pudo obtener la llave pública JWT de Supabase")
            key = jwk
        claims = jwt.decode(
            token,
            key,
            algorithms=[alg],
            audience=settings.supabase_jwt_audience,
        )
    except UnauthorizedError:
        raise
    except JWTError as exc:
        raise UnauthorizedError("Token JWT inválido o expirado") from exc

    if not claims.get("sub"):
        raise UnauthorizedError("El token no contiene el subject (sub)")
    return claims


def service_role_token() -> str:
    """JWT de servicio derivado del secreto del proyecto (uso interno del backend)."""
    issued_at = int(time.time())
    return jwt.encode(
        {
            "role": "service_role",
            "iss": "supabase",
            "iat": issued_at,
            "exp": issued_at + 3600,
        },
        settings.supabase_jwt_secret,
        algorithm="HS256",
    )


# ---------------------------------------------------------------------------
# HMAC-SHA256 para tickets QR anti-fraude
# ---------------------------------------------------------------------------
def _key() -> bytes:
    return settings.qr_hmac_secret_key.encode("utf-8")


def sign_message(message: str) -> str:
    """Devuelve la firma HMAC-SHA256 en base64url sinpadding."""
    digest = hmac.new(_key(), message.encode("utf-8"), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def verify_message(message: str, signature: str) -> bool:
    expected = sign_message(message)
    return hmac.compare_digest(expected, signature.strip())


def generate_ticket_code() -> str:
    """Código legible tipo #DP-8492."""
    return f"#DP-{secrets.randbelow(10_000):04d}"


# ---------------------------------------------------------------------------
# PIN de staff (hash propio, sin dependencias extra de hashing)
# ---------------------------------------------------------------------------
def hash_pin(pin: str) -> str:
    if not pin.isdigit() or not 4 <= len(pin) <= 8:
        raise ValueError("El PIN debe tener entre 4 y 8 dígitos")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, PBKDF2_ITERATIONS)
    salt_b64 = base64.urlsafe_b64encode(salt).decode()
    digest_b64 = base64.urlsafe_b64encode(digest).decode()
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt_b64}${digest_b64}"


def verify_pin(pin: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        algorithm, iterations, salt_b64, digest_b64 = stored.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        salt = base64.urlsafe_b64decode(salt_b64)
        expected = base64.urlsafe_b64decode(digest_b64)
        actual = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, int(iterations))
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def token_expiry_hint() -> timedelta:
    """Solo informativo: Supabase emite los tokens, el backend no los crea."""
    return timedelta(minutes=60)
