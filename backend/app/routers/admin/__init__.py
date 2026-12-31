"""Admin router package.

Re-exports ``router`` so that ``from app.routers.admin import router``
continues to work exactly as before the decomposition.
"""

from fastapi import APIRouter

from app.routers.admin.stats import router as stats_router
from app.routers.admin.users import router as users_router
from app.routers.admin.orders import router as orders_router
from app.routers.admin.payments import router as payments_router
from app.routers.admin.gold_receivers import router as gold_receivers_router
from app.routers.admin.hand_overs import router as hand_overs_router
from app.routers.admin.refunds import router as refunds_router
from app.routers.admin.reviews import router as reviews_router
from app.routers.admin.tiers import router as tiers_router
from app.routers.admin.milestones import router as milestones_router
from app.routers.admin.walkthrough import router as walkthrough_router

router = APIRouter(
    prefix="/admin",
    tags=["Admin"],
)

router.include_router(stats_router)
router.include_router(users_router)
router.include_router(orders_router)
router.include_router(payments_router)
router.include_router(gold_receivers_router)
router.include_router(hand_overs_router)
router.include_router(refunds_router)
router.include_router(reviews_router)
router.include_router(tiers_router)
router.include_router(milestones_router)
router.include_router(walkthrough_router)
