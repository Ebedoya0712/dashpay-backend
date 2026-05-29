"""
Cliente de Supabase — inicialización y acceso centralizado.

Usa el service_role key para tener acceso completo desde el backend,
sin las restricciones de RLS que aplican al anon key del frontend.
"""

from functools import lru_cache
from supabase import create_client, Client
from app.config import get_settings


@lru_cache
def get_supabase_client() -> Client:
    """Retorna un cliente Supabase singleton con service_role key."""
    settings = get_settings()
    return create_client(
        supabase_url=settings.supabase_url,
        supabase_key=settings.supabase_service_key,
    )
