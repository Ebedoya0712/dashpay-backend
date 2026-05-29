"""
Servicio de Pagos — lógica de negocio para transacciones y gestión de inventario.

Encapsula todas las operaciones sobre la tabla `transactions` y `products`:
- Creación de órdenes (checkout con validación de stock)
- Confirmación de pago (webhook Bancaribe que descuenta stock físico)
- Generación de QR firmado
- Verificación de QR en puerta de salida
"""

import uuid
from datetime import datetime, timezone
from typing import Any

from app.database import get_supabase_client
from app.security import generate_qr_token
from app.schemas.payment import (
    CheckoutRequest,
    CheckoutResponse,
    BancaribeWebhookRequest,
    BancaribeWebhookResponse,
    QrVerifyResponse,
    TransactionStatus,
)

# Tasa de IVA (16%)
TAX_RATE = 0.16


def _generate_transaction_code() -> str:
    """Genera un código de transacción único y legible: TXN-XXXXXXXX."""
    short_id = uuid.uuid4().hex[:8].upper()
    return f"TXN-{short_id}"


def create_checkout(request: CheckoutRequest) -> CheckoutResponse:
    """
    Crea una transacción en estado PENDING validando precios reales y stock en la base de datos por store_id.

    1. Consulta precios y stock de productos en la base de datos.
    2. Valida la disponibilidad de stock físico.
    3. Calcula subtotal, impuesto (16%) y total basándose en datos del servidor para evitar fraudes.
    4. Serializa los items como JSONB.
    5. Inserta en la tabla transactions con estado PENDING.
    6. Retorna los datos de la orden.
    """
    db = get_supabase_client()

    # 1. Obtener IDs de productos solicitados
    product_ids = [item.product_id for item in request.items]

    # 2. Consultar productos desde Supabase filtrando por store_id y product_ids
    result_prod = (
        db.table("products")
        .select("id, price, name, barcode, stock_quantity")
        .in_("id", product_ids)
        .eq("store_id", request.store_id)
        .execute()
    )

    db_products = {p["id"]: p for p in result_prod.data}

    # 3. Calcular montos usando precios validados del servidor y comprobar stock
    subtotal = 0.0
    items_json = []
    item_count = 0

    for item in request.items:
        db_prod = db_products.get(item.product_id)
        if not db_prod:
            raise ValueError(f"Producto con ID {item.product_id} no pertenece o no existe en la tienda {request.store_id}.")

        # Validar stock disponible
        available_stock = int(db_prod.get("stock_quantity") or 0)
        if available_stock < item.quantity:
            raise ValueError(
                f"Stock insuficiente para '{db_prod['name']}'. Disponible: {available_stock}, solicitado: {item.quantity}."
            )

        real_price = float(db_prod["price"])
        line_total = round(real_price * item.quantity, 2)
        subtotal += line_total
        item_count += item.quantity

        items_json.append({
            "product_id": item.product_id,
            "name": db_prod["name"],
            "barcode": db_prod["barcode"],
            "price": real_price,
            "quantity": item.quantity,
            "line_total": line_total,
        })

    tax_amount = round(subtotal * TAX_RATE, 2)
    total = round(subtotal + tax_amount, 2)
    transaction_code = _generate_transaction_code()

    # 4. Insertar transacción en la base de datos
    insert_data = {
        "transaction_code": transaction_code,
        "customer_id": request.customer_id,
        "store_id": request.store_id,
        "status": TransactionStatus.PENDING.value,
        "subtotal": subtotal,
        "tax_rate": TAX_RATE,
        "tax_amount": tax_amount,
        "total": total,
        "currency": "USD",
        "items": items_json,
        "item_count": item_count,
        "payment_method": request.payment_method,
    }

    result = (
        db.table("transactions")
        .insert(insert_data)
        .execute()
    )

    transaction = result.data[0]

    return CheckoutResponse(
        transaction_id=transaction["id"],
        transaction_code=transaction_code,
        status=TransactionStatus.PENDING,
        subtotal=subtotal,
        tax_amount=tax_amount,
        total=total,
        item_count=item_count,
    )


