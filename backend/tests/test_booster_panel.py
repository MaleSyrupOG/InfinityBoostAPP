"""What the panel of a booster reads: their completed orders, what they are owed and their place among the others.

Covers:
- The completed orders are one list, with the gold of each one, if it was paid and its stars. Its total is the one of Performance
- An order from before the places of the boosters says if an admin wrote down that it was paid by hand, and what they are owed counts it
- What somebody else was paid for an order is not theirs
- What is not paid yet says how much of it is on its way, on the web and in Discord, and Discord has the last ones of the same list
- The history of the payouts has only what ended, and its dates are the ones that it shows
- Their orders in Discord say which one waits for their answer
- Who ties for the first is the first, and each place is of the figure that the page shows
"""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import delete, select

from app.models.booster_payment import BoosterPayment, PaymentStatus as Payout
from app.models.customer import Review
from app.models.order import OrderBooster, OrderBoosterStatus, OrderStatus, PaymentStatus
from app.models.transaction import Transaction, TransactionType
from app.services.booster_stats import completed_jobs
from tests.test_roll_expiry import _now
from tests.test_team_invitations import _ok, as_user, person  # noqa: F401  fixtures
from tests.test_team_money import solo  # noqa: F401  a fixture

pytestmark = pytest.mark.asyncio(loop_scope="session")

LIST = "/orders/my-completed"
PLACES = "/orders/my-performance/places"


@pytest.fixture
def pays(db_session, admin_user):
    """A payout of a booster, in the state that the case needs."""
    async def make(booster, amount: int, status: Payout, *, ago: timedelta = timedelta(0), expires: timedelta = timedelta(hours=24), **more):
        payout = BoosterPayment(
            booster_id=booster.id, admin_id=admin_user.id, amount=amount, status=status, payment_code=f"PAY-{uuid.uuid4().hex[:8].upper()}",
            created_at=_now() - ago, expires_at=_now() - ago + expires, **more,
        )
        db_session.add(payout)
        await db_session.commit()
        return payout
    return make


# ----------------------------------------------------------------------------------------- the completed orders


async def test_a_completed_order_says_its_gold_if_it_was_paid_and_its_stars(solo, person, as_user, customer_user, db_session):  # noqa: F811
    booster = await person("Bruna")
    paid = await solo(booster, payout_amount=65000, payment_status=PaymentStatus.PAID, completed_at=_now() - timedelta(hours=2))
    owed = await solo(booster, payout_amount=32500, completed_at=_now() - timedelta(hours=1))
    db_session.add(Review(order_id=paid.id, customer_id=customer_user.id, booster_id=booster.id, rating=4))
    await db_session.commit()

    read = await _ok(as_user(booster).get(LIST))

    assert [(one["order_number"], one["gold_amount"], one["status"], one["rating"]) for one in read["jobs"]] == [
        (owed.order_number, 32500, "pending", None), (paid.order_number, 65000, "confirmed", 4),
    ]
    first = read["jobs"][0]
    assert (first["order_id"], first["run_number"], first["character_name"], first["character_realm"]) == (
        str(owed.id), None, owed.character_name, owed.character_realm,
    )


async def test_the_total_is_the_one_of_performance_and_the_pages_have_all_of_them(solo, person, as_user, db_session):  # noqa: F811
    booster = await person("Constância")
    made = [await solo(booster, payout_amount=1000 + n, completed_at=_now() - timedelta(minutes=n)) for n in range(5)]
    booster.total_completed = 5
    await db_session.commit()

    pages = [await _ok(as_user(booster).get(LIST, params={"page": page, "page_size": 2})) for page in (1, 2, 3, 4)]

    assert [[one["order_number"] for one in page["jobs"]] for page in pages] == [
        [order.order_number for order in made[start:start + 2]] for start in (0, 2, 4, 6)
    ]
    performance = await _ok(as_user(booster).get("/orders/my-performance"))
    assert {page["total"] for page in pages} == {5} == {performance["total_completions"]}
    assert "recent_completions" not in performance
    # All the ones that My Orders shows are one request, up to these
    assert len((await _ok(as_user(booster).get(LIST, params={"page_size": 1000})))["jobs"]) == 5


