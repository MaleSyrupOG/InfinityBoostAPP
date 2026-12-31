"""How the commission of each order is: not done yet, waiting to be paid or paid. The web and Discord say the same.

Covers:
- Each order of the list says it, with what of it was paid already, and one that gives nothing says nothing
- The three totals are the sum of those orders, and what waits to be paid is what is unpaid: an order that goes on is not in it
- A payout that was sent waits until its advertiser confirms it, and one that is a part of its orders pays the oldest ones first
- An order that is completed while the list is read is not paid because of that
- The filters: by the state of the commission, by the one of the order, also cancelled, and the two at once
- The list has all of the orders, each one once, however many there are
- The other cases, with what an advertiser kept or paid back, are in test_advertiser_collects.py (money and sections)
"""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from app.models.advertiser_payment import AdvertiserPayment
from app.models.order import OrderStatus
from app.services import commission_service
from tests.test_advertiser_rates import _order, seller  # noqa: F401  a fixture

pytestmark = pytest.mark.asyncio(loop_scope="session")

ORDERS = "/advertiser/orders"
GIVES = 20_000  # each order of 100,000g, at the rate that it saved


@pytest.fixture
def sold(db_session, customer_user, seller):  # noqa: F811
    """An order of the seller, made so many days ago."""
    async def make(status: OrderStatus, days: int = 0, **values):
        order = _order(customer_user, seller, status=status, **{"advertiser_commission_rate_bp": 2000, **values})
        order.created_at -= timedelta(days=days)
        order.completed_at = order.created_at if status == OrderStatus.COMPLETED else None
        db_session.add(order)
        await db_session.commit()
        return order
    return make


@pytest.fixture
def pays(db_session, admin_user, seller):  # noqa: F811
    async def make(amount: int, *orders, status: str = "confirmed"):
        payout = AdvertiserPayment(
            advertiser_id=seller.id, admin_id=admin_user.id, amount=amount, status=status, order_ids=json.dumps([str(one.id) for one in orders]),
            sent_at=orders[0].created_at,
        )
        db_session.add(payout)
        await db_session.commit()
        return payout
    return make


@pytest.fixture
def read(advertiser_client, bot_client, seller):  # noqa: F811
    async def ask(**asked) -> dict:
        answer = await advertiser_client.get(ORDERS, params={"page_size": 100, **asked})
        assert answer.status_code == 200, answer.text
        return answer.json()

    async def totals() -> dict:
        """The three totals, the same on the two sides, once it is checked that they are the sum of the orders."""
        web = (await advertiser_client.get("/advertiser/earnings")).json()
        discord = (await bot_client.get(f"/bot/advertiser/earnings/{seller.discord_id}")).json()
        assert web["commissions"] == discord["commissions"] and web["commissions"]["waiting"] == web["unpaid"]
        orders = (await ask())["orders"]
        left = [(one["commission_state"], one["advertiser_cut"] - one["commission_paid"]) for one in orders]
        assert web["commissions"] == {
            **{state: sum(gold for its, gold in left if its == state) for state in ("not_done", "waiting")},
            "paid": sum(one["commission_paid"] for one in orders),
        }
        in_discord = (await bot_client.get(f"/bot/advertiser/orders/{seller.discord_id}")).json()["orders"]
        assert {one["order_number"]: (one["commission_state"], one["commission_paid"]) for one in in_discord} == {
            one["order_number"]: (one["commission_state"], one["commission_paid"]) for one in orders}
        return web["commissions"]
    ask.totals = totals
    return ask


async def test_each_order_says_how_its_commission_is_and_the_totals_are_their_sum(sold, pays, read):
    """An order in progress was in "Confirmed", with what is unpaid, and the two numbers were not the same."""
    going_on = [await sold(status) for status in (OrderStatus.PENDING, OrderStatus.CONFIRMED, OrderStatus.ROLLING, OrderStatus.IN_PROGRESS)]
    paid, half, waits = [await sold(OrderStatus.COMPLETED, days) for days in (3, 2, 1)]
    cancelled, gave_back = await sold(OrderStatus.CANCELLED), await sold(OrderStatus.COMPLETED, gold_paid=0)
    await pays(30_000, paid, half)

    states = {one["order_number"]: (one["commission_state"], one["advertiser_cut"], one["commission_paid"]) for one in (await read())["orders"]}

    assert states == {
        **{one.order_number: ("not_done", GIVES, 0) for one in going_on},
        paid.order_number: ("paid", GIVES, GIVES), half.order_number: ("waiting", GIVES, 10_000), waits.order_number: ("waiting", GIVES, 0),
        cancelled.order_number: (None, 0, 0), gave_back.order_number: (None, 0, 0),
    }
    assert await read.totals() == {"not_done": 4 * GIVES, "waiting": 30_000, "paid": 30_000}


