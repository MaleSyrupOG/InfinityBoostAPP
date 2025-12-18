"""Gamification API endpoints for badges, ranks, daily rewards, and spin the wheel."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel
from uuid import UUID

from app.database import get_db
from app.services.auth import get_current_user
from app.models.user import User, UserRole
from app.models.gamification import BADGE_DEFINITIONS, RANK_DEFINITIONS, SPIN_PRIZES, DAILY_REWARDS
from app.services import gamification_service

router = APIRouter(prefix="/gamification", tags=["gamification"])


# ==================== BADGES ====================

@router.get("/badges")
async def get_my_badges(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get all badges earned by the current user."""
    badges = await gamification_service.get_user_badges(db, current_user.id)
    return {"badges": badges}


@router.get("/badges/all")
async def get_all_badges_status(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get all possible badges with unlock status."""
    badges = await gamification_service.get_all_badges_with_status(db, current_user.id)
    return {"badges": badges}


@router.get("/badges/definitions")
async def get_badge_definitions():
    """Get all badge definitions (public)."""
    return {
        "badges": [
            {"badge_type": bt.value, **definition}
            for bt, definition in BADGE_DEFINITIONS.items()
        ]
    }


@router.post("/badges/check")
async def check_badges(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Check and award any eligible badges."""
    awarded = await gamification_service.check_and_award_badges(db, current_user.id)
    await db.commit()
    return {
        "awarded": [
            {"badge_type": bt.value, **BADGE_DEFINITIONS[bt]}
            for bt in awarded
        ]
    }


# ==================== BOOSTER RANKS ====================

@router.get("/booster/stats")
async def get_my_booster_stats(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get current user's booster stats and rank."""
    if current_user.role not in [UserRole.BOOSTER, UserRole.ADMIN]:
        raise HTTPException(status_code=403, detail="Not a booster")

    stats = await gamification_service.get_or_create_booster_stats(db, current_user.id)
    await db.commit()

    return {
        "rank": stats.rank.value,
        "rank_info": RANK_DEFINITIONS[stats.rank],
        "total_orders": stats.total_orders,
        "total_gold_earned": stats.total_gold_earned,
        "average_completion_time": stats.average_completion_time,
        "on_time_rate": stats.on_time_rate,
        "weekly_orders": stats.weekly_orders,
        "monthly_orders": stats.monthly_orders,
        "average_rating": current_user.average_rating
    }


@router.get("/booster/leaderboard")
async def get_leaderboard(
    period: str = "weekly",
    db: AsyncSession = Depends(get_db)
):
    """Get booster leaderboard (public)."""
    if period not in ["weekly", "monthly"]:
        period = "weekly"

    leaderboard = await gamification_service.get_booster_leaderboard(db, period)
    return {"leaderboard": leaderboard, "period": period}


@router.get("/booster/ranks")
async def get_rank_definitions():
    """Get all rank definitions (public)."""
    return {
        "ranks": [
            {"rank": rank.value, **definition}
            for rank, definition in RANK_DEFINITIONS.items()
        ]
    }


# ==================== DAILY LOGIN ====================

@router.get("/daily")
async def get_daily_status(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get daily reward status for current user."""
    status = await gamification_service.get_daily_reward_status(db, current_user.id)
    await db.commit()
    return status


@router.post("/daily/claim")
async def claim_daily_reward(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Claim daily login reward."""
    result = await gamification_service.claim_daily_reward(db, current_user.id)
    if result is None:
        raise HTTPException(status_code=400, detail="Already claimed today")

    await db.commit()
    return result


# ==================== SPIN THE WHEEL ====================

class SpinRequest(BaseModel):
    spin_type: str = "token"  # "token" or "order_completion"
    order_id: UUID | None = None


@router.post("/spin")
async def spin_the_wheel(
    request: SpinRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Spin the wheel for a prize."""
    # If spinning for order completion, verify eligibility
    if request.spin_type == "order_completion":
        if not request.order_id:
            raise HTTPException(status_code=400, detail="Order ID required for order completion spin")

        can_spin = await gamification_service.can_spin_after_order(db, current_user.id, request.order_id)
        if not can_spin:
            raise HTTPException(status_code=400, detail="Already spun for this order")

    result = await gamification_service.spin_wheel(
        db,
        current_user.id,
        request.spin_type,
        request.order_id
    )

    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])

    await db.commit()
    return result


@router.get("/spin/history")
async def get_spin_history(
    limit: int = 10,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get user's spin history."""
    history = await gamification_service.get_spin_history(db, current_user.id, limit)
    return {"history": history}


@router.get("/spin/prizes")
async def get_spin_prizes():
    """Get all possible spin prizes (public)."""
    return {
        "prizes": [
            {"prize": prize.value, **info}
            for prize, info in SPIN_PRIZES.items()
        ]
    }


@router.get("/spin/available")
async def get_available_spins(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get number of available spin tokens."""
    streak = await gamification_service.get_or_create_login_streak(db, current_user.id)
    await db.commit()
    return {"spin_tokens": streak.spin_tokens}


# ==================== DISCOUNTS & CREDITS ====================

@router.get("/discounts")
async def get_my_discounts(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get user's available discounts."""
    discounts = await gamification_service.get_user_discounts(db, current_user.id)
    return {"discounts": discounts}


@router.get("/credit")
async def get_my_credit(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get user's gold credit balance."""
    credit = await gamification_service.get_user_gold_credit(db, current_user.id)
    return {"gold_credit": credit}


# ==================== GAMIFICATION SUMMARY ====================

@router.get("/summary")
async def get_gamification_summary(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get a summary of all gamification features for current user."""
    badges = await gamification_service.get_user_badges(db, current_user.id)
    daily_status = await gamification_service.get_daily_reward_status(db, current_user.id)
    discounts = await gamification_service.get_user_discounts(db, current_user.id)
    credit = await gamification_service.get_user_gold_credit(db, current_user.id)

    # Get booster stats if applicable
    booster_stats = None
    if current_user.role in [UserRole.BOOSTER, UserRole.ADMIN]:
        stats = await gamification_service.get_or_create_booster_stats(db, current_user.id)
        booster_stats = {
            "rank": stats.rank.value,
            "rank_info": RANK_DEFINITIONS[stats.rank],
            "total_orders": stats.total_orders
        }

    await db.commit()

    return {
        "badges": {
            "count": len(badges),
            "recent": badges[:5]
        },
        "daily": {
            "can_claim": daily_status["can_claim"],
            "streak": daily_status["current_streak"],
            "spin_tokens": daily_status["spin_tokens"]
        },
        "rewards": {
            "gold_credit": credit,
            "discounts_available": len(discounts)
        },
        "booster": booster_stats
    }
