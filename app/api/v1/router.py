from fastapi import APIRouter

from app.api.v1.endpoints import (
    auth,
    closures,
    merchants,
    products,
    sales,
    tickets,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router, prefix="/auth", tags=["Autenticación"])
api_router.include_router(merchants.router, prefix="/merchants", tags=["Comercios"])
api_router.include_router(products.router, prefix="/products", tags=["Productos"])
api_router.include_router(sales.router, prefix="/sales", tags=["Ventas y checkout"])
api_router.include_router(tickets.router, prefix="/tickets", tags=["Tickets y seguridad"])
api_router.include_router(closures.router, prefix="/closures", tags=["Cierres y liquidación BDV"])
