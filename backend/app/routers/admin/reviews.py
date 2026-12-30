"""Admin customer review listing endpoint."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import case, func, select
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
    ).order_by(Review.created_at.desc(), Review.id.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(query)
    reviews = result.scalars().all()

    stats = await _stats(db)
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
            "team_size": order.team_size if order else 1,
            "service_name": service_name,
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

    return {
        "reviews": review_list,
        "total": stats["total_reviews"],
        "stats": stats,
    }


async def _stats(db: AsyncSession) -> dict:
    """Of all the reviews, and not of the page that is read. What nobody has rated has no average: a zero would be the worst one."""
    scores = (Review.rating, Review.communication_rating, Review.speed_rating, Review.skill_rating)
    row = (await db.execute(select(
        func.count(Review.id), *(func.avg(score) for score in scores), func.avg(case((Review.would_recommend, 100.0), else_=0.0)).filter(
            Review.would_recommend.is_not(None),
        ),
    ))).one()
    total, rating, communication, speed, skill, recommend = row
    given = dict((await db.execute(select(Review.rating, func.count(Review.id)).group_by(Review.rating))).all())

    def average(value, digits: int = 2) -> float | None:
        return None if value is None else round(float(value), digits)

    return {
        "total_reviews": total,
        "average_rating": average(rating),
        "average_communication": average(communication),
        "average_speed": average(speed),
        "average_skill": average(skill),
        "recommend_rate": average(recommend, 1),
        "rating_distribution": {stars: given.get(stars, 0) for stars in range(1, 6)},
    }
