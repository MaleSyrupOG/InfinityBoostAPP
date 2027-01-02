"""What the figures of a booster count: the orders they really completed, their reviews and their answers."""
import logging
from collections.abc import Sequence
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import and_, distinct, exists, func, or_, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.customer import Review
from app.models.order import SENT, BoosterRole, Order, OrderBooster, OrderBoosterStatus, OrderStatus
from app.models.user import User
from app.redis import redis_client

logger = logging.getLogger(__name__)

# A seat that was only offered (INVITED), turned down (DECLINED) or handed over
# (REASSIGNED) earns no credit. ACCEPTED and ACTIVE are listed because the count
# runs when the order closes, just before the settlement marks them COMPLETED.
CREDITED_SEATS = (
    OrderBoosterStatus.ACCEPTED,
    OrderBoosterStatus.ACTIVE,
    OrderBoosterStatus.COMPLETED,
)


def job():
    """Column for a query on Order: which job it is of. The seats of a raid run are one: whoever finished it played one night."""
    return func.coalesce(Order.raid_run_id, Order.id)


def jobs():
    """How many of them there are."""
    return func.count(distinct(job()))


def _asked_for_it():
    """Condition on OrderBooster: they answered for the order. Nobody is asked for each seat of a raid run: they signed up for all of it."""
    return ~exists().where(Order.id == OrderBooster.order_id, Order.raid_run_id.is_not(None)).correlate(OrderBooster)


def counts_for_acceptance():
    """Which places count for the acceptance rate, whether they were accepted or not.

    Not the ones handed over, nor an invitation that Discord could not deliver and nobody
    answered. The winner of a roll has no `delivery`: they rolled for the order.
    """
    return and_(
        OrderBooster.status != OrderBoosterStatus.REASSIGNED,
        or_(OrderBooster.delivery.is_(None), OrderBooster.delivery == SENT), _asked_for_it(),
    )


def was_accepted():
    """The ones of them that somebody took."""
    return and_(OrderBooster.status.in_(CREDITED_SEATS), _asked_for_it())


def minutes_to_answer():
    """Column for a query on OrderBooster: how long somebody takes to answer. None if nobody ever asked them.

    A place that was given and not offered has the same moment in both dates: whoever leads a team, and whoever an
    admin names. The orders of before can have microseconds between them, and nobody answers within a second.
    """
    answer = OrderBooster.accepted_at - OrderBooster.invited_at
    return func.avg(func.extract("epoch", answer) / 60.0).filter(answer > timedelta(seconds=1))


async def led_by(db: AsyncSession, order: Order):
    """Who a review or a dispute of an order names: its booster, or whoever led its raid run, once it is closed."""
    if order.takes_a_booster:
        return order.booster_id
    return await db.scalar(select(OrderBooster.booster_id).where(OrderBooster.order_id == order.id, OrderBooster.role == BoosterRole.LEAD))


def on_the_website():
    """Condition on Review: anybody can read it. Its customer left it public, and no admin has hidden it."""
    return and_(Review.is_public, Review.hidden_at.is_(None))


def review_of_place():
    """Condition to join a finished place with the review of its order, if it counts for that booster (review_credits).

    The query needs Order too.
    """
    return and_(
        Review.order_id == OrderBooster.order_id, Review.hidden_at.is_(None),
        or_(Order.required_boosters > 1, Review.booster_id == OrderBooster.booster_id),
    )


def review_credits(also_hidden: bool = False):
    """Who each review counts for: a row with review_id, booster_id and rating for every booster who finished the order.
    One that an admin hid counts for nobody. `also_hidden`: who it is of.

    A review is of the whole team. Whoever left it before the end finished nothing. An order for one booster is of
    the one that its review names: Discord used to leave whoever they replaced with their place, which ended with it.
    So is a team from before the places of the boosters.
    """
    finished = (
        OrderBooster.order_id == Review.order_id, OrderBooster.status == OrderBoosterStatus.COMPLETED,
        Review.order_id.in_(select(Order.id).where(Order.required_boosters > 1)),
    )
    counts = [] if also_hidden else [Review.hidden_at.is_(None)]
    return union_all(
        select(Review.id.label("review_id"), OrderBooster.booster_id, Review.rating).join(OrderBooster, and_(*finished)).where(*counts),
        select(Review.id, Review.booster_id, Review.rating).where(
            Review.booster_id.isnot(None), ~select(OrderBooster.id).where(*finished).correlate(Review).exists(), *counts,
        ),
    ).subquery("review_credits")


