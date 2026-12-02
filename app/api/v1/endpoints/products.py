from __future__ import annotations

import math
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import merchant_scope
from app.core.errors import NotFoundError
from app.db.session import get_db
from app.models.product import Product
from app.schemas.common import Page
from app.schemas.product import ProductCreate, ProductOut, ProductStockUpdate, ProductUpdate

router = APIRouter()


async def _product_or_404(db: AsyncSession, product_id: uuid.UUID, merchant_id: uuid.UUID) -> Product:
    product = await db.scalar(
        select(Product).where(Product.id == product_id, Product.merchant_id == merchant_id)
    )
    if product is None:
        raise NotFoundError("Producto no encontrado")
    return product


@router.get("", response_model=Page[ProductOut], summary="Listar productos con filtros y paginación")
async def list_products(
    db: AsyncSession = Depends(get_db),
    merchant_id: uuid.UUID = Depends(merchant_scope),
    sku: str | None = Query(default=None),
    barcode: str | None = Query(default=None),
    category: str | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    only_low_stock: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
) -> Page[ProductOut]:
    conditions = [Product.merchant_id == merchant_id]
    if sku:
        conditions.append(Product.sku.ilike(f"%{sku}%"))
    if barcode:
        conditions.append(Product.barcode == barcode)
    if category:
        conditions.append(Product.category.ilike(f"%{category}%"))
    if is_active is not None:
        conditions.append(Product.is_active.is_(is_active))
    if only_low_stock:
        conditions.append(Product.stock_quantity <= Product.min_stock_alert)

    total = int(await db.scalar(select(func.count()).select_from(Product).where(*conditions)) or 0)
    rows = await db.execute(
        select(Product)
        .where(*conditions)
        .order_by(Product.name)
        .offset((page - 1) * size)
        .limit(size)
    )
    return Page[ProductOut](
        items=[ProductOut.model_validate(product) for product in rows.scalars().all()],
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


@router.get("/by-barcode/{barcode}", response_model=ProductOut, summary="Buscar producto por código de barras")
async def get_by_barcode(
    barcode: str,
    db: AsyncSession = Depends(get_db),
    merchant_id: uuid.UUID = Depends(merchant_scope),
) -> Product:
    product = await db.scalar(
        select(Product).where(Product.merchant_id == merchant_id, Product.barcode == barcode)
    )
    if product is None:
        raise NotFoundError("No existe un producto con ese código de barras")
    return product


@router.post("", response_model=ProductOut, status_code=status.HTTP_201_CREATED, summary="Crear producto")
async def create_product(
    body: ProductCreate,
    db: AsyncSession = Depends(get_db),
    merchant_id: uuid.UUID = Depends(merchant_scope),
) -> Product:
    product = Product(merchant_id=merchant_id, **body.model_dump())
    db.add(product)
    await db.commit()
    await db.refresh(product)
    return product


@router.patch("/{product_id}", response_model=ProductOut, summary="Editar producto")
async def update_product(
    product_id: uuid.UUID,
    body: ProductUpdate,
    db: AsyncSession = Depends(get_db),
    merchant_id: uuid.UUID = Depends(merchant_scope),
) -> Product:
    product = await _product_or_404(db, product_id, merchant_id)
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(product, field, value)
    await db.commit()
    await db.refresh(product)
    return product


@router.patch("/{product_id}/stock", response_model=ProductOut, summary="Ajustar inventario (delta o set)")
async def update_stock(
    product_id: uuid.UUID,
    body: ProductStockUpdate,
    db: AsyncSession = Depends(get_db),
    merchant_id: uuid.UUID = Depends(merchant_scope),
) -> Product:
    product = await _product_or_404(db, product_id, merchant_id)
    if body.mode == "delta":
        new_stock = product.stock_quantity + body.quantity
    else:
        if body.quantity < 0:
            from app.core.errors import AppError

            raise AppError("El modo 'set' requiere una cantidad >= 0", status_code=422)
        new_stock = body.quantity
    product.stock_quantity = new_stock
    await db.commit()
    await db.refresh(product)
    return product


@router.delete("/{product_id}", response_model=ProductOut, summary="Desactivar producto (borrado lógico)")
async def deactivate_product(
    product_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    merchant_id: uuid.UUID = Depends(merchant_scope),
) -> Product:
    product = await _product_or_404(db, product_id, merchant_id)
    product.is_active = False
    await db.commit()
    await db.refresh(product)
    return product
