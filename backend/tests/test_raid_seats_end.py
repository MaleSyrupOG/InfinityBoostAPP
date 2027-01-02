"""A seat is cancelled in time or too late, its customer cannot come, and its run moves or is cancelled. And what each one is told.

Covers:
- In time a customer cancels on either side: the balance comes back at once, and the gold with the receipt of always
- Too late they say that they cannot come: it is not given back, their place stays theirs, and whoever leads the run knows it
- A delay of up to 3 hours, also in several steps, does not open the limit again. Another date does, with 48 hours at least, and who could not
  come decides again
- A run that is cancelled gives everything back to everybody, once, also if it stops half way. Whoever changed it reads that it is done, and the
  open pages of who is out are read again
- What a customer hears of their seat is said once on the web and once in Discord, also if the bot was off
- The notices with an hour: 12 hours before the limit to cancel, and an hour before the start
- The page of the order, the list of the orders and the page of the run say how the seat is, and the open page of who boosts in it hears each
  change
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select, update

from app.models.audit import AuditAction, AuditLog
from app.models.marketing import Affiliate
from app.models.notification import AdminNotice, Notification
from app.models.order import Order, OrderStatus
from app.models.raid import RaidRun
from app.models.user import User
from app.routers.orders import _settlement
from app.services import raid_notices, raid_seats
from tests.test_friend_reward import account, web  # noqa: F401  fixtures
from tests.test_payment_deadline import _now
from tests.test_raid_boosters import PALADIN, ask, booster, done, pages, signs_up  # noqa: F401  fixtures
from tests.test_raid_notices import _forget, mark
from tests.test_raid_prices import new_raid, raid  # noqa: F401  fixtures
from tests.test_raid_runs import _cancel, _in, _leads, _move, _row, _why, ana, edit, form, schedule  # noqa: F401  fixtures
from tests.test_raid_seats import (  # noqa: F401  most of them are fixtures
    BOTH, _order, _reasons, _seat, at, buys, confirm, eva, leo, mia, reserved, seat_of, sent,
)
from tests.test_rates_and_rewards import saved  # noqa: F401  the tiers of a new database
from tests.test_team_invitations import _pushed, pushes  # noqa: F401  a fixture
from tests.test_who_hears import channel as in_the_channel, emails, heard, hears, told  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

GOLD_AND_BALANCE = pytest.mark.parametrize("gold, balance", [(400_000, 0), (300_000, 100_000), (0, 400_000)], ids=["gold", "both", "balance"])


@pytest.fixture
def pays(account, buys, reserved):  # noqa: F811
    """Somebody with a seat that they paid with gold, with balance or with both."""
    async def make(run: dict, gold: int = 400_000, balance: int = 0, name: str = "Eva", **changes) -> tuple[User, Order]:
        who = await account(name, loyalty_balance=balance)
        order = await (reserved if gold else buys)(who, run, use_loyalty_balance=balance > 0, **changes)
        assert (order.status, order.total_gold, order.balance_used) == (OrderStatus.CONFIRMED, gold, balance)
        return who, order
    return make


async def _passes(db_session, run: dict, **ago) -> RaidRun:
    """The limit to cancel of a run was so long ago."""
    row = await _row(db_session, run)
    row.cancel_until = _now() - timedelta(**(ago or {"minutes": 1}))
    await db_session.commit()
    return row


async def _balance(db_session, who: User) -> int:
    return await db_session.scalar(select(User.loyalty_balance).where(User.id == who.id))


# ------------------------------------------------------------------------------------------ in time


@BOTH
@GOLD_AND_BALANCE
async def test_a_customer_cancels_in_time_and_has_it_all_back(side, gold, balance, schedule, pays, at, client, db_session):  # noqa: F811
    run = await schedule()
    who, order = await pays(run, gold, balance)
    assert (await at(side, who, "GET", run)).json()["seat"]["can_cancel"] is True

    page = await at(side, who, "POST", run, "seat/cancel")

    assert page.status_code == 200 and page.json()["seat"] is None and page.json()["cannot_buy"] is None, page.text
    order = await _order(db_session, order.order_number)
    assert (order.status, await _balance(db_session, who), order.gold_paid) == (OrderStatus.CANCELLED, balance, gold)
    assert (order.refund or {}).get("amount") == (gold or None)
    assert (await client.get(f"/raids/{run['number']}")).json()["seats_left"] == 8


async def test_the_page_of_the_order_cancels_it_too(schedule, pays, web, db_session):  # noqa: F811
    run = await schedule()
    who, order = await pays(run)

    answer = await web(who, "POST", f"/orders/{order.id}/cancel")

    assert answer.status_code == 200 and answer.json()["refund"]["status"] == "pending", answer.text


async def test_the_balance_of_an_affiliate_pays_first_what_they_owe(schedule, buys, eva, at, db_session):  # noqa: F811
    run = await schedule()
    db_session.add(theirs := Affiliate(user_id=eva.id, referral_code="SEAT2026", available_balance=400_000))
    await db_session.commit()
    await buys(eva, run, use_affiliate_balance=True)
    await db_session.execute(update(Affiliate).where(Affiliate.id == theirs.id).values(owes=150_000))
    await db_session.commit()
    seat = (await at("web", eva, "GET", run)).json()["seat"]
    assert (seat["balance_used"], seat["affiliate_balance_used"]) == (400_000, 400_000)  # the question before it says it with this

    assert (await at("web", eva, "POST", run, "seat/cancel")).status_code == 200

    await db_session.refresh(theirs)
    assert (theirs.available_balance, theirs.owes) == (250_000, 0)
    said = await db_session.scalar(select(Notification.message).where(Notification.user_id == eva.id, Notification.title == "Seat Cancelled"))
    assert said.endswith("is cancelled. 250,000g of balance is in your account again, and 150,000g paid what you owed as an affiliate.")


@BOTH
async def test_the_item_is_free_again(side, schedule, reserved, eva, leo, at, client):  # noqa: F811
    run = await schedule()
    await reserved(eva, run, "VIP", "Voidheart")
    left = lambda page: {line["name"]: line["left"] for line in page.json()["sells"]}  # noqa: E731
    assert left(await client.get(f"/raids/{run['number']}"))["Voidheart"] == 0

    await at(side, eva, "POST", run, "seat/cancel")

    assert left(await client.get(f"/raids/{run['number']}")) == {"VIP": 2, "Shared loot": 8, "Voidheart": 1}


@BOTH
async def test_a_seat_that_is_not_paid_is_cancelled_at_any_time(side, schedule, buys, eva, at, db_session):  # noqa: F811
    run = await schedule()
    order = await buys(eva, run)
    await _passes(db_session, run)

    assert (await at(side, eva, "POST", run, "seat/cancel")).status_code == 200
    assert (await _order(db_session, order.order_number)).status == OrderStatus.CANCELLED


@BOTH
async def test_somebody_without_a_seat_cancels_nothing(side, schedule, reserved, eva, leo, at):  # noqa: F811
    run = await schedule()
    await reserved(eva, run)

    for path in ("seat/cancel", "seat/absent"):
        assert _why(await at(side, leo, "POST", run, path)) == (409, f"You have no seat in {run['name']}")


# ------------------------------------------------------------------------------------------- too late


@BOTH
async def test_too_late_they_say_that_they_cannot_come(side, schedule, ana, pays, at, web, client, heard, told, db_session):  # noqa: F811
    run = await schedule(leader=_leads(ana))
    who, order = await pays(run, 300_000, 100_000)
    await _passes(db_session, run)
    when = "It is too late to cancel this seat for its gold: the limit has passed. You can say that you cannot come, without gold back"

    seat = (await at(side, who, "GET", run)).json()["seat"]
    assert (seat["can_cancel"], seat["can_say_absent"], seat["is_absent"]) == (False, True, False)
    assert _why(await at(side, who, "POST", run, "seat/cancel")) == (409, when)
    assert _why(await web(who, "POST", f"/orders/{order.id}/cancel")) == (409, when)
    await _forget(db_session, told)

    page = await at(side, who, "POST", run, "seat/absent")

    assert page.json()["seat"]["is_absent"] is True, page.text
    order = await _order(db_session, order.order_number)
    assert (order.status, order.gold_paid, order.refund, await _balance(db_session, who)) == (OrderStatus.CONFIRMED, 300_000, None, 0)
    assert (await client.get(f"/raids/{run['number']}")).json()["seats_left"] == 7  # it stays theirs, and everybody is paid for it
    assert await heard(ana) == hears(f"A Customer Cannot Come to {run['name']}")
    crew = (await web(ana, "GET", f"/booster/raids/{run['number']}/crew")).json()
    assert [one["is_absent"] for one in crew["customers"]] == [True]
    assert _why(await at(side, who, "POST", run, "seat/absent")) == (409, f"Its leader knows already that you cannot come to {run['name']}")


@BOTH
async def test_in_time_nobody_loses_their_gold_by_mistake(side, schedule, pays, at):
    run = await schedule()
    who, _ = await pays(run)

    refused = await at(side, who, "POST", run, "seat/absent")

    assert refused.status_code == 409 and refused.json()["detail"].startswith("You can still cancel your seat and get everything back")


async def test_without_a_leader_the_admins_hear_that_a_customer_cannot_come(schedule, pays, at, told, db_session):  # noqa: F811
    run = await schedule()
    who, _ = await pays(run)
    await _passes(db_session, run)
    await _forget(db_session, told)

    await at("web", who, "POST", run, "seat/absent")

    assert [title for title, *_ in in_the_channel(told)] == [f"A Customer Cannot Come to {run['name']}"]


async def test_an_admin_can_cancel_it_late_and_give_it_back(schedule, pays, admin_client, db_session):
    run = await schedule()
    who, order = await pays(run, 300_000, 100_000)
    await _passes(db_session, run)

    answer = await admin_client.patch(f"/orders/{order.id}", json={"status": "cancelled", "reason": "They are in the hospital"})

    assert answer.status_code == 200, answer.text
    order = await _order(db_session, order.order_number)
    assert (order.refund["amount"], await _balance(db_session, who)) == (300_000, 100_000)


# ---------------------------------------------------------------------------------------- another date


async def _limit(db_session, run: dict) -> datetime:
    return (await _row(db_session, run)).cancel_until


@pytest.mark.parametrize("steps, opens", [
    ([timedelta(hours=3)], False), ([timedelta(hours=2), timedelta(hours=1)], False), ([timedelta(hours=2), timedelta(hours=2)], True),
    ([timedelta(hours=3, minutes=1)], True), ([timedelta(hours=-1)], True), ([timedelta(days=2)], True),
], ids=["3 hours", "in two steps", "two that are more than 3", "3 hours and a minute", "earlier", "another day"])
async def test_a_short_delay_does_not_open_the_limit_again(steps, opens, schedule, pays, admin_client, db_session):
    """Who had lost the right to their gold does not have it again for it. With another date they do."""
    run = await schedule(start_at=_in(hours=20), cancel_until=_in(hours=1))
    await pays(run)
    limit, closes = (await _passes(db_session, run)).cancel_until, datetime.fromisoformat(run["sales_close_at"])

    for step in steps:
        moved = await _move(admin_client, run, (datetime.fromisoformat(run["start_at"]) + step).isoformat())
        assert moved.status_code == 200, moved.text
        run = moved.json()

    now = await _limit(db_session, run)
    assert datetime.fromisoformat(run["sales_close_at"]) == closes + sum(steps, timedelta())
    if opens:  # 48 hours to decide, and no later than the close of the sales
        assert now == min(datetime.fromisoformat(run["sales_close_at"]), max(now, _now() + timedelta(hours=47, minutes=59)))
        assert now > _now()
    else:
        assert now == limit


async def test_an_edit_of_the_sales_between_two_delays_does_not_make_them_shorter(schedule, pays, edit, admin_client, db_session):  # noqa: F811
    """What the delays are counted from is the date of the limit to cancel, and not the last time that somebody saved the form."""
    run = await schedule(start_at=_in(hours=20), cancel_until=_in(hours=1))
    await pays(run)
    await _passes(db_session, run)
    later = lambda run: (datetime.fromisoformat(run["start_at"]) + timedelta(hours=3)).isoformat()  # noqa: E731
    row = (await _move(admin_client, run, later(run))).json()
    saved = await edit(row, sales_close_at=(datetime.fromisoformat(row["sales_close_at"]) + timedelta(minutes=5)).isoformat())
    assert saved.status_code == 200, saved.text
    assert await _limit(db_session, run) < _now()

    moved = await _move(admin_client, saved.json(), later(saved.json()))

    assert moved.status_code == 200, moved.text
    assert await _limit(db_session, run) > _now()  # six hours are another date: who paid can cancel again


@BOTH
@pytest.mark.parametrize("later, stays", [(timedelta(hours=2), True), (timedelta(days=2), False)], ids=["a short delay", "another day"])
async def test_who_could_not_come_can_come_on_another_date(side, later, stays, schedule, ana, pays, at, web, admin_client, db_session):  # noqa: F811
    """They said it of a date, and with another one they decide again. A short delay is the same night."""
    run = await schedule(leader=_leads(ana), start_at=_in(hours=20), cancel_until=_in(hours=1))
    who, _ = await pays(run)
    await _passes(db_session, run)
    assert (await at(side, who, "POST", run, "seat/absent")).json()["seat"]["is_absent"] is True

    moved = await _move(admin_client, run, (datetime.fromisoformat(run["start_at"]) + later).isoformat())

    assert moved.status_code == 200, moved.text
    seat = (await at(side, who, "GET", run)).json()["seat"]
    assert (seat["is_absent"], seat["can_cancel"]) == (stays, not stays)
    crew = (await web(ana, "GET", f"/booster/raids/{run['number']}/crew")).json()
    assert [one["is_absent"] for one in crew["customers"]] == [stays]


async def test_another_date_keeps_the_limit_at_its_distance_with_48_hours_at_least(schedule, pays, admin_client, db_session):
    run = await schedule()
    await pays(run)

    far = (await _move(admin_client, run, _in(days=20))).json()
    assert datetime.fromisoformat(far["cancel_until"]) == datetime.fromisoformat(far["start_at"]) - timedelta(hours=24)
    near = (await _move(admin_client, far, _in(days=2, hours=12))).json()  # a day before is in 36 hours
    assert abs(datetime.fromisoformat(near["cancel_until"]) - _now() - timedelta(hours=48)) < timedelta(minutes=1)
    nearer = (await _move(admin_client, near, _in(hours=30))).json()
    assert nearer["cancel_until"] == nearer["sales_close_at"]


async def test_short_delays_before_the_limit_move_it_with_the_run(schedule, pays, admin_client, db_session):
    """Nobody has lost anything yet. The distance is the same after each of them, and after another date too."""
    run = await schedule()
    await pays(run)

    for step in (timedelta(hours=2), timedelta(hours=3), timedelta(days=9)):
        run = (await _move(admin_client, run, (datetime.fromisoformat(run["start_at"]) + step).isoformat())).json()
        assert datetime.fromisoformat(run["start_at"]) - datetime.fromisoformat(run["cancel_until"]) == timedelta(hours=24)


async def test_a_short_delay_on_the_night_itself_leaves_the_sales_closed(schedule, pays, admin_client, db_session):
    run = await schedule(start_at=_in(hours=20), cancel_until=_in(hours=1))
    await pays(run)
    row = await _row(db_session, run)
    row.start_at, row.agreed_start_at = _now() + timedelta(minutes=30), _now() + timedelta(minutes=30)
    row.sales_close_at = closed = _now() - timedelta(minutes=90)
    row.cancel_until = _now() - timedelta(hours=20)
    await db_session.commit()

    moved = await _move(admin_client, run, _in(hours=1))

    assert moved.status_code == 200, moved.text
    assert (await _row(db_session, run)).sales_close_at == closed


async def test_a_run_with_customers_does_not_move_to_when_nobody_can_say_no(schedule, pays, admin_client):
    run = await schedule()
    await pays(run)

    status, why = _why(await _move(admin_client, run, _in(hours=1)))

    assert status == 400 and "its customers need time to cancel" in why


async def test_who_has_not_paid_keeps_their_time_until_the_sales_close(schedule, buys, eva, leo, admin_client, db_session):  # noqa: F811
    run = await schedule()
    order = await buys(eva, run)
    due = order.payment_due_at

    later = (await _move(admin_client, run, _in(days=9))).json()
    assert (await _order(db_session, order.order_number)).payment_due_at == due
    sooner = (await _move(admin_client, later, _in(hours=20))).json()
    assert (await _order(db_session, order.order_number)).payment_due_at == datetime.fromisoformat(sooner["sales_close_at"])


async def test_everybody_hears_the_new_date(schedule, ana, pays, buys, leo, admin_client, heard, told, db_session):  # noqa: F811
    run = await schedule(leader=_leads(ana))
    who, _ = await pays(run)
    await buys(leo, run)
    await _forget(db_session, told)

    moved = (await _move(admin_client, run, _in(days=9))).json()

    title = f"{run['name']} Has Another Date"
    for one in (who, leo, ana):
        assert title in (await heard(one))["bell"]
    said = await db_session.scalar(select(Notification.message).where(Notification.user_id == who.id, Notification.title == title))
    assert mark(moved["start_at"]) in said and mark(run["start_at"]) in said
    assert said.endswith(f"If you cannot come then, cancel your seat before {mark(moved['cancel_until'])}, and you get everything back.")


async def test_a_short_delay_says_that_the_limit_has_passed(schedule, pays, admin_client, db_session):
    run = await schedule(start_at=_in(hours=20), cancel_until=_in(hours=1))
    who, _ = await pays(run)
    await _passes(db_session, run)

    await _move(admin_client, run, (datetime.fromisoformat(run["start_at"]) + timedelta(hours=1)).isoformat())

    said = await db_session.scalar(select(Notification.message).where(
        Notification.user_id == who.id, Notification.title == f"{run['name']} Has Another Date"))
    assert said.endswith("The limit to cancel for your gold has passed, and it stays as it was.")


# --------------------------------------------------------------------------------- the run is cancelled


async def test_a_run_that_is_cancelled_gives_everything_back(schedule, ana, pays, buys, leo, at, admin_client, heard, told, db_session):  # noqa: F811
    """With every way of paying, to who has not paid too, and to who said too late that they cannot come."""
    run = await schedule(leader=_leads(ana))
    paid = [await pays(run, gold, balance, name) for gold, balance, name in ((400_000, 0, "Gold"), (300_000, 100_000, "Both"), (0, 400_000, "Balance"))]
    waiting = await buys(leo, run)
    await _passes(db_session, run)
    assert (await at("web", paid[0][0], "POST", run, "seat/absent")).json()["seat"]["is_absent"] is True
    await _forget(db_session, told)

    answer = await _cancel(admin_client, run)

    assert answer.status_code == 200, answer.text
    for (who, order), (gold, balance) in zip(paid, ((400_000, 0), (300_000, 100_000), (0, 400_000))):
        order = await _order(db_session, order.order_number)
        assert (order.status, order.gold_paid, await _balance(db_session, who)) == (OrderStatus.CANCELLED, gold, balance)
        assert (await _reasons(db_session, order))[-1] == ("cancelled", f"{run['name']} is cancelled")
        assert await heard(who) == hears(f"{run['name']} Is Cancelled")
        assert order.cancellation_dm_sent is True  # Discord hears it like this, and the bot does not say it again
    assert (await _order(db_session, waiting.order_number)).status == OrderStatus.CANCELLED
    said = await db_session.scalar(select(Notification.message).where(
        Notification.user_id == paid[1][0].id, Notification.title == f"{run['name']} Is Cancelled"))
    assert "An admin gives you your 300,000g back in the game" in said and "100,000g of balance is in your account again" in said
    # The Audit Log said that the run did it: it is the reason, and not who
    lines = (await db_session.scalars(select(AuditLog).where(AuditLog.action == AuditAction.REFUND_ISSUED))).all()
    assert [(one.user_id, one.user_name, one.details["reason"]) for one in lines] == [(None, "System", run["name"])] * 2
    # Who gives it back hears it once, with whose it is
    gold = [notice for notice in in_the_channel(told) if notice[0] == "Gold to Give Back"]
    assert len(gold) == 1
    message = await db_session.scalar(select(AdminNotice.message).where(AdminNotice.title == "Gold to Give Back"))
    assert "700,000g" in message and all(order.order_number in message for _, order in paid[:2]) and paid[2][1].order_number not in message
    assert "/admin refund and its number" in message


async def test_who_said_that_they_paid_reads_that_their_gold_comes_back_too(schedule, buys, sent, eva, leo, admin_client, db_session):  # noqa: F811
    """No admin had found it when the run was cancelled. Who had not sent it does not read of gold."""
    run = await schedule()
    await sent(eva, await buys(eva, run))
    await buys(leo, run)

    await _cancel(admin_client, run)

    said = {who.id: message for who in (eva, leo) if (message := await db_session.scalar(select(Notification.message).where(
        Notification.user_id == who.id, Notification.title == f"{run['name']} Is Cancelled")))}
    assert said[eva.id].endswith("If you sent its gold already, an admin gives it back when it arrives.")
    assert "gold" not in said[leo.id]


@pytest.mark.parametrize("way", ["the panel", "the page of the run", "discord"])
async def test_the_seats_that_are_left_follow_it_later_and_once(way, schedule, pays, admin_client, bot_client, admin_user, db_session, monkeypatch):
    """The server stops, or one of them fails: the next pass goes on with the ones that are left. Whoever cancelled the run reads that it is."""
    run = await schedule()
    paid = [await pays(run, 0, 400_000, name) for name in ("One", "Two", "Three")]
    # Plain values: what fails takes back what the session knows
    people, settle, broken = [(who.id, order.order_number) for who, order in paid], _settlement.settle_cancellation, paid[1][1].id

    async def fails(db, order, *args, **changes):
        if order.id == broken:
            raise RuntimeError("The server stops here")
        await settle(db, order, *args, **changes)

    monkeypatch.setattr(_settlement, "settle_cancellation", fails)
    path, version = f"/raids/{run['number']}/cancel", {"version": run["version"]}
    answer = await {
        "the panel": lambda: _cancel(admin_client, run), "the page of the run": lambda: admin_client.post(f"/booster{path}", json=version),
        "discord": lambda: bot_client.post(f"/bot{path}", params={"discord_id": admin_user.discord_id}, json=version),
    }[way]()
    assert answer.status_code == 200, answer.text
    assert answer.json().get("run", answer.json())["status"] == "cancelled"
    statuses = [(await _order(db_session, number)).status.value for _, number in people]
    assert statuses == ["cancelled", "confirmed", "cancelled"]

    monkeypatch.setattr(_settlement, "settle_cancellation", settle)
    for _ in range(2):
        await raid_seats.follow_runs(db_session)

    assert [(await _order(db_session, number)).status.value for _, number in people] == ["cancelled"] * 3
    balances = await db_session.scalars(select(User.loyalty_balance).where(User.id.in_([who for who, _ in people])))
    assert list(balances) == [400_000] * 3


@pytest.mark.parametrize("way", ["web", "discord", "the customer cancels"])
async def test_whoever_changes_a_seat_reads_it_also_if_another_one_fails(
    way, schedule, form, buys, sent, eva, leo, mia, web, admin_client, bot_client, admin_user, db_session, monkeypatch,  # noqa: F811
):
    """What fails is of somebody else, and takes back only what is theirs. The answer goes on with what it had."""
    run = await schedule(seats=1, sells=[form()["sells"][1]])
    order, other = await buys(leo, run), await buys(eva, run)
    order = await sent(leo, order)
    if way == "the customer cancels":  # the sales are closed, and who has not paid goes out with the first change
        row = await _row(db_session, run)
        row.cancel_until = row.sales_close_at = _now()
        await db_session.commit()
    gold = {
        "order_number": order.order_number, "gold_amount": 400_000, "payment_code": order.verification_code, "character_received": "Bank",
        "realm_received": "Draenor", "arrived_before": 0,
    }
    settle, broken, number, theirs = _settlement.settle_cancellation, other.id, order.order_number, other.order_number

    async def fails(db, order, *args, **changes):
        if order.id == broken:
            raise RuntimeError("The server stops here")
        await settle(db, order, *args, **changes)

    monkeypatch.setattr(_settlement, "settle_cancellation", fails)
    answer = await {
        "web": lambda: admin_client.post("/transactions", json=gold),
        "discord": lambda: bot_client.post("/bot/transactions", json={**gold, "confirmed_by_discord_id": admin_user.discord_id}),
        "the customer cancels": lambda: web(leo, "POST", f"/orders/{order.id}/cancel"),
    }[way]()

    assert answer.status_code == 200, answer.text
    assert (await _order(db_session, number)).status == (OrderStatus.CANCELLED if way == "the customer cancels" else OrderStatus.CONFIRMED)
    assert (await _order(db_session, theirs)).status == OrderStatus.PENDING  # the next pass looks again


@pytest.mark.parametrize("how", ["the run is cancelled", "somebody else has it", "the pass of each minute"])
async def test_the_open_page_of_who_is_out_is_read_again_after_it(how, schedule, form, pages, buys, sent, confirm, eva, leo, admin_client, admin_user, db_session):  # noqa: F811
    """Its live message comes after the change, or the page would go on saying that they have a seat. A seat that is paid does not ask by itself."""
    run = await schedule(seats=1, sells=[form()["sells"][1]])
    order, first = await buys(eva, run), await buys(leo, run)
    if how == "somebody else has it":
        first = await sent(leo, first)
    if how == "the pass of each minute":
        row = await _row(db_session, run)
        row.cancel_until = row.sales_close_at = _now()
        await db_session.commit()
    seen, sockets = [], await pages(eva, admin_user)

    async def reads_again(message):
        if message["type"] == "raid_update":
            seen.append((await _order(db_session, order.order_number)).status.value)

    sockets["Eva"].send_json = reads_again
    if how == "the run is cancelled":
        await _cancel(admin_client, run)
    elif how == "somebody else has it":
        await confirm(first)
    else:
        await raid_seats.follow_runs(db_session)

    assert seen and seen[-1] == "cancelled", seen
    assert {"type": "raid_update", "data": {"run_number": run["number"]}} in sockets["TestAdmin"].sent


async def test_the_open_page_of_who_boosts_hears_each_change_of_a_seat(schedule, pages, buys, sent, confirm, at, eva, ana, booster, signs_up):  # noqa: F811
    """The leader reads who goes, and if the run can start: they do not wait for the page to ask by itself."""
    run, bea, outsider = await schedule(leader=_leads(ana)), await booster("Bea"), await booster("Outsider")
    await signs_up(bea, run)
    order = await sent(eva, await buys(eva, run))
    said = {"type": "raid_update", "data": {"run_number": run["number"]}}

    async def hears_it(does) -> None:
        sockets = await pages(ana, bea, outsider)
        answer = await does
        assert answer.status_code == 200, answer.text
        assert {name: said in socket.sent for name, socket in sockets.items()} == {"Ana": True, "Bea": True, "Outsider": False}

    await hears_it(confirm(order))
    await hears_it(at("web", eva, "POST", run, "seat/cancel"))


async def test_who_has_not_paid_when_the_sales_close_is_out(schedule, buys, sent, eva, leo, db_session):  # noqa: F811
    """Also if nobody could be paid, and no time ran. A payment that was sent waits for an admin until the run starts."""
    run = await schedule()
    order, paid = await buys(eva, run), await sent(leo, await buys(leo, run))
    await db_session.execute(update(Order).where(Order.id == order.id).values(pay_to_character=None, payment_due_at=None))
    row = await _row(db_session, run)
    row.cancel_until = row.sales_close_at = _now()
    await db_session.commit()

    await raid_seats.follow_runs(db_session)

    assert [(await _order(db_session, one.order_number)).status.value for one in (order, paid)] == ["cancelled", "pending"]


# ------------------------------------------------------------------------------------------ what they hear


async def test_a_customer_hears_that_their_seat_is_reserved(schedule, ana, account, buys, sent, confirm, heard, told, emails, db_session):  # noqa: F811
    run, eva = await schedule(leader=_leads(ana)), await account("Eva", email="eva@seat.test", email_order_updates=True)
    order = await sent(eva, await buys(eva, run, "VIP"))
    await _forget(db_session, told)
    emails.clear()

    await confirm(order)

    assert await heard(eva) == hears("Seat Reserved", email="Seat Reserved")
    kept = await db_session.scalar(select(Notification).where(Notification.user_id == eva.id, Notification.title == "Seat Reserved"))
    assert kept.discord_until and kept.look == "seat_reserved" and kept.url == f"/lookup?order={order.order_number}"
    assert mark(run["start_at"]) in kept.message and "Ana leads it" in kept.message and mark(run["cancel_until"]) in kept.message


@pytest.mark.parametrize("who_does_it", ["they", "an admin"])
async def test_a_seat_that_is_cancelled_says_what_comes_back(who_does_it, schedule, pays, web, admin_client, heard, told, db_session):  # noqa: F811
    run = await schedule()
    who, order = await pays(run, 300_000, 100_000)
    await _forget(db_session, told)

    if who_does_it == "they":
        await web(who, "POST", f"/orders/{order.id}/cancel")
    else:
        await admin_client.patch(f"/orders/{order.id}", json={"status": "cancelled", "reason": "You asked for it"})

    assert await heard(who) == hears("Seat Cancelled")
    said = await db_session.scalar(select(Notification.message).where(Notification.user_id == who.id, Notification.title == "Seat Cancelled"))
    assert "300,000g back in the game" in said and "100,000g of balance" in said
    assert ("You asked for it" in said) is (who_does_it == "an admin")
    assert [title for title, *_ in in_the_channel(told)] == ["Gold to Give Back"]


async def test_who_waits_and_who_is_too_late_hear_what_to_do(schedule, eva, leo, buys, sent, confirm, heard, told, admin_client, form, db_session):  # noqa: F811
    run = await schedule(seats=1, sells=[form()["sells"][1]])
    first, _ = await buys(leo, run), await buys(eva, run)
    await _forget(db_session, told)

    first = await sent(leo, first)
    assert await heard(eva) == hears("Wait, Do Not Send the Gold Yet")
    await _forget(db_session, told)
    await raid_seats.follow_runs(db_session)
    assert await heard(eva) == {}  # it was said once
    await confirm(first)
    assert await heard(eva) == hears("Do Not Send the Gold")


async def test_who_waited_hears_that_they_can_pay(schedule, eva, leo, buys, sent, heard, told, admin_client, bot_client, form, db_session):  # noqa: F811
    """In private and in the ticket where they pay, which has no button to say that they sent it while they wait."""
    run = await schedule(seats=1, sells=[form()["sells"][1]])
    first, second = await buys(leo, run), await buys(eva, run)
    await db_session.execute(update(Order).where(Order.id == second.id).values(discord_channel_id="501", pay_to_character="Bank", pay_to_realm="Draenor"))
    await db_session.commit()

    async def in_discord() -> tuple:
        listed = (await bot_client.get("/bot/orders", params={"status": "pending", "limit": 200})).json()["orders"]
        payment = (await bot_client.get(f"/bot/orders/{second.order_number}/payment")).json()
        return next(one["asks_for_gold"] for one in listed if one["id"] == str(second.id)), payment["hold"], payment["left"]

    assert await in_discord() == (True, False, 400_000)
    first = await sent(leo, first)
    assert await in_discord() == (False, True, 0)
    assert {"order_number": second.order_number} in told.of("payment-details")

    await admin_client.post(f"/admin/orders/{first.id}/reject-payment", json={"reason": "It is not in the mail"})

    assert "You Can Send the Gold Now" in (await heard(eva))["discord"] and await in_discord() == (True, False, 400_000)
    assert told.of("payment-details").count({"order_number": second.order_number}) == 2


async def test_who_waited_and_has_nobody_to_pay_waits_for_an_admin(schedule, eva, leo, buys, sent, admin_client, form, bot_client, db_session):  # noqa: F811
    """The seat is free, and no character receives that gold: nobody says to send it."""
    run = await schedule(seats=1, sells=[form()["sells"][1]])
    first, second = await buys(leo, run), await buys(eva, run)
    assert second.pay_to_character is None
    first = await sent(leo, first)

    await admin_client.post(f"/admin/orders/{first.id}/reject-payment", json={"reason": "It is not in the mail"})

    said = await db_session.scalar(select(Notification.message).where(Notification.user_id == eva.id).order_by(Notification.created_at.desc()).limit(1))
    assert "is free" in said and "An admin will tell you which character receives its gold" in said and "Send its gold" not in said
    payment = (await bot_client.get(f"/bot/orders/{second.order_number}/payment")).json()
    assert (payment["hold"], payment["waits"], payment["pay_to"]) == (False, True, None)


async def test_the_boosters_of_the_app_do_not_hear_of_a_new_seat(schedule, eva, buys, monkeypatch):  # noqa: F811
    """It is no work for them: their lists stay as they are, and nothing pops up."""
    from app.websocket import manager

    heard, real = [], manager.broadcast

    async def listens(message, audience=("admin", "booster", "advertiser"), skip=()):
        heard.append((message["type"], set(audience)))
        await real(message, audience=audience, skip=skip)

    monkeypatch.setattr(manager, "broadcast", listens)
    await buys(eva, await schedule())

    assert ("new_order", {"admin"}) in heard
    assert all(audience == {"admin"} for _, audience in heard)


async def _pass(db_session, run: dict, told, **changes) -> None:
    """The run is as near as it says, and the pass of every minute."""
    row = await _row(db_session, run)
    for name, value in changes.items():
        setattr(row, name, value)
    row.told = []
    await db_session.commit()
    await _forget(db_session, told)
    await raid_notices.run_raid_notices(db_session)


async def test_twelve_hours_before_the_limit_the_customers_are_reminded(schedule, pays, buys, leo, heard, told, db_session):  # noqa: F811
    run = await schedule()
    who, _ = await pays(run)
    await buys(leo, run)  # who has not paid has another limit

    await _pass(db_session, run, told, cancel_until=_now() + timedelta(hours=11))
    await raid_notices.run_raid_notices(db_session)

    title = f"Last Hours to Cancel {run['name']}"
    assert (await heard(who), await heard(leo)) == (hears(title), {})
    assert await db_session.scalar(select(func.count(Notification.id)).where(Notification.title == title)) == 1


async def test_an_hour_before_the_customers_are_called(schedule, ana, pays, at, heard, told, db_session):  # noqa: F811
    """But for who said already that they cannot come."""
    run = await schedule(leader=_leads(ana))
    (who, _), (absent, _) = await pays(run), await pays(run, name="Absent")
    await _passes(db_session, run)
    await at("web", absent, "POST", run, "seat/absent")
    now = _now()

    await _pass(
        db_session, run, told, start_at=now + timedelta(minutes=50), cancel_until=now - timedelta(hours=1), sales_close_at=now - timedelta(minutes=30),
    )

    title = f"{run['name']} Starts Soon"
    assert (await heard(who), await heard(absent)) == (hears(title), {})
    said = await db_session.scalar(select(Notification).where(Notification.user_id == who.id, Notification.title == title))
    assert "Áccéntúatíon-Argent Dawn" in said.message and "Ana leads it" in said.message
    assert said.look == "seat_soon"  # with the button to say that they cannot come


async def test_a_part_of_the_payment_is_a_payment_when_the_run_moves(schedule, eva, buys, admin_client, db_session):  # noqa: F811
    run = await schedule()
    order = await buys(eva, run)
    await admin_client.post("/transactions", json={
        "order_number": order.order_number, "gold_amount": 5, "arrived_before": 0, "payment_code": order.verification_code, "character_received": "Bank", "realm_received": "Draenor",
    })

    await _move(admin_client, run, _in(days=9))

    said = await db_session.scalar(select(Notification.message).where(
        Notification.user_id == eva.id, Notification.title == f"{run['name']} Has Another Date"))
    assert said.endswith("If you cannot come then, cancel your order, and you get everything back.")


# --------------------------------------------------------------------------------------- how a seat is read


async def test_a_payment_that_nobody_checked_is_not_sold_yet(schedule, ana, reserved, buys, sent, eva, leo, web):  # noqa: F811
    """What the boosters read that they earn: it counts as a seat that is left, at the cheapest price."""
    run = await schedule(leader=_leads(ana), seats=2)
    pay = lambda: web(ana, "GET", f"/booster/raids/{run['number']}/crew")  # noqa: E731
    empty = (await pay()).json()["pay"]
    waiting = await buys(eva, run, "VIP")
    await sent(eva, waiting)
    assert (await pay()).json()["pay"] == empty and empty["sold"] == 0

    await reserved(leo, run, "VIP")

    now = (await pay()).json()["pay"]
    assert now["sold"] == 1 and now["share"] > empty["share"]


async def test_each_page_says_how_the_seat_is(schedule, ana, reserved, eva, web, admin_client, bot_client, signs_up, db_session):  # noqa: F811
    run = await schedule()
    await signs_up(ana, run, plays=PALADIN)
    leads = await admin_client.post(f"/booster/raids/{run['number']}/leader", json={"user_id": str(ana.id)})
    assert leads.status_code == 200, leads.text
    order = await reserved(eva, run, "VIP", "Voidheart")

    detail = (await web(eva, "GET", f"/orders/lookup/{order.order_number}")).json()
    listed = (await web(eva, "GET", "/orders/", params={"my_orders": True})).json()["orders"][0]
    of_admin = (await admin_client.get(f"/orders/{order.id}")).json()
    of_admin_listed = next(one for one in (await admin_client.get("/orders/")).json()["orders"] if one["id"] == str(order.id))
    in_discord = (await bot_client.get(f"/bot/orders/{order.order_number}")).json()
    in_a_list = (await bot_client.get("/bot/orders", params={"customer_discord_id": eva.discord_id})).json()["orders"][0]

    for page in (detail, listed, of_admin, of_admin_listed, in_discord, in_a_list):
        seat = page["seat"]
        assert (seat["run_number"], seat["run_name"], seat["seat"], seat["item"]) == (run["number"], run["name"], "VIP", "Voidheart")
        assert (seat["start_at"], seat["cancel_until"], seat["leader"]) == (run["start_at"], run["cancel_until"], "Ana")
        assert (seat["leader_character"], seat["can_cancel"], seat["hold"]) == ("Cruzada-Argent Dawn", True, False)
        assert page.get("service_name", run["name"]).endswith(run["name"])


async def test_the_run_says_which_payment_tickets_close(schedule, reserved, buys, eva, leo, bot_client, db_session):  # noqa: F811
    """A paid seat is in no list of the bot. Its ticket comes with the age of its order: an older channel is of another one."""
    run = await schedule()
    paid, waiting = await reserved(eva, run), await buys(leo, run)
    await db_session.execute(update(Order).where(Order.id.in_([paid.id, waiting.id])).values(discord_channel_id="501"))
    await db_session.commit()

    listed = next(one for one in (await bot_client.get("/bot/raids")).json() if one["number"] == run["number"])

    assert listed["channel"]["paid_tickets"] == [
        {"order_number": paid.order_number, "discord_channel_id": "501", "created_at": paid.created_at.isoformat()}]
    assert listed["channel"]["inside"] == [eva.discord_id]  # who has not paid does not get in


async def test_an_admin_reads_the_seats_of_a_run_and_a_booster_does_not(schedule, ana, reserved, buys, sent, eva, leo, web, admin_client):  # noqa: F811
    """Who pays what is only for the admins, and so are the payments that wait."""
    run = await schedule(leader=_leads(ana))
    order = await reserved(eva, run, "VIP")
    waiting = await sent(leo, await buys(leo, run))

    of_admin = (await admin_client.get(f"/booster/raids/{run['number']}/crew")).json()
    of_leader = (await web(ana, "GET", f"/booster/raids/{run['number']}/crew")).json()

    assert [(one["order_number"], one["is_reserved"], one["is_sent"], one["total_gold"]) for one in of_admin["seats"]] == [
        (order.order_number, True, True, 1_200_000), (waiting.order_number, False, True, 400_000)]
    assert of_leader["seats"] is None
    assert "1200000" not in str(of_leader["customers"]) and order.order_number not in str(of_leader)
    refused = await web(ana, "GET", f"/orders/{order.id}")
    assert refused.status_code == 403


async def test_what_was_done_with_a_seat_is_in_the_audit_log(schedule, pays, at, db_session):
    run = await schedule()
    who, order = await pays(run)
    await _passes(db_session, run)
    await at("discord", who, "POST", run, "seat/absent")

    assert await db_session.scalar(select(func.count(AuditLog.id)).where(AuditLog.resource_name == order.order_number, AuditLog.action == "raid_seat_absent")) == 1