async def test_only_what_they_completed_is_there(solo, person, as_user, db_session):  # noqa: F811
    booster, other = await person("Bruna"), await person("Other")
    done = await solo(booster, payout_amount=1000)
    await solo(booster, OrderStatus.IN_PROGRESS, status=OrderBoosterStatus.ACTIVE)
    await solo(booster, OrderStatus.CANCELLED, payout_amount=1000)  # a place of before could say completed in one that was not
    left = await solo(booster, status=OrderBoosterStatus.REASSIGNED)
    left.booster_id = other.id
    await db_session.commit()

    read = await _ok(as_user(booster).get(LIST))

    assert ([one["order_number"] for one in read["jobs"]], read["total"]) == ([done.order_number], 1)
    assert [one["order_number"] for one in (await _ok(as_user(other).get(LIST)))["jobs"]] == [left.order_number]


@pytest.fixture
def sums(as_user, bot_client):  # noqa: F811
    """The completed orders of a booster, and what they are owed, were paid and earned: the web and Discord say the same."""
    async def read(booster) -> tuple[list[tuple], tuple]:
        jobs, earned = [await _ok(as_user(booster).get(path)) for path in (LIST, "/orders/my-earnings")]
        told = await _ok(bot_client.get(f"/bot/boosters/{booster.discord_id}"))
        assert told["recent_entries"] == jobs["jobs"][:5] and earned.items() <= told.items()
        return [(one["order_number"], one["gold_amount"], one["status"]) for one in jobs["jobs"]], tuple(
            earned[figure] for figure in ("pending_earnings", "confirmed_earnings", "lifetime_earnings")
        )
    return read


async def test_an_order_from_before_the_places_says_if_it_was_paid_by_hand(solo, person, sums, admin_user, db_session):  # noqa: F811
    booster = await person("Veteran")
    order = await solo(booster)  # without a place

    gold = order.total_gold * 65 // 100
    assert await sums(booster) == ([(order.order_number, gold, "pending")], (gold, 0, gold))

    db_session.add(Transaction(
        order_id=order.id, type=TransactionType.PAYOUT, gold_amount=gold, character_received="Bruna", realm_received="Draenor", confirmed_by=admin_user.id,
    ))
    await db_session.commit()
    assert await sums(booster) == ([(order.order_number, gold, "confirmed")], (0, gold, gold))


async def test_what_somebody_else_was_paid_for_an_order_is_not_theirs(solo, person, sums, db_session):  # noqa: F811
    """Discord used to name another booster for an order and to leave the one they replaced with their place, which ended with it."""
    first, second = await person("First"), await person("Second")
    order = await solo(first, payout_amount=32500, payment_status=PaymentStatus.PAID)
    order.booster_id = second.id
    await db_session.commit()

    gold = order.total_gold * 65 // 100
    assert await sums(first) == ([(order.order_number, 32500, "confirmed")], (0, 32500, 32500))
    assert await sums(second) == ([(order.order_number, gold, "pending")], (gold, 0, gold))


async def test_a_customer_does_not_read_the_list(customer_client):
    for path in (LIST, PLACES):
        assert (await customer_client.get(path)).status_code == 403


# --------------------------------------------------------------------------------------------- what they are owed


