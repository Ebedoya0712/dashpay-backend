"""Schemas Pydantic para productos."""

from pydantic import BaseModel


class ProductResponse(BaseModel):
    """Producto retornado por la API."""
    id: str
    barcode: str
    sku: str | None = None
    name: str
    description: str | None = None
    image_url: str | None = None
    price: float
    category: str
    stock_quantity: int
