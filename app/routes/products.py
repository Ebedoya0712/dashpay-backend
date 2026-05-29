"""
Endpoints de productos.

Provee acceso al catálogo de productos para el frontend Flutter.
"""

from fastapi import APIRouter, HTTPException, Query

from app.services import product_service
from app.schemas.product import ProductResponse

router = APIRouter(prefix="/api/v1/products", tags=["Productos"])


@router.get(
    "/barcode/{barcode}",
    response_model=ProductResponse,
    summary="Buscar producto por código de barras",
    description="Busca un producto activo por su código de barras. Usado por el escáner de Flutter.",
)
def get_product_by_barcode(
    barcode: str,
    store_id: str | None = Query(default=None, description="Filtrar por tienda"),
):
    """Busca un producto por código de barras."""
    product = product_service.find_by_barcode(barcode, store_id)

    if not product:
        raise HTTPException(
            status_code=404,
            detail=f"Producto con código de barras '{barcode}' no encontrado.",
        )

    return product


@router.get(
    "/",
    response_model=list[ProductResponse],
    summary="Listar productos del catálogo",
    description="Retorna todos los productos activos, con filtro opcional por tienda.",
)
def list_products(
    store_id: str | None = Query(default=None, description="Filtrar por tienda"),
    limit: int = Query(default=100, ge=1, le=500, description="Límite de resultados"),
):
    """Lista todos los productos activos."""
    return product_service.get_all_products(store_id, limit)