async def refresh_average_ratings(db: AsyncSession, review: Review) -> list[User]:
    """Average again the reviews of everybody this one is of, and return them. Without any there is no average. Call it before the commit.

    Their rows are locked first, always in the same order: with two reviews at once, the second one waits and then
    counts the first. Who they are is asked before that: PostgreSQL looks at the condition of a lock again after the wait,
    and with this question in it, it can leave out the one it waited for.
    """
    await db.flush()
    whose = review_credits(also_hidden=True)
    return await average_again(db, (await db.scalars(select(whose.c.booster_id).where(whose.c.review_id == review.id))).all())


async def average_again(db: AsyncSession, ids: Sequence[UUID]) -> list[User]:
    """The same for these boosters: a place that they get in an order later brings its reviews too."""
    credits = review_credits()
    boosters = list(await db.scalars(
        select(User).where(User.id.in_(ids)).order_by(User.id).with_for_update(key_share=True).execution_options(populate_existing=True)
    ))
    averages = dict((await db.execute(
        select(credits.c.booster_id, func.avg(credits.c.rating))
        .where(credits.c.booster_id.in_([booster.id for booster in boosters])).group_by(credits.c.booster_id)
    )).all())
    for booster in boosters:
        average = averages.get(booster.id)
        booster.average_rating = None if average is None else float(average)
    return boosters


REVIEWS_KEPT = 300  # seconds that the public page of a booster keeps their reviews


async def reviews_key(booster_id: UUID) -> str:
    """How the name of what that page keeps begins, until one of the reviews changes (forget_reviews_of)."""
    return f"booster:reviews:{booster_id}:{await redis_client.get(f'booster:reviews-changed:{booster_id}') or 0}"


async def forget_reviews_of(boosters: list[User]) -> None:
    """Their public pages keep the reviews for five minutes. What has changed is seen now: call it after the commit.

    From now on they are kept under another name. Whoever was reading the old ones at this moment leaves them where nobody looks.
    """
    try:
        for booster in boosters:
            # For longer than anything under the old name
            await redis_client.setex(f"booster:reviews-changed:{booster.id}", 2 * REVIEWS_KEPT, uuid4().hex)
    except Exception as e:
        logger.error("Failed to invalidate booster reviews cache: %s", e, exc_info=True)


def completed_by(booster_id):
    """Condition for a query on Order: the ones that somebody completed, where they hold a credited seat or that are theirs.
    `booster_id`: of one account, or a column of a query."""
    credited_seat = exists().where(
        OrderBooster.order_id == Order.id, OrderBooster.booster_id == booster_id, OrderBooster.status.in_(CREDITED_SEATS),
    ).correlate(Order, User)
    return and_(Order.status == OrderStatus.COMPLETED, or_(Order.booster_id == booster_id, credited_seat))


def completed_jobs(booster_id):
    """How many jobs somebody completed: their orders, and each raid run once."""
    return select(jobs()).select_from(Order).where(completed_by(booster_id))


async def refresh_completed_counts(db: AsyncSession, order: Order) -> None:
    """Recount ``total_completed`` for every booster attached to ``order``.

    Call it when the order becomes COMPLETED. It counts instead of adding one,
    so calling it twice, or after a missed update, still leaves the right number.
    """
    await db.flush()

    booster_ids = set(
        await db.scalars(select(OrderBooster.booster_id).where(OrderBooster.order_id == order.id))
    )
    if order.booster_id:
        booster_ids.add(order.booster_id)
    if not booster_ids:
        return

    rows = await db.execute(
        select(User, completed_jobs(User.id).correlate(User).scalar_subquery()).where(User.id.in_(booster_ids))
    )
    for user, completed in rows.all():
        user.total_completed = completed
    await db.flush()
