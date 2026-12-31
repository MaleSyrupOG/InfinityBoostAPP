"""How many orders of a customer can wait for their first payment at once. Each one has a ticket in Discord, where the others pay too.

Covers:
- One number for the order window, a favorite, Discord and a seat of a run, and the refusal says which orders wait
- What is paid, in part or whole, or cancelled leaves its place. An order that somebody asks for again is the same one
- Only what they order themselves counts: neither what an advertiser, a partner or an admin makes for them, nor what somebody else has
- Two orders at once do not pass it, and an order that ends meanwhile waits for nobody in a circle
"""

from __future__ import annotations

import asyncio
import uuid

import pytest
from sqlalchemy import delete, func, select, update

from app.config import get_settings
from app.models.audit import AuditLog
from app.models.marketing import Affiliate, FlashSale
from app.models.order import Order, OrderStatus
from app.models.user import User
from app.routers.orders import crud
from app.services import order_service
from tests.test_discord_balance import apart  # noqa: F401  a fixture
from tests.test_friend_reward import account, web  # noqa: F401  fixtures
from tests.test_order_price import CHARACTER, _sale
from tests.test_raid_prices import buy, new_raid, raid  # noqa: F401  fixtures
from tests.test_raid_runs import form, schedule  # noqa: F401  fixtures
from tests.test_raid_seats import at, seat_of  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

PLACES = ("the order window", "a favorite", "Discord", "a seat", "a seat in Discord", "a custom order")


@pytest.fixture(autouse=True)
def three(monkeypatch):
    assert get_settings().unpaid_orders_per_customer == 10
    monkeypatch.setattr(get_settings(), "unpaid_orders_per_customer", 3)


@pytest.fixture
def orders(web, bot_client, test_service, schedule, seat_of, new_raid):  # noqa: F811
    """Somebody orders something, in one of the places where they can."""
    async def send(where: str, who: User, **changes):
        if where == "the order window":
            return await web(who, "POST", "/orders/", json={**CHARACTER, "service_id": str(test_service.id), **changes})
        if where == "a custom order":
            return await web(who, "POST", "/orders/", json={**CHARACTER, "notes": "A key", **changes})
        if where == "a favorite":
            saved = await web(who, "POST", "/customer/favorites", json={**CHARACTER, "name": "Mine", "service_id": str(test_service.id)})
            return await web(who, "POST", f"/customer/favorites/{saved.json()['id']}/reorder")
        if where == "Discord":
            return await bot_client.post("/bot/orders", json={
                **CHARACTER, "discord_id": who.discord_id, "discord_username": who.discord_username, "service_id": str(test_service.id),
                "service_name": test_service.name, "total_gold": test_service.get_price("eu"), **changes,
            })
        run = await schedule()
        return await seat_of(who, run, side="web" if where == "a seat" else "discord")
    return send


async def _count(db_session, who: User) -> int:
    return await db_session.scalar(select(func.count(Order.id)).where(Order.customer_id == who.id))


def _numbers(answers) -> list[str]:
    assert [one.status_code for one in answers] == [200] * len(answers), [one.text for one in answers]
    return [one.json()["order_number"] for one in answers]


@pytest.mark.parametrize("last", PLACES)
async def test_the_one_that_is_too_many_is_refused_everywhere(last, orders, account, db_session):  # noqa: F811
    """With one from each place, and in the same words."""
    who, somebody_else = await account("Eva"), await account("Leo")
    first, second, third = _numbers([await orders(where, who) for where in ("the order window", "Discord", "a seat")])

    refused = await orders(last, who)

    assert (refused.status_code, refused.json()["detail"]) == (409, (
        f"You already have 3 orders that wait for their payment: {first}, {second} and {third}. You can order again when one of them is paid, or if "
        "you cancel one"
    ))
    assert await _count(db_session, who) == 3
    assert (await orders(last, somebody_else)).status_code == 200


@pytest.mark.parametrize("change", ["cancelled", "a part is paid", "paid"])
async def test_one_that_is_paid_or_cancelled_leaves_its_place(change, orders, web, account, db_session):  # noqa: F811
    who = await account("Eva")
    answers = [await orders("the order window", who) for _ in range(3)]
    _numbers(answers)
    # That they say that they paid is not a payment yet: an admin has to find it
    assert (await web(who, "POST", f"/orders/{answers[0].json()['id']}/submit-payment")).status_code == 200
    assert (await orders("Discord", who)).status_code == 409

    if change == "cancelled":
        assert (await web(who, "POST", f"/orders/{answers[1].json()['id']}/cancel")).status_code == 200
    else:
        await db_session.execute(update(Order).where(Order.id == uuid.UUID(answers[1].json()["id"])).values(
            {"gold_paid": 5} if change == "a part is paid" else {"gold_paid": Order.total_gold, "status": OrderStatus.CONFIRMED}))
        await db_session.commit()

    assert (await orders("Discord", who)).status_code == 200
    assert (await orders("the order window", who)).status_code == 409


async def test_an_order_asked_again_is_the_same_one(orders, account, db_session):  # noqa: F811
    """Its answer was lost, and there is no place left."""
    who = await account("Eva")
    for _ in range(2):
        await orders("the order window", who)
    named = {"order_id": str(uuid.uuid4())}

    first, again = [await orders("the order window", who, **named) for _ in range(2)]

    assert _numbers([first, again]) == [first.json()["order_number"]] * 2
    assert await _count(db_session, who) == 3


