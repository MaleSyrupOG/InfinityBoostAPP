"""Smart order recommendation engine for boosters.

Scores available queue orders against a booster's profile using a weighted
composite of six factors: specialty match, rating, workload, availability,
response time, and role match.  All heavy lifting is done at the SQL level
to stay within the 500ms performance budget.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order import (
    Order,
    OrderBooster,
    OrderBoosterStatus,
)
from app.models.service import Service
from app.models.user import User

if TYPE_CHECKING:
    from collections.abc import Sequence

# ── Configurable constants ──────────────────────────────────────────────
MIN_COMPLETIONS_FOR_RECOMMENDATIONS: int = 3
HIGH_WORKLOAD_THRESHOLD: int = 3
FAST_RESPONSE_MINUTES: float = 5.0
SLOW_RESPONSE_MINUTES: float = 60.0

# Scoring weights (must sum to 1.0)
WEIGHT_SPECIALTY: float = 0.25
WEIGHT_RATING: float = 0.20
WEIGHT_WORKLOAD: float = 0.20
WEIGHT_AVAILABILITY: float = 0.15
WEIGHT_RESPONSE_TIME: float = 0.10
WEIGHT_ROLE_MATCH: float = 0.10

# Reason display labels
REASON_LABELS: dict[str, str] = {
    "specialty": "{category} Specialist",
    "rating": "Top Rated",
    "workload": "Low Workload",
    "availability": "Available Now",
    "response_time": "Fast Responder",
    "role_match": "Role Match",
}


@dataclass(frozen=True, slots=True)
class RecommendationResult:
    """A single scored recommendation for a queue order."""
    order: Order
    match_score: int  # 0-100 percentage
    reasons: list[str]


# ── Pure scoring functions ──────────────────────────────────────────────

def _specialty_score(
    booster_category_counts: dict[str, int],
    booster_total_completions: int,
    order_category: str | None,
) -> float:
    """Score based on booster's experience in the order's service category.

    Returns the fraction of the booster's completed orders that match the
    order's category.  0.0 if the booster has never completed an order in
    this category or if the category is unknown.
    """
    if not order_category or booster_total_completions == 0:
        return 0.0
    count = booster_category_counts.get(order_category, 0)
    return count / booster_total_completions


def _rating_score(average_rating: float | None) -> float:
    """Normalize average_rating (1.0-5.0) to 0.0-1.0.

    Returns 0.5 (neutral) when no rating exists.
    """
    if average_rating is None:
        return 0.5
    return max(0.0, min(1.0, (average_rating - 1.0) / 4.0))


def _workload_score(active_order_count: int) -> float:
    """Score inversely proportional to current active order count.

    Returns 0.0 when the booster is at or above HIGH_WORKLOAD_THRESHOLD.
    """
    return max(0.0, 1.0 - (active_order_count / HIGH_WORKLOAD_THRESHOLD))


def _availability_score(is_available: bool) -> float:
    """Binary availability: 1.0 if available, 0.0 otherwise."""
    return 1.0 if is_available else 0.0


def _response_time_score(avg_response_minutes: float | None) -> float:
    """Linear interpolation between fast (1.0) and slow (0.0) response time.

    Returns 0.5 (neutral) when no response history exists.
    """
    if avg_response_minutes is None:
        return 0.5
    clamped = max(0.0, min(1.0,
        (avg_response_minutes - FAST_RESPONSE_MINUTES)
        / (SLOW_RESPONSE_MINUTES - FAST_RESPONSE_MINUTES)
    ))
    return 1.0 - clamped


def _role_match_score(
    booster_wow_roles: list[str] | None,
    role_template: dict[str, int] | None,
    filled_roles: dict[str, int] | None,
) -> float:
    """Score based on whether the booster's WoW roles match unfilled positions.

    Returns 1.0 for non-group orders (no role template), 0.0 when the booster
    has no roles configured or doesn't match any unfilled position, and 1.0
    when the booster matches at least one unfilled role.

    Handles the critical mapping: "dps" in role_template matches "mdps" or
    "rdps" in booster wow_roles.
    """
    if not role_template:
        return 1.0

    if not booster_wow_roles:
        return 0.0

    # Compute unfilled roles
    unfilled: dict[str, int] = {}
    for role, count in role_template.items():
        filled = (filled_roles or {}).get(role, 0)
        remaining = count - filled
        if remaining > 0:
            unfilled[role] = remaining

    if not unfilled:
        return 0.0

    # Check if booster matches any unfilled role
    booster_set = set(booster_wow_roles)
    for role in unfilled:
        if role in booster_set:
            return 1.0
        # "dps" in template matches "mdps" or "rdps" in booster roles
        if role == "dps" and ("mdps" in booster_set or "rdps" in booster_set):
            return 1.0

    return 0.0


def _compute_filled_roles(order_boosters: list) -> dict[str, int]:
    """Count accepted/active OrderBooster records by role.

    Only considers boosters in ACCEPTED or ACTIVE status — declined,
    reassigned, or invited boosters do not count as filling a slot.
    """
    filled: dict[str, int] = {}
    for ob in order_boosters:
        if ob.status in (OrderBoosterStatus.ACCEPTED, OrderBoosterStatus.ACTIVE):
            role_val = ob.role.value if ob.role else None
            if role_val:
                filled[role_val] = filled.get(role_val, 0) + 1
    return filled


def compute_recommendation_score(
    specialty: float,
    rating: float,
    workload: float,
    availability: float,
    response_time: float,
    role_match: float = 1.0,
) -> float:
    """Weighted composite score.  Returns a value in [0.0, 1.0]."""
    return (
        WEIGHT_SPECIALTY * specialty
        + WEIGHT_RATING * rating
        + WEIGHT_WORKLOAD * workload
        + WEIGHT_AVAILABILITY * availability
        + WEIGHT_RESPONSE_TIME * response_time
        + WEIGHT_ROLE_MATCH * role_match
    )


def _top_reasons(
    scores: dict[str, float],
    order_category: str | None,
    top_n: int = 2,
) -> list[str]:
    """Return human-readable labels for the top-N scoring factors."""
    sorted_factors = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    reasons: list[str] = []
    for factor, value in sorted_factors:
        if len(reasons) >= top_n:
            break
        if value <= 0.0:
            continue
        label = REASON_LABELS[factor]
        if factor == "specialty" and order_category:
            label = label.format(category=order_category.replace("_", " ").title())
        reasons.append(label)
    return reasons


# ── DB helper: aggregate booster profile data ───────────────────────────

async def _get_booster_profile(
    db: AsyncSession,
    booster_id,
) -> tuple[dict[str, int], int, int, float | None]:
    """Fetch aggregated booster data in two SQL queries.

    Returns:
        (category_counts, total_completions, active_count, avg_response_minutes)
    """
    # 1. Category affinity: completed orders grouped by service category
    cat_stmt = (
        select(
            Service.category,
            func.count().label("cnt"),
        )
        .select_from(OrderBooster)
        .join(Order, Order.id == OrderBooster.order_id)
        .join(Service, Service.id == Order.service_id)
        .where(
            OrderBooster.booster_id == booster_id,
            OrderBooster.status == OrderBoosterStatus.COMPLETED,
        )
        .group_by(Service.category)
    )
    cat_result = await db.execute(cat_stmt)
    category_counts: dict[str, int] = {}
    total_completions = 0
    for row in cat_result:
        cat_value = row.category.value if hasattr(row.category, 'value') else str(row.category)
        category_counts[cat_value] = row.cnt
        total_completions += row.cnt

    # 2. Active count + avg response time in a single query
    active_count_stmt = (
        select(func.count())
        .select_from(OrderBooster)
        .where(
            OrderBooster.booster_id == booster_id,
            OrderBooster.status.in_([
                OrderBoosterStatus.ACCEPTED,
                OrderBoosterStatus.ACTIVE,
            ]),
        )
    )
    active_result = await db.execute(active_count_stmt)
    active_count = active_result.scalar() or 0

    # 3. Average response time (minutes between invited_at and accepted_at)
    resp_stmt = (
        select(
            func.avg(
                func.extract("epoch", OrderBooster.accepted_at)
                - func.extract("epoch", OrderBooster.invited_at)
            ).label("avg_seconds")
        )
        .where(
            OrderBooster.booster_id == booster_id,
            OrderBooster.accepted_at.isnot(None),
        )
    )
    resp_result = await db.execute(resp_stmt)
    avg_seconds = resp_result.scalar()
    avg_response_minutes = float(avg_seconds) / 60.0 if avg_seconds is not None else None

    return category_counts, total_completions, active_count, avg_response_minutes


# ── Main orchestrator ───────────────────────────────────────────────────

async def get_recommended_orders(
    db: AsyncSession,
    booster: User,
    queue_orders: Sequence[Order],
    limit: int = 5,
) -> list[RecommendationResult]:
    """Score and rank available queue orders for a booster.

    The caller must supply pre-fetched queue orders (with ``.service``
    eagerly loaded) so that the query logic lives in one place.

    Returns an empty list if the booster has fewer than
    MIN_COMPLETIONS_FOR_RECOMMENDATIONS completed orders (AC4).
    """
    if (booster.total_completed or 0) < MIN_COMPLETIONS_FOR_RECOMMENDATIONS:
        return []

    if not queue_orders:
        return []

    # Fetch booster profile data (SQL aggregation)
    category_counts, total_completions, active_count, avg_response_minutes = (
        await _get_booster_profile(db, booster.id)
    )

    # If the booster has no completed OrderBooster records despite total_completed >= 3,
    # fall back to User.total_completed for the denominator
    if total_completions == 0:
        total_completions = booster.total_completed or 0

    # Pre-compute booster-level scores (order-independent)
    rating = _rating_score(booster.average_rating)
    workload = _workload_score(active_count)
    availability = _availability_score(booster.is_available)
    response_time = _response_time_score(avg_response_minutes)

    # Score each order
    booster_wow_roles = booster.wow_roles  # JSONB list[str] or None
    scored: list[RecommendationResult] = []
    for order in queue_orders:
        svc = order.service
        order_category = svc.category.value if svc else None

        specialty = _specialty_score(category_counts, total_completions, order_category)

        # Compute effective role template and filled roles for this order
        effective_template = order.role_template_override or (
            svc.role_template if svc else None
        )
        obs = order.order_boosters or []
        filled_roles = _compute_filled_roles(obs)
        role_match = _role_match_score(booster_wow_roles, effective_template, filled_roles)

        factor_scores = {
            "specialty": specialty,
            "rating": rating,
            "workload": workload,
            "availability": availability,
            "response_time": response_time,
            "role_match": role_match,
        }

        raw_score = compute_recommendation_score(
            specialty=specialty,
            rating=rating,
            workload=workload,
            availability=availability,
            response_time=response_time,
            role_match=role_match,
        )
        match_pct = min(100, max(0, round(raw_score * 100)))
        reasons = _top_reasons(factor_scores, order_category)

        scored.append(RecommendationResult(
            order=order,
            match_score=match_pct,
            reasons=reasons,
        ))

    # Sort by score descending, return top N
    scored.sort(key=lambda r: r.match_score, reverse=True)
    return scored[:limit]
