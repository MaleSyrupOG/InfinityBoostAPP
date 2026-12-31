"""A customer buys a seat in the run of a raid, and it is theirs when its payment is confirmed. The same on the web and in Discord.

Covers:
- What a customer reads before they pay, the price in the order of the design, and the new one if it changed meanwhile
- Who cannot buy and why: a class without the armor of the run, a booster of it, somebody who has a seat, and a run that is full
- Whoever confirms the payment and from wherever: the last seat, the last one of a type and the item are of the first one
- The others hear that they do not send the gold yet, and then that they do not send it. A payment that was sent is never cancelled alone
- Who paid only a part waits as the others do, and has it back if the seat is of somebody else. Nobody reads two contrary things
- Gold that comes for a seat that is taken is written down and goes back to its customer, in one step
- A seat never starts, ends nor goes back on its own, and nobody rolls for it nor is named for it
- With two connections at once: the last seat, the same item, the same customer twice, a payment while the run is cancelled or starts, and
  two admins who look at the mails of the same runs
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta

import pytest
from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError

from app.models.audit import AuditLog
from app.models.customer import Referral
from app.models.marketing import Affiliate, AffiliateReferral, FlashSale
from app.models.notification import AdminNotice, Notification
from app.models.order import ActorType, Order, OrderStatus, OrderTransitionHistory
from app.models.raid import RaidRun, RaidRunPrice, RaidSeat
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.raid import RunVersion, SeatBuy
from app.schemas.transaction import ConfirmPayment
from app.services import arrived_mail, raid_notices, raid_runs, raid_seats
from app.services.addon_codes import ARRIVED, ArrivedCode
from app.services.payment_confirmation import confirm_payment
from app.services.state_machine import execute_status_transition
from tests.test_addon_codes import made as coded
from tests.test_friend_reward import _waits, account, web  # noqa: F401  fixtures
from tests.test_payment_deadline import _now
from tests.test_raid_boosters import MAGE, booster  # noqa: F401  a fixture
from tests.test_raid_prices import buy, new_raid, raid  # noqa: F401  fixtures
from tests.test_raid_runs import _in, _row, _why, apart, edit, form, schedule  # noqa: F401  fixtures
from tests.test_rates_and_rewards import saved  # noqa: F401  the tiers of a new database
from tests.test_sales_everywhere import running  # noqa: F401  a fixture

pytestmark = pytest.mark.asyncio(loop_scope="session")

SIDES = ("web", "discord")
BOTH = pytest.mark.parametrize("side", SIDES)
WHO = {"character_name": "Áccéntúatíon", "character_realm": "Argent Dawn", "character_class": "paladin", "faction": "horde"}


@pytest.fixture
def at(web, bot_client):  # noqa: F811
    """Somebody does something about their seat, on one of the two sides."""
    async def send(side: str, who: User, method: str, run: dict, path: str = "seat", **sent):
        where = f"/{run['number']}/{path}"
        if side == "web":
            return await web(who, method, f"/raids{where}", **sent)
        return await bot_client.request(method, f"/bot/raids{where}", params={"discord_id": who.discord_id}, **sent)
    return send


def lines(run: dict) -> dict[str, str]:
    return {line["name"]: line["id"] for line in run["sells"]}


@pytest.fixture
def seat_of(at):
    """Buy a seat with what its price is now."""
    async def send(who: User, run: dict, seat: str = "Shared loot", item: str | None = None, side: str = "web", **changes):
        choice = {
            "price_id": lines(run)[seat], "item_id": lines(run)[item] if item else None,
            **{name: changes.pop(name) for name in ("use_affiliate_balance", "use_loyalty_balance") if name in changes},
        }
        price = (await at(side, who, "POST", run, "seat/price", json=choice)).json()
        said = {"expected_price": price["price"], "expected_to_pay": price["to_pay"]} if "price" in price else {
            "expected_price": 0, "expected_to_pay": 0}
        return await at(side, who, "POST", run, json={**WHO, **choice, **said, **changes})
    return send


@pytest.fixture
def buys(seat_of, db_session):
    async def send(who: User, run: dict, *args, **changes) -> Order:
        answer = await seat_of(who, run, *args, **changes)
        assert answer.status_code == 200, answer.text
        return await _order(db_session, answer.json()["order_number"])
    return send


@pytest.fixture
def sent(web, db_session):  # noqa: F811
    """The customer says that they sent the gold of their seat."""
    async def say(who: User, order: Order) -> Order:
        answer = await web(who, "POST", f"/orders/{order.id}/submit-payment")
        assert answer.status_code == 200, answer.text
        return await _order(db_session, order.order_number)
    return say


@pytest.fixture
def confirm(admin_client):
    async def send(order: Order, **said):
        return await admin_client.post(f"/admin/orders/{order.id}/confirm-payment", json={
            "payment_code": order.verification_code, "left": order.total_gold - (order.gold_paid or 0), **said})
    return send


@pytest.fixture
def reserved(buys, sent, confirm, db_session):
    """Somebody with a seat that is paid."""
    async def make(who: User, run: dict, *args, **changes) -> Order:
        order = await sent(who, await buys(who, run, *args, **changes))
        answer = await confirm(order)
        assert answer.status_code == 200, answer.text
        return await _order(db_session, order.order_number)
    return make


async def _order(db_session, number: str) -> Order:
    return await db_session.scalar(select(Order).where(Order.order_number == number).execution_options(populate_existing=True))


async def _seat(db_session, order: Order) -> RaidSeat:
    return await db_session.scalar(select(RaidSeat).where(RaidSeat.order_id == order.id).execution_options(populate_existing=True))


async def _reasons(db_session, order: Order) -> list[tuple]:
    return [tuple(row) for row in await db_session.execute(
        select(OrderTransitionHistory.to_value, OrderTransitionHistory.reason).where(OrderTransitionHistory.order_id == order.id)
        .order_by(OrderTransitionHistory.created_at)
    )]


@pytest.fixture
async def eva(account) -> User:  # noqa: F811
    return await account("Eva")


@pytest.fixture
async def leo(account) -> User:  # noqa: F811
    return await account("Leo")


@pytest.fixture
async def mia(account) -> User:  # noqa: F811
    return await account("Mia")


# -------------------------------------------------------------------------------------- before they pay


@BOTH
async def test_what_a_customer_reads_before_they_pay(side, schedule, buy, leo, mia, eva, at, db_session):  # noqa: F811
    run = await schedule()
    row = await _row(db_session, run)
    await buy(row, "VIP", customer_id=leo.id, character_class="paladin")
    await buy(row, "Shared loot", customer_id=mia.id, status=OrderStatus.PENDING, gold_paid=0, character_class="mage")

    page = (await at(side, eva, "GET", run)).json()

    assert (page["cannot_buy"], page["seat"], page["run"]["sales"]) == (None, None, "open")
    assert [page["run"][when] for when in ("start_at", "cancel_until", "sales_close_at")] == [
        run[when] for when in ("start_at", "cancel_until", "sales_close_at")]
    assert page["run"]["service"]["estimated_minutes"] == 180
    # Who else goes and what is left. Who has not paid is not there yet
    assert {line["name"]: (line["left"], line["armors"]) for line in page["run"]["sells"]} == {
        "VIP": (1, {"plate": 1}), "Shared loot": (7, {}), "Voidheart": (1, {}),
    }


@BOTH
async def test_the_price_is_worked_out_in_the_order_of_the_design(
    side, schedule, account, raid, running, at, buys, saved, db_session,  # noqa: F811
):
    """Shared loot with a sale of 10%, the item at its whole price, 5% of loyalty on both, and then the balance."""
    run, sale = await schedule(), await running(
        name="Weekend", discount_type="percentage", discount_value=10, applies_to="services", service_ids=[raid["id"]],
    )
    leo = await account("Leo", customer_loyalty_tier="gold", loyalty_balance=32_000)
    choice = {"price_id": lines(run)["Shared loot"], "item_id": lines(run)["Voidheart"], "use_loyalty_balance": True}

    price = (await at(side, leo, "POST", run, "seat/price", json=choice)).json()

    assert {name: price[name] for name in ("seat", "full_seat", "item", "price", "loyalty_discount_gold", "loyalty_balance_used", "to_pay")} == {
        "seat": 360_000, "full_seat": 400_000, "item": 200_000, "price": 560_000, "loyalty_discount_gold": 28_000,
        "loyalty_balance_used": 32_000, "to_pay": 500_000,
    }
    order = await buys(leo, run, "Shared loot", "Voidheart", side=side, use_loyalty_balance=True)
    assert (order.total_gold, order.loyalty_balance_used, order.booster_pay_base) == (500_000, 32_000, 532_000)
    assert (await _seat(db_session, order)).item_gold == 190_000  # what goes back if it does not drop
    assert order.flash_sale_id == sale.id
    await db_session.refresh(leo)
    assert leo.loyalty_balance == 0


@BOTH
async def test_a_seat_is_an_order_of_its_run(side, schedule, eva, buys, db_session, raid):  # noqa: F811
    run = await schedule()

    order = await buys(eva, run, "VIP", side=side)

    row, seat = await _row(db_session, run), await _seat(db_session, order)
    assert (order.raid_run_id, str(order.service_id), order.customer_id, order.status) == (row.id, raid["id"], eva.id, OrderStatus.PENDING)
    assert (order.total_gold, order.region.value, order.faction.value, order.character_class) == (1_200_000, "eu", "horde", "paladin")
    assert (str(seat.run_price_id), seat.item_id, seat.item_gold) == (lines(run)["VIP"], None, 0)
    assert abs(order.payment_due_at - _now() - timedelta(hours=24)) < timedelta(minutes=1)
    assert await _reasons(db_session, order) == [("pending", None)]
    written = await db_session.scalar(select(AuditLog).where(AuditLog.resource_id == order.order_number))
    assert (written.user_name, written.details["run"], written.details["seat"]) == ("Eva", run["name"], "VIP")


async def test_the_time_to_pay_ends_when_the_sales_close(schedule, eva, buys, db_session, admin_client, sent):
    """24 hours, or until the sales close: whatever comes first. Also when an admin gives the whole time again."""
    run = await schedule(start_at=_in(hours=20), cancel_until=_in(hours=1))
    closes = datetime.fromisoformat(run["sales_close_at"])

    order = await buys(eva, run)
    assert order.payment_due_at == closes

    order = await sent(eva, order)
    refused = await admin_client.post(f"/admin/orders/{order.id}/reject-payment", json={"reason": "It is not in the mail"})
    assert refused.status_code == 200, refused.text
    assert (await _order(db_session, order.order_number)).payment_due_at == closes


async def test_a_seat_that_nobody_could_be_paid_for_gets_its_time_when_somebody_can(schedule, eva, buys, admin_client, db_session):
    """No time runs without a character that receives the gold. Then it begins, and it ends when the sales close."""
    run = await schedule(start_at=_in(hours=20), cancel_until=_in(hours=1))
    order = await buys(eva, run)
    assert (order.pay_to_character, order.pay_before) == (None, None)

    made = await admin_client.post("/admin/gold-receivers", json={
        "character_name": "Seatbank", "character_realm": "Draenor", "region": "eu", "faction": "horde"})

    assert made.status_code == 200, made.text
    order = await _order(db_session, order.order_number)
    assert (order.pay_to_character, order.pay_before) == ("Seatbank", datetime.fromisoformat(run["sales_close_at"]))


@BOTH
@pytest.mark.parametrize("change, says", [
    ({"character_class": "mage"}, "is only for the classes that wear plate: Death Knight, Paladin, Warrior"),
    ({"character_class": ""}, "at least 1"),
    ({"price_id": str(uuid.uuid4())}, "does not sell this any more"),
    ({"expected_price": 1}, "The price is now 400,000g"),
    ({"expected_to_pay": 1}, "What is left to pay has changed"),
])
async def test_what_cannot_be_bought(side, change, says, schedule, eva, seat_of, db_session):
    run = await schedule()

    status, why = _why(await seat_of(eva, run, side=side, **change))

    assert status in (400, 409, 422) and says in why, why
    assert await db_session.scalar(select(func.count(RaidSeat.order_id))) == 0


async def test_a_type_is_not_an_item_and_an_item_is_not_a_seat(schedule, eva, at):
    run = await schedule()
    vip, item = lines(run)["VIP"], lines(run)["Voidheart"]

    for choice in ({"price_id": item}, {"price_id": vip, "item_id": vip}):
        assert _why(await at("web", eva, "POST", run, "seat/price", json=choice))[0] == 409


@BOTH
async def test_what_the_run_stopped_selling_is_not_bought(side, schedule, edit, eva, leo, buys, at):
    run = await schedule()
    await buys(leo, run, "VIP")
    answer = await edit(run, sells=[{"raid_price_id": one["raid_price_id"], "price": one["price"]} for one in run["sells"][1:]])
    assert answer.status_code == 200, answer.text

    refused = await at(side, eva, "POST", run, "seat/price", json={"price_id": lines(run)["VIP"]})
    assert _why(refused) == (409, f"{run['name']} does not sell this any more. Load the page again")


@BOTH
async def test_a_customer_has_one_seat_in_each_run(side, schedule, eva, buys, seat_of, at, web):  # noqa: F811
    run, other = await schedule(), await schedule()
    order = await buys(eva, run, "VIP", side=side)
    why = f"You have a seat in {run['name']} already: {order.order_number}. A friend buys theirs with their own account"

    page = (await at(side, eva, "GET", run)).json()
    assert (page["cannot_buy"], page["seat"]["order_number"]) == (why, order.order_number)
    assert _why(await seat_of(eva, run, side=side)) == (409, why)
    await buys(eva, other, side=side)
    # A seat that was cancelled leaves its place
    assert (await web(eva, "POST", f"/orders/{order.id}/cancel")).status_code == 200
    await buys(eva, run, side=side)


async def test_the_database_does_not_take_two_seats_of_one_customer(schedule, eva, buy, db_session):  # noqa: F811
    row = await _row(db_session, await schedule())
    await buy(row, customer_id=eva.id)
    await buy(row, customer_id=eva.id, status=OrderStatus.CANCELLED)

    async with db_session.begin_nested() as step:
        with pytest.raises(IntegrityError, match="uq_orders_one_seat"):
            await buy(row, customer_id=eva.id, status=OrderStatus.PENDING)
        if step.is_active:
            await step.rollback()


@BOTH
async def test_a_booster_of_the_run_buys_no_seat_in_it(side, schedule, booster, web, seat_of, at):  # noqa: F811
    run, bea = await schedule(), await booster("Bea")
    assert (await web(bea, "PUT", f"/booster/raids/{run['number']}/signup", json=MAGE)).status_code == 200
    why = f"You signed up as a booster of {run['name']}, so you cannot buy a seat in it"

    assert (await at(side, bea, "GET", run)).json()["cannot_buy"] == why
    assert _why(await seat_of(bea, run, side=side)) == (409, why)
    await web(bea, "POST", f"/booster/raids/{run['number']}/withdraw")
    assert (await seat_of(bea, run, side=side)).status_code == 200


@BOTH
async def test_nothing_is_sold_once_the_sales_close_or_without_the_raid(side, schedule, eva, seat_of, admin_client, raid, db_session):  # noqa: F811
    run, other = await schedule(), await schedule()
    row = await _row(db_session, run)
    row.cancel_until = row.sales_close_at = _now()
    await db_session.commit()

    assert _why(await seat_of(eva, run, side=side)) == (409, f"The sales of {run['name']} are closed")
    await admin_client.put(f"/services/{raid['id']}", json={"is_active": False})
    assert _why(await seat_of(eva, other, side=side)) == (409, f"The sales of {other['name']} are closed")


@pytest.mark.parametrize("kind", ["friend", "affiliate"])
async def test_the_code_of_who_brought_them_counts(kind, schedule, eva, account, buys, seat_of, db_session):  # noqa: F811
    """As in any other order, before the first one."""
    run, brings = await schedule(), await account("Brings", referral_code="SEAT2026")
    if kind == "affiliate":
        db_session.add(Affiliate(user_id=brings.id, referral_code="SEAT2026", is_active=True))
        await db_session.commit()

    refused = await seat_of(eva, run, referral_code="NOBODY99")
    await buys(eva, run, referral_code="SEAT2026")

    assert refused.status_code in (400, 404)
    came = select(func.count(Referral.id)).where(Referral.referred_id == eva.id) if kind == "friend" else \
        select(func.count(AffiliateReferral.id)).where(AffiliateReferral.referred_user_id == eva.id)
    assert await db_session.scalar(came) == 1


@BOTH
async def test_the_code_of_an_affiliate_is_not_saved_if_their_seat_is_refused_after_it(side, schedule, eva, account, seat_of, db_session):  # noqa: F811
    run, brings, who = await schedule(), await account("Brings", referral_code="SEAT2026"), eva.id
    db_session.add(Affiliate(user_id=brings.id, referral_code="SEAT2026", is_active=True))
    await db_session.commit()

    refused = await seat_of(eva, run, side=side, referral_code="SEAT2026", expected_to_pay=1)
    await db_session.rollback()  # as the session of a request that was refused

    assert _why(refused)[0] == 409 and _why(refused)[1].startswith("What is left to pay has changed")
    assert await db_session.scalar(select(func.count(AffiliateReferral.id)).where(AffiliateReferral.referred_user_id == who)) == 0


@BOTH
async def test_a_suspended_account_buys_nothing(side, schedule, account, seat_of):  # noqa: F811
    refused = await seat_of(await account("Out", is_banned=True), await schedule(), side=side)

    assert _why(refused) == (403, "Your account has been suspended")


@BOTH
async def test_an_order_that_is_asked_for_twice_is_one(side, schedule, eva, seat_of, db_session):
    """The answer was lost: the page asks again with the same name."""
    run, ident = await schedule(), str(uuid.uuid4())

    first = await seat_of(eva, run, "VIP", side=side, order_id=ident)
    again = await seat_of(eva, run, "VIP", side=side, order_id=ident, expected_price=1_200_000, expected_to_pay=1_200_000)
    other = await seat_of(eva, run, "Shared loot", side=side, order_id=ident)

    assert first.status_code == again.status_code == 200 and first.json()["order_number"] == again.json()["order_number"]
    assert other.status_code == 409 and "was already created with what you sent before" in other.json()["detail"]
    assert await db_session.scalar(select(func.count(RaidSeat.order_id))) == 1


async def test_somebody_new_in_discord_gets_their_account_with_their_first_seat(schedule, bot_client, db_session):
    run, new = await schedule(), "900000000000777001"
    choice, params = {"price_id": lines(run)["VIP"]}, {"discord_id": new}
    who = {"discord_username": "Nuria", "discord_avatar": None}

    page = await bot_client.get(f"/bot/raids/{run['number']}/seat", params=params)
    price = await bot_client.post(f"/bot/raids/{run['number']}/seat/price", params=params, json=choice)
    made = await bot_client.post(f"/bot/raids/{run['number']}/seat", params=params, json={
        **WHO, **choice, **who, "expected_price": 1_200_000, "expected_to_pay": 1_200_000,
    })

    assert (page.status_code, price.status_code, made.status_code) == (200, 200, 200), (page.text, price.text, made.text)
    assert await db_session.scalar(select(User.discord_username).where(User.discord_id == new)) == "Nuria"


@BOTH
async def test_a_seat_that_the_balance_covers_is_reserved_at_once(side, schedule, account, buys, client, saved, db_session):  # noqa: F811
    run, leo = await schedule(), await account("Leo", loyalty_balance=1_000_000)

    order = await buys(leo, run, side=side, use_loyalty_balance=True)

    assert (order.status, order.total_gold, order.gold_paid, order.loyalty_balance_used) == (OrderStatus.CONFIRMED, 0, 0, 400_000)
    assert (await client.get(f"/raids/{run['number']}")).json()["seats_left"] == 7
    assert await db_session.scalar(select(func.count(Transaction.id)).where(Transaction.order_id == order.id)) == 0


async def test_the_sale_is_counted_and_comes_back(schedule, eva, buys, raid, running, web, db_session):  # noqa: F811
    run = await schedule()
    sale = await running(
        name="Weekend", discount_type="percentage", discount_value=50, applies_to="services", service_ids=[raid["id"]], max_uses=5,
    )

    async def used() -> int:
        return await db_session.scalar(select(FlashSale.times_used).where(FlashSale.id == sale.id))

    order = await buys(eva, run)
    assert (order.total_gold, await used()) == (200_000, 1)
    await web(eva, "POST", f"/orders/{order.id}/cancel")
    assert await used() == 0


# --------------------------------------------------------------------------- nobody pays for what is taken


@pytest.mark.parametrize("sold_out, says", [
    ({"seats": 1, "boosters": 20}, "{run} is full"),
    ({}, "{run} is full"),
], ids=["the run", "its only type"])
@BOTH
async def test_a_payment_that_was_sent_holds_its_place_for_the_ones_who_come(
    side, sold_out, says, schedule, form, eva, leo, mia, buys, sent, seat_of, client,
):
    """No more is sold when the seats that are reserved and the payments that were sent fill it. Who only ordered holds nothing."""
    vip = {**form()["sells"][0], "max_sold": 1}
    run = await schedule(sells=[vip], **sold_out)
    order = await buys(leo, run, "VIP", side=side)
    await buys(mia, run, "VIP", side=side)

    await sent(leo, order)

    page = (await client.get(f"/raids/{run['number']}")).json()
    assert [line["left"] for line in page["sells"]] == [0]
    assert _why(await seat_of(eva, run, "VIP", side=side)) == (409, says.format(run=run["name"]))


@BOTH
async def test_a_type_that_is_sold_out_leaves_the_others(side, schedule, form, eva, leo, buys, sent, seat_of, at):
    vip, shared, _ = form()["sells"]
    run = await schedule(sells=[{**vip, "max_sold": 1}, shared])
    await sent(leo, await buys(leo, run, "VIP", side=side))

    assert _why(await seat_of(eva, run, "VIP", side=side)) == (409, f"“VIP” is sold out in {run['name']}")
    page = (await at(side, eva, "GET", run)).json()
    assert (page["cannot_buy"], page["run"]["seats_left"]) == (None, 7)


@BOTH
async def test_a_run_is_full_when_every_type_is_sold_out(side, schedule, form, edit, eva, leo, buys, sent, at):
    """Nothing forces the maximums to add up to the seats, and a type can be taken off the sale: what is left cannot be bought."""
    vip, shared, item = form()["sells"]
    run = await schedule(seats=8, sells=[{**vip, "max_sold": 2}, {**shared, "max_sold": 1}, item])
    page = (await at(side, eva, "GET", run)).json()
    assert (page["cannot_buy"], page["run"]["seats_left"]) == (None, 3)  # and not the 8 of the run

    await sent(leo, await buys(leo, run, "Shared loot", side=side))
    off = await edit(run, sells=[{"raid_price_id": shared["raid_price_id"], "price": 400_000, "max_sold": 1}])
    assert off.status_code == 200, off.text

    page = (await at(side, eva, "GET", run)).json()
    assert (page["cannot_buy"], page["run"]["seats_left"]) == (f"{run['name']} is full", 0)


@BOTH
async def test_an_item_is_of_one_customer(side, schedule, eva, leo, buys, sent, seat_of):
    run = await schedule()
    await sent(leo, await buys(leo, run, "VIP", "Voidheart", side=side))

    assert _why(await seat_of(eva, run, "VIP", "Voidheart", side=side)) == (409, f"“Voidheart” is sold out in {run['name']}")
    assert (await seat_of(eva, run, "VIP", side=side)).status_code == 200


async def test_who_has_not_paid_waits_while_somebody_says_that_they_did(schedule, form, eva, leo, buys, sent, web, admin_client, db_session):  # noqa: F811
    """They do not send the gold for nothing. No time runs while they wait, and they have all of it when the place is free again."""
    run = await schedule(seats=1, sells=[form()["sells"][1]])
    first, second = await buys(leo, run), await buys(eva, run)
    second.payment_due_at = _now() + timedelta(minutes=5)
    await db_session.commit()

    async def waits() -> bool:
        return (await web(eva, "GET", f"/orders/lookup/{second.order_number}")).json()["seat"]["hold"]

    assert await waits() is False
    first = await sent(leo, first)
    assert await waits() is True and (await _seat(db_session, second)).told_to_wait is True
    await admin_client.post(f"/admin/orders/{first.id}/reject-payment", json={"reason": "It is not in the mail"})
    assert await waits() is False and (await _seat(db_session, second)).told_to_wait is False
    assert (await _order(db_session, second.order_number)).payment_due_at > _now() + timedelta(hours=23)


async def test_nobody_is_cancelled_for_not_paying_while_they_are_told_to_wait(schedule, form, eva, leo, buys, sent, db_session):
    from app.main import cancel_unpaid_orders

    run = await schedule(seats=1, sells=[form()["sells"][1]])
    first, second = await buys(leo, run), await buys(eva, run)
    await sent(leo, first)
    await db_session.execute(update(Order).where(Order.id == second.id).values(payment_due_at=_now() - timedelta(hours=1), pay_to_character="Bank"))
    await db_session.commit()

    assert second.order_number not in [one["order_number"] for one in await cancel_unpaid_orders(db_session)]


@pytest.fixture
def pays_a_part(admin_client, db_session):
    """An admin writes down gold that is not all of it."""
    async def send(order: Order) -> Order:
        answer = await admin_client.post("/transactions", json={**_with_the_ledger(order)[2], "gold_amount": 100_000})
        assert answer.status_code == 200, answer.text
        return await _order(db_session, order.order_number)
    return send


async def _asks(web, bot_client, who: User, order: Order) -> tuple:  # noqa: F811
    """Is its customer asked for gold: on the page of the order, in the list of the bot and in the ticket. And if they are told to wait."""
    seat = (await web(who, "GET", f"/orders/lookup/{order.order_number}")).json()["seat"]
    listed = (await bot_client.get("/bot/orders", params={"status": "pending", "limit": 200})).json()["orders"]
    payment = (await bot_client.get(f"/bot/orders/{order.order_number}/payment")).json()
    assert payment["hold"] == seat["hold"]
    return seat["can_pay"], next(one["asks_for_gold"] for one in listed if one["id"] == str(order.id)), payment["left"], seat["hold"]


async def test_who_paid_a_part_is_not_asked_for_the_rest_while_somebody_says_that_they_paid(
    schedule, form, eva, leo, buys, sent, pays_a_part, web, bot_client, admin_client, db_session,  # noqa: F811
):
    """What they hold themselves does not make them wait."""
    run = await schedule(seats=1, sells=[form()["sells"][1]])
    first, second = await buys(leo, run), await buys(eva, run)
    await db_session.execute(update(Order).where(Order.id.in_([first.id, second.id])).values(pay_to_character="Bank", pay_to_realm="Draenor"))
    await db_session.commit()

    second = await pays_a_part(second)
    assert await _asks(web, bot_client, eva, second) == (True, True, 300_000, False)
    assert await _asks(web, bot_client, leo, first) == (False, False, 0, True)

    first = await sent(leo, first)  # he had traded it before he read that he had to wait
    assert await _asks(web, bot_client, eva, second) == (False, False, 0, True)
    assert (await _seat(db_session, second)).told_to_wait is True

    await admin_client.post(f"/admin/orders/{first.id}/reject-payment", json={"reason": "It is not in the mail"})
    assert await _asks(web, bot_client, eva, second) == (True, True, 300_000, False)
    said = await db_session.scalar(select(Notification.message).where(
        Notification.user_id == eva.id, Notification.title == "You Can Send the Gold Now"))
    assert "Send the rest of its gold" in said


async def test_who_paid_a_part_has_it_back_when_somebody_else_gets_the_seat(schedule, form, eva, leo, buys, sent, pays_a_part, confirm, db_session):
    """Nobody can have it with the rest, so nobody asks for it. An admin reads whose gold goes back."""
    run = await schedule(seats=1, sells=[form()["sells"][1]])
    first, second = await buys(leo, run), await buys(eva, run)
    first, second = await sent(leo, first), await pays_a_part(second)

    assert (await confirm(first)).status_code == 200

    second = await _order(db_session, second.order_number)
    assert (second.status, second.gold_paid, second.refund["status"], second.refund["amount"]) == (OrderStatus.CANCELLED, 100_000, "pending", 100_000)
    said = await db_session.scalar(select(Notification.message).where(
        Notification.user_id == eva.id, Notification.title == "Do Not Send the Gold"))
    assert f"the last seat of {run['name']} is taken" in said and "100,000g back in the game" in said
    message = await db_session.scalar(select(AdminNotice.message).where(AdminNotice.title == "Gold to Give Back"))
    assert "100,000g" in message and second.order_number in message
    # An admin of the payments can have no other permission, and then the page of the order is not for them
    assert f"/admin refund {second.order_number}" in message


async def test_who_paid_a_part_when_the_sales_close_waits_for_an_admin(
    schedule, form, eva, leo, buys, sent, pays_a_part, web, bot_client, admin_client, db_session,  # noqa: F811
):
    """The rest can be in the mail already, so nobody cancels it. But nobody asks for it any more, also if the seat is free again then, and the
    admins hear of it."""
    run = await schedule(seats=1, sells=[form()["sells"][1]])
    first, order = await buys(leo, run), await buys(eva, run)
    order, first = await pays_a_part(order), await sent(leo, first)
    row = await _row(db_session, run)
    row.cancel_until = row.sales_close_at = _now()
    await db_session.commit()

    await raid_seats.follow_runs(db_session)
    await raid_notices.run_raid_notices(db_session)
    await admin_client.post(f"/admin/orders/{first.id}/reject-payment", json={"reason": "It is not in the mail"})

    assert (await _order(db_session, order.order_number)).status == OrderStatus.PENDING
    assert await _asks(web, bot_client, eva, order) == (False, False, 0, False)
    told = list(await db_session.scalars(select(Notification.title).where(Notification.user_id == eva.id).order_by(Notification.created_at)))
    assert told == ["Payment Received", "Wait, Do Not Send the Gold Yet"]
    message = await db_session.scalar(select(AdminNotice.message).where(AdminNotice.title == f"{run['name']} Has Payments to Check"))
    assert "it has 1 payment that nobody has checked and 1 seat that is paid only in part" in message


@BOTH
async def test_a_part_of_the_payment_is_not_the_whole_of_it(side, schedule, eva, buys, pays_a_part, at, db_session):
    """My raid says what is left, and not that an admin looks for it."""
    run = await schedule()
    order = await pays_a_part(await buys(eva, run, side=side))

    seat = (await at(side, eva, "GET", run)).json()["seat"]

    assert (seat["is_sent"], seat["gold_paid"], seat["total_gold"]) == (False, 100_000, 400_000)
    row = next(one for one in (await _crew_of_admin(at, db_session, run))["seats"] if one["order_number"] == order.order_number)
    assert (row["is_sent"], row["gold_paid"]) == (False, 100_000)


async def _crew_of_admin(at, db_session, run: dict) -> dict:
    admin = await db_session.scalar(select(User).where(User.discord_id == "900000000000100003"))
    return (await at("discord", admin, "GET", run, "crew")).json()


@pytest.mark.parametrize("first_is", ["reserved", "sent"])
async def test_a_payment_that_was_not_found_does_not_ask_for_gold_that_would_go_back(
    first_is, schedule, form, eva, leo, buys, sent, confirm, admin_client, db_session,
):
    """Somebody else has the seat, or says that they paid for it: what they read first cannot say the contrary of what comes after."""
    run = await schedule(seats=1, sells=[form()["sells"][1]])
    first, second = await buys(leo, run), await buys(eva, run)
    second, first = await sent(eva, second), await sent(leo, first)
    if first_is == "reserved":
        assert (await confirm(first)).status_code == 200
    await db_session.execute(delete(Notification))
    await db_session.commit()

    refused = await admin_client.post(f"/admin/orders/{second.id}/reject-payment", json={"reason": "It is not in the mail"})

    assert refused.status_code == 200, refused.text
    said = [tuple(row) for row in await db_session.execute(
        select(Notification.title, Notification.message).where(Notification.user_id == eva.id).order_by(Notification.created_at))]
    assert [title for title, _ in said] == ["Payment Not Confirmed", {"reserved": "Do Not Send the Gold", "sent": "Wait, Do Not Send the Gold Yet"}[first_is]]
    assert not any("I Sent the Gold" in message for _, message in said), said
    assert {"reserved": f"the last seat of {run['name']} is taken", "sent": "Do not send it again yet"}[first_is] in said[0][1]
    assert (await _order(db_session, second.order_number)).status == {"reserved": OrderStatus.CANCELLED, "sent": OrderStatus.PENDING}[first_is]


async def test_a_payment_of_a_seat_that_is_free_is_sent_again(schedule, eva, buys, sent, admin_client, db_session):
    order = await buys(eva, await schedule())
    await db_session.execute(update(Order).where(Order.id == order.id).values(pay_to_character="Bank", pay_to_realm="Draenor"))
    await db_session.commit()
    await sent(eva, order)

    await admin_client.post(f"/admin/orders/{order.id}/reject-payment", json={"reason": "It is not in the mail"})

    said = await db_session.scalar(select(Notification.message).where(Notification.user_id == eva.id, Notification.title == "Payment Not Confirmed"))
    assert "Send it and press I Sent the Gold again before" in said


async def test_after_the_sales_close_nobody_says_that_they_paid_nor_is_asked_to(schedule, eva, leo, buys, sent, web, admin_client, db_session):  # noqa: F811
    run = await schedule()
    order, paid = await buys(leo, run), await sent(eva, await buys(eva, run))
    row = await _row(db_session, run)
    row.cancel_until = row.sales_close_at = _now()
    await db_session.commit()

    status, why = _why(await web(leo, "POST", f"/orders/{order.id}/submit-payment"))
    assert (status, why.startswith(f"The sales of {run['name']} are closed, so do not send the gold.")) == (409, True)
    refused = await admin_client.post(f"/admin/orders/{paid.id}/reject-payment", json={"reason": "It is not in the mail"})

    assert refused.status_code == 200, refused.text
    said = await db_session.scalar(select(Notification.message).where(Notification.user_id == eva.id, Notification.title == "Payment Not Confirmed"))
    assert said.endswith(f"The sales of {run['name']} are closed, so do not send it now: this seat is cancelled.")
    assert (await _order(db_session, paid.order_number)).status == OrderStatus.CANCELLED


@pytest.mark.parametrize("what", ["seat", "type", "item"])
async def test_the_others_are_cancelled_when_it_is_taken(what, schedule, form, eva, leo, mia, buys, sent, confirm, db_session):
    """Whoever said that they paid is not: an admin looks at their gold first. Neither is who can still have what they ordered."""
    vip, shared, item = form()["sells"]
    run = await schedule(**{"seat": {"seats": 1, "sells": [{**vip, "max_sold": None}, shared, item]}, "type": {"sells": [{**vip, "max_sold": 1}, shared, item]}, "item": {}}[what])
    bought = {"seat": ("VIP",), "type": ("VIP",), "item": ("Shared loot", "Voidheart")}[what]
    first, second, third = [await buys(who, run, *bought) for who in (leo, eva, mia)]
    first, third = await sent(leo, first), await sent(mia, third)

    assert (await confirm(first)).status_code == 200

    says = {"seat": f"the last seat of {run['name']} is taken", "type": f"“VIP” is taken in {run['name']}", "item": f"“Voidheart” is taken in {run['name']}"}
    second = await _order(db_session, second.order_number)
    assert (second.status, (await _reasons(db_session, second))[-1]) == (OrderStatus.CANCELLED, ("cancelled", f"Do not send the gold: {says[what]}"))
    assert (await _order(db_session, third.order_number)).status == OrderStatus.PENDING


# --------------------------------------------------------------------------------- the seat is taken, once


def _by_the_web(order):
    return "POST", f"/admin/orders/{order.id}/confirm-payment", {"payment_code": order.verification_code, "left": order.total_gold}


def _with_the_ledger(order):
    return "POST", "/transactions", {
        "order_number": order.order_number, "gold_amount": order.total_gold, "payment_code": order.verification_code,
        "character_received": "Bank", "realm_received": "Draenor", "arrived_before": order.gold_paid or 0,
    }


def _a_part(order):
    return "POST", "/transactions", {**_with_the_ledger(order)[2], "gold_amount": 5}


def _by_hand(order):
    return "PATCH", f"/orders/{order.id}", {"status": "confirmed"}


def _override(order):
    return "POST", f"/admin/orders/{order.id}/override-status", {"status": "confirmed", "reason": "I have it", "version": order.version}


def _in_discord(order):
    return "BOT POST", "/bot/transactions", {**_with_the_ledger(order)[2], "confirmed_by_discord_id": "900000000000100003"}


def _patched_in_discord(order):
    return "BOT PATCH", f"/bot/orders/{order.order_number}?admin_discord_id=900000000000100003", {"status": "confirmed"}


WAYS = (_by_the_web, _with_the_ledger, _by_hand, _override, _in_discord, _patched_in_discord)


@pytest.fixture
def do(admin_client, bot_client):
    async def send(way, order: Order, **more):
        method, path, body = way(order)
        client = bot_client if method.startswith("BOT") else admin_client
        return await client.request(method.removeprefix("BOT "), path, json={**body, **more})
    return send


@pytest.mark.parametrize("way", WAYS, ids=lambda way: way.__name__)
async def test_a_seat_is_taken_when_its_payment_is_confirmed(way, schedule, leo, buys, sent, do, client, db_session):
    run = await schedule()
    order = await sent(leo, await buys(leo, run))

    answer = await do(way, order)

    assert answer.status_code == 200, answer.text
    assert (await _order(db_session, order.order_number)).status == OrderStatus.CONFIRMED
    assert (await client.get(f"/raids/{run['number']}")).json()["seats_left"] == 7


@pytest.mark.parametrize("taken", ["seat", "type", "item"])
@pytest.mark.parametrize("way", [*WAYS, _a_part], ids=lambda way: way.__name__)
async def test_the_last_one_is_of_who_is_confirmed_first(way, taken, schedule, form, eva, leo, buys, sent, confirm, do, db_session, web):  # noqa: F811
    """Whoever confirms the second one and from wherever reads why, and nothing of it changes."""
    vip, shared, item = form()["sells"]
    run = await schedule(**{"seat": {"seats": 1, "sells": [{**vip, "max_sold": None}, item]}, "type": {"sells": [{**vip, "max_sold": 1}, shared, item]}, "item": {}}[taken])
    bought = ("VIP", "Voidheart") if taken == "item" else ("VIP",)
    first, second = await buys(leo, run, *bought), await buys(eva, run, *bought)
    first, second = await sent(leo, first), await sent(eva, second)
    assert (await confirm(first)).status_code == 200
    says = {
        "seat": f"No seat left: the last seat of {run['name']} is taken", "type": f"No seat left: “VIP” is taken in {run['name']}",
        "item": f"No seat left: “Voidheart” is taken in {run['name']}",
    }[taken]

    status, why = _why(await do(way, second))

    assert status == 409 and why.startswith(says), why
    second = await _order(db_session, second.order_number)
    assert (second.status, second.gold_paid) == (OrderStatus.PENDING, 0) and second.payment_submitted_at
    assert await db_session.scalar(select(func.count(Transaction.id)).where(Transaction.order_id == second.id)) == 0
    # Its customer reads it too: an admin has their gold
    assert (await web(eva, "GET", f"/orders/lookup/{second.order_number}")).json()["seat"]["no_seat_left"].startswith(says)


async def test_an_admin_can_make_room_and_confirm_it(schedule, form, edit, eva, leo, buys, sent, confirm, db_session):
    shared = form()["sells"][1]
    run = await schedule(seats=1, sells=[shared])
    first, second = await buys(leo, run), await buys(eva, run)
    first, second = await sent(leo, first), await sent(eva, second)
    await confirm(first)
    assert (await confirm(second)).status_code == 409

    answer = await edit(run, seats=2, sells=[shared])

    assert answer.status_code == 200, answer.text
    assert (await confirm(second)).status_code == 200


# ------------------------------------------------------------------------------------ give the gold back


@pytest.fixture
async def too_late(schedule, form, eva, leo, buys, sent, confirm, db_session):
    """Eva paid for the only seat of a run, and it is of Leo."""
    run = await schedule(seats=1, sells=[form()["sells"][1]])
    first, second = await buys(leo, run), await buys(eva, run)
    first, second = await sent(leo, first), await sent(eva, second)
    assert (await confirm(first)).status_code == 200
    return second


@pytest.mark.parametrize("way", [_by_the_web, _with_the_ledger, _in_discord], ids=lambda way: way.__name__)
async def test_gold_without_a_seat_goes_back_in_one_step(way, too_late, do, db_session, admin_client):
    answer = await do(way, too_late, give_back=True)

    assert answer.status_code == 200, answer.text
    order = await _order(db_session, too_late.order_number)
    assert (order.status, order.gold_paid, order.refund["status"], order.refund["amount"]) == (OrderStatus.CANCELLED, 400_000, "pending", 400_000)
    paid = (await db_session.scalars(select(Transaction).where(Transaction.order_id == order.id))).one()
    assert (paid.type.value, paid.gold_amount) == ("payment", 400_000)
    assert (await _reasons(db_session, order))[-1] == ("cancelled", f"No seat was left in RUN-{order.raid_run.number}")
    # The receipt of always
    back = await admin_client.post(f"/orders/{order.id}/refund/send", json={"amount": 400_000})
    assert back.status_code == 200 and back.json()["code"].startswith("REF-")


@pytest.mark.parametrize("way", [_by_the_web, _with_the_ledger, _in_discord], ids=lambda way: way.__name__)
async def test_the_code_of_the_gold_is_looked_at_too(way, too_late, do, db_session):
    refused = await do(way, too_late, give_back=True, payment_code="PAY-OTHER1")

    assert refused.status_code == 400
    assert (await _order(db_session, too_late.order_number)).status == OrderStatus.PENDING


@pytest.mark.parametrize("way", [_by_the_web, _with_the_ledger, _in_discord], ids=lambda way: way.__name__)
async def test_only_gold_without_a_seat_goes_back_like_this(way, schedule, eva, buys, sent, do, make_order, db_session):
    run = await schedule()
    order = await sent(eva, await buys(eva, run))

    assert _why(await do(way, order, give_back=True)) == (409, f"There is a seat for it in {run['name']}: confirm the payment")
    assert (await _order(db_session, order.order_number)).status == OrderStatus.PENDING
    other = await make_order(eva)
    assert _why(await do(way, other, give_back=True)) == (409, "This order is not a seat of a run: confirm its payment, or cancel it")


@pytest.fixture
def make_order(db_session, test_service):
    from tests.test_payment_deadline import _new_order

    async def make(who: User, **values) -> Order:
        order = _new_order(who.id, test_service.id, **{"payment_submitted_at": _now(), "payment_due_at": None, **values})
        db_session.add(order)
        await db_session.commit()
        return order
    return make


async def _paste(client, order: Order, copper: int, **said) -> tuple[dict, dict]:
    """The addon of an admin saw a mail with the code of a seat: what it would do, and what it did."""
    code = coded(ARRIVED, {"character": "Bank-Draenor", "mails": [
        {"sender": "Eva-Draenor", "code": order.verification_code, "copper": copper, "at": int(datetime.now().timestamp()) - 600},
    ]})
    seen = (await client.post("/addon/arrived", json={"code": code})).json()["mails"][0]
    done = await client.post("/addon/arrived/write", json={"character": "Bank-Draenor", "mails": [{
        **{name: seen[name] for name in ("sender", "code", "copper", "at", "arrived_before")}, "given_by": "customer", "sure": True, **said,
    }]})
    return seen, done.json()


async def test_a_mail_for_a_seat_that_is_taken_says_that_it_goes_back(too_late, admin_client, db_session):
    """The admin reads it before they say yes, and trying it leaves nothing behind."""
    before, number = await db_session.scalar(select(func.count(Notification.id))), too_late.order_number

    seen, done = await _paste(admin_client, too_late, 400_000 * 10_000)

    assert seen["outcomes"][0]["gives_back"] is True and seen["tick"] is False
    assert seen["outcomes"][0]["happens"] == "The seat is taken: the order is cancelled, and 400,000g goes back to Eva."
    assert done["rows"][0]["outcome"] == "refused" and "is taken" in done["rows"][0]["says"]  # it was not said that it goes back
    order = await _order(db_session, number)
    assert (order.status, order.gold_paid, await db_session.scalar(select(func.count(Notification.id)))) == (OrderStatus.PENDING, 0, before)

    _, done = await _paste(admin_client, order, 400_000 * 10_000, give_back=True)
    assert done["rows"][0]["outcome"] == "done", done
    order = await _order(db_session, number)
    assert (order.status, order.gold_paid) == (OrderStatus.CANCELLED, 400_000)


async def test_a_mail_for_a_seat_that_is_free_reserves_it(schedule, eva, buys, sent, admin_client, db_session):
    order = await sent(eva, await buys(eva, await schedule()))

    seen, done = await _paste(admin_client, order, 400_000 * 10_000)

    assert (seen["outcomes"][0]["happens"], seen["outcomes"][0]["gives_back"], seen["tick"]) == ("The seat is reserved.", False, True)
    assert done["rows"][0]["outcome"] == "done"
    assert (await _order(db_session, order.order_number)).status == OrderStatus.CONFIRMED


# ------------------------------------------------------------------------------------- it follows its run


@pytest.mark.parametrize("status", ["pending", "rolling", "in_progress", "completed"])
@pytest.mark.parametrize("side", ["override", "patch", "discord"])
async def test_a_seat_that_is_reserved_goes_nowhere_on_its_own(side, status, schedule, leo, reserved, booster, admin_client, bot_client, db_session):
    order = await reserved(leo, await schedule())
    if status == "in_progress":  # so that nothing else refuses it
        await db_session.execute(update(Order).where(Order.id == order.id).values(booster_id=(await booster("Bea")).id))
        await db_session.commit()

    if side == "override":
        refused = await admin_client.post(f"/admin/orders/{order.id}/override-status", json={
            "status": status, "reason": "Because of this", "version": order.version})
    elif side == "patch":
        refused = await admin_client.patch(f"/orders/{order.id}", json={"status": status})
    else:
        refused = await bot_client.patch(
            f"/bot/orders/{order.order_number}", params={"admin_discord_id": "900000000000100003"}, json={"status": status})

    assert refused.status_code in (400, 409), refused.text
    assert (await _order(db_session, order.order_number)).status == OrderStatus.CONFIRMED


@pytest.mark.parametrize("side", ["assign", "patch", "discord"])
@pytest.mark.parametrize("paid", [False, True])
async def test_nobody_is_named_the_booster_of_a_seat(side, paid, schedule, leo, buys, reserved, booster, admin_client, bot_client, db_session):
    run, bea = await schedule(), await booster("Bea")
    order = await (reserved if paid else buys)(leo, run)

    refused = await {
        "assign": lambda: admin_client.post(f"/admin/orders/{order.id}/assign", params={"booster_id": str(bea.id)}),
        "patch": lambda: admin_client.patch(f"/orders/{order.id}", json={"booster_id": str(bea.id)}),
        "discord": lambda: bot_client.patch(
            f"/bot/orders/{order.order_number}", params={"admin_discord_id": "900000000000100003"},
            json={"booster_discord_id": bea.discord_id, "status": order.status.value},
        ),
    }[side]()

    assert _why(refused) == (400, f"This order is a seat of {run['name']}: the boosters of the run do it, and nobody else")
    assert (await _order(db_session, order.order_number)).booster_id is None


async def test_a_seat_has_no_team_of_its_own(schedule, leo, reserved, admin_client):
    order = await reserved(leo, await schedule())

    refused = await admin_client.put(f"/admin/orders/{order.id}/team", json={"required_boosters": 5})

    assert refused.status_code == 409 and "is a seat of" in refused.json()["detail"]


# ------------------------------------------------------------------------------------------ two at once


@pytest.fixture
async def rush(apart, session_factory, admin_user):  # noqa: F811
    """A run with one seat and one item that other connections see, and three customers who ordered it."""
    async with session_factory() as db:
        price = apart.sells[0].raid_price_id
        run = await raid_runs.schedule_run(db, apart.model_copy(update={"seats": 1}), admin_user)
        await db.flush()
        item = RaidRunPrice(id=uuid.uuid4(), run_id=run.id, kind="item", name="Voidheart", description="", price=5, max_sold=1)
        people = [User(
            id=uuid.uuid4(), discord_id=f"9{uuid.uuid4().int % 10**17:017d}", discord_username=f"Rush{number}", roles=["customer"],
            loyalty_balance=3,
        ) for number in range(3)]
        db.add_all([item, *people])
        await db.commit()
        number, line, run_id = run.number, next(one.id for one in run.prices if one.kind == "seat"), run.id

    class Rush:
        customers = people

        def wants(self, **changes) -> SeatBuy:
            return SeatBuy(**{**WHO, "price_id": line, "expected_price": 5, "expected_to_pay": 5, **changes})

        async def orders(self, *who: User, **changes) -> list[uuid.UUID]:
            """All of them say that they paid, once each one has ordered it."""
            made = []
            for one in who:
                async with session_factory() as db:
                    made.append((await raid_seats.buy_seat(db, number, self.wants(**changes), await db.get(User, one.id), "web")).id)
                    await db.commit()
            async with session_factory() as db:
                await db.execute(update(Order).where(Order.id.in_(made)).values(payment_submitted_at=_now()))
                await db.commit()
            return made

        async def seats(self, many: int) -> None:
            async with session_factory() as db:
                await db.execute(update(RaidRun).where(RaidRun.id == run_id).values(seats=many))
                await db.commit()

        async def status(self, *ids) -> list[str]:
            async with session_factory() as db:
                return [(await db.get(Order, one)).status.value for one in ids]

    rush = Rush()
    rush.number, rush.item, rush.price, rush.run_id = number, item.id, price, run_id
    yield rush
    async with session_factory() as db:
        orders = select(Order.id).where(Order.raid_run_id == run_id)
        numbers = list(await db.scalars(select(Order.order_number).where(Order.raid_run_id == run_id)))
        await db.execute(delete(AuditLog).where(AuditLog.resource_id.in_(numbers) | AuditLog.resource_name.in_(numbers)))
        await db.execute(delete(AdminNotice).where(AdminNotice.message.contains(f"RUN-{number} ")))
        await db.execute(delete(Notification).where(Notification.message.contains(numbers[0])))
        await db.execute(delete(Notification).where(Notification.order_id.in_(orders)))
        await db.execute(delete(Transaction).where(Transaction.order_id.in_(orders)))
        await db.execute(delete(Order).where(Order.raid_run_id == run_id))
        await db.execute(delete(User).where(User.id.in_([one.id for one in people])))
        await db.commit()


async def _confirm(db, order_id, admin) -> None:
    """As the route: it locks the order first."""
    order = await db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    await confirm_payment(db, order, admin, None, ConfirmPayment(payment_code=order.verification_code, left=order.total_gold))


async def _second_waits(session_factory, first, second) -> HTTPException | None:
    """The second one waits for the first, and then looks again."""
    async with session_factory() as one, session_factory() as other:
        await first(one)
        late = asyncio.create_task(second(other))
        assert await _waits(late)
        await one.commit()
        try:
            await asyncio.wait_for(late, timeout=10)
        except HTTPException as refused:
            await other.rollback()
            return refused
        await other.commit()
        return None


@pytest.mark.parametrize("what", ["the last seat", "the item"])
async def test_two_payments_at_once_take_it_once(what, rush, session_factory, admin_user):
    if what == "the item":
        await rush.seats(5)
        ids = await rush.orders(*rush.customers[:2], item_id=rush.item, expected_price=10, expected_to_pay=10)
    else:
        ids = await rush.orders(*rush.customers[:2])

    refused = await _second_waits(session_factory, *(lambda db, one=one: _confirm(db, one, admin_user) for one in ids))

    assert refused.status_code == 409 and refused.detail.startswith("No seat left")
    assert await rush.status(*ids) == ["confirmed", "pending"]


async def test_the_same_customer_at_once_gets_one(rush, session_factory):
    async def buy_it(db):
        await raid_seats.buy_seat(db, rush.number, rush.wants(), await db.get(User, rush.customers[0].id), "web")

    refused = await _second_waits(session_factory, buy_it, buy_it)

    assert refused.status_code == 409 and refused.detail.startswith("You have a seat in")


async def _cancel_the_run(db, rush, admin) -> None:
    await raid_runs.cancel_run(db, rush.number, RunVersion(version=1), admin)


async def test_a_payment_that_is_confirmed_first_goes_back_with_the_run(rush, session_factory, admin_user):
    order_id, = await rush.orders(rush.customers[0])

    refused = await _second_waits(
        session_factory, lambda db: _confirm(db, order_id, admin_user), lambda db: _cancel_the_run(db, rush, admin_user))
    assert refused is None
    async with session_factory() as db:
        await raid_seats.follow_run(db, rush.run_id, BackgroundTasks())
        order = await db.get(Order, order_id, populate_existing=True)
        assert (order.status, order.gold_paid, order.refund["status"]) == (OrderStatus.CANCELLED, 5, "pending")


async def test_a_run_that_is_cancelled_first_takes_no_payment(rush, session_factory, admin_user):
    order_id, = await rush.orders(rush.customers[0])

    refused = await _second_waits(
        session_factory, lambda db: _cancel_the_run(db, rush, admin_user), lambda db: _confirm(db, order_id, admin_user))

    assert (refused.status_code, refused.detail) == (409, f"No seat left: RUN-{rush.number} is cancelled. Give the gold back")
    assert await rush.status(order_id) == ["pending"]


@pytest.mark.parametrize("cancels_first", [True, False])
async def test_a_customer_cancels_before_it_starts_or_goes_in_it(cancels_first, rush, session_factory, admin_user):
    """Only what a seat needs of the start: the change of the status, with the lock of every change. All of it is in test_raid_night.py."""
    order_id, = await rush.orders(rush.customers[0])
    async with session_factory() as db:
        await _confirm(db, order_id, admin_user)
        await db.commit()

    async def cancel(db):
        order = await db.scalar(select(Order).where(Order.id == order_id).with_for_update())
        await raid_seats.refuse_to_cancel(db, order)
        await execute_status_transition(db, order, OrderStatus.CANCELLED, ActorType.CUSTOMER, rush.customers[0].id)

    async def start(db):
        (await raid_runs.lock_run(db, rush.number)).status = "in_progress"
        await db.flush()

    refused = await _second_waits(session_factory, *((cancel, start) if cancels_first else (start, cancel)))

    assert (refused is None) is cancels_first and await rush.status(order_id) == ["cancelled" if cancels_first else "confirmed"]
    if refused:
        assert (refused.status_code, refused.detail) == (409, f"RUN-{rush.number} is in progress, so its seats cannot be cancelled")


async def test_two_who_cancel_the_same_seat_give_its_balance_back_once(rush, session_factory, admin_user):
    from app.routers.orders._settlement import settle_cancellation

    who = rush.customers[0]
    order_id, = await rush.orders(who, use_loyalty_balance=True, expected_to_pay=2)
    async with session_factory() as db:
        await _confirm(db, order_id, admin_user)
        await db.commit()

    async def cancel(db):
        order = await db.scalar(select(Order).where(Order.id == order_id).with_for_update())
        await execute_status_transition(db, order, OrderStatus.CANCELLED, ActorType.CUSTOMER, who.id)
        await settle_cancellation(db, order, None)

    refused = await _second_waits(session_factory, cancel, cancel)

    assert refused.status_code == 400
    async with session_factory() as db:
        assert (await db.get(User, who.id)).loyalty_balance == 3


async def test_two_admins_who_look_at_the_mails_of_two_runs_do_not_wait_for_each_other(rush, apart, session_factory, admin_user, monkeypatch):  # noqa: F811
    """Each one has a mail of both runs, in the contrary order. Whoever needs two runs takes them in one order (raid_runs.py)."""
    await rush.seats(5)
    async with session_factory() as db:
        other = await raid_runs.schedule_run(db, apart, admin_user)
        await db.commit()
        other_id, number, line = other.id, other.number, next(one.id for one in other.prices if one.kind == "seat")
        there = [await raid_seats.buy_seat(db, number, rush.wants(price_id=line), await db.get(User, one.id), "web") for one in rush.customers[:2]]
        await db.commit()
        there = [order.id for order in there]
    here = await rush.orders(*rush.customers[:2])
    async with session_factory() as db:
        code_of = {row.id: row.verification_code for row in await db.scalars(select(Order).where(Order.id.in_([*here, *there])))}
    codes = [ArrivedCode(character="Bank-Draenor", mails=[
        {"sender": "Rush-Draenor", "code": code_of[one], "copper": 50_000, "at": at} for at, one in enumerate(mails, 1_798_600_000)
    ]) for mails in ((here[0], there[0]), (there[1], here[1]))]
    look, met, first = arrived_mail._look, asyncio.Event(), set()

    async def looks(db, order_id, *args):
        """After its first mail, each one waits for the other: what they have locked until then is what can cross."""
        await look(db, order_id, *args)
        if db not in first:
            first.add(db)
            if len(first) == 2:
                met.set()
            try:
                await asyncio.wait_for(met.wait(), timeout=1)
            except asyncio.TimeoutError:
                pass  # the other one waits until this one ends, which is right

    monkeypatch.setattr(arrived_mail, "_look", looks)

    async def previews(code):
        async with session_factory() as db:
            return await arrived_mail.look_at(db, code, await db.get(User, admin_user.id))

    try:
        seen = await asyncio.wait_for(asyncio.gather(*map(previews, codes)), timeout=30)
        assert [[mail.outcomes[0].happens for mail in one.mails] for one in seen] == [["The seat is reserved."] * 2] * 2
    finally:
        async with session_factory() as db:
            orders = select(Order.id).where(Order.raid_run_id == other_id)
            numbers = list(await db.scalars(select(Order.order_number).where(Order.raid_run_id == other_id)))
            await db.execute(delete(AuditLog).where(AuditLog.resource_id.in_(numbers) | AuditLog.resource_name.in_(numbers)))
            await db.execute(delete(Notification).where(Notification.order_id.in_(orders)))
            await db.execute(delete(Order).where(Order.raid_run_id == other_id))
            await db.commit()
