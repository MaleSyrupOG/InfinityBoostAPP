"""Admin customer review listing endpoint."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.models.user import User
from app.models.order import Order
from app.models.customer import Review
from app.permissions import require_permission, MANAGE_ORDERS

router = APIRouter()


@router.get("/reviews")
async def list_all_reviews(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """List all customer reviews with detailed ratings (admin only)."""
    # EAGER LOAD all relationships to avoid N+1 queries
    query = select(Review).options(
        selectinload(Review.customer),
        selectinload(Review.booster),
        selectinload(Review.order).selectinload(Order.service),
    ).order_by(Review.created_at.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(query)
    reviews = result.scalars().all()

    review_list = []
    for review in reviews:
        # All data already loaded via selectinload - no extra queries!
        customer = review.customer
        booster = review.booster
        order = review.order
        service_name = order.sold_as(order.service) if order else None

        review_list.append({
            "id": str(review.id),
            "order_id": str(review.order_id),
            "order_number": order.order_number if order else None,
            "customer_id": str(review.customer_id),
            "customer_name": customer.discord_username if customer else "Unknown",
            "customer_avatar": customer.discord_avatar if customer else None,
            "booster_id": str(review.booster_id) if review.booster_id else None,
            "booster_name": booster.discord_username if booster else None,
            "booster_avatar": booster.discord_avatar if booster else None,
            "team_size": order.required_boosters if order else 1,
            "service_name": service_name or "Unknown",
            "rating": review.rating,
            "communication_rating": review.communication_rating,
            "speed_rating": review.speed_rating,
            "skill_rating": review.skill_rating,
            "would_recommend": review.would_recommend,
            "comment": review.comment,
            "is_public": review.is_public,
            "created_at": review.created_at.isoformat(),
            "updated_at": review.updated_at.isoformat() if review.updated_at else None,
        })

    # Calculate stats
    total_reviews = len(review_list)
    avg_rating = sum(r["rating"] for r in review_list) / total_reviews if total_reviews > 0 else 0
    avg_communication = sum(r["communication_rating"] for r in review_list if r["communication_rating"]) / len([r for r in review_list if r["communication_rating"]]) if any(r["communication_rating"] for r in review_list) else 0
    avg_speed = sum(r["speed_rating"] for r in review_list if r["speed_rating"]) / len([r for r in review_list if r["speed_rating"]]) if any(r["speed_rating"] for r in review_list) else 0
    avg_skill = sum(r["skill_rating"] for r in review_list if r["skill_rating"]) / len([r for r in review_list if r["skill_rating"]]) if any(r["skill_rating"] for r in review_list) else 0
    recommend_rate = len([r for r in review_list if r["would_recommend"]]) / len([r for r in review_list if r["would_recommend"] is not None]) * 100 if any(r["would_recommend"] is not None for r in review_list) else 0

    # Rating distribution
    rating_distribution = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}
    for r in review_list:
        rating_distribution[r["rating"]] = rating_distribution.get(r["rating"], 0) + 1

    return {
        "reviews": review_list,
        "stats": {
            "total_reviews": total_reviews,
            "average_rating": round(avg_rating, 2),
            "average_communication": round(avg_communication, 2),
            "average_speed": round(avg_speed, 2),
            "average_skill": round(avg_skill, 2),
            "recommend_rate": round(recommend_rate, 1),
            "rating_distribution": rating_distribution,
        },
    }
