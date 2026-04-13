"""Orders router package.

Re-exports ``router`` so that ``from app.routers.orders import router``
continues to work unchanged.  Also re-exports helper functions that tests
import directly (e.g. ``_process_advertiser_tier``, ``_process_customer_milestones``).

Note: prefix="/orders" and tags=["Orders"] are set here on the main router.
Sub-routers are included via ``include_router`` with no additional prefix.
"""
from fastapi import APIRouter
from fastapi.routing import APIRoute

from app.routers.orders.crud import router as crud_router
from app.routers.orders.completion import router as completion_router
from app.routers.orders.booster import router as booster_router
from app.routers.orders.rolls import router as rolls_router
from app.routers.orders.assembly import router as assembly_router

# Re-export helpers that tests import via ``from app.routers.orders import ...``
from app.routers.orders._helpers import (  # noqa: F401
    _process_advertiser_tier,
    _process_customer_loyalty_tier,
    _process_customer_milestones,
)

router = APIRouter(prefix="/orders", tags=["Orders"])


def _include_sub_router(parent: APIRouter, child: APIRouter) -> None:
    """Include a sub-router's routes into the parent, working around FastAPI's
    validation that disallows both prefix and path being empty strings.

    FastAPI's ``include_router`` raises ``FastAPIError`` when *both* the
    include-prefix and a route's path are ``""``.  Since we keep the prefix
    on the *parent* router (``/orders``) and sub-routers intentionally use
    ``""`` for root-level order endpoints (GET /orders, POST /orders), we
    copy routes directly, which is the same thing ``include_router`` does
    internally after validation.
    """
    for route in child.routes:
        parent.routes.append(route)


# Registration order matters for path matching:
# static paths (/queue, /recommended, /rolling/active, /recent-purchases)
# must be registered BEFORE parameterized paths (/{order_id}).
_include_sub_router(router, booster_router)
_include_sub_router(router, rolls_router)
_include_sub_router(router, crud_router)
_include_sub_router(router, completion_router)
_include_sub_router(router, assembly_router)