def process_bancaribe_webhook(
    request: BancaribeWebhookRequest,
) -> BancaribeWebhookResponse:
    """
    Procesa la confirmación de pago de Bancaribe.

    1. Busca la transacción por transaction_code o transaction_id.
    2. Valida que esté en PENDING.
    3. Descuenta del stock físico de la tienda la cantidad comprada de cada producto.
    4. Actualiza el estado a PAID.
    5. Genera el QR token firmado con JWT.
    6. Retorna la respuesta con el QR token.
    """
    db = get_supabase_client()

    # Buscar transacción (intentando por ID si se proporciona, o por código de transacción)
    query = db.table("transactions").select("*")
    if request.transaction_id:
        query = query.eq("id", request.transaction_id)
    else:
        query = query.eq("transaction_code", request.transaction_code)
    
    result = query.maybe_single().execute()
    transaction = result.data

    if not transaction:
        return BancaribeWebhookResponse(
            success=False,
            transaction_id=request.transaction_id or "",
            transaction_code=request.transaction_code,
            status=TransactionStatus.PENDING,
            message=f"Transacción con código {request.transaction_code} no encontrada.",
        )

    # Validar estado actual
    if transaction["status"] != TransactionStatus.PENDING.value:
        return BancaribeWebhookResponse(
            success=False,
            transaction_id=transaction["id"],
            transaction_code=transaction["transaction_code"],
            status=TransactionStatus(transaction["status"]),
            message=f"Transacción ya procesada. Estado actual: {transaction['status']}.",
        )

    # Verificar que el monto coincida
    if abs(float(transaction["total"]) - request.amount) > 0.01:
        return BancaribeWebhookResponse(
            success=False,
            transaction_id=transaction["id"],
            transaction_code=transaction["transaction_code"],
            status=TransactionStatus.PENDING,
            message="El monto del webhook no coincide con el total de la transacción.",
        )

    # 3. ACTUALIZAR STOCK FÍSICO DE LA TIENDA
    items = transaction.get("items") or []
    for item in items:
        prod_id = item.get("product_id")
        qty = int(item.get("quantity") or 0)
        if prod_id and qty > 0:
            try:
                # Obtener stock actual de este producto
                prod_res = db.table("products").select("stock_quantity").eq("id", prod_id).maybe_single().execute()
                if prod_res.data:
                    current_stock = int(prod_res.data.get("stock_quantity") or 0)
                    new_stock = max(0, current_stock - qty)
                    # Actualizar en Supabase
                    db.table("products").update({"stock_quantity": new_stock}).eq("id", prod_id).execute()
            except Exception as stock_err:
                print(f"⚠️ Alerta al actualizar stock para producto {prod_id}: {str(stock_err)}")

    # Generar QR token firmado
    qr_token = generate_qr_token(
        transaction_id=transaction["id"],
        transaction_code=transaction["transaction_code"],
        total=float(transaction["total"]),
        store_id=transaction["store_id"],
    )

    now = datetime.now(timezone.utc).isoformat()

    # Actualizar transacción a PAID
    db.table("transactions").update({
        "status": TransactionStatus.PAID.value,
        "authorization_code": request.authorization_code,
        "bank_reference": request.bank_reference,
        "qr_token": qr_token,
        "qr_generated_at": now,
        "paid_at": now,
    }).eq("id", transaction["id"]).execute()

    return BancaribeWebhookResponse(
        success=True,
        transaction_id=transaction["id"],
        transaction_code=transaction["transaction_code"],
        status=TransactionStatus.PAID,
        qr_token=qr_token,
        message="Pago confirmado. Inventario actualizado y QR de salida generado.",
    )


def verify_exit_qr(
    transaction_id: str,
    guard_id: str | None = None,
) -> QrVerifyResponse:
    """
    Verifica el QR de salida y marca la transacción como VERIFIED_EXIT.

    1. Busca la transacción por ID.
    2. Valida que esté en estado PAID.
    3. Obtiene datos del comercio y cliente.
    4. Actualiza estado a VERIFIED_EXIT con timestamp y guardia.
    """
    db = get_supabase_client()

    # Buscar transacción con joins
    result = (
        db.table("transactions")
        .select("*, stores(name), profiles(full_name)")
        .eq("id", transaction_id)
        .maybe_single()
        .execute()
    )

    transaction = result.data
    if not transaction:
        return QrVerifyResponse(
            success=False,
            transaction_id=transaction_id,
            transaction_code="N/A",
            status=TransactionStatus.PENDING,
            total=0,
            item_count=0,
            message="Transacción no encontrada.",
        )

    current_status = transaction["status"]

    # Si ya fue verificada, retornar info sin error grave
    if current_status == TransactionStatus.VERIFIED_EXIT.value:
        return QrVerifyResponse(
            success=False,
            transaction_id=transaction["id"],
            transaction_code=transaction["transaction_code"],
            status=TransactionStatus.VERIFIED_EXIT,
            total=float(transaction["total"]),
            item_count=transaction["item_count"],
            store_name=transaction.get("stores", {}).get("name"),
            customer_name=transaction.get("profiles", {}).get("full_name"),
            paid_at=transaction.get("paid_at"),
            verified_at=transaction.get("verified_at"),
            message="⚠️ Esta transacción ya fue verificada anteriormente.",
        )

    # Solo se puede verificar si está PAID
    if current_status != TransactionStatus.PAID.value:
        return QrVerifyResponse(
            success=False,
            transaction_id=transaction["id"],
            transaction_code=transaction["transaction_code"],
            status=TransactionStatus(current_status),
            total=float(transaction["total"]),
            item_count=transaction["item_count"],
            message=f"No se puede verificar. Estado actual: {current_status}.",
        )

    current_time = datetime.now(timezone.utc).isoformat()

    # Actualizar a VERIFIED_EXIT
    update_data: dict = {
        "status": TransactionStatus.VERIFIED_EXIT.value,
        "verified_at": current_time,
    }
    if guard_id:
        update_data["verified_by"] = guard_id

    db.table("transactions").update(update_data).eq(
        "id", transaction["id"]
    ).execute()

    return QrVerifyResponse(
        success=True,
        transaction_id=transaction["id"],
        transaction_code=transaction["transaction_code"],
        status=TransactionStatus.VERIFIED_EXIT,
        total=float(transaction["total"]),
        item_count=transaction["item_count"],
        store_name=transaction.get("stores", {}).get("name"),
        customer_name=transaction.get("profiles", {}).get("full_name"),
        paid_at=transaction.get("paid_at"),
        verified_at=current_time,
        message="✅ Salida verificada correctamente. ¡Gracias por su compra!",
    )
