"""
Servicio de Productos — consultas al catálogo.

Encapsula las queries a la tabla `products` en Supabase.
"""

from app.database import get_supabase_client
from app.schemas.product import ProductResponse


def find_by_barcode(barcode: str, store_id: str | None = None) -> ProductResponse | None:
    """
    Busca un producto por código de barras.

    Args:
        barcode: Código de barras del producto.
        store_id: Opcional — filtrar por tienda específica.

    Returns:
        ProductResponse si se encuentra, None si no existe.
    """
    db = get_supabase_client()

    query = (
        db.table("products")
        .select("*")
        .eq("barcode", barcode)
        .eq("is_active", True)
    )

    if store_id:
        query = query.eq("store_id", store_id)

    result = query.maybe_single().execute()

    if not result.data:
        return None

    row = result.data
    return ProductResponse(
        id=row["id"],
        barcode=row["barcode"],
        sku=row.get("sku"),
        name=row["name"],
        description=row.get("description"),
        image_url=row.get("image_url"),
        price=float(row["price"]),
        category=row["category"],
        stock_quantity=row["stock_quantity"],
    )


def get_all_products(store_id: str | None = None, limit: int = 100) -> list[ProductResponse]:
    """
    Obtiene todos los productos activos, opcionalmente filtrados por tienda.
    """
    db = get_supabase_client()

    query = (
        db.table("products")
        .select("*")
        .eq("is_active", True)
        .order("name", desc=False)
        .limit(limit)
    )

    if store_id:
        query = query.eq("store_id", store_id)

    result = query.execute()

    return [
        ProductResponse(
            id=row["id"],
            barcode=row["barcode"],
            sku=row.get("sku"),
            name=row["name"],
            description=row.get("description"),
            image_url=row.get("image_url"),
            price=float(row["price"]),
            category=row["category"],
            stock_quantity=row["stock_quantity"],
        )
        for row in result.data
    ]
