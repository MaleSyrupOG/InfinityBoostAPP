"""Which booster the app recommends for an order, and why.

Four things are known of a booster, and each one is worth some points. They add up to 100, and whoever has more goes first. It is
a sum and not a model that learnt something: the same data gives always the same list, and every booster comes with the points
that they got for each thing, so an admin can see why and choose somebody else. It does not know everything: an average of one
review counts as much as one of forty.

Assign Booster and the page of Operations read their list from here. tests/test_booster_ranking.py has examples of who wins.
"""
from dataclasses import dataclass

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order import Order, OrderBooster
from app.models.user import BOOSTER_SPECIALTIES, User
from app.permissions import who_does_not_do_it
from app.wording import percent
from app.services.assignment_service import why_unfit
from app.services.booster_stats import minutes_to_answer
from app.services.operations_service import current_orders_of
from app.services.recommendation_service import FAST_RESPONSE_MINUTES, SLOW_RESPONSE_MINUTES

# Who is not recommended, whatever their points say: they are at the end of the list
MIN_RATING = 4.0
MAX_ORDERS = 5


@dataclass(frozen=True, slots=True)
class Factor:
    name: str
    points: int  # the most that it gives
    about: str  # for the admins, on the page of Operations


# The only place that has them. What a booster does weighs most, but less than the reviews and the workload together: somebody good
# and free goes before a specialist with bad reviews who has no time. How fast they answer only decides between similar boosters.
FACTORS = {
    "specialty": Factor(
        "Specialty", 35,
        "What they say that they boost. All the points if the order is of that kind, and none if it is of another.",
    ),
    "rating": Factor("Rating", 30, f"The average of their reviews: no points with {MIN_RATING} stars, all of them with 5.0."),
    "workload": Factor("Workload", 20, f"The orders that they have now, alone or in a team. All the points with none, no points with {MAX_ORDERS}."),
    "response": Factor(
        "Response", 15,
        f"How long they take to answer, as Booster Performance measures it. All the points up to {FAST_RESPONSE_MINUTES:.0f} minutes, "
        f"no points from {SLOW_RESPONSE_MINUTES:.0f}.",
    ),
}

# The part of the points for what nobody knows yet: the middle. With nothing, whoever starts would never be recommended, and without
# orders nobody gets reviews. With all of it, it would be better to have no reviews than good ones. So a new booster goes behind who
# has shown that they are good, and before who has shown the opposite.
UNKNOWN = 0.5
ABOUT_UNKNOWN = (
    f"What nobody knows yet gives {percent(UNKNOWN * 100)} of its points: whoever starts goes behind who has shown that they are good, and "
    "before who has shown the opposite."
)


def _between(value: float, worst: float, best: float) -> float:
    """Where it is from the worst (0) to the best (1), and never out of them."""
    return min(1.0, max(0.0, (value - worst) / (best - worst)))


def what_is_known(
    wanted: set[str], specialties: set[str], rating: float | None, orders: int, minutes: float | None,
) -> dict[str, float | None]:
    """How good a booster is in each thing for an order that asks for `wanted`, from 0 to 1. None: nobody knows.

    The rating starts at the minimum and not at one star: whoever is under it is not recommended, so the middle of the scale has to
    be the middle of the ones who can be.
    """
    return {
        # A pack can ask for two kinds of service: it is the part of them that they do
        "specialty": len(wanted & specialties) / len(wanted) if wanted and specialties else None,
        "rating": None if rating is None else _between(rating, MIN_RATING, 5.0),
        "workload": _between(orders, MAX_ORDERS, 0),
        "response": None if minutes is None else _between(minutes, SLOW_RESPONSE_MINUTES, FAST_RESPONSE_MINUTES),
    }


def points(known: dict[str, float | None]) -> dict[str, float]:
    """What each thing gives. The score is their sum, so what an admin reads adds up."""
    return {key: round(factor.points * (UNKNOWN if known[key] is None else known[key]), 1) for key, factor in FACTORS.items()}


def asked_by(order: Order) -> set[str]:
    """The kinds of service of an order: more than one in a pack. Empty if no booster can say that they do it, as a Custom Order.

    The order comes with its service, or with the ones of its pack.
    """
    services = [item.service for item in order.bundle.items] if order.bundle else [order.service]
    return {service.category.value.lower() for service in services if service} & set(BOOSTER_SPECIALTIES)


async def rank_boosters(db: AsyncSession, wanted: set[str], order: Order | None = None) -> list[dict]:
    """Every booster who is available, the best one first. With an order, only whoever the API would let have it."""
    answers = (
        select(OrderBooster.booster_id, minutes_to_answer().label("minutes")).group_by(OrderBooster.booster_id).subquery()
    )
    rows = await db.execute(
        select(User, answers.c.minutes).outerjoin(answers, answers.c.booster_id == User.id).where(
            or_(User.roles.contains(["booster"]), User.roles.contains(["admin"])), User.is_available, User.is_banned.is_(False),
        )
    )
    ranked, found = [], rows.all()
    out = await who_does_not_do_it(db, order, *(booster for booster, _ in found)) if order else set()
    for booster, minutes in found:
        if order and (booster.id in out or why_unfit(order, booster)):
            continue
        orders, rating = await current_orders_of(db, booster.id), booster.average_rating
        known = what_is_known(wanted, set(booster.specialties), rating, orders, None if minutes is None else float(minutes))
        given = points(known)
        is_full, is_under = orders >= MAX_ORDERS, rating is not None and rating < MIN_RATING
        ranked.append({
            "booster_id": str(booster.id),
            "booster_name": booster.discord_username,
            "booster_avatar": booster.discord_avatar,
            "score": round(sum(given.values()), 1),
            "points": given,
            "unknown": [key for key, value in known.items() if value is None],
            "rating": round(rating, 2) if rating is not None else None,
            "total_orders": booster.total_completed or 0,
            "current_orders": orders,
            "max_concurrent": MAX_ORDERS,
            "has_specialty": bool(known["specialty"]),
            "at_capacity": is_full,
            "below_min_rating": is_under,
            "is_eligible": not is_full and not is_under,
            "flags": {"top_choice": False, "capacity_warning": orders >= MAX_ORDERS - 1},
        })
    # The name only so that two with the same points do not change places
    ranked.sort(key=lambda one: (not one["is_eligible"], -one["score"], one["booster_name"]))
    if ranked and ranked[0]["is_eligible"]:
        ranked[0]["flags"]["top_choice"] = True
    return ranked
