from app.routers.auth import router as auth_router
from app.routers.services import router as services_router
from app.routers.orders import router as orders_router
from app.routers.admin import router as admin_router
from app.routers.bot import router as bot_router
from app.routers.transactions import router as transactions_router
from app.routers.notifications import router as notifications_router

__all__ = ["auth_router", "services_router", "orders_router", "admin_router", "bot_router", "transactions_router", "notifications_router"]
