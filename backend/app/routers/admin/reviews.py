"""The reviews of the customers for the admins, who can hide one of them."""
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import case, func, select
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.models.user import User
from app.models.audit import AuditAction
from app.models.order import Order
from app.models.customer import Review
from app.permissions import require_permission, MANAGE_ORDERS
from app.services.audit_service import log_audit_event
from app.services.booster_stats import forget_reviews_of, refresh_average_ratings
from app.services.operations_service import about_them

router = APIRouter()


class HideReview(BaseModel):
    model_config = ConfigDict(strict=True)

    is_hidden: bool


def _hidden(review: Review) -> dict | None:
    """Since when it is out of the website, and who did it. Null: it is not."""
    return {"by": review.hidden_by.discord_username, "at": review.hidden_at.isoformat()} if review.hidden_at else None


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
        selectinload(Review.hidden_by),
        selectinload(Review.order).selectinload(Order.service),
    ).order_by(Review.created_at.desc(), Review.id.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(query)
    reviews = result.scalars().all()

    stats, did = await _stats(db), await about_them(db, admin, *(review.order_id for review in reviews))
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
            "hidden": _hidden(review),
            "is_about_them": review.order_id in did,  # another admin hides it
            "created_at": review.created_at.isoformat(),
            "updated_at": review.updated_at.isoformat() if review.updated_at else None,
        })

    return {
        "reviews": review_list,
        "total": stats["total_reviews"],
        "stats": stats,
    }


@router.put("/reviews/{review_id}/hidden")
async def set_hidden(
    review_id: UUID,
    data: HideReview,
    admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """Take a review out of the website and of the averages, or put it back. Who wrote it reads it as before."""
    review = await db.scalar(
        select(Review).options(selectinload(Review.hidden_by), selectinload(Review.order)).where(Review.id == review_id).with_for_update(of=Review)
    )
    if not review:
        raise HTTPException(status_code=404, detail="Review not found")
    if await about_them(db, admin, review.order_id):
        raise HTTPException(403, "You did this order, or led it, so another admin hides its review or shows it again.")

    # Another admin can have done it while this one looked at the list: it keeps who did it, and has one line
    boosters = []
    if data.is_hidden != (review.hidden_at is not None):
        review.hidden_at = datetime.now(timezone.utc).replace(tzinfo=None) if data.is_hidden else None
        review.hidden_by = admin if data.is_hidden else None
        boosters = await refresh_average_ratings(db, review)
        await log_audit_event(
            db, AuditAction.REVIEW_HIDDEN if data.is_hidden else AuditAction.REVIEW_SHOWN, user=admin, resource_type="review",
            resource_id=str(review.id), resource_name=review.order.order_number, details={"rating": review.rating},
        )
    answer = {"id": str(review.id), "hidden": _hidden(review)}
    await db.commit()
    if boosters:
        await forget_reviews_of(boosters)
    return answer


async def _stats(db: AsyncSession) -> dict:
    """Of all the reviews, and not of the page that is read. A hidden one is only one more of them: it counts in no average. What nobody has
    rated has no average: a zero would be the worst one."""
    scores = (Review.rating, Review.communication_rating, Review.speed_rating, Review.skill_rating)
    counts = Review.hidden_at.is_(None)
    row = (await db.execute(select(
        func.count(Review.id), *(func.avg(score).filter(counts) for score in scores),
        func.avg(case((Review.would_recommend, 100.0), else_=0.0)).filter(Review.would_recommend.is_not(None), counts),
    ))).one()
    total, rating, communication, speed, skill, recommend = row
    given = dict((await db.execute(select(Review.rating, func.count(Review.id)).where(counts).group_by(Review.rating))).all())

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
