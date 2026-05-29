"""
Router de Dashboards — Endpoints de Inteligencia de Negocio para Tiendas y Clientes.

Endpoints:
    GET /api/v1/dashboard/store/{store_id}    → Métricas administrativas del comercio
    GET /api/v1/dashboard/customer/{customer_id} → Métricas del consumidor y última compra
"""

from datetime import datetime, date, timezone
from fastapi import APIRouter, HTTPException

from app.database import get_supabase_client
from app.schemas.payment import StoreDashboardResponse, CustomerDashboardResponse

router = APIRouter(prefix="/api/v1/dashboard", tags=["Dashboards"])


# ── 1. Dashboard de Comercio (B2B) ────────────────────

@router.get(
    "/store/{store_id}",
    response_model=StoreDashboardResponse,
    summary="Obtener métricas del Dashboard de Tienda",
    description="Calcula las ganancias totales acumuladas, el inventario cargado y las ventas cobradas hoy.",
)
def get_store_dashboard(store_id: str):
    """
    Retorna:
    - total_earnings: Suma de la columna 'total' de transacciones en estado PAID o VERIFIED_EXIT.
    - product_count: Conteo total de productos registrados en la tabla 'products' para esta tienda.
    - today_sales: Suma de las transacciones PAID o VERIFIED_EXIT creadas el día de hoy.
    """
    db = get_supabase_client()

    try:
        # 1. Obtener ganancias totales y del día
        res_trans = (
            db.table("transactions")
            .select("total, created_at")
            .eq("store_id", store_id)
            .in_("status", ["PAID", "VERIFIED_EXIT"])
            .execute()
        )

        total_earnings = 0.0
        today_sales = 0.0
        today = date.today()

        if res_trans.data:
            for t in res_trans.data:
                total_val = float(t.get("total") or 0.0)
                total_earnings += total_val
                
                # Calcular ventas de hoy
                created_at_str = t.get("created_at")
                if created_at_str:
                    try:
                        # Reemplazar Z con +00:00 para soporte de fromisoformat en versiones previas de Python
                        created_date = datetime.fromisoformat(created_at_str.replace("Z", "+00:00")).date()
                        if created_date == today:
                            today_sales += total_val
                    except Exception:
                        pass

        # 2. Obtener conteo de productos en inventario
        res_prod = (
            db.table("products")
            .select("id")
            .eq("store_id", store_id)
            .execute()
        )
        product_count = len(res_prod.data) if res_prod.data else 0

        return StoreDashboardResponse(
            total_earnings=round(total_earnings, 2),
            product_count=product_count,
            today_sales=round(today_sales, 2),
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error al obtener métricas del dashboard de tienda: {str(e)}",
        )


# ── 2. Dashboard de Cliente (B2C) ─────────────────────

@router.get(
    "/customer/{customer_id}",
    response_model=CustomerDashboardResponse,
    summary="Obtener métricas del Dashboard de Cliente",
    description="Devuelve el gasto total acumulado del comprador, comercios visitados y su última compra.",
)
def get_customer_dashboard(customer_id: str):
    """
    Retorna:
    - total_spent: Suma de la columna 'total' de transacciones en estado PAID o VERIFIED_EXIT para el cliente.
    - unique_stores: Cantidad de tiendas diferentes (store_id únicos) donde ha comprado con éxito.
    - last_transaction: Detalle estructurado de la última compra realizada.
    """
    db = get_supabase_client()

    try:
        # Obtener todas las transacciones exitosas del cliente
        res_trans = (
            db.table("transactions")
            .select("*, stores(name)")
            .eq("customer_id", customer_id)
            .in_("status", ["PAID", "VERIFIED_EXIT"])
            .execute()
        )

        total_spent = 0.0
        store_ids = set()
        last_transaction = None

        if res_trans.data:
            # Ordenar transacciones por fecha de creación descendente para obtener la última
            sorted_trans = sorted(
                res_trans.data,
                key=lambda x: x.get("created_at", ""),
                reverse=True
            )
            
            # Última transacción mapeada
            last_raw = sorted_trans[0]
            last_transaction = {
                "id": last_raw.get("id"),
                "transaction_code": last_raw.get("transaction_code"),
                "status": last_raw.get("status"),
                "total": float(last_raw.get("total") or 0.0),
                "item_count": last_raw.get("item_count"),
                "created_at": last_raw.get("created_at"),
                "store_name": last_raw.get("stores", {}).get("name") if last_raw.get("stores") else "Tienda Desconocida"
            }

            # Calcular acumulados
            for t in res_trans.data:
                total_spent += float(t.get("total") or 0.0)
                store_ids.add(t.get("store_id"))

        return CustomerDashboardResponse(
            total_spent=round(total_spent, 2),
            unique_stores=len(store_ids),
            last_transaction=last_transaction,
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error al obtener métricas del dashboard de cliente: {str(e)}",
        )
