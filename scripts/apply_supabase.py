#!/usr/bin/env python3
"""Aplica migración + seed de DashPay en Supabase de forma idempotente.

Usa DIRECT_URL (Session pooler, 5432) del .env. La API usa DATABASE_URL
(Transaction pooler, 6543) con statement_cache_size=0; este script no la toca.
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
from urllib.parse import unquote, urlparse

import asyncpg
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
TABLES = (
    "merchants",
    "profiles",
    "exchange_rates",
    "products",
    "cash_closures",
    "sales",
    "sale_items",
    "tickets",
    "security_scan_logs",
)


def direct_url() -> str:
    values = dotenv_values(ROOT / ".env")
    url = values.get("DIRECT_URL")
    if not url:
        raise SystemExit("DIRECT_URL no está definida en .env")
    return url


def connection_kwargs(url: str) -> dict[str, object]:
    parsed = urlparse(url)
    password = unquote(parsed.password or "")
    if not password:
        raise SystemExit("DIRECT_URL no incluye contraseña")
    return {
        "user": unquote(parsed.username or ""),
        "password": password,
        "host": parsed.hostname,
        "port": parsed.port or 5432,
        "database": parsed.path.lstrip("/") or "postgres",
        "ssl": "require",
    }


async def apply_all(conn: asyncpg.Connection) -> None:
    migrations = sorted((ROOT / "supabase/migrations").glob("*.sql"))
    files = migrations + [ROOT / "supabase/seed.sql"]
    for path in files:
        sql = path.read_text(encoding="utf-8")
        await conn.execute(sql)
        print(f"APLICADO  {path.relative_to(ROOT)}")


async def verify(conn: asyncpg.Connection) -> None:
    existing = {
        row[0]
        for row in await conn.fetch(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
        )
    }
    missing = [table for table in TABLES if table not in existing]
    if missing:
        raise RuntimeError(f"Faltan tablas: {', '.join(missing)}")
    if "ai_recipe_scans" in existing:
        raise RuntimeError("La tabla ai_recipe_scans todavía existe en Supabase")

    print("VERIFICACIÓN (filas por tabla):")
    for table in TABLES:
        count = await conn.fetchval(f"SELECT count(*) FROM public.{table}")
        print(f"  {table:22} {count:>5}")


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Aplica migración y seed de DashPay en Supabase (idempotente)."
    )
    parser.add_argument("--verify-only", action="store_true", help="Solo verifica tablas y conteos")
    args = parser.parse_args()

    conn = await asyncpg.connect(**connection_kwargs(direct_url()))
    try:
        if not args.verify_only:
            await apply_all(conn)
        await verify(conn)
    finally:
        await conn.close()

    print("OK: esquema y datos listos" if not args.verify_only else "OK: verificación completada")


if __name__ == "__main__":
    asyncio.run(main())