async def test_what_others_make_for_them_does_not_count(orders, account, advertiser_client, bot_client, advertiser_user, db_session):  # noqa: F811
    """They can cancel it, and it does not stop them from ordering. Nor does what they have stop who books for them."""
    who = await account("Eva")
    booked = {**CHARACTER, "total_gold": 5000}

    async def book(where: str):
        if where == "web":
            return await advertiser_client.post("/advertiser/orders", json={**booked, "customer_discord_id": who.discord_id, "service_name": "A key"})
        return await bot_client.post("/bot/orders", json={
            **booked, "discord_id": who.discord_id, "discord_username": "Eva", "service_name": "[ADVERTISER] A key",
            "advertiser_discord_id": advertiser_user.discord_id,
        })
    assert [(await book(where)).status_code for where in ("web", "discord") * 2] == [200] * 4

    _numbers([await orders("the order window", who) for _ in range(3)])
    assert (await orders("the order window", who)).status_code == 409
    assert [(await book(where)).status_code for where in ("web", "discord")] == [200] * 2
    assert await _count(db_session, who) == 9


async def test_nothing_is_taken_for_an_order_that_is_refused(apart, test_service):  # noqa: F811
    """Its balance and the number of its order are there for the next one."""
    async with apart.session() as session:
        await session.execute(update(Affiliate).where(Affiliate.user_id == apart.user.id).values(available_balance=10_000))
        await session.commit()
    asked = {**CHARACTER, "service_id": str(test_service.id)}
    _numbers([await apart.customer.post("/orders/", json=asked) for _ in range(3)])

    assert (await apart.customer.post("/orders/", json={**asked, "use_affiliate_balance": True})).status_code == 409

    async with apart.session() as session:
        assert await session.scalar(select(Affiliate.available_balance).where(Affiliate.user_id == apart.user.id)) == 10_000
        assert await session.scalar(select(func.count(AuditLog.id)).where(AuditLog.user_id == apart.user.id)) == 3


async def test_orders_that_come_at_once_do_not_pass_it(apart, test_service):  # noqa: F811
    async def on_the_web():
        return await apart.customer.post("/orders/", json={**CHARACTER, "service_id": str(test_service.id)})

    async def in_discord():
        return await apart.bot.post("/bot/orders", json={
            **CHARACTER, "discord_id": apart.user.discord_id, "discord_username": "TwoSides", "service_id": str(test_service.id),
            "service_name": test_service.name, "total_gold": test_service.get_price("eu"),
        })

    answers = await asyncio.gather(*(send() for send in (on_the_web, in_discord) * 2))

    assert sorted(answer.status_code for answer in answers) == [200] * 3 + [409], [one.text for one in answers]


async def test_the_count_waits_for_the_order_before_by_itself(apart):  # noqa: F811
    async with apart.session() as first, apart.session() as second:
        await order_service.refuse_more_unpaid(first, apart.user)
        waiting = asyncio.create_task(order_service.refuse_more_unpaid(second, apart.user))
        done, _ = await asyncio.wait({waiting}, timeout=0.5)
        assert not done
        await first.commit()
        await asyncio.wait_for(waiting, timeout=10)


@pytest.mark.parametrize("step, with_a_sale", [("charge_order_total", True), ("pay_with_balance", False), ("refuse_more_unpaid", True)])
async def test_an_order_and_a_cancellation_do_not_wait_for_each_other(step, with_a_sale, apart, test_service, monkeypatch):  # noqa: F811
    """Both take the sale, the balances and the customer in this order. The cancellation comes right before each thing that the order takes,
    and it either ends first or waits for the order: with another order each one would have what the other needs."""
    sale = _sale(applies_to="services", service_ids=[str(test_service.id)])
    async with apart.session() as session:
        if with_a_sale:
            session.add(sale)
        await session.execute(update(Affiliate).where(Affiliate.user_id == apart.user.id).values(available_balance=20))
        await session.execute(update(User).where(User.id == apart.user.id).values(loyalty_balance=20))
        await session.commit()
    asked = {
        **CHARACTER, "service_id": str(test_service.id), "use_affiliate_balance": True, "affiliate_balance_amount": 10,
        "use_loyalty_balance": True, "loyalty_balance_amount": 10,
    }
    take, cancelling = getattr(crud, step), []

    async def while_it_cancels(*args, **kwargs):
        cancelling.append(asyncio.create_task(apart.customer.post(f"/orders/{made.json()['id']}/cancel")))
        await asyncio.wait(cancelling, timeout=0.5)
        return await take(*args, **kwargs)
    try:
        made = await apart.customer.post("/orders/", json=asked)
        _numbers([made])
        monkeypatch.setattr(crud, step, while_it_cancels)

        ordered = await asyncio.wait_for(apart.customer.post("/orders/", json=asked), timeout=20)
        cancelled = await asyncio.wait_for(cancelling[0], timeout=20)

        assert (ordered.status_code, cancelled.status_code) == (200, 200), (ordered.text, cancelled.text)
        async with apart.session() as session:
            assert await session.scalar(select(Affiliate.available_balance).where(Affiliate.user_id == apart.user.id)) == 10
            assert await session.scalar(select(User.loyalty_balance).where(User.id == apart.user.id)) == 10
    finally:
        await asyncio.gather(*cancelling, return_exceptions=True)
        async with apart.session() as session:
            await session.execute(update(Order).where(Order.flash_sale_id == sale.id).values(flash_sale_id=None))
            await session.execute(delete(FlashSale).where(FlashSale.id == sale.id))
            await session.commit()
