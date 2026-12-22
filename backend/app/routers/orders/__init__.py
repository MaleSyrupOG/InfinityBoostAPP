"""Orders router package.

Re-exports ``router`` so that ``from app.routers.orders import router``
continues to work unchanged.  Also re-exports helper functions that tests
import directly (e.g. ``_process_advertiser_tier``, ``_process_customer_milestones``).

Note: prefix="/orders" and tags=["Orders"] are set here on the main router.
Sub-routers are included via ``include_router`` with no additional prefix.
"""
from fastapi import APIRouter

from app.routers.orders.crud import router as crud_router, create_order, list_orders
from app.schemas.order import OrderListResponse, CheckoutOrderResponse
from app.routers.orders.completion import router as completion_router
from app.routers.orders.booster import router as booster_router
from app.routers.orders.rolls import router as rolls_router
from app.routers.orders.team import router as team_router
from app.routers.orders.assembly import router as assembly_router
from app.routers.orders.refunds import router as refunds_router

# Re-export helpers that tests import via ``from app.routers.orders import ...``
from app.routers.orders._helpers import (  # noqa: F401
    _process_advertiser_tier,
    _process_customer_loyalty_tier,
    _process_customer_milestones,
)

router = APIRouter(prefix="/orders", tags=["Orders"])

# Registration order matters for path matching:
# static paths (/queue, /recommended, /rolling/active, /recent-purchases)
# must be registered BEFORE parameterized paths (/{order_id}).
router.include_router(booster_router)
router.include_router(rolls_router)
router.include_router(crud_router)
router.include_router(completion_router)
router.include_router(assembly_router)
router.include_router(team_router)
router.include_router(refunds_router)

# Older clients (including Companion) omit the trailing slash. Avoid redirects
# behind the proxy while keeping a single canonical schema in OpenAPI.
router.add_api_route("", list_orders, methods=["GET"], response_model=OrderListResponse, include_in_schema=False)
router.add_api_route("", create_order, methods=["POST"], response_model=CheckoutOrderResponse, include_in_schema=False)
