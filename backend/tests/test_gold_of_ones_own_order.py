"""Nobody writes down the gold of their own order, as its customer or as its advertiser, nor of one that they do: another admin does it, or
the owner.

Covers:
- Every way of saying that gold came or did not, of giving it back and of changing the price, on the web and in Discord
- The gold of a seat that somebody else has, an order that starts paid, what was written down by mistake, and the refund of a dispute
- The same of an order that they do, or have a place in, and its lists offer no button for it
- The owner of the website can: they may be the only admin
- What moves no gold stays: an order that a balance covers, one that is paid already, and cancelling while a customer could
- Cancelling it once somebody has begun it, or a seat after the limit of its run, is for another admin too, also if it was taken back
- And so is what gives back a seat of theirs after that limit: cancelling its whole run, or giving it another date or another limit
- Who did an order, or led it, does not solve its dispute
- Nobody is paid for having brought the customer of an order whose gold they wrote down, nor of a price that nobody else has looked at

The mails that the addon saw have the same rule (test_arrived_mail.py), and so has who is paid (test_nobody_pays_themselves.py).
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.models.audit import AuditLog
from app.models.customer import Referral
from app.models.marketing import Affiliate, AffiliateEarning, AffiliateReferral
from app.models.notification import Notification
from app.models.operations import Dispute, DisputeCategory, DisputeStatus
from app.models.order import BoosterRole, Order, OrderBooster, OrderBoosterStatus, OrderRoll, OrderStatus
from app.models.raid import RaidRun, RaidSignup
from app.models.transaction import Transaction
from app.models.user import User, UserRole
from app.permissions import MANAGE_ORDERS, MANAGE_PAYMENTS
from tests.test_friend_reward import account, web  # noqa: F401  fixtures
from tests.test_raid_boosters import booster  # noqa: F401  a fixture
from tests.test_raid_prices import buy, new_raid, raid  # noqa: F401  fixtures
from tests.test_raid_runs import _in, edit, form, schedule  # noqa: F401  some are fixtures
from tests.test_raid_seats import at, buys, confirm, eva, leo, reserved, seat_of, sent, too_late  # noqa: F401  fixtures
from tests.test_rates_and_rewards import saved  # noqa: F401  the tiers of a new database
from tests.test_roll_expiry import _new_order, _now
from tests.test_team_invitations import _ok, _refusal, as_user, person  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

WHY = "It is your own order: another admin, or the owner, writes down its gold and its price."
WHAT_THEY_DO = "You do this order, or rolled for it: another admin, or the owner, writes down its gold and its price."
BOTH = pytest.mark.parametrize("which", ["customer", "advertiser"])


@pytest.fixture
async def goldie(person) -> User:  # noqa: F811
    """She manages the orders and the payments."""
    return await person(
        "Goldie", "advertiser", "admin", role=UserRole.ADMIN, admin_permissions=[MANAGE_ORDERS, MANAGE_PAYMENTS],
        discord_id="912345678901234567",
    )


@pytest.fixture
def hers(goldie, customer_user, advertiser_user, test_service, db_session):
    """An order that she buys, or that she brought."""
    async def make(which: str, **values) -> Order:
        order = _new_order((goldie if which == "customer" else customer_user).id, test_service.id, ends_in_seconds=None)
        if which == "advertiser" or values.get("advertiser_collects"):
            values = {
                "advertiser_id": (goldie if which == "advertiser" else advertiser_user).id, "advertiser_commission_rate_bp": 1500, **values,
            }
        for name, value in {"status": OrderStatus.PENDING, **values}.items():
            setattr(order, name, value)
        db_session.add(order)
        await db_session.commit()
        return order
    return make


@pytest.fixture
def does(as_user, client, bot_client):  # noqa: F811
    """An admin does one of the WAYS, on the web or with a command."""
    def ask(who: User, order: Order, way):
        method, path, body = way(order, who)
        if path.startswith("/bot/"):
            return bot_client.request(method, path, json=body, params={"admin_discord_id": who.discord_id})
        return getattr(as_user(who), method.lower())(path, **({"json": body} if body else {}))
    return ask


# ------------------------------------------------------------------------------------------- the ways of doing it


def _gold(order: Order, **more) -> dict:
    before = 0 if more.get("type") == "payout" else order.gold_paid or 0
    return {
        "order_number": order.order_number, "gold_amount": 40_000, "character_received": "Bank", "realm_received": "Draenor", "arrived_before": before,
        **more,
    }


def _web(**more):
    return lambda order, who: ("POST", "/transactions", _gold(order, **more))


def _discord(**more):
    return lambda order, who: ("POST", "/bot/transactions", _gold(order, confirmed_by_discord_id=who.discord_id, **more))


def _button(name: str, **body):
    return lambda order, who: ("POST", f"/admin/orders/{order.id}/{name}", body)


def _refund(reissue: bool, discord: bool = False):
    return lambda order, who: (
        "POST", f"/bot/orders/{order.order_number}/refund/send" if discord else f"/orders/{order.id}/refund/send",
        {"amount": 40_000, "reissue": reissue},
    )


SENT = {"payment_submitted_at": _now()}
PAID = {"status": OrderStatus.CONFIRMED, "gold_paid": 100_000}
CANCELLED = {"status": OrderStatus.CANCELLED, "gold_paid": 40_000}
GIVEN = {**CANCELLED, "refund_amount": 40_000, "refund_sent_at": _now(), "refund_expires_at": _now() + timedelta(hours=9)}
COLLECTED = {"advertiser_collects": True, "pay_to_character": "Bank", "pay_to_realm": "Draenor"}

# What it does: what the order says before, and what is asked for
WAYS = {
    "Record Payment": ({}, _web(without_code=True)),
    "Record Payment, with another price": ({}, _web(without_code=True, total_gold=90_000)),
    "/admin confirm": ({}, _discord(without_code=True)),
    "a refund by hand": (PAID, _web(type="refund")),
    "a refund by hand in Discord": (PAID, _discord(type="refund")),
    "gold of a cancelled order": ({"status": OrderStatus.CANCELLED}, _web(without_code=True)),
    "Confirm Payment": (SENT, _button("confirm-payment", without_code=True, left=100_000)),
    "Reject Payment": (SENT, _button("reject-payment", reason="It is not there")),
    "Override Status": ({}, _button("override-status", status="confirmed", reason="I have it")),
    "the status": ({}, lambda order, who: ("PATCH", f"/orders/{order.id}", {"status": "confirmed"})),
    "the status in Discord": ({}, lambda order, who: ("PATCH", f"/bot/orders/{order.order_number}", {"status": "confirmed"})),
    "/admin setprice": ({}, lambda order, who: ("PATCH", f"/bot/orders/{order.order_number}", {"total_gold": 90_000})),
    "the refund with its receipt": (CANCELLED, _refund(False)),
    "/admin refund": (CANCELLED, _refund(False, discord=True)),
    "another code of the refund": (GIVEN, _refund(True)),
    "It Was Paid to its advertiser": (
        COLLECTED, lambda order, who: ("POST", f"/admin/hand-overs/{order.order_number}", {"what": "paid", "reason": "They say so"})),
}
each_way = pytest.mark.parametrize("before, way", WAYS.values(), ids=WAYS)


@BOTH
@each_way
async def test_another_admin_does_it(which, before, way, hers, does, goldie, admin_user, db_session):
    order = await hers(which, **before)
    told = select(func.count(AuditLog.id)).where(AuditLog.resource_name.contains(order.order_number))
    was = (order.status, order.gold_paid, order.total_gold, order.payment_submitted_at, order.refund_sent_at, order.refund_code_digest, order.version)

    assert _refusal(await does(goldie, order, way)) == (403, WHY)

    await db_session.refresh(order)
    assert was == (
        order.status, order.gold_paid, order.total_gold, order.payment_submitted_at, order.refund_sent_at, order.refund_code_digest, order.version)
    assert await db_session.scalar(select(func.count(Transaction.id)).where(Transaction.order_id == order.id)) == 0
    assert await db_session.scalar(told) == 0
    await _ok(does(admin_user, order, way))


@BOTH
@each_way
async def test_the_owner_can(which, before, way, hers, does, goldie, monkeypatch):
    monkeypatch.setattr(get_settings(), "owner_discord_id", goldie.discord_id)

    await _ok(does(goldie, await hers(which, **before), way))


@BOTH
async def test_a_payout_by_hand_of_their_order_too(which, hers, does, goldie, admin_user, booster_user, db_session):
    order = await hers(which, status=OrderStatus.COMPLETED, gold_paid=100_000, booster_id=booster_user.id)

    for way in (_web(type="payout"), _discord(type="payout")):
        assert _refusal(await does(goldie, order, way)) == (403, WHY)
    assert await db_session.scalar(select(func.count(Transaction.id)).where(Transaction.order_id == order.id)) == 0
    await _ok(does(admin_user, order, _web(type="payout")))


@BOTH
@pytest.mark.parametrize("what", ["paid", "not_arrived", "not_paid", "covered", "undo"])
async def test_nor_what_is_decided_of_the_gold_that_an_advertiser_has(which, what, hers, does, goldie):
    order = await hers(which, **COLLECTED)

    answer = await does(goldie, order, lambda order, who: ("POST", f"/admin/hand-overs/{order.order_number}", {"what": what, "reason": "Mine"}))

    assert _refusal(answer) == (403, WHY)


async def test_the_list_of_that_gold_says_which_ones_are_hers(hers, as_user, goldie, advertiser_user):  # noqa: F811
    """The page offers no button for hers."""
    marked = {**COLLECTED, "payment_submitted_at": _now()}
    bought, brought = await hers("customer", **marked), await hers("advertiser", **marked)

    rows = (await _ok(as_user(goldie).get("/admin/hand-overs")))["orders"]

    assert {row["order_number"]: (row["advertiser"]["id"], row["another_writes"]) for row in rows} == {
        bought.order_number: (str(advertiser_user.id), WHY), brought.order_number: (str(goldie.id), WHY),
    }


@BOTH
async def test_the_command_says_it_before_its_windows(which, hers, does, goldie, admin_user):
    """/admin confirm and /admin refund read the order first, and nobody writes a code for nothing."""
    order = await hers(which)

    def read(order, who):
        return "GET", f"/bot/orders/{order.order_number}/gold", None

    assert _refusal(await does(goldie, order, read)) == (403, WHY)
    assert (await _ok(does(admin_user, order, read)))["left"] == 100_000


async def test_the_list_of_transactions_offers_no_undo_of_theirs(hers, as_user, goldie, admin_client, db_session):  # noqa: F811
    order = await hers("advertiser", **{**COLLECTED, **PAID, "handed_over_at": _now()})
    db_session.add(Transaction(order_id=order.id, type="PAYMENT", gold_amount=100_000, character_received="Bank", realm_received="Draenor"))
    await db_session.commit()
    path = f"/transactions?order_id={order.id}"

    # The panel says there who does it
    for who, undoes in ((as_user(goldie), (False, WHY)), (admin_client, (True, None))):
        one, = (await _ok(who.get(path)))["transactions"]
        assert (one["can_undo"], one["another_undoes"]) == undoes


@pytest.mark.parametrize("way", [
    lambda order, who: ("POST", f"/admin/orders/{order.id}/confirm-payment", {"without_code": True, "give_back": True, "left": order.total_gold}),
    _web(without_code=True, give_back=True), _discord(without_code=True, give_back=True),
], ids=["Confirm Payment", "Record Payment", "/admin confirm"])
async def test_the_gold_of_a_seat_that_is_taken_goes_back_with_another_admin(way, too_late, does, goldie, admin_user, db_session):  # noqa: F811
    too_late.customer_id = goldie.id
    await db_session.commit()

    assert _refusal(await does(goldie, too_late, way)) == (403, WHY)
    assert too_late.status == OrderStatus.PENDING
    await _ok(does(admin_user, too_late, way))
    assert too_late.status == OrderStatus.CANCELLED


async def test_an_order_that_starts_paid_is_not_for_whoever_makes_it(goldie, as_user, admin_client, test_service, monkeypatch, db_session):  # noqa: F811
    asked = {
        "service_id": str(test_service.id), "customer_discord_id": goldie.discord_id, "total_gold": 100_000, "character_name": "Goldiechar",
        "character_realm": "Draenor", "region": "eu", "faction": "horde",
    }

    assert _refusal(await as_user(goldie).post("/admin/orders", json=asked)) == (403, WHY)
    assert await db_session.scalar(select(func.count(Order.id)).where(Order.customer_id == goldie.id)) == 0
    await _ok(admin_client.post("/admin/orders", json=asked))
    monkeypatch.setattr(get_settings(), "owner_discord_id", goldie.discord_id)
    await _ok(as_user(goldie).post("/admin/orders", json=asked))


@pytest.fixture
def disputed(hers, db_session):  # noqa: F811
    """An order of hers that is being done, and what its customer says of it."""
    async def make(which: str) -> Dispute:
        order = await hers(which, **{**PAID, "status": OrderStatus.IN_PROGRESS})
        dispute = Dispute(
            order_id=order.id, customer_id=order.customer_id, category=DisputeCategory.TIMING, subject="Late", description="Nobody has come",
            status=DisputeStatus.OPEN,
        )
        db_session.add(dispute)
        await db_session.commit()
        return dispute
    return make


def _resolve(who, dispute: Dispute, **answer):
    return who.post(f"/operations/disputes/{dispute.id}/resolve", json={"resolution_notes": "We looked at it together", **answer})


@BOTH
@pytest.mark.parametrize("answer, gold", [
    ({"resolution_type": "full_refund"}, 100_000), ({"resolution_type": "full_refund", "refund_amount": 0}, 0),
    ({"resolution_type": "partial_refund", "refund_amount": 5_000}, 5_000), ({"resolution_type": "redo_service", "refund_amount": 5_000}, 5_000),
], ids=["all of it", "all of it, by hand", "a part", "with another answer"])
async def test_another_admin_decides_what_a_dispute_gives_back(which, answer, gold, disputed, goldie, as_user, admin_client, db_session):  # noqa: F811
    dispute = await disputed(which)

    assert _refusal(await _resolve(as_user(goldie), dispute, **answer)) == (403, WHY)

    await db_session.refresh(dispute)
    assert (dispute.status, dispute.refund_amount) == (DisputeStatus.OPEN, None)
    await _ok(_resolve(admin_client, dispute, **answer))
    await db_session.refresh(dispute)
    assert (dispute.status, dispute.refund_amount) == (DisputeStatus.RESOLVED, gold)


@BOTH
async def test_a_dispute_without_gold_is_theirs_too_and_the_owner_gives_it_back(which, disputed, goldie, as_user, admin_client, monkeypatch):  # noqa: F811
    first, second = await disputed(which), await disputed(which)

    async def listed(who) -> set[str | None]:
        """The page asks nobody for the gold that they cannot decide. The list says it, and each one alone too."""
        rows = (await _ok(who.get("/operations/disputes")))["disputes"]
        return {one["another_writes"] for one in rows} | {
            (await _ok(who.get(f"/operations/disputes/{one['id']}")))["another_writes"] for one in rows}

    assert (await listed(as_user(goldie)), await listed(admin_client)) == ({WHY}, {None})
    await _ok(_resolve(as_user(goldie), first, resolution_type="no_action"))
    monkeypatch.setattr(get_settings(), "owner_discord_id", goldie.discord_id)
    assert await listed(as_user(goldie)) == {None}
    await _ok(_resolve(as_user(goldie), second, resolution_type="full_refund"))


# ------------------------------------------------------------------------------------------- of an order that she does


@pytest.fixture
def boosts(hers, goldie, booster_user, db_session):
    """An order of somebody else that she does, in one of the ways of being in it."""
    async def make(how: str, **values) -> Order:
        order = await hers("nobody", **values)
        if how == "has it":
            order.booster_id = goldie.id
        else:
            order.booster_id, order.required_boosters = booster_user.id, 2
            db_session.add(OrderBooster(order_id=order.id, booster_id=goldie.id, role=BoosterRole.MDPS, status=OrderBoosterStatus(how)))
        await db_session.commit()
        return order
    return make


@each_way
async def test_whoever_does_an_order_writes_nothing_of_its_gold(before, way, boosts, does, goldie, admin_user, db_session):
    order = await boosts("has it", **before)
    was = (order.status, order.gold_paid, order.total_gold, order.payment_submitted_at, order.refund_sent_at, order.version)

    assert _refusal(await does(goldie, order, way)) == (403, WHAT_THEY_DO)

    await db_session.refresh(order)
    assert was == (order.status, order.gold_paid, order.total_gold, order.payment_submitted_at, order.refund_sent_at, order.version)
    assert await db_session.scalar(select(func.count(Transaction.id)).where(Transaction.order_id == order.id)) == 0
    await _ok(does(admin_user, order, way))


@each_way
async def test_the_owner_can_of_what_they_do_too(before, way, boosts, does, goldie, monkeypatch):
    monkeypatch.setattr(get_settings(), "owner_discord_id", goldie.discord_id)

    await _ok(does(goldie, await boosts("has it", **before), way))


@pytest.mark.parametrize("how, writes", [
    ("invited", False), ("accepted", False), ("active", False), ("completed", False), ("declined", True), ("reassigned", True),
])
async def test_nor_does_whoever_has_a_place_in_its_team(how, writes, boosts, does, goldie):
    order = await boosts(how)

    for way in (_web(without_code=True), _discord(without_code=True)):
        answer = await does(goldie, order, way)
        if writes:
            assert answer.status_code == 200, answer.text
            return  # the same gold would be there twice
        assert _refusal(answer) == (403, WHAT_THEY_DO)


async def test_the_command_says_it_before_its_windows_of_what_she_does_too(boosts, does, goldie):
    def read(order, who):
        return "GET", f"/bot/orders/{order.order_number}/gold", None

    assert _refusal(await does(goldie, await boosts("has it"), read)) == (403, WHAT_THEY_DO)


async def test_and_so_do_the_lists_of_the_gold(boosts, as_user, goldie, admin_client, db_session):  # noqa: F811
    """No button for what she does: neither the hand-over, nor the refund, nor what undoes a payment."""
    with_its_advertiser = await boosts("has it", **{**COLLECTED, "payment_submitted_at": _now()})
    cancelled = await boosts("active", **CANCELLED)
    arrived = await boosts("has it", **{**COLLECTED, **PAID, "handed_over_at": _now()})
    db_session.add(Transaction(order_id=arrived.id, type="PAYMENT", gold_amount=100_000, character_received="Bank", realm_received="Draenor"))
    await db_session.commit()

    for who, another in ((as_user(goldie), WHAT_THEY_DO), (admin_client, None)):
        rows = {row["order_number"]: row["another_writes"] for row in (await _ok(who.get("/admin/hand-overs")))["orders"]}
        assert rows == {with_its_advertiser.order_number: another}
        rows = {row["order_number"]: row["another_writes"] for row in (await _ok(who.get("/admin/refunds")))["refunds"]}
        assert rows == {cancelled.order_number: another}
        one, = (await _ok(who.get(f"/transactions?order_id={arrived.id}")))["transactions"]
        assert (one["can_undo"], one["another_undoes"]) == (another is None, another)
        assert (await _ok(who.get(f"/orders/{arrived.id}")))["another_writes"] == another


@pytest.mark.parametrize("how", ["rolled for it", "is invited to it"])
@pytest.mark.parametrize("answer", [
    {"resolution_type": "full_refund"}, {"resolution_type": "partial_refund", "refund_amount": 5_000}, {"resolution_type": "redo_service", "refund_amount": 5_000},
], ids=["all of it", "a part", "with another answer"])
async def test_nor_does_she_decide_what_a_dispute_gives_back_of_one_that_could_be_hers(  # noqa: F811
    answer, how, boosts, hers, as_user, goldie, admin_client, db_session,
):
    """Nobody has done it yet, so she can solve it without gold. Whoever did it solves nothing of it."""
    if how == "rolled for it":
        order = await hers("nobody", **{**PAID, "status": OrderStatus.ROLLING})
        db_session.add(OrderRoll(order_id=order.id, booster_id=goldie.id, roll_value=90, role="mdps"))
    else:
        order = await boosts("invited", **PAID)
    db_session.add(dispute := Dispute(
        order_id=order.id, customer_id=order.customer_id, category=DisputeCategory.TIMING, subject="Late", description="Nobody has come",
        status=DisputeStatus.OPEN))
    await db_session.commit()

    for who, another in ((as_user(goldie), WHAT_THEY_DO), (admin_client, None)):
        listed, = (await _ok(who.get("/operations/disputes")))["disputes"]
        page = await _ok(who.get(f"/operations/disputes/{dispute.id}"))
        assert [(one["another_writes"], one["is_about_them"]) for one in (listed, page)] == [(another, False)] * 2
    assert _refusal(await _resolve(as_user(goldie), dispute, **answer)) == (403, WHAT_THEY_DO)
    await db_session.refresh(dispute)
    assert (dispute.status, dispute.refund_amount) == (DisputeStatus.OPEN, None)
    await _ok(_resolve(as_user(goldie), dispute, resolution_type="no_action"))


async def test_what_she_does_is_still_hers_to_cancel(boosts, does, goldie):
    """Nobody is paid for it then."""
    await _ok(does(goldie, await boosts("has it", **{**PAID, "status": OrderStatus.IN_PROGRESS}), CANCELS["the status"]))


# ------------------------------------------------------------------------------------------------- what stays


async def test_an_order_that_the_balance_covers_is_confirmed_by_itself(goldie, as_user, test_service, db_session):  # noqa: F811
    goldie.loyalty_balance = 90_000
    await db_session.commit()

    order = await _ok(as_user(goldie).post("/orders/", json={
        "service_id": str(test_service.id), "character_name": "Goldiechar", "character_realm": "Draenor", "region": "eu", "faction": "horde",
        "use_loyalty_balance": True,
    }))

    assert (order["status"], order["total_gold"]) == ("confirmed", 0)


async def test_one_from_before_that_rule_brings_no_gold_either(hers, does, goldie):
    order = await hers("customer", total_gold=0, loyalty_balance_used=50_000)

    assert (await _ok(does(goldie, order, _button("confirm-payment"))))["status"] == "confirmed"


@BOTH
@pytest.mark.parametrize("before, status", [
    ({"gold_paid": 100_000}, "confirmed"), (PAID, "pending"), ({}, "cancelled"), (PAID, "cancelled"), (PAID, "rolling"),
], ids=["paid already", "back to unpaid", "cancelled", "cancelled with its gold", "its roll"])
async def test_what_writes_down_no_gold_is_theirs_too(which, before, status, hers, does, goldie):
    order = await hers(which, **before)

    assert (await _ok(does(goldie, order, _button("override-status", status=status, reason="By hand"))))["status"] == status


# ------------------------------------------------------------------------------------------- once it is being played


CANCELS = {
    "the status": lambda order, who: ("PATCH", f"/orders/{order.id}", {"status": "cancelled", "reason": "I do not want it"}),
    "Override Status": _button("override-status", status="cancelled", reason="I do not want it"),
    "/admin cancel": lambda order, who: ("PATCH", f"/bot/orders/{order.order_number}", {"status": "cancelled"}),
}
each_cancel = pytest.mark.parametrize("way", CANCELS.values(), ids=CANCELS)
NOT_ONES_OWN = "It is your own order: once somebody has begun it, another admin, or the owner, cancels it."
NOT_THE_SEAT = "It is your own seat, and its limit to cancel has passed: another admin, or the owner, cancels it."


@pytest.fixture
def played(hers, booster_user):
    """Paid with the balance of its customer, and somebody is doing it."""
    async def make(which: str) -> Order:
        return await hers(which, **{**PAID, "status": OrderStatus.IN_PROGRESS, "loyalty_balance_used": 50_000, "booster_id": booster_user.id})
    return make


@BOTH
@each_cancel
async def test_an_order_that_is_being_played_is_cancelled_by_another_admin(which, way, played, does, goldie, admin_user, db_session):
    order = await played(which)
    customer = await db_session.get(User, order.customer_id)
    before = customer.loyalty_balance

    assert _refusal(await does(goldie, order, way)) == (403, NOT_ONES_OWN)

    await db_session.refresh(order), await db_session.refresh(customer)
    assert (order.status, customer.loyalty_balance) == (OrderStatus.IN_PROGRESS, before)
    await _ok(does(admin_user, order, way))
    await db_session.refresh(customer)
    assert (order.status, customer.loyalty_balance) == (OrderStatus.CANCELLED, before + 50_000)


@BOTH
@each_cancel
async def test_one_that_was_taken_back_was_begun_all_the_same(which, way, hers, does, goldie, admin_user, booster_user):
    order = await hers(which, **PAID, booster_id=booster_user.id)
    for status in ("in_progress", "confirmed", "pending"):
        await _ok(does(goldie, order, _button("override-status", status=status, reason="Nobody does it")))

        if status != "in_progress":
            assert _refusal(await does(goldie, order, way)) == (403, NOT_ONES_OWN)
    if which == "customer":  # the button of its customer too
        assert _refusal(await does(goldie, order, lambda order, who: ("POST", f"/orders/{order.id}/cancel", None))) == (403, NOT_ONES_OWN)
    await _ok(does(admin_user, order, way))


@BOTH
@each_cancel
async def test_the_owner_cancels_theirs(which, way, played, does, goldie, monkeypatch):
    monkeypatch.setattr(get_settings(), "owner_discord_id", goldie.discord_id)

    await _ok(does(goldie, await played(which), way))


@each_cancel
async def test_a_seat_is_theirs_to_cancel_until_the_limit_of_its_run(way, schedule, edit, leo, reserved, does, goldie, admin_user, db_session):  # noqa: F811
    run = await schedule()
    order = await reserved(leo, run)
    order.customer_id = goldie.id
    before = order.raid_run.cancel_until
    order.raid_run.cancel_until = _now() - timedelta(minutes=1)
    await db_session.commit()

    assert _refusal(await does(goldie, order, way)) == (403, NOT_THE_SEAT)
    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED

    order.raid_run.cancel_until = before
    await db_session.commit()
    await _ok(does(goldie, order, way))  # as any customer can


THE_RUN = "You have a seat in {} that can no longer be cancelled for gold. Another admin, or the owner, cancels the run"
OR_MOVES_IT = ", or gives it another date or another limit to cancel: you can only delay it, 3 hours at most"


@pytest.fixture
async def with_her_seat(schedule, leo, reserved, goldie, db_session) -> dict:  # noqa: F811
    """A run of the next week where she has a seat, and its limit to cancel has passed."""
    run = await schedule()
    order = await reserved(leo, run)
    order.customer_id, order.raid_run.cancel_until = goldie.id, _now() - timedelta(minutes=1)
    await db_session.commit()
    return run


@pytest.fixture
def to_the_run(web, bot_client):  # noqa: F811
    """An admin does something with a run: in Raid Runs, in its page or in Discord."""
    async def ask(where: str, who: User, run: dict, what: str, **sent):
        path, sent = f"/raids/{run['number']}/{what}", {"json": {"version": run["version"], **sent}}
        if where == "discord":
            return await bot_client.post(f"/bot{path}", params={"discord_id": who.discord_id}, **sent)
        return await web(who, "POST", f"/{'admin' if where == 'panel' else 'booster'}{path}", **sent)
    return ask


async def _run(db_session, run: dict) -> RaidRun:
    return await db_session.scalar(select(RaidRun).where(RaidRun.number == run["number"]).execution_options(populate_existing=True))


in_each_place = pytest.mark.parametrize("where", ["panel", "page", "discord"])


@in_each_place
@pytest.mark.parametrize("what, body", [
    ("cancel", {}), ("move", {"start_at": _in(days=9)}), ("move", {"start_at": _in(days=5)}), ("move", {"start_at": _in(days=7, hours=4)}),
], ids=["cancel", "later", "sooner", "after a long delay"])
async def test_what_gives_her_seat_back_is_for_another_admin(where, what, body, with_her_seat, to_the_run, goldie, admin_user, db_session):
    run, before = with_her_seat, await _run(db_session, with_her_seat)
    was = (before.status, before.start_at, before.cancel_until, before.version)

    refused = await to_the_run(where, goldie, run, what, **body)

    assert _refusal(refused) == (403, THE_RUN.format(run["name"]) + OR_MOVES_IT)
    after = await _run(db_session, run)
    assert (after.status, after.start_at, after.cancel_until, after.version) == was
    await _ok(to_the_run(where, admin_user, run, what, **body))


@in_each_place
async def test_she_delays_it_as_long_as_nobody_can_cancel(where, with_her_seat, to_the_run, goldie, db_session):
    """The same night: the limit stays where it was."""
    limit = (await _run(db_session, with_her_seat)).cancel_until

    await _ok(to_the_run(where, goldie, with_her_seat, "move", start_at=_in(days=7, hours=2)))

    assert (await _run(db_session, with_her_seat)).cancel_until == limit


async def test_nor_does_she_give_it_another_limit(with_her_seat, form, web, goldie, admin_user, db_session):  # noqa: F811
    """With the form of the run. The rest of it is hers to change."""
    run, passed = with_her_seat, (await _run(db_session, with_her_seat)).cancel_until

    def sends(who: User, limit, version: int, **changes):
        return web(who, "PUT", f"/admin/raids/{run['number']}", json=form(**{
            "start_at": run["start_at"], "cancel_until": limit.isoformat(), "sales_close_at": run["sales_close_at"], "version": version, **changes}))

    assert _refusal(await sends(goldie, _now() + timedelta(days=1), 1)) == (403, THE_RUN.format(run["name"]) + OR_MOVES_IT)
    changed = await _ok(sends(goldie, passed, 1, seats=9))
    assert (changed["seats"], changed["version"]) == (9, 2)
    await _ok(sends(goldie, passed, 2, seats=9, sales_close_at=_in(days=6)))  # when it sells no more gives nobody their gold back
    await _ok(sends(admin_user, _now() + timedelta(days=1), 3))


@in_each_place
@pytest.mark.parametrize("why", ["before the limit", "it is not paid", "it was cancelled", "she leads it", "she is the owner"])
async def test_the_run_is_hers_to_cancel(why, where, with_her_seat, to_the_run, goldie, leo, db_session, monkeypatch):  # noqa: F811
    """Whoever could not get their seat back with it, or could without it, cancels the run as any other."""
    row = await _run(db_session, with_her_seat)
    order = await db_session.scalar(select(Order).where(Order.raid_run_id == row.id))
    if why == "before the limit":
        row.cancel_until = _now() + timedelta(hours=1)
    elif why == "it is not paid":  # and that one she can cancel at any time
        order.status, order.gold_paid = OrderStatus.PENDING, 0
    elif why == "it was cancelled":
        order.status = OrderStatus.CANCELLED
    elif why == "she leads it":
        order.customer_id, row.leader_id = leo.id, goldie.id
        db_session.add(RaidSignup(run_id=row.id, booster_id=goldie.id, character_class="mage", spec="fire", status="accepted", is_named=True))
    else:
        monkeypatch.setattr(get_settings(), "owner_discord_id", goldie.discord_id)
    await db_session.commit()

    await _ok(to_the_run(where, goldie, with_her_seat, "cancel"))


@pytest.mark.parametrize("where", ["page", "discord"])
async def test_a_run_where_no_boss_died_too(where, with_her_seat, to_the_run, web, goldie, admin_user, db_session):  # noqa: F811
    row = await _run(db_session, with_her_seat)
    row.status, row.report_version, row.bosses_killed, row.bosses_total = "reported", 1, 0, 8
    row.cancel_until = row.sales_close_at  # it began before its hour
    await db_session.commit()

    async def reads() -> str | None:
        return (await _ok(web(goldie, "GET", f"/booster/raids/{with_her_seat['number']}/crew")))["cannot_cancel"]

    assert await reads() == THE_RUN.format(with_her_seat["name"])
    row.bosses_killed = 1  # nobody cancels it, so no other admin does
    await db_session.commit()
    assert await reads() is None
    row.bosses_killed = 0
    await db_session.commit()
    assert _refusal(await to_the_run(where, goldie, with_her_seat, "cancel")) == (403, THE_RUN.format(with_her_seat["name"]))
    await _ok(to_the_run(where, admin_user, with_her_seat, "cancel"))


async def test_she_reads_who_does_it(with_her_seat, schedule, web, bot_client, goldie, admin_user, db_session):  # noqa: F811
    """Where the button would be. The others read nothing of it, and neither does she in a run where she has no seat."""
    other, number = await schedule(), with_her_seat["number"]

    async def reads(who: User) -> list[str | None]:
        listed = {run["number"]: run["cannot_cancel"] for run in (await _ok(web(who, "GET", "/admin/raids")))["runs"]}
        page = await _ok(web(who, "GET", f"/booster/raids/{number}/crew"))
        in_discord = await _ok(bot_client.get(f"/bot/raids/{number}/crew", params={"discord_id": who.discord_id}))
        assert listed[other["number"]] is None
        return [listed[number], page["cannot_cancel"], in_discord["cannot_cancel"]]

    assert await reads(goldie) == [THE_RUN.format(with_her_seat["name"]) + OR_MOVES_IT] * 3
    assert await reads(admin_user) == [None] * 3
    row = await _run(db_session, with_her_seat)
    row.cancel_until = _now() + timedelta(hours=1)
    await db_session.commit()
    assert await reads(goldie) == [None] * 3


async def test_a_leader_who_does_not_manage_the_orders_reads_nothing_of_it(with_her_seat, booster, web, db_session):  # noqa: F811
    """They cannot cancel it anyway."""
    ana, row = await booster("Ana"), await _run(db_session, with_her_seat)
    row.leader_id = ana.id
    db_session.add(RaidSignup(run_id=row.id, booster_id=ana.id, character_class="mage", spec="fire", status="accepted", is_named=True))
    await db_session.commit()

    assert (await _ok(web(ana, "GET", f"/booster/raids/{with_her_seat['number']}/crew")))["cannot_cancel"] is None


# --------------------------------------------------------------------------------------------- who did it, or led it

ANSWERS = ["no_action", "redo_service", "booster_warning", "full_refund"]
IT_IS_ABOUT_THEM = "You did this order, or led it, so another admin solves its dispute."


@pytest.mark.parametrize("how", ["booster", "in its team", "left it"])
async def test_who_did_an_order_does_not_solve_its_dispute(how, disputed, goldie, booster_user, as_user, admin_client, monkeypatch, db_session):  # noqa: F811
    first, second = await disputed("customer"), await disputed("customer")
    for dispute in (first, second):
        order = await db_session.get(Order, dispute.order_id)
        order.customer_id = dispute.customer_id = booster_user.id
        if how == "booster":
            order.booster_id = goldie.id
        else:
            order.required_boosters = 2
            db_session.add(OrderBooster(
                order_id=order.id, booster_id=goldie.id, accepted_at=_now(), role=BoosterRole.MDPS,
                status=OrderBoosterStatus.ACTIVE if how == "in its team" else OrderBoosterStatus.REASSIGNED,
            ))
    await db_session.commit()

    for answer in ANSWERS:
        assert _refusal(await _resolve(as_user(goldie), first, resolution_type=answer)) == (403, IT_IS_ABOUT_THEM)
    await db_session.refresh(first)
    assert first.status == DisputeStatus.OPEN
    read = await _ok(as_user(goldie).get(f"/operations/disputes/{first.id}"))
    assert (read["is_about_them"], (await _ok(admin_client.get(f"/operations/disputes/{first.id}")))["is_about_them"]) == (True, False)
    await _ok(_resolve(admin_client, first, resolution_type="no_action"))
    monkeypatch.setattr(get_settings(), "owner_discord_id", goldie.discord_id)
    await _ok(_resolve(as_user(goldie), second, resolution_type="no_action"))


async def test_who_was_only_invited_solves_it(disputed, goldie, booster_user, as_user, db_session):  # noqa: F811
    dispute = await disputed("customer")
    order = await db_session.get(Order, dispute.order_id)
    order.customer_id, order.required_boosters = booster_user.id, 2
    db_session.add(OrderBooster(order_id=order.id, booster_id=goldie.id, role=BoosterRole.MDPS, status=OrderBoosterStatus.DECLINED))
    await db_session.commit()

    await _ok(_resolve(as_user(goldie), dispute, resolution_type="no_action"))


@pytest.mark.parametrize("how, solves", [("leader", False), ("accepted", False), ("finished", False), ("declined", True)])
async def test_who_leads_a_run_or_has_a_spot_in_it_does_not_solve_the_dispute_of_one_of_its_seats(  # noqa: F811
    how, solves, schedule, leo, reserved, goldie, as_user, admin_client, db_session,
):
    run = await schedule()
    order = await reserved(leo, run)
    if how == "leader":
        order.raid_run.leader_id = goldie.id
    else:
        db_session.add(RaidSignup(run_id=order.raid_run_id, booster_id=goldie.id, character_class="mage", spec="frost", status=how))
    db_session.add(dispute := Dispute(
        order_id=order.id, customer_id=leo.id, category=DisputeCategory.TIMING, subject="Late", description="Nobody has come", status=DisputeStatus.OPEN))
    await db_session.commit()

    if solves:
        await _ok(_resolve(as_user(goldie), dispute, resolution_type="no_action"))
        return
    assert _refusal(await _resolve(as_user(goldie), dispute, resolution_type="no_action")) == (403, IT_IS_ABOUT_THEM)
    await _ok(_resolve(admin_client, dispute, resolution_type="no_action"))


# ------------------------------------------------------------------------------------ who brought its customer


@pytest.fixture
async def brought(goldie, account, db_session):  # noqa: F811
    """Leo came with the code of Goldie, as an affiliate and as a friend."""
    leo = await account("Leo")
    db_session.add(theirs := Affiliate(user_id=goldie.id, referral_code="GOLDIE", available_balance=0))
    await db_session.flush()
    db_session.add_all([
        AffiliateReferral(affiliate_id=theirs.id, referred_user_id=leo.id, referral_code_used="GOLDIE"),
        Referral(referrer_id=goldie.id, referred_id=leo.id, referral_code="GOLDIE2", reward_rate_bp=1000, reward_limit=50_000),
    ])
    await db_session.commit()
    return leo, theirs


@pytest.fixture
def ends(as_user, admin_client, booster_user, test_service, db_session):  # noqa: F811
    """An order for them that starts paid, made by an admin, and that ends well."""
    async def make(leo: User, by: User) -> Order:
        made = await _ok(as_user(by).post("/admin/orders", json={
            "service_id": str(test_service.id), "customer_discord_id": leo.discord_id, "total_gold": 100_000, "character_name": "Leochar",
            "character_realm": "Draenor", "region": "eu", "faction": "horde"}))
        order = await db_session.scalar(select(Order).where(Order.order_number == made["order_number"]))
        order.status, order.booster_id = OrderStatus.IN_PROGRESS, booster_user.id
        await db_session.commit()
        await _ok(admin_client.post(f"/orders/{order.id}/complete"))
        return order
    return make


async def _given(db_session, who: User, theirs: Affiliate) -> tuple[int, int]:
    await db_session.refresh(who), await db_session.refresh(theirs)
    return theirs.available_balance, who.loyalty_balance


async def test_nobody_is_paid_for_bringing_the_customer_of_gold_that_they_wrote_down(brought, ends, goldie, db_session):
    leo, theirs = brought

    await ends(leo, goldie)

    assert await _given(db_session, goldie, theirs) == (0, 0)
    assert await db_session.scalar(select(AffiliateEarning.id)) is None
    await db_session.refresh(leo)
    assert leo.loyalty_balance == 10_000  # the friend did nothing of it, and gets what they were promised


async def test_with_another_admin_who_writes_it_they_are(brought, ends, goldie, admin_user, db_session):
    leo, theirs = brought

    await ends(leo, admin_user)

    assert await _given(db_session, goldie, theirs) == (5_000, 10_000)


async def test_the_owner_is_paid_too(brought, ends, goldie, monkeypatch, db_session):
    monkeypatch.setattr(get_settings(), "owner_discord_id", goldie.discord_id)
    leo, theirs = brought

    await ends(leo, goldie)

    assert await _given(db_session, goldie, theirs) == (5_000, 10_000)


async def test_saying_that_it_is_paid_without_its_gold_counts_the_same(brought, hers, does, goldie, admin_client, booster_user, db_session):
    """An admin can confirm an order without writing its gold down."""
    leo, theirs = brought
    order = await hers("customer")
    order.customer_id = leo.id
    await db_session.commit()
    await _ok(does(goldie, order, _button("override-status", status="confirmed", reason="They paid")))
    order.status, order.booster_id = OrderStatus.IN_PROGRESS, booster_user.id
    await db_session.commit()

    await _ok(admin_client.post(f"/orders/{order.id}/complete"))

    assert await _given(db_session, goldie, theirs) == (0, 0)


@pytest.mark.parametrize("when, price, is_written, is_the_owner, gets", [
    ("once it was confirmed", 200_000, False, False, 5_000),
    ("once it was confirmed", 200_000, True, False, 10_000),
    ("once it was confirmed", 60_000, False, False, 3_000),
    ("before", 200_000, False, False, 10_000),
    ("once it was confirmed", 200_000, False, True, 10_000),
])
async def test_the_commission_is_not_of_a_price_that_only_they_have_looked_at(
    when, price, is_written, is_the_owner, gets, brought, hers, does, goldie, admin_user, admin_client, booster_user, monkeypatch, db_session,
):
    """Whoever confirms the order looks at its price, and so does who writes down its gold. What they put on top of that gives them nothing, and
    the rest is theirs. A lower one gives nobody more."""
    leo, theirs = brought
    order = await hers("customer")
    order.customer_id = leo.id
    await db_session.commit()
    if is_the_owner:
        monkeypatch.setattr(get_settings(), "owner_discord_id", goldie.discord_id)

    async def sets_it():
        await _ok(does(goldie, order, lambda order, who: ("PATCH", f"/bot/orders/{order.order_number}", {"total_gold": price})))

    if when == "before":
        await sets_it()
    await _ok(does(admin_user, order, _button("override-status", status="confirmed", reason="They paid")))
    if when != "before":
        await sets_it()
    if is_written:
        await _ok(does(admin_user, order, _web(without_code=True, gold_amount=price)))
    order.status, order.booster_id = OrderStatus.IN_PROGRESS, booster_user.id
    await db_session.commit()

    await _ok(admin_client.post(f"/orders/{order.id}/complete"))

    assert (await _given(db_session, goldie, theirs))[0] == gets


@pytest.mark.parametrize("steps, gets", [
    ([("hers", 200_000), ("hers", 300_000)], 5_000),
    ([("hers", 60_000), ("hers", 200_000)], 5_000), ([("hers", 10_000), ("hers", 100_000)], 5_000), ([("hers", 200_000), ("hers", 60_000)], 3_000),
    ([("theirs", 150_000), ("hers", 200_000)], 7_500),
    ([("hers", 200_000), ("theirs", 250_000)], 12_500), ([("hers", 200_000), ("theirs", 120_000)], 6_000),
    ([("hers", 200_000), ("gold", 130_000)], 6_500), ([("hers", 200_000), ("gold", 40_000)], 5_000),
], ids=["twice", "after she lowered it", "back as it was", "and then she lowered it", "after another admin did", "and then another admin did", "and then another admin lowered it",
        "and a part of its gold came", "and a small part of its gold came"])
async def test_an_affiliate_who_raises_a_price_has_the_commission_of_what_somebody_else_looked_at(
    steps, gets, brought, hers, does, goldie, admin_user, admin_client, booster_user, db_session,
):
    leo, theirs = brought
    order = await hers("customer")
    order.customer_id = leo.id
    await db_session.commit()
    await _ok(does(admin_user, order, _button("override-status", status="confirmed", reason="They paid")))
    for who, gold in steps:
        await _ok(does(goldie if who == "hers" else admin_user, order, _web(without_code=True, gold_amount=gold) if who == "gold" else (
            lambda order, who: ("PATCH", f"/bot/orders/{order.order_number}", {"total_gold": gold}))))
    order.status, order.booster_id = OrderStatus.IN_PROGRESS, booster_user.id
    await db_session.commit()

    await _ok(admin_client.post(f"/orders/{order.id}/complete"))

    assert (await _given(db_session, goldie, theirs))[0] == gets
    earning = await db_session.scalar(select(AffiliateEarning))
    await db_session.refresh(theirs)
    assert (earning.order_gold * 5 // 100, theirs.total_gold_generated) == (gets, earning.order_gold)  # and their figures count the same gold


async def test_a_commission_of_a_part_comes_back_with_all_of_the_gold(brought, hers, does, goldie, admin_user, admin_client, booster_user, db_session):
    """She raised the price, so it is of what the order was worth before. As the one of any other order, it waits for all that is missing."""
    leo, theirs = brought
    order = await hers("customer")
    order.customer_id = leo.id
    await db_session.commit()
    await _ok(does(admin_user, order, _button("override-status", status="confirmed", reason="They paid")))
    await _ok(does(goldie, order, lambda order, who: ("PATCH", f"/bot/orders/{order.order_number}", {"total_gold": 200_000})))
    order.status, order.booster_id = OrderStatus.IN_PROGRESS, booster_user.id
    await db_session.commit()
    await _ok(admin_client.post(f"/orders/{order.id}/complete"))
    has = [(await _given(db_session, goldie, theirs))[0]]

    for kind, gold in (("payment", 200_000), ("refund", 200_000), ("payment", 100_000), ("payment", 100_000)):
        await db_session.refresh(order)
        await _ok(does(admin_user, order, _web(type=kind, gold_amount=gold, **({"without_code": True} if kind == "payment" else {}))))
        has.append((await _given(db_session, goldie, theirs))[0])

    assert has == [5_000, 5_000, 0, 0, 5_000]


async def test_a_friend_reads_the_part_that_they_did_get(brought, hers, does, goldie, web, admin_user, admin_client, booster_user, db_session):  # noqa: F811
    """Another admin wrote the first part of the gold down, and they the last one: only of the first one they have something."""
    leo, theirs = brought
    order = await hers("customer", status=OrderStatus.IN_PROGRESS, booster_id=booster_user.id, gold_paid=40_000)
    order.customer_id = leo.id
    await db_session.commit()
    await _ok(admin_client.post(f"/orders/{order.id}/complete"))
    assert (await _given(db_session, goldie, theirs))[1] == 4_000

    await _ok(does(goldie, order, _web(without_code=True, gold_amount=60_000)))

    await db_session.refresh(leo)
    assert ((await _given(db_session, goldie, theirs))[1], leo.loyalty_balance) == (4_000, 10_000)
    page = (await web(goldie, "GET", "/customer/referral")).json()
    assert (page["total_reward"], [one["reward"] for one in page["referrals"]]) == (4_000, [4_000])


async def test_gold_that_a_friend_writes_down_after_the_order_is_only_for_the_other(brought, hers, does, goldie, web, admin_client, booster_user, db_session):  # noqa: F811
    leo, theirs = brought
    order = await hers("customer", status=OrderStatus.IN_PROGRESS, booster_id=booster_user.id)
    order.customer_id = leo.id
    await db_session.commit()
    await _ok(admin_client.post(f"/orders/{order.id}/complete"))
    assert (await _given(db_session, goldie, theirs))[1] == 0

    await _ok(does(goldie, order, _web(without_code=True, gold_amount=100_000)))

    await db_session.refresh(leo)
    assert ((await _given(db_session, goldie, theirs))[1], leo.loyalty_balance) == (0, 10_000)
    # What each one reads is what they have
    told = {row.user_id: row.message for row in await db_session.scalars(select(Notification).where(Notification.title.startswith("You got")))}
    assert set(told) == {leo.id} and "so did the friend" not in told[leo.id]
    page = (await web(goldie, "GET", "/customer/referral")).json()
    assert (page["total_reward"], [(one["claimed"], one["reward"]) for one in page["referrals"]]) == (0, [(True, 0)])