async def test_what_is_not_paid_yet_says_how_much_is_on_its_way(solo, person, as_user, pays, bot_client):  # noqa: F811
    booster = await person("Bruna")
    for n in range(6):
        await solo(booster, payout_amount=10000 + n, completed_at=_now() - timedelta(minutes=n))
    await solo(booster, payout_amount=500, payment_status=PaymentStatus.PAID, completed_at=_now() - timedelta(days=1))
    sent = {"sent_at": _now()}
    for amount, status, more in (
        (1, Payout.PENDING, {}), (20, Payout.AWAITING_CONFIRMATION, sent), (300, Payout.EXPIRED, sent),  # its gold was sent
        (4000, Payout.CONFIRMED, sent), (50000, Payout.CANCELLED, {}), (600000, Payout.EXPIRED, {}),
        (7000000, Payout.PENDING, {"ago": timedelta(days=2)}),  # nobody sent it in time
    ):
        await pays(booster, amount, status, **more)

    web = await _ok(as_user(booster).get("/orders/my-earnings"))
    discord = await _ok(bot_client.get(f"/bot/boosters/{booster.discord_id}"))

    for read in (web, discord):
        assert (read["pending_earnings"], read["on_its_way"], read["confirmed_earnings"], read["lifetime_earnings"]) == (60015, 321, 500, 60515)
    assert "recent_entries" not in web
    # The last five of the same list
    assert discord["recent_entries"] == (await _ok(as_user(booster).get(LIST)))["jobs"][:5]
    assert [one["gold_amount"] for one in discord["recent_entries"]] == [10000, 10001, 10002, 10003, 10004]


HISTORY = "/booster-payments/my-history"


async def test_the_history_has_only_what_ended(person, as_user, pays):  # noqa: F811
    booster = await person("Bruna")
    sent = {"sent_at": _now()}
    for amount, status, more in (
        (1, Payout.PENDING, {}), (2, Payout.AWAITING_CONFIRMATION, sent), (3, Payout.EXPIRED, sent),
        (4, Payout.CONFIRMED, {**sent, "confirmed_at": _now()}), (5, Payout.CANCELLED, {}), (6, Payout.EXPIRED, {}),
        (7, Payout.PENDING, {"ago": timedelta(days=2)}),
    ):
        await pays(booster, amount, status, **more)

    ended = await _ok(as_user(booster).get(HISTORY))
    waiting = await _ok(as_user(booster).get("/booster-payments/my-payments"))

    assert ({one["amount"]: one["status"] for one in ended["payments"]}, ended["total"]) == (
        {4: "confirmed", 5: "cancelled", 6: "expired", 7: "expired"}, 4,
    )
    assert {one["amount"] for one in waiting["pending"]} == {1, 2, 3}  # and what waits is in the other one, whole
    assert "summary" not in ended


async def test_the_days_of_the_history_are_the_ones_that_it_shows(person, as_user, pays):  # noqa: F811
    """The day that a payout was confirmed, that its code ran out, or that one that was cancelled was opened."""
    booster, day = await person("Bruna"), timedelta(days=1)
    await pays(booster, 1, Payout.CONFIRMED, ago=10 * day, sent_at=_now() - 9 * day, confirmed_at=_now() - 3 * day)
    await pays(booster, 2, Payout.EXPIRED, ago=5 * day)  # ran out four days ago
    await pays(booster, 3, Payout.CANCELLED, ago=2 * day)

    async def since(days: int) -> list[int]:
        moment = (_now() - days * day - timedelta(hours=1)).isoformat() + "Z"
        return [one["amount"] for one in (await _ok(as_user(booster).get(HISTORY, params={"from_date": moment})))["payments"]]

    assert [await since(days) for days in (1, 2, 3, 4)] == [[], [3], [3, 1], [3, 1, 2]]


async def test_their_orders_in_discord_say_which_one_waits_for_their_answer(solo, person, bot_client):  # noqa: F811
    """The web has it in a group of its own, and here it was "Confirmed", as one that they had accepted."""
    booster = await person("Bruna")
    won = await solo(booster, OrderStatus.CONFIRMED, status=OrderBoosterStatus.INVITED)
    taken = await solo(booster, OrderStatus.CONFIRMED, status=OrderBoosterStatus.ACCEPTED)
    named = await solo(booster, OrderStatus.CONFIRMED)

    read = (await _ok(bot_client.get(f"/bot/boosters/{booster.discord_id}/orders")))["orders"]

    assert {one["order_number"]: one["pending_acceptance"] for one in read} == {
        won.order_number: True, taken.order_number: False, named.order_number: False,
    }


