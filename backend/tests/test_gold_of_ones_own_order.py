"""Nobody writes down the gold of their own order, as its customer or as its advertiser: another admin does it, or the owner.

Covers:
- Every way of saying that gold came or did not, of giving it back and of changing the price, on the web and in Discord
- The gold of a seat that somebody else has, an order that starts paid, what was written down by mistake, and the refund of a dispute
- The owner of the website can: they may be the only admin
- What moves no gold stays: an order that a balance covers, one that is paid already, and cancelling

The mails that the addon saw have the same rule (test_arrived_mail.py), and so has who is paid (test_nobody_pays_themselves.py).
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.models.audit import AuditLog
from app.models.operations import Dispute, DisputeCategory, DisputeStatus
from app.models.order import Order, OrderStatus
from app.models.transaction import Transaction
from app.models.user import User, UserRole
from app.permissions import MANAGE_ORDERS, MANAGE_PAYMENTS
from tests.test_friend_reward import account, web  # noqa: F401  fixtures
from tests.test_raid_boosters import booster  # noqa: F401  a fixture
from tests.test_raid_prices import buy, new_raid, raid  # noqa: F401  fixtures
from tests.test_raid_runs import edit, form, schedule  # noqa: F401  fixtures
from tests.test_raid_seats import at, buys, confirm, eva, leo, seat_of, sent, too_late  # noqa: F401  fixtures
from tests.test_rates_and_rewards import saved  # noqa: F401  the tiers of a new database
from tests.test_roll_expiry import _new_order, _now
from tests.test_team_invitations import _ok, _refusal, as_user, person  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

WHY = "It is your own order: another admin, or the owner, writes down its gold and its price."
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
    return {"order_number": order.order_number, "gold_amount": 40_000, "character_received": "Bank", "realm_received": "Draenor", **more}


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
    "Confirm Payment": (SENT, _button("confirm-payment", without_code=True)),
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


async def test_the_list_of_that_gold_says_whose_each_order_is(hers, as_user, goldie, customer_user, advertiser_user):  # noqa: F811
    """The page offers no button for hers."""
    marked = {**COLLECTED, "payment_submitted_at": _now()}
    bought, brought = await hers("customer", **marked), await hers("advertiser", **marked)

    rows = (await _ok(as_user(goldie).get("/admin/hand-overs")))["orders"]

    assert {row["order_number"]: (row["customer_id"], row["advertiser"]["id"]) for row in rows} == {
        bought.order_number: (str(goldie.id), str(advertiser_user.id)), brought.order_number: (str(customer_user.id), str(goldie.id)),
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
    for who, undoes in ((as_user(goldie), (False, True)), (admin_client, (True, False))):
        one, = (await _ok(who.get(path)))["transactions"]
        assert (one["can_undo"], one["another_undoes"]) == undoes


@pytest.mark.parametrize("way", [
    lambda order, who: ("POST", f"/admin/orders/{order.id}/confirm-payment", {"without_code": True, "give_back": True}),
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

    async def listed(who) -> set[bool]:
        """The page asks nobody for the gold that they cannot decide. The list says it, and each one alone too."""
        rows = (await _ok(who.get("/operations/disputes")))["disputes"]
        return {one["is_own"] for one in rows} | {(await _ok(who.get(f"/operations/disputes/{one['id']}")))["is_own"] for one in rows}

    assert (await listed(as_user(goldie)), await listed(admin_client)) == ({True}, {False})
    await _ok(_resolve(as_user(goldie), first, resolution_type="no_action"))
    monkeypatch.setattr(get_settings(), "owner_discord_id", goldie.discord_id)
    assert await listed(as_user(goldie)) == {False}
    await _ok(_resolve(as_user(goldie), second, resolution_type="full_refund"))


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


async def test_the_booster_of_an_order_is_nobody_of_these(hers, does, goldie, customer_user, db_session):
    """Whoever plays it is paid for it, and that is another rule."""
    order = await hers("customer", booster_id=goldie.id)
    order.customer_id = customer_user.id
    await db_session.commit()

    await _ok(does(goldie, order, _web(without_code=True)))
