"""Booster badge and trust score computation — stateless, no DB writes."""

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order import OrderBooster, OrderBoosterStatus, Order, OrderStatus
from app.models.service import Service
from app.services.booster_stats import counts_for_acceptance

# Badge definitions: computed from existing data, never stored
COMPLETION_BADGES = [
    {"key": "ELITE", "name": "Elite Booster", "icon": "crown", "threshold": 500, "description": "Completed 500+ orders"},
    {"key": "GOLD", "name": "Gold Booster", "icon": "trophy", "threshold": 250, "description": "Completed 250+ orders"},
    {"key": "SILVER", "name": "Silver Booster", "icon": "award", "threshold": 100, "description": "Completed 100+ orders"},
    {"key": "BRONZE", "name": "Bronze Booster", "icon": "award", "threshold": 50, "description": "Completed 50+ orders"},
    {"key": "VERIFIED", "name": "Verified Booster", "icon": "shield-check", "threshold": 10, "description": "Completed 10+ orders"},
]

SPECIALTY_BADGES = {
    "MYTHIC_PLUS": {"key": "MYTHIC_EXPERT", "name": "Mythic+ Expert", "icon": "key", "threshold": 50},
    "RAID": {"key": "RAID_EXPERT", "name": "Raid Expert", "icon": "swords", "threshold": 50},
    "PVP": {"key": "PVP_EXPERT", "name": "PvP Expert", "icon": "target", "threshold": 50},
}


def compute_badges(total_completed: int, category_counts: dict[str, int]) -> list[dict]:
    """Compute earned badges from completion count and per-category counts.

    Returns list of badge dicts sorted by prestige (highest first).
    """
    badges = []

    # Highest completion milestone only (list is ordered highest-first)
    for badge in COMPLETION_BADGES:
        if total_completed >= badge["threshold"]:
            badges.append({
                "key": badge["key"],
                "name": badge["name"],
                "icon": badge["icon"],
                "description": badge["description"],
            })
            break

    # Specialty badges
    for category, badge_def in SPECIALTY_BADGES.items():
        count = category_counts.get(category, 0)
        if count >= badge_def["threshold"]:
            badges.append({
                "key": badge_def["key"],
                "name": badge_def["name"],
                "icon": badge_def["icon"],
                "description": f"Completed {badge_def['threshold']}+ {category.replace('_', ' ').title()} orders",
            })

    return badges


def compute_trust_score(
    total_completed: int,
    average_rating: float | None,
    avg_response_minutes: float | None,
    acceptance_rate: float | None,
    account_age_days: int = 0,
) -> dict | None:
    """Compute trust score (0-100) with per-factor breakdown.

    Returns None for boosters with < 5 completions (too little data).
    Returns dict with 'total' score and 'breakdown' per factor.
    """
    if total_completed < 5:
        return None

    # Per-factor scores (each 0-100)
    completion_score = round(min(total_completed / 100.0, 1.0) * 100)
    rating_score = round((average_rating / 5.0) * 100) if average_rating is not None else 50
    if avg_response_minutes is not None:
        response_score = round(max(0.0, 100.0 - (avg_response_minutes / 1.2)))
    else:
        response_score = 50
    acceptance_score = round(acceptance_rate * 100) if acceptance_rate is not None else 50
    age_score = round(min(account_age_days / 180.0, 1.0) * 100)

    # Weighted total
    total = (
        completion_score * 0.25
        + rating_score * 0.25
        + response_score * 0.20
        + acceptance_score * 0.20
        + age_score * 0.10
    )

    return {
        "total": max(0, min(100, round(total))),
        "breakdown": {
            "completions": {"score": completion_score, "weight": 25, "label": "Completions"},
            "rating": {"score": rating_score, "weight": 25, "label": "Rating"},
            "response_time": {"score": response_score, "weight": 20, "label": "Response Time"},
            "acceptance_rate": {"score": acceptance_score, "weight": 20, "label": "Acceptance Rate"},
            "account_age": {"score": age_score, "weight": 10, "label": "Account Age"},
        },
    }


async def get_category_counts(db: AsyncSession, booster_id) -> dict[str, int]:
    """Get per-category completion counts for a booster."""
    result = await db.execute(
        select(Service.category, func.count(func.distinct(OrderBooster.order_id)))
        .select_from(OrderBooster)
        .join(Order, OrderBooster.order_id == Order.id)
        .join(Service, Order.service_id == Service.id)
        .where(
            OrderBooster.booster_id == booster_id,
            OrderBooster.status == OrderBoosterStatus.COMPLETED,
            Order.status == OrderStatus.COMPLETED,
        )
        .group_by(Service.category)
    )
    return {row[0].value if hasattr(row[0], 'value') else str(row[0]): row[1] for row in result.all()}


async def get_booster_ob_stats(db: AsyncSession, booster_id) -> dict:
    """Get acceptance rate and avg response time for a booster."""
    agg = await db.execute(
        select(
            func.count().filter(
                OrderBooster.status.in_([
                    OrderBoosterStatus.ACCEPTED,
                    OrderBoosterStatus.ACTIVE,
                    OrderBoosterStatus.COMPLETED,
                ])
            ).label("accepted"),
            func.count().filter(
                counts_for_acceptance()
            ).label("total"),
            func.avg(
                func.extract('epoch', OrderBooster.accepted_at - OrderBooster.invited_at) / 60.0
            ).filter(
                OrderBooster.accepted_at.isnot(None)
            ).label("avg_response"),
        )
        .where(OrderBooster.booster_id == booster_id)
    )
    row = agg.one()
    total = int(row.total)
    accepted = int(row.accepted)
    return {
        "acceptance_rate": round(accepted / total, 4) if total > 0 else None,
        "avg_response_minutes": round(float(row.avg_response), 1) if row.avg_response is not None else None,
    }