# ----------------------------------------------------------------------------------- their place among the others


async def test_who_ties_for_the_first_is_the_first(solo, person, as_user, customer_user, db_session):  # noqa: F811
    await db_session.execute(delete(Review))
    await db_session.execute(delete(OrderBooster))
    boosters = [await person(name) for name in ("Ana", "Bea", "Cruz", "Dana")]
    for booster, orders, rating, minutes in zip(boosters, (3, 3, 2, 1), (5, 4, 5, None), (5, 5, 1, 30)):
        for _ in range(orders):
            order = await solo(booster, payout_amount=1, invited_at=_now() - timedelta(minutes=minutes), accepted_at=_now())
        if rating:
            db_session.add(Review(order_id=order.id, customer_id=customer_user.id, booster_id=booster.id, rating=rating))
        booster.total_completed = orders
    for booster in boosters:  # the same minutes to the microsecond: a tie
        minutes = dict(zip(boosters, (5, 5, 1, 30)))[booster]
        for place in await db_session.scalars(select(OrderBooster).where(OrderBooster.booster_id == booster.id)):
            place.invited_at = place.accepted_at - timedelta(minutes=minutes)
    await db_session.commit()

    read = [await _ok(as_user(booster).get(PLACES)) for booster in boosters]

    def said(figure: str) -> list:
        return [body[figure] and (body[figure]["place"], body[figure]["of"]) for body in read]

    assert said("completions") == [(1, 4), (1, 4), (3, 4), (4, 4)]
    assert said("rating") == [(1, 3), (3, 3), (1, 3), None]  # nobody reviewed the last one, and it is not that they are worse
    assert said("response_time") == [(2, 4), (2, 4), (1, 4), (4, 4)]
    assert said("acceptance_rate") == [(1, 4)] * 4  # 100% of them: it said "Top 67%"


async def test_each_place_is_of_the_figure_that_the_page_shows(solo, person, as_user, db_session):  # noqa: F811
    """A veteran with orders from before the places had none, and a place of before could say completed in an order that was not."""
    await db_session.execute(delete(OrderBooster))
    veteran, other, never = boosters = [await person(name) for name in ("Veteran", "Other", "Never")]

    async def answers(booster, minutes: int, order_status=OrderStatus.COMPLETED, **place) -> None:
        await solo(booster, order_status, payout_amount=1, invited_at=_now() - timedelta(minutes=minutes), accepted_at=_now(), **place)

    for _ in range(3):
        await solo(veteran)
    await answers(veteran, 20, OrderStatus.IN_PROGRESS, status=OrderBoosterStatus.ACTIVE)
    await answers(other, 10)
    for _ in range(3):
        await answers(other, 50, OrderStatus.CANCELLED)
    await answers(never, 1, OrderStatus.CANCELLED)
    for booster in boosters:
        booster.total_completed = await db_session.scalar(completed_jobs(booster.id))
    await db_session.commit()

    shown = [await _ok(as_user(booster).get("/orders/my-performance")) for booster in boosters]
    places = [await _ok(as_user(booster).get(PLACES)) for booster in boosters]

    assert [(figures["total_completions"], place["completions"]) for figures, place in zip(shown, places)] == [
        (3, {"place": 1, "of": 2}), (1, {"place": 2, "of": 2}), (0, None),
    ]
    assert [(figures["avg_response_time_minutes"], place["response_time"]) for figures, place in zip(shown, places)] == [
        (20.0, {"place": 1, "of": 2}), (40.0, {"place": 2, "of": 2}), (1.0, None),  # nobody has completed anything there
    ]