async def test_a_payout_waits_until_its_advertiser_confirms_it(sold, pays, read, db_session):
    done = await sold(OrderStatus.COMPLETED)
    sent = await pays(GIVES, done, status="awaiting_confirmation")
    assert await read.totals() == {"not_done": 0, "waiting": GIVES, "paid": 0}

    sent.status = "confirmed"
    await db_session.commit()

    assert await read.totals() == {"not_done": 0, "waiting": 0, "paid": GIVES}


async def test_more_gold_than_they_earned_is_no_commission(sold, pays, read, advertiser_client):
    """It is what they owe, which is said apart."""
    done = await sold(OrderStatus.COMPLETED)
    await pays(50_000, done)

    assert await read.totals() == {"not_done": 0, "waiting": 0, "paid": GIVES}
    assert (await advertiser_client.get("/advertiser/earnings")).json()["owes"] == 30_000


async def test_an_order_that_is_completed_while_they_are_read_is_not_paid(sold, seller, db_session, monkeypatch):  # noqa: F811
    """What is left of the completed ones and how each order is are two queries, and it can end between them."""
    order, read_what_is_left = await sold(OrderStatus.IN_PROGRESS), commission_service.waiting_commissions

    async def and_it_ends(*args, **kwargs):
        left = await read_what_is_left(*args, **kwargs)
        order.status = OrderStatus.COMPLETED
        await db_session.commit()
        return left
    monkeypatch.setattr(commission_service, "waiting_commissions", and_it_ends)

    its = (await commission_service.commissions(db_session, seller))[order.id]
    assert (its.state, its.gold, its.paid) == (commission_service.CommissionState.NOT_DONE, GIVES, 0)
    its = (await commission_service.commissions(db_session, seller))[order.id]
    assert (its.state, its.gold, its.paid) == (commission_service.CommissionState.WAITING, GIVES, 0)


async def test_the_filters_of_the_list(sold, pays, read, advertiser_client):
    going_on, cancelled = await sold(OrderStatus.IN_PROGRESS, 1), await sold(OrderStatus.CANCELLED, 2)
    waits, half, paid = [await sold(OrderStatus.COMPLETED, days) for days in (3, 4, 5)]
    await pays(30_000, half, paid)

    async def found(**asked) -> tuple[list[str], int]:
        page = await read(**asked)
        return [one["order_number"] for one in page["orders"]], page["total"]

    def these(*orders) -> tuple[list[str], int]:
        return [one.order_number for one in orders], len(orders)

    assert await found(commission="not_done") == these(going_on)
    assert await found(commission="waiting") == these(waits, half)
    assert await found(commission="paid") == these(half, paid)  # what of it was paid is there too
    assert await found(status="cancelled") == these(cancelled)
    assert await found(status="completed", commission="paid") == these(half, paid)
    assert await found(status="in_progress", commission="paid") == these()
    assert (await advertiser_client.get(ORDERS, params={"commission": "confirmed"})).status_code == 422


async def test_the_pages_have_all_of_the_orders_each_one_once(sold, read):
    """Some were booked at the same moment, as the ones of a file."""
    made = [await sold(OrderStatus.PENDING, days) for days in (1, 1, 1, 2, 2)]
    for order in made:
        order.created_at = made[0].created_at

    pages = [await read(page=page, page_size=2) for page in (1, 2, 3, 4)]

    # Each page is another query: what is the same for its order needs one of its own, or it could be in two pages or in none
    assert [one["id"] for page in pages for one in page["orders"]] == sorted(str(one.id) for one in made)
    assert {page["total"] for page in pages} == {5}


async def test_the_orders_and_their_commissions_are_one_list(advertiser_client, customer_client):
    assert (await advertiser_client.get("/advertiser/commission-pipeline")).status_code == 404
    assert (await customer_client.get(ORDERS)).status_code == 403
