"""A dispute that gives back an order gives back the balance that paid it too, and not only the gold.

Covers:
- All of it is all the gold that was paid and all the balance that was used, also of an order that was paid only with balance
- A part of it is gold first, then the milestone balance and then the one of an affiliate, as in a seat of a raid run
- The customer reads how much comes back and how, on the web and in Discord, and an admin reads before what there is to give back, in the list of
  the disputes and in the page of one. So does a customer for whom an admin opened it: it is one of theirs (test_dispute_rules.py)
- The page of the order says to the admins how much gold a dispute gave back that nobody has written down as given: until then its customer
  cannot be deleted
- Nobody gets more than they paid: a second dispute, a cancellation and the refund that an admin writes down count what went back already
- A part of an order whose gold nobody wrote down is in the list of the refunds too, which says that its gold goes first. Also once the order is
  cancelled, and then it is all of it
- The gold of a cancelled order that its advertiser still has is not "nothing": the dispute says who has it
- Of an order that waits for its payment goes back the gold that is written down as arrived. The balance that it used pays a part of it while it
  is open, so that goes back by cancelling it
- An order that nobody has begun is cancelled, which gives all of it back and takes it out of the queue: neither a dispute nor a refund by hand
  gives back all of it and leaves it there
- The price of the order stays, and with it what its boosters, its advertiser and whoever brought the customer earn or lose, as before
- With two connections at once: two admins who solve it, and one who solves it while another one cancels the order
"""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select, text

from app.models.audit import AuditLog
from app.models.marketing import Affiliate, AffiliateEarning, AffiliateReferral
from app.models.notification import AdminNotice, Notification
from app.models.operations import Dispute, DisputeCategory, DisputeResolution, DisputeStatus
from app.models.order import ActorType, Order, OrderBooster, OrderStatus, OrderTransitionHistory
from app.models.user import User, UserRole
from app.routers.orders._settlement import settle_cancellation
from app.services import dispute_refunds, owed_gold
from app.services.booster_payouts import paid_orders
from app.services.operations_service import operations_service
from app.services.order_service import platform_earnings
from app.services.state_machine import execute_status_transition
from tests.test_friend_reward import account, bought, web  # noqa: F401  fixtures
from tests.test_payment_deadline import _migration_sql, _now
from tests.test_raid_seats import _second_waits
from tests.test_roll_expiry import _new_order
from tests.test_who_hears import told  # noqa: F401  a fixture

pytestmark = pytest.mark.asyncio(loop_scope="session")

NOTES = "We looked at it together"
FULL = {"resolution_type": "full_refund"}


def part(gold: int, how: str = "partial_refund") -> dict:
    return {"resolution_type": how, "refund_amount": gold}


@pytest.fixture
def paid_with(account, bought, db_session):  # noqa: F811
    """An order of Leo that is done: 60,000g in gold, 25,000g of their milestone balance and 15,000g of what they earned as an affiliate,
    and their balances after that."""
    async def make(gold: int = 60_000, loyalty: int = 25_000, affiliate: int = 15_000, **values) -> tuple[User, Order]:
        leo = await account("Leo", loyalty_balance=1_000)
        db_session.add(Affiliate(user_id=leo.id, referral_code=uuid.uuid4().hex[:10].upper(), available_balance=2_000))
        order = await bought(leo, gold, loyalty_balance_used=loyalty, affiliate_balance_used=affiliate, **{"status": OrderStatus.COMPLETED, **values})
        return leo, order
    return make


@pytest.fixture
def solve(admin_client, db_session):
    """The customer opens a dispute about it, and an admin solves it."""
    async def do(order: Order, answer: dict):
        dispute = Dispute(
            order_id=order.id, customer_id=order.customer_id, category=DisputeCategory.SERVICE_QUALITY, subject="It is not done",
            description="Nobody has come to do it", status=DisputeStatus.OPEN,
        )
        db_session.add(dispute)
        await db_session.commit()
        return await admin_client.post(f"/operations/disputes/{dispute.id}/resolve", json={"resolution_notes": NOTES, **answer})
    return do


@pytest.fixture
def balances(db_session):
    async def of(who: User) -> tuple[int, int]:
        return (
            await db_session.scalar(select(User.loyalty_balance).where(User.id == who.id)),
            await db_session.scalar(select(Affiliate.available_balance).where(Affiliate.user_id == who.id)),
        )
    return of


async def _last_dispute(db_session, order: Order) -> Dispute:
    return await db_session.scalar(
        select(Dispute).where(Dispute.order_id == order.id).order_by(Dispute.created_at.desc()).limit(1).execution_options(populate_existing=True)
    )


# ----------------------------------------------------------------------------------------------- how much of each


@pytest.mark.parametrize("answer, gold, loyalty, affiliate", [
    (FULL, 60_000, 25_000, 15_000), (part(10_000), 10_000, 0, 0), (part(60_000), 60_000, 0, 0), (part(70_000), 60_000, 10_000, 0),
    (part(90_000), 60_000, 25_000, 5_000), (part(100_000), 60_000, 25_000, 15_000), (part(61_000, "redo_service"), 60_000, 1_000, 0),
], ids=["all of it", "a part of the gold", "all the gold", "and some milestones", "and some of an affiliate", "all, as a part", "with another answer"])
async def test_what_goes_back_is_what_paid_it(answer, gold, loyalty, affiliate, paid_with, solve, balances, db_session):
    leo, order = await paid_with()

    solved = await solve(order, answer)

    assert solved.status_code == 200, solved.text
    assert solved.json()["refund_amount"] == gold + loyalty + affiliate
    assert await balances(leo) == (1_000 + loyalty, 2_000 + affiliate)
    dispute = await _last_dispute(db_session, order)
    assert (dispute.refund_amount, dispute.refund_balance) == (gold + loyalty + affiliate, loyalty + affiliate)
    # The gold waits for the admin who gives it in the game, as before
    await db_session.refresh(order)
    assert (order.gold_paid, order.total_gold, order.booster_pay_base) == (60_000, 60_000, 100_000)
    given = {row.details["type"]: row.details for row in await db_session.scalars(select(AuditLog).where(
        AuditLog.resource_id == str(order.id), AuditLog.action == "refund_issued", AuditLog.details["type"].as_string().is_not(None),
    ))}
    assert {name: row["refunded_gold"] for name, row in given.items()} == {
        name: some for name, some in (("loyalty_balance_refund", loyalty), ("affiliate_balance_refund", affiliate)) if some
    }


async def test_an_order_that_only_the_balance_paid_can_be_given_back(paid_with, solve, balances, db_session):
    """It was refused, because it had cost no gold."""
    leo, order = await paid_with(gold=0)

    solved = await solve(order, FULL)

    assert (solved.status_code, solved.json().get("refund_amount")) == (200, 40_000), solved.text
    assert await balances(leo) == (26_000, 17_000)


@pytest.mark.parametrize("answer", [part(100_001), part(100_001, "redo_service"), {**FULL, "refund_amount": 100_001}], ids=str)
async def test_nobody_gets_more_than_they_paid(answer, paid_with, solve, balances, db_session):
    leo, order = await paid_with()

    refused = await solve(order, answer)

    assert (refused.status_code, refused.json()["detail"]) == (
        400, "Only 100,000g can go back: 60,000g of gold and 40,000g of balance. The rest was not paid, or went back already",
    )
    assert await balances(leo) == (1_000, 2_000)
    assert (await _last_dispute(db_session, order)).status == DisputeStatus.OPEN


async def test_an_order_whose_payment_nobody_wrote_down_gives_back_its_price(paid_with, solve, balances):
    """An admin can confirm an order without writing its gold down: it is paid all the same."""
    leo, order = await paid_with(gold_paid=0)

    assert (await solve(order, FULL)).json()["refund_amount"] == 100_000
    assert (await solve(order, FULL)).status_code == 400
    assert await balances(leo) == (26_000, 17_000)


# ------------------------------------------------------------------------------------- once, whatever comes after it


async def test_a_second_dispute_gives_back_what_is_left(paid_with, solve, balances, admin_client, db_session):
    leo, order = await paid_with()
    assert (await solve(order, part(70_000))).status_code == 200

    too_much = await solve(order, part(30_001))
    assert (too_much.status_code, too_much.json()["detail"]) == (
        400, "Only 30,000g can go back: 0g of gold and 30,000g of balance. The rest was not paid, or went back already",
    )

    # An admin gives the gold of the first one, and writes it down: it does not go back again
    order.status = OrderStatus.IN_PROGRESS
    await db_session.commit()
    written = await admin_client.post("/transactions", json={
        "order_number": order.order_number, "type": "refund", "gold_amount": 60_000, "character_received": "Friendly", "realm_received": "Silvermoon",
        "arrived_before": 60_000,
    })
    assert written.status_code in (200, 201), written.text
    await db_session.refresh(order)
    assert order.gold_paid == 0
    left = await solve(order, FULL)
    assert (left.status_code, left.json().get("refund_amount")) == (200, 30_000), left.text
    assert await balances(leo) == (26_000, 17_000)

    nothing = await solve(order, FULL)
    assert (nothing.status_code, nothing.json()["detail"]) == (
        400, "Nothing is left to give back of this order. Choose another answer, or write 0 as the refund",
    )
    assert (await solve(order, {**FULL, "refund_amount": 0})).status_code == 200
    assert await balances(leo) == (26_000, 17_000)


async def test_an_order_that_is_cancelled_after_it_gives_back_the_rest(paid_with, solve, balances, admin_client, db_session):
    """The balance that the dispute had given back came back again."""
    leo, order = await paid_with(status=OrderStatus.IN_PROGRESS)
    assert (await solve(order, part(70_000))).status_code == 200
    assert await balances(leo) == (11_000, 2_000)

    cancelled = await admin_client.post(f"/admin/orders/{order.id}/override-status", json={"status": "cancelled", "reason": "Nobody can do it"})

    assert cancelled.status_code == 200, cancelled.text
    assert await balances(leo) == (26_000, 17_000)
    await db_session.refresh(order)
    assert order.refund["amount"] == 60_000  # with the receipt of every cancelled order


async def test_a_cancelled_order_does_not_give_back_its_balance_again(paid_with, solve, balances, db_session):
    leo, order = await paid_with(status=OrderStatus.CANCELLED)

    solved = await solve(order, FULL)

    assert (solved.status_code, solved.json().get("refund_amount")) == (200, 60_000), solved.text
    assert await balances(leo) == (1_000, 2_000)
    assert (await _last_dispute(db_session, order)).refund_balance == 0


async def test_gold_that_was_given_while_they_talked_is_of_that_dispute(paid_with, solve, admin_client, db_session):
    """An admin gives the gold first and solves it after that: it is all of it, and nothing waits to be given."""
    leo, order = await paid_with(status=OrderStatus.IN_PROGRESS)
    dispute = Dispute(order_id=order.id, customer_id=leo.id, category=DisputeCategory.OTHER, subject="Late", description="Nobody has come")
    db_session.add(dispute)
    await db_session.commit()
    before = (await admin_client.get("/transactions/stats/summary")).json()["pending_refunds"]
    await admin_client.post("/transactions", json={
        "order_number": order.order_number, "type": "refund", "gold_amount": 60_000, "character_received": "Friendly", "realm_received": "Silvermoon",
        "arrived_before": 60_000,
    })

    solved = await admin_client.post(f"/operations/disputes/{dispute.id}/resolve", json={"resolution_notes": NOTES, **FULL})

    assert (solved.status_code, solved.json().get("refund_amount")) == (200, 100_000), solved.text
    assert (await db_session.scalar(select(Notification.message).where(Notification.user_id == leo.id, Notification.title.startswith("Dispute")))).endswith(
        " 100,000g goes back to you. A dispute decided it. You got 60,000g of it in the game already. 40,000g of balance is in your account again.")
    assert (await admin_client.get("/transactions/stats/summary")).json()["pending_refunds"] == before
    assert (await solve(order, FULL)).status_code == 400


async def test_the_order_says_the_gold_that_is_still_to_be_given(paid_with, solve, web, admin_client, db_session):  # noqa: F811
    """An admin gives it in the game, in two parts, and writes them down in the page of the order. After that its customer can be deleted."""
    leo, order = await paid_with(booster_id=None)
    who, path = leo.id, f"/orders/{order.id}"

    async def waits() -> int:
        return (await admin_client.get(path)).json()["gold_to_give"]

    async def is_open() -> list[str]:
        return (await admin_client.get(f"/admin/users/{who}/deletion")).json()["open"]

    assert (await waits(), await is_open()) == (0, [])
    before = (await admin_client.get("/transactions/stats/summary")).json()["pending_refunds"]
    assert (await solve(order, FULL)).status_code == 200
    says = [f"A dispute gave gold back, and nobody has written it down as a refund: {order.order_number}"]
    assert "gold_to_give" not in (await web(leo, "GET", path)).json()

    for gold, left in ((20_000, 60_000), (40_000, 40_000)):
        assert (await waits(), await is_open()) == (left, says)
        written = await admin_client.post("/transactions", json={
            "order_id": str(order.id), "type": "refund", "gold_amount": gold, "character_received": order.character_name, "realm_received": order.character_realm,
            "arrived_before": order.gold_paid,
        })
        assert written.status_code == 200, written.text

    assert (await waits(), await is_open()) == (0, [])
    assert (await admin_client.get("/transactions/stats/summary")).json()["pending_refunds"] == before
    assert (await admin_client.delete(f"/admin/users/{who}")).status_code == 200


async def test_the_gold_of_a_cancelled_order_is_not_written_down_by_hand(paid_with, solve, admin_client, db_session):
    _, order = await paid_with(status=OrderStatus.IN_PROGRESS)
    await solve(order, FULL)
    order.status = OrderStatus.CANCELLED
    await db_session.commit()

    page = (await admin_client.get(f"/orders/{order.id}")).json()

    assert (page["gold_to_give"], page["refund"]["amount"]) == (0, 60_000)  # with its receipt


async def test_the_figures_count_the_balance_once_and_not_as_gold(paid_with, solve, admin_client, db_session):
    """The panel of the payments says the gold that waits to be given, and the platform does not earn a balance that went back."""
    _, order = await paid_with()
    waits, earns = (await admin_client.get("/transactions/stats/summary")).json()["pending_refunds"], await platform_earnings(db_session)

    await solve(order, part(70_000))

    assert (await admin_client.get("/transactions/stats/summary")).json()["pending_refunds"] == waits + 60_000
    assert await platform_earnings(db_session) == earns - 10_000


# --------------------------------------------------------------------------------- one that nobody has begun


NOT_BEGUN = {
    "in the queue": {"status": OrderStatus.CONFIRMED, "booster_id": None, "started_at": None},
    "in its roll": {"status": OrderStatus.ROLLING, "booster_id": None, "started_at": None},
    "before its booster begins": {"status": OrderStatus.CONFIRMED, "started_at": None},
}
not_begun = pytest.mark.parametrize("how", NOT_BEGUN.values(), ids=NOT_BEGUN)


def cancel_it(order: Order) -> str:
    return f"Nobody is doing {order.order_number} now: cancel it, and everything that its customer paid goes back with that."


@not_begun
@pytest.mark.parametrize("answer", [FULL, part(100_000), part(100_000, "redo_service")], ids=["all of it", "all, as a part", "with another answer"])
async def test_an_order_that_nobody_has_begun_is_cancelled_to_give_it_all_back(answer, how, paid_with, solve, balances, admin_client, db_session):
    """It would be played for nothing, and its booster paid."""
    leo, order = await paid_with(**how)

    refused = await solve(order, answer)

    assert (refused.status_code, refused.json()["detail"]) == (400, f"{cancel_it(order)} Then solve the dispute.")
    assert await balances(leo) == (1_000, 2_000)
    dispute = await _last_dispute(db_session, order)
    assert (dispute.status, dispute.refund_amount) == (DisputeStatus.OPEN, None)
    cancelled = await admin_client.post(f"/admin/orders/{order.id}/override-status", json={"status": "cancelled", "reason": "Nobody can do it"})
    assert cancelled.status_code == 200, cancelled.text
    await db_session.refresh(order)
    assert (await balances(leo), order.refund["amount"]) == ((26_000, 17_000), 60_000)
    ended = await admin_client.post(f"/operations/disputes/{dispute.id}/resolve", json={"resolution_notes": NOTES, **FULL})
    assert (ended.status_code, ended.json().get("refund_amount")) == (200, 60_000), ended.text
    assert await balances(leo) == (26_000, 17_000)


async def test_the_page_of_the_dispute_says_it(paid_with, admin_client, db_session):
    answers = {}
    for name, how in {**NOT_BEGUN, "being played": {"status": OrderStatus.IN_PROGRESS}, "done": {}, "cancelled": {"status": OrderStatus.CANCELLED}}.items():
        _, order = await paid_with(**how)
        db_session.add(Dispute(
            order_id=order.id, customer_id=order.customer_id, category=DisputeCategory.OTHER, subject="Late", description="Nobody has come"))
        await db_session.commit()
        answers[name] = (await _what_an_admin_reads(admin_client, order))["open"]["cancel_first"]

    assert answers == {**dict.fromkeys(NOT_BEGUN, True), "being played": False, "done": False, "cancelled": False}


@not_begun
async def test_a_part_of_it_goes_back_as_before(how, paid_with, solve, balances, db_session):
    """Its customer pays less for the same: whoever does it is paid on its price, as in any other dispute."""
    leo, order = await paid_with(**how)

    assert (await solve(order, part(99_999))).status_code == 200
    last = await solve(order, part(1))

    assert (last.status_code, last.json()["detail"]) == (400, f"{cancel_it(order)} Then solve the dispute.")


async def test_one_that_was_begun_and_waits_again_is_as_one_that_is_played(paid_with, solve, balances, admin_client, db_session):
    """An admin sent it back, and its booster keeps it. Without a booster it is in the queue again, for somebody who begins it from nothing."""
    leo, order = await paid_with(status=OrderStatus.CONFIRMED, started_at=None)
    for status in ("in_progress", "confirmed"):
        sent = await admin_client.post(f"/admin/orders/{order.id}/override-status", json={"status": status, "reason": "By hand"})
        assert sent.status_code == 200, sent.text

    order.booster_id, booster = None, order.booster_id
    await db_session.commit()
    assert (await solve(order, FULL)).status_code == 400
    order.booster_id = booster
    await db_session.commit()

    assert (await solve(order, FULL)).status_code == 200
    assert await balances(leo) == (26_000, 17_000)


@pytest.mark.parametrize("side", ["web", "discord"])
@not_begun
async def test_nor_does_an_admin_write_all_of_its_gold_down_as_given(how, side, paid_with, admin_client, admin_user, bot_client, db_session):
    leo, order = await paid_with(**how)

    async def gives(gold: int):
        await db_session.refresh(order)
        said = {
            "order_number": order.order_number, "type": "refund", "gold_amount": gold, "character_received": "Friendly", "realm_received": "Silvermoon",
            "arrived_before": order.gold_paid}
        if side == "web":
            return await admin_client.post("/transactions", json=said)
        return await bot_client.post("/bot/transactions", json={**said, "confirmed_by_discord_id": admin_user.discord_id})

    refused = await gives(60_000)
    assert (refused.status_code, refused.json()["detail"]) == (409, cancel_it(order))
    assert (await gives(20_000)).status_code == 200
    assert (await gives(40_000)).json()["detail"] == cancel_it(order)
    await db_session.refresh(order)
    assert (order.status, order.gold_paid) == (how["status"], 40_000)


@pytest.mark.parametrize("side", ["web", "discord"])
@not_begun
async def test_the_gold_that_a_dispute_gave_back_is_written_down_while_a_balance_still_pays_it(
    how, side, paid_with, solve, balances, admin_client, admin_user, bot_client, db_session,
):
    """The dispute said that the order goes on. What is left of its balance pays for it."""
    leo, order = await paid_with(**how)
    assert (await solve(order, part(70_000))).status_code == 200
    waits = {row["order_number"]: (row["how"], row["gold"]) for row in (await admin_client.get("/admin/refunds")).json()["refunds"]}
    assert waits == {order.order_number: ("by_hand", 60_000)}

    for gold in (20_000, 40_000):
        await db_session.refresh(order)
        said = {
            "order_number": order.order_number, "type": "refund", "gold_amount": gold, "character_received": "Friendly", "realm_received": "Silvermoon",
            "arrived_before": order.gold_paid}
        written = await admin_client.post("/transactions", json=said) if side == "web" \
            else await bot_client.post("/bot/transactions", json={**said, "confirmed_by_discord_id": admin_user.discord_id})
        assert written.status_code == 200, written.text

    await db_session.refresh(order)
    assert (order.status, order.gold_paid, await balances(leo)) == (how["status"], 0, (11_000, 2_000))
    last = await solve(order, FULL)  # and what is left goes back by cancelling it
    assert (last.status_code, last.json()["detail"]) == (400, f"{cancel_it(order)} Then solve the dispute.")


async def test_nor_when_it_leaves_nothing_in_an_order_that_waits_for_a_booster_again(paid_with, solve, admin_client, db_session):
    """A dispute gave back all of it while somebody played it. Now nobody does, and it is in the queue."""
    _, order = await paid_with(status=OrderStatus.IN_PROGRESS)
    assert (await solve(order, FULL)).status_code == 200
    order.status, order.booster_id = OrderStatus.CONFIRMED, None
    await db_session.commit()

    refused = await admin_client.post("/transactions", json={
        "order_number": order.order_number, "type": "refund", "gold_amount": 60_000, "character_received": "Friendly", "realm_received": "Silvermoon",
        "arrived_before": 60_000})

    assert (refused.status_code, refused.json()["detail"]) == (409, cancel_it(order))


@not_begun
async def test_one_that_was_confirmed_without_writing_its_gold_down_says_what_to_do(how, paid_with, solve, balances, admin_client, db_session):
    """Cancelling it gives its balance back, and its gold once an admin of the payments writes it down. Until then the dispute says that it waits."""
    leo, order = await paid_with(gold_paid=0, **how)

    refused = await solve(order, FULL)

    assert (refused.status_code, refused.json()["detail"]) == (
        400, f"Nobody is doing {order.order_number} now, and its gold is not written down: cancel it, and then an admin with Manage Payments records its "
             "60,000g in it, to give it back with a refund code. Then solve the dispute.")
    says = (await _what_an_admin_reads(admin_client, order))["open"]
    assert says == {"gold": 60_000, "balance": 40_000, "is_cancelled": False, "cancel_first": True, "is_recorded": False}
    cancelled = await admin_client.post(f"/admin/orders/{order.id}/override-status", json={"status": "cancelled", "reason": "Nobody can do it"})
    assert cancelled.status_code == 200, cancelled.text
    nothing_yet = {"gold": 0, "balance": 0, "is_cancelled": True, "cancel_first": False}
    assert (await _what_an_admin_reads(admin_client, order))["open"] == {**nothing_yet, "is_recorded": False}
    dispute = await _last_dispute(db_session, order)
    for answer in (FULL, part(60_000)):
        early = await admin_client.post(f"/operations/disputes/{dispute.id}/resolve", json={"resolution_notes": NOTES, **answer})
        assert (early.status_code, early.json()["detail"]) == (
            400, f"The gold of {order.order_number} is not written down: an admin with Manage Payments records it in the order, to give it back with a "
                 "refund code. Then solve the dispute.")
    written = await admin_client.post("/transactions", json={
        "order_number": order.order_number, "type": "payment", "gold_amount": 60_000, "character_received": "Bank", "realm_received": "Draenor",
        "arrived_before": 0, "without_code": True})
    assert written.status_code == 200, written.text
    await db_session.refresh(order)
    assert (await balances(leo), order.refund["amount"]) == ((26_000, 17_000), 60_000)
    assert (await _what_an_admin_reads(admin_client, order))["open"] == {**nothing_yet, "gold": 60_000, "is_recorded": True}
    ended = await admin_client.post(f"/operations/disputes/{dispute.id}/resolve", json={"resolution_notes": NOTES, **FULL})
    assert (ended.status_code, ended.json().get("refund_amount")) == (200, 60_000), ended.text


@pytest.mark.parametrize("how", [{"status": OrderStatus.IN_PROGRESS}, {}, {"status": OrderStatus.CONFIRMED, "started_at": None}], ids=["being played", "done", "in the queue"])
async def test_a_part_of_one_whose_gold_nobody_wrote_down_is_in_the_list_of_the_refunds(how, paid_with, solve, admin_client, db_session):
    """It is given once the gold of the order is written down, and who pays reads that."""
    leo, order = await paid_with(gold_paid=0, **how)
    db_session.add(Dispute(
        order_id=order.id, customer_id=order.customer_id, category=DisputeCategory.OTHER, subject="Late", description="Nobody has come"))
    await db_session.commit()
    assert (await _what_an_admin_reads(admin_client, order))["open"]["is_recorded"] is False

    async def listed() -> tuple | None:
        rows = (await admin_client.get("/admin/refunds")).json()["refunds"]
        return next(((row["how"], row["gold"], row["gold_to_give"], row["gold_paid"], row["to_write"]) for row in rows if row["id"] == str(order.id)), None)

    async def owed() -> int:
        return (await admin_client.get("/transactions/stats/summary")).json()["pending_refunds"]

    async def is_open() -> bool:
        says = (await admin_client.get(f"/admin/users/{leo.id}/deletion")).json()["open"]
        return f"A dispute gave gold back, and nobody has written it down as a refund: {order.order_number}" in says

    async def late() -> list[tuple]:
        return [(one.gold, one.how) for one in await owed_gold._customers(db_session, _now() + timedelta(hours=1)) if one.name == "Leo"]

    before = await owed()
    assert (await listed(), await is_open(), await late()) == (None, False, [])
    assert (await solve(order, part(10_000))).status_code == 200

    assert await listed() == ("unwritten", 10_000, 0, 0, {"total_gold": 60_000, "verification_code": order.verification_code})
    first = "write down the gold of the order first, in Transactions, and then give it in the game"
    assert (await is_open(), await late()) == (True, [(10_000, first)])
    assert await owed() == before  # the platform has no gold of it, as far as it is written down
    said, = await db_session.scalars(select(AdminNotice).where(AdminNotice.message.contains(order.order_number)))
    assert (said.title, said.url) == ("Gold to Give Back", f"/admin/payments/transactions?refund={order.order_number}")
    assert said.message == (
        f"10,000g that a dispute gave back is still to be given to its customer: {order.order_number} (Leo) 10,000g. Nobody has written down the gold "
        "of the order: record it first in Transactions on the website, and then give it in the game.")

    written = await admin_client.post("/transactions", json={
        "order_number": order.order_number, "type": "payment", "gold_amount": 60_000, "character_received": "Bank", "realm_received": "Draenor",
        "arrived_before": 0, "without_code": True})
    assert written.status_code == 200, written.text
    assert await listed() == ("by_hand", 10_000, 10_000, 60_000, None)
    assert await late() == [(10_000, "give it in the game and write it down in Transactions")]
    assert await owed() == before + 10_000


async def test_and_if_that_order_is_cancelled_all_of_it_waits_for_the_same(paid_with, solve, admin_client, db_session):
    leo, order = await paid_with(gold_paid=0, status=OrderStatus.IN_PROGRESS)
    assert (await solve(order, part(10_000))).status_code == 200

    async def listed() -> list[tuple]:
        rows = (await admin_client.get("/admin/refunds")).json()["refunds"]
        return [(row["how"], row["gold"], row["to_write"]) for row in rows if row["id"] == str(order.id)]

    async def waits() -> tuple[bool, list[int]]:
        is_open = (await admin_client.get(f"/admin/users/{leo.id}/deletion")).json()["open"]
        late = await owed_gold._customers(db_session, _now() + timedelta(hours=1))
        return any(order.order_number in line for line in is_open), [one.gold for one in late if one.name == "Leo"]

    cancelled = await admin_client.post(f"/admin/orders/{order.id}/override-status", json={"status": "cancelled", "reason": "Nobody can play it"})
    assert cancelled.status_code == 200, cancelled.text

    assert await listed() == [("unwritten", 60_000, {"total_gold": 60_000, "verification_code": order.verification_code})]
    assert await waits() == (True, [60_000])

    written = await admin_client.post("/transactions", json={
        "order_number": order.order_number, "type": "payment", "gold_amount": 60_000, "character_received": "Bank", "realm_received": "Draenor",
        "arrived_before": 0, "without_code": True, "given_by": "customer"})
    assert written.status_code == 200, written.text
    assert await listed() == [("receipt", 60_000, None)]
    assert await waits() == (True, [60_000])


async def test_one_that_was_cancelled_while_its_advertiser_has_the_gold_waits_for_them(paid_with, solve, advertiser_user, admin_client, db_session):
    """It is in Gold With Advertisers, and nobody records it as the customer's."""
    _, order = await paid_with(
        gold_paid=0, status=OrderStatus.IN_PROGRESS, advertiser_id=advertiser_user.id, advertiser_commission_rate_bp=1500, advertiser_collects=True,
        payment_submitted_at=_now(), collected_at=_now())
    assert (await solve(order, part(10_000))).status_code == 200
    order.status = OrderStatus.CANCELLED
    db_session.add(OrderTransitionHistory(
        order_id=order.id, transition_type="status", from_value="in_progress", to_value="cancelled", actor_type=ActorType.ADMIN))
    await db_session.commit()
    assert order.gold_with_advertiser

    assert order.order_number not in [row["order_number"] for row in (await admin_client.get("/admin/refunds")).json()["refunds"]]


async def test_one_that_gives_only_balance_back_waits_for_no_gold(paid_with, solve, admin_client, db_session):
    _, order = await paid_with(gold=0, status=OrderStatus.IN_PROGRESS)

    assert (await solve(order, part(5_000))).status_code == 200

    assert order.order_number not in [row["order_number"] for row in (await admin_client.get("/admin/refunds")).json()["refunds"]]


@pytest.mark.parametrize("arrived", [0, 20_000], ids=["all of it", "a part of it"])
async def test_the_gold_that_its_advertiser_still_has_is_said(arrived, paid_with, solve, advertiser_user, admin_client, db_session):
    _, order = await paid_with(
        loyalty=0, affiliate=0, status=OrderStatus.CANCELLED, gold_paid=arrived, booster_id=None, started_at=None, advertiser_id=advertiser_user.id,
        advertiser_commission_rate_bp=1500, advertiser_collects=True, payment_submitted_at=_now(), collected_at=_now())
    left = 60_000 - arrived

    refused = await solve(order, FULL)

    if arrived:  # what is here can be decided, and all of it goes back at once
        assert refused.status_code == 200, refused.text
        return
    assert (refused.status_code, refused.json()["detail"]) == (
        400, f"TestAdvertiser still has {left:,}g of {order.order_number}: once an admin with Manage Payments writes down in Gold With Advertisers that "
             "it was handed over, it goes back with a refund code. Then solve the dispute.")
    dispute = await _last_dispute(db_session, order)
    for page in ((await admin_client.get(f"/operations/disputes/{dispute.id}")).json(), *(await admin_client.get("/operations/disputes")).json()["disputes"]):
        assert page["with_advertiser"] == {"name": "TestAdvertiser", "gold": left}


async def test_and_of_any_other_order_nobody_has_it(paid_with, advertiser_user, admin_client, db_session):
    """Nor of one that waits for its payment again, whose gold does not come back with a code: its dispute does not say that it is cancelled."""
    with_them = {"gold_paid": 0, "booster_id": None, "started_at": None, "advertiser_id": advertiser_user.id, "advertiser_commission_rate_bp": 1500,
                 "advertiser_collects": True, "payment_submitted_at": _now(), "collected_at": _now()}
    for status, more in ((OrderStatus.IN_PROGRESS, {}), (OrderStatus.CANCELLED, {}), (OrderStatus.PENDING, with_them)):
        _, order = await paid_with(status=status, **more)
        db_session.add(Dispute(
            order_id=order.id, customer_id=order.customer_id, category=DisputeCategory.OTHER, subject="Late", description="Nobody has come"))
    await db_session.commit()

    assert order.gold_with_advertiser
    assert [one["with_advertiser"] for one in (await admin_client.get("/operations/disputes")).json()["disputes"]] == [None] * 3


async def test_one_that_was_cancelled_before_it_was_paid_waits_for_no_gold(paid_with, solve, admin_client):
    _, order = await paid_with(loyalty=0, affiliate=0, status=OrderStatus.PENDING, gold_paid=0, booster_id=None, started_at=None)
    cancelled = await admin_client.post(f"/admin/orders/{order.id}/override-status", json={"status": "cancelled", "reason": "They do not want it"})
    assert cancelled.status_code == 200, cancelled.text

    refused = await solve(order, FULL)

    assert (refused.status_code, refused.json()["detail"].partition(".")[0]) == (400, "Nothing is left to give back of this order")
    assert (await _what_an_admin_reads(admin_client, order))["open"] == {
        "gold": 0, "balance": 0, "is_cancelled": True, "cancel_first": False, "is_recorded": True}


async def test_one_that_is_not_paid_yet_gives_back_what_arrived(paid_with, admin_client):
    """It waits for its payment, and is in no queue."""
    _, order = await paid_with(status=OrderStatus.PENDING, gold_paid=20_000, booster_id=None, started_at=None)

    written = await admin_client.post("/transactions", json={
        "order_number": order.order_number, "type": "refund", "gold_amount": 20_000, "character_received": "Friendly", "realm_received": "Silvermoon",
        "arrived_before": 20_000})

    assert written.status_code == 200, written.text


@pytest.mark.parametrize("arrived", [0, 20_000], ids=["no gold", "a part of its gold"])
async def test_one_that_waits_for_its_payment_again_is_cancelled_to_give_its_balance_back(
    arrived, paid_with, balances, told, admin_client, db_session,  # noqa: F811
):
    """An admin sent it back while its dispute was open. Its balance pays a part of it while it is open, so its dispute gives back only gold."""
    leo, order = await paid_with(status=OrderStatus.CONFIRMED, gold_paid=arrived, booster_id=None, started_at=None)
    dispute = Dispute(order_id=order.id, customer_id=leo.id, category=DisputeCategory.OTHER, subject="Late", description="Nobody has come")
    db_session.add(dispute)
    await db_session.commit()
    sent = await admin_client.post(f"/admin/orders/{order.id}/override-status", json={"status": "pending", "reason": "Its gold is not here"})
    assert sent.status_code == 200, sent.text

    async def solved(answer: dict):
        return await admin_client.post(f"/operations/disputes/{dispute.id}/resolve", json={"resolution_notes": NOTES, **answer})

    assert (await _what_an_admin_reads(admin_client, order))["open"] == {
        "gold": arrived, "balance": 40_000, "is_cancelled": False, "cancel_first": True, "is_recorded": True, "waits_for_payment": True}
    all_of_it = arrived + 40_000
    assert (await solved(part(all_of_it + 1))).json()["detail"] == (
        f"Only {all_of_it:,}g can go back: {arrived:,}g of gold and 40,000g of balance. The rest was not paid, or went back already")
    before = await balances(leo)
    for answer in (FULL, part(arrived + 1)):  # also a part of it, if it takes some of the balance
        refused = await solved(answer)
        assert (refused.status_code, refused.json()["detail"]) == (
            400, f"{order.order_number} waits for its payment: cancel it, and the balance that it used goes back with that. Then solve the dispute.")
    assert await balances(leo) == before and not told.of("dispute-resolved")

    cancelled = await admin_client.post(f"/admin/orders/{order.id}/override-status", json={"status": "cancelled", "reason": "They do not want it"})
    assert cancelled.status_code == 200, cancelled.text
    assert await balances(leo) == (26_000, 17_000)
    assert (await solved({"resolution_type": "no_action"})).status_code == 200
    assert await balances(leo) == (26_000, 17_000)


async def test_and_its_dispute_gives_back_a_part_of_its_gold(paid_with, solve, balances, told, admin_client):  # noqa: F811
    """What is left of its price is still to be paid, so nobody gets it for less."""
    leo, order = await paid_with(status=OrderStatus.PENDING, gold_paid=20_000, booster_id=None, started_at=None)
    before = await balances(leo)

    assert (await solve(order, part(20_000))).json().get("refund_amount") == 20_000

    assert await balances(leo) == before
    end, = told.of("dispute-resolved")
    assert end["for_customer"] == "20,000g goes back to you. A dispute decided it. An admin gives you 20,000g in the game."
    waits = {row["order_number"]: (row["how"], row["gold"]) for row in (await admin_client.get("/admin/refunds")).json()["refunds"]}
    assert waits == {order.order_number: ("by_hand", 20_000)}


async def test_and_nothing_of_one_that_nothing_arrived_for(paid_with, solve, admin_client, db_session):
    _, order = await paid_with(loyalty=0, affiliate=0, status=OrderStatus.PENDING, gold_paid=0, booster_id=None, started_at=None)

    refused = await solve(order, FULL)

    assert (refused.status_code, refused.json()["detail"]) == (
        400, "Nothing is left to give back of this order. Choose another answer, or write 0 as the refund")
    assert (await _last_dispute(db_session, order)).status == DisputeStatus.OPEN


# -------------------------------------------------------------------------------------------- who reads what


@pytest.mark.parametrize("answer, says", [
    (FULL, "100,000g goes back to you. A dispute decided it. An admin gives you 60,000g in the game. 40,000g of balance is in your account again."),
    (part(5_000), "5,000g goes back to you. A dispute decided it. An admin gives you 5,000g in the game."),
], ids=["with balance", "only gold"])
async def test_the_customer_reads_what_comes_back_and_how(answer, says, paid_with, solve, told, web, db_session):  # noqa: F811
    leo, order = await paid_with()

    await solve(order, answer)

    bell = (await db_session.scalars(select(Notification).where(Notification.user_id == leo.id))).all()
    assert [one.message for one in bell] == [f"Your dispute for order {order.order_number} has been resolved. {says}"]
    end, = told.of("dispute-resolved")
    # The boosters of the order are in the channel, and read how much. How it was paid is in the private message of the customer
    total = 100_000 if answer is FULL else 5_000
    assert (end["refund_amount"], end["for_customer"]) == (total, says)
    mine = (await web(leo, "GET", "/operations/disputes/my")).json()["disputes"][0]
    page = (await web(leo, "GET", f"/operations/disputes/{mine['id']}")).json()
    assert (mine["refund_amount"], mine["refund_balance"]) == (total, total - min(total, 60_000))
    assert (page["resolution"]["refund_amount"], page["resolution"]["refund_balance"]) == (total, total - min(total, 60_000))


async def test_an_admin_who_opened_it_for_the_customer_does_not_read_it_in_their_place(paid_with, told, web, admin_user, admin_client, db_session):  # noqa: F811
    leo, order = await paid_with()
    opened = await admin_client.post("/operations/disputes", json={
        "order_id": str(order.id), "category": "timing", "subject": "Leo says that it is late", "description": "Nobody has come to do it",
    })
    assert opened.status_code == 200, opened.text

    await admin_client.post(f"/operations/disputes/{opened.json()['id']}/resolve", json={"resolution_notes": NOTES, **FULL})

    def of(who):
        return select(Notification.message, Notification.url).where(Notification.user_id == who.id, Notification.title.startswith("Dispute Resolved"))

    theirs, opens = (await db_session.execute(of(leo))).one()
    assert "40,000g of balance is in your account again" in theirs and opens == f"/disputes?dispute={opened.json()['id']}"
    read = (await web(leo, "GET", f"/operations/disputes/{opened.json()['id']}")).json()["resolution"]
    assert (read["refund_amount"], read["refund_balance"]) == (100_000, 40_000)
    ours, opens = (await db_session.execute(of(admin_user))).one()
    assert ours.endswith("has been resolved.") and opens == f"/disputes?dispute={opened.json()['id']}"
    end, = told.of("dispute-resolved")
    assert end["customer_discord_id"] == leo.discord_id and "40,000g of balance" in end["for_customer"]


async def test_a_dispute_that_gives_nothing_back_says_nothing_of_it(paid_with, solve, told, db_session):  # noqa: F811
    leo, order = await paid_with()

    await solve(order, {"resolution_type": "no_action"})

    assert (await db_session.scalar(select(Notification.message).where(Notification.user_id == leo.id))).endswith("has been resolved.")
    assert told.of("dispute-resolved")[0]["for_customer"] is None


async def _what_an_admin_reads(admin_client, order: Order) -> dict[str, dict]:
    """What the list and the page of each dispute of this order say of its gold, which is the same, by its status."""
    listed = [one for one in (await admin_client.get("/operations/disputes")).json()["disputes"] if one["order_id"] == str(order.id)]
    for one in listed:
        page = (await admin_client.get(f"/operations/disputes/{one['id']}")).json()
        assert {key: page[key] for key in ("run", "gives_back", "another_writes")} == {key: one[key] for key in ("run", "gives_back", "another_writes")}
    return {one["status"]: one["gives_back"] for one in listed}


async def test_the_admin_reads_what_can_go_back_before_they_decide(paid_with, solve, admin_client, db_session):
    _, order = await paid_with()
    await solve(order, part(70_000))
    db_session.add(Dispute(
        order_id=order.id, customer_id=order.customer_id, category=DisputeCategory.OTHER, subject="Again", description="It is still not done",
    ))
    await db_session.commit()

    assert await _what_an_admin_reads(admin_client, order) == {
        "open": {"gold": 0, "balance": 30_000, "is_cancelled": False, "cancel_first": False, "is_recorded": True}, "resolved": None}


async def test_the_gold_of_a_cancelled_order_goes_back_in_another_way(paid_with, admin_client, db_session):
    """With the receipt of every cancelled order: the API refuses a refund of one that an admin writes down. So the page says which way it is."""
    _, order = await paid_with(status=OrderStatus.CANCELLED)
    db_session.add(Dispute(
        order_id=order.id, customer_id=order.customer_id, category=DisputeCategory.OTHER, subject="Again", description="It is still not done",
    ))
    await db_session.commit()

    assert await _what_an_admin_reads(admin_client, order) == {
        "open": {"gold": 60_000, "balance": 0, "is_cancelled": True, "cancel_first": False, "is_recorded": True}}


async def test_only_the_customer_and_the_admins_read_how_much_was_balance(paid_with, solve, web, booster_user, admin_user, db_session):  # noqa: F811
    """What somebody uses of their balance is between them and the admins. Who did the order reads the whole amount, as before."""
    leo, order = await paid_with()
    await solve(order, FULL)
    dispute = await _last_dispute(db_session, order)
    dispute.booster_id = booster_user.id
    await db_session.commit()

    for who, reads in ((leo, 40_000), (admin_user, 40_000), (booster_user, None)):
        one = (await web(who, "GET", f"/operations/disputes/{dispute.id}")).json()["resolution"]
        assert (one["refund_amount"], one["refund_balance"]) == (100_000, reads), who.discord_username
    for who, reads in ((leo, 40_000), (booster_user, None)):
        mine, = (await web(who, "GET", "/operations/disputes/my")).json()["disputes"]
        assert (mine["refund_amount"], mine["refund_balance"]) == (100_000, reads), who.discord_username


# ------------------------------------------------------------------------------------------ what the others earn


async def test_the_shares_and_the_commissions_do_as_before(paid_with, solve, account, booster_user, admin_client, db_session):  # noqa: F811
    """A booster is paid for what they did, and whoever brought the customer loses their commission."""
    seller = await account("Seller", role=UserRole.ADVERTISER, roles=["customer", "advertiser"])
    leo, order = await paid_with(status=OrderStatus.IN_PROGRESS)
    assert (await admin_client.post(f"/orders/{order.id}/complete")).status_code == 200
    share = await db_session.scalar(select(OrderBooster.payout_amount).where(OrderBooster.order_id == order.id))
    friend = Affiliate(user_id=seller.id, referral_code=uuid.uuid4().hex[:10].upper(), available_balance=3_000)
    db_session.add(friend)
    await db_session.flush()
    came = AffiliateReferral(affiliate_id=friend.id, referred_user_id=leo.id, referral_code_used=friend.referral_code)
    db_session.add(came)
    await db_session.flush()
    earning = AffiliateEarning(
        affiliate_id=friend.id, referral_id=came.id, order_id=order.id, order_gold=60_000, commission_rate=5, commission_gold=3_000,
    )
    db_session.add(earning)
    await db_session.commit()

    assert (await solve(order, FULL)).status_code == 200

    assert share and await db_session.scalar(select(OrderBooster.payout_amount).where(OrderBooster.order_id == order.id)) == share
    assert await paid_orders(db_session, [order.id]) == set()  # it is still owed to them
    await db_session.refresh(earning)
    await db_session.refresh(friend)
    assert (earning.status, friend.available_balance) == ("cancelled", 0)


@pytest.fixture
def brought(account, paid_with, db_session):  # noqa: F811
    """An order of 100,000g of a customer who came with the code of an affiliate, who has nothing yet."""
    async def make(**values) -> tuple[Affiliate, Order]:
        seller = await account("Seller", role=UserRole.ADVERTISER, roles=["customer", "advertiser"])
        leo, order = await paid_with(100_000, 0, 0, **{"status": OrderStatus.IN_PROGRESS, **values})
        db_session.add(theirs := Affiliate(user_id=seller.id, referral_code=uuid.uuid4().hex[:10].upper(), available_balance=0))
        await db_session.flush()
        db_session.add(AffiliateReferral(affiliate_id=theirs.id, referred_user_id=leo.id, referral_code_used=theirs.referral_code))
        await db_session.commit()
        return theirs, order
    return make


@pytest.fixture
def keeps(db_session):
    """What an affiliate has, and how each commission of theirs is."""
    async def read(theirs: Affiliate) -> tuple[int, list[str]]:
        await db_session.refresh(theirs)
        rows = await db_session.scalars(
            select(AffiliateEarning.status).where(AffiliateEarning.affiliate_id == theirs.id).execution_options(populate_existing=True))
        return theirs.available_balance, list(rows)
    return read


@pytest.mark.parametrize("answers, left", [
    ([part(100_000)], 0), ([part(100_000, "redo_service")], 0), ([part(40_000), part(60_000)], 0), ([FULL], 0),
    ([{**FULL, "refund_amount": 1}], 5_000), ([part(99_999)], 5_000), ([{"resolution_type": "no_action"}], 5_000),
], ids=["all of it as a part", "all of it with another answer", "all of it in two", "all of it", "a part, called all", "almost all", "nothing"])
async def test_the_commission_of_an_affiliate_goes_back_when_nothing_is_left(answers, left, brought, solve, keeps, admin_client):
    """Whatever the answer is called."""
    theirs, order = await brought()
    assert (await admin_client.post(f"/orders/{order.id}/complete")).status_code == 200
    assert await keeps(theirs) == (5_000, ["pending"])

    for answer in answers:
        assert (solved := await solve(order, answer)).status_code == 200, solved.text

    assert await keeps(theirs) == (left, ["pending" if left else "cancelled"])


@pytest.mark.parametrize("answer, left", [(FULL, 0), (part(100_000), 0), (part(30_000), 5_000)], ids=["all of it", "all, as a part", "a part"])
async def test_an_order_whose_gold_went_back_already_gives_no_commission(answer, left, brought, solve, keeps, admin_client):
    theirs, order = await brought()
    assert (await solve(order, answer)).status_code == 200

    assert (await admin_client.post(f"/orders/{order.id}/complete")).status_code == 200

    assert await keeps(theirs) == (left, ["pending"] if left else [])


@pytest.mark.parametrize("answer, given, left", [
    (None, [100_000], 0), (None, [40_000, 60_000], 0), (None, [99_999], 5_000), (part(40_000), [40_000, 60_000], 0), (part(40_000), [40_000], 5_000),
], ids=["all of it", "in two", "almost all", "what a dispute decided, and the rest", "only what a dispute decided"])
async def test_the_commission_goes_back_with_the_gold_that_an_admin_gives_back(answer, given, left, brought, solve, keeps, admin_client):
    """The same as with a dispute, when somebody writes the return down after the order is completed."""
    theirs, order = await brought()
    assert (await admin_client.post(f"/orders/{order.id}/complete")).status_code == 200
    if answer:
        assert (await solve(order, answer)).status_code == 200
    assert await keeps(theirs) == (5_000, ["pending"])

    there_is = 100_000
    for gold in given:
        written = await admin_client.post("/transactions", json={
            "order_id": str(order.id), "type": "refund", "gold_amount": gold, "arrived_before": there_is,
            "character_received": "Friendly", "realm_received": "Silvermoon",
        })
        assert written.status_code in (200, 201), written.text
        there_is -= gold

    assert await keeps(theirs) == (left, ["pending" if left else "cancelled"])


async def test_an_order_of_more_gold_than_32_bits_ends_and_is_given_back(brought, solve, keeps, admin_client, db_session):
    theirs, order = await brought(total_gold=3_000_000_000, gold_paid=3_000_000_000)

    assert (done := await admin_client.post(f"/orders/{order.id}/complete")).status_code == 200, done.text
    assert await keeps(theirs) == (150_000_000, ["pending"])
    solved = await solve(order, FULL)

    assert (solved.status_code, solved.json()["refund_amount"]) == (200, 3_000_000_000), solved.text
    assert await keeps(theirs) == (0, ["cancelled"])


async def test_the_migration_makes_them_as_big_as_an_order_and_goes_back(db_session):
    names = {"disputes": ["refund_amount", "refund_balance"], "affiliate_earnings": ["commission_gold", "order_gold"], "affiliate_payouts": ["amount"]}

    async def kinds() -> set[str]:
        rows = await db_session.execute(text(
            "SELECT table_name, column_name, data_type FROM information_schema.columns WHERE table_name = ANY(:tables)"), {"tables": list(names)})
        return {kind for table, column, kind in rows if column in names[table]}

    assert await kinds() == {"bigint"}
    for step, now in (("DOWNGRADE", {"integer"}), ("UPGRADE", {"bigint"})):
        for statement in _migration_sql("088_gold_of_64_bits", step):
            await db_session.execute(text(statement))
        assert await kinds() == now
    assert _migration_sql("088_gold_of_64_bits", "down_revision") == "087_one_application_form"


# --------------------------------------------------------------------------------- two at the same moment


@pytest.fixture
async def argued(session_factory, customer_user, booster_user, admin_user, test_service):
    """An order that other connections see, with 5g of gold and 7g of balance in it, and its dispute. `solve`: an admin gives it all back, as
    the route does. `cancel`: another one cancels it."""
    order = _new_order(customer_user.id, test_service.id, ends_in_seconds=None)
    order.status, order.booster_id = OrderStatus.IN_PROGRESS, booster_user.id
    order.total_gold = order.gold_paid = 5
    order.loyalty_balance_used = 7
    dispute = Dispute(
        order_id=order.id, customer_id=customer_user.id, category=DisputeCategory.TIMING, subject="Late", description="Nobody has come yet",
    )
    async with session_factory() as db:
        had = await db.scalar(select(User.loyalty_balance).where(User.id == customer_user.id))
        db.add(order)
        await db.flush()
        db.add(dispute)
        await db.commit()

    class Argued:
        id = order.id

        @staticmethod
        async def solve(db):
            try:
                solved = await operations_service.resolve_dispute(db, dispute.id, DisputeResolution.FULL_REFUND, NOTES)
            except ValueError as e:
                raise HTTPException(400, str(e))
            await dispute_refunds.give_balance(db, await db.get(Order, order.id), solved, await db.get(User, admin_user.id))

        @staticmethod
        async def cancel(db):
            admin = await db.get(User, admin_user.id)
            one = await db.scalar(select(Order).where(Order.id == order.id).with_for_update().execution_options(populate_existing=True))
            await execute_status_transition(db, one, OrderStatus.CANCELLED, ActorType.ADMIN, admin.id, reason="Nobody can do it")
            await settle_cancellation(db, one, admin)

        @staticmethod
        async def got() -> int:
            async with session_factory() as db:
                return await db.scalar(select(User.loyalty_balance).where(User.id == customer_user.id)) - had

    yield Argued
    async with session_factory() as db:
        about = [str(order.id), str(dispute.id), order.order_number]
        await db.execute(delete(AuditLog).where(AuditLog.resource_id.in_(about)))
        await db.execute(delete(Notification).where(Notification.order_id == order.id))
        await db.execute(delete(Dispute).where(Dispute.order_id == order.id))
        await db.execute(delete(OrderTransitionHistory).where(OrderTransitionHistory.order_id == order.id))
        await db.execute(delete(OrderBooster).where(OrderBooster.order_id == order.id))
        await db.execute(delete(Order).where(Order.id == order.id))
        await db.execute(User.__table__.update().where(User.id == customer_user.id).values(loyalty_balance=had))
        await db.commit()


async def test_two_admins_who_solve_it_at_once_give_it_back_once(argued, session_factory):
    refused = await _second_waits(session_factory, argued.solve, argued.solve)

    assert isinstance(refused, HTTPException)
    assert (refused.status_code, refused.detail) == (400, "Dispute is already resolved or closed")
    assert await argued.got() == 7


@pytest.mark.parametrize("first", ["solve", "cancel"])
async def test_a_dispute_and_a_cancellation_at_once_give_the_balance_back_once(first, argued, session_factory):
    second = "cancel" if first == "solve" else "solve"

    refused = await _second_waits(session_factory, getattr(argued, first), getattr(argued, second))

    assert refused is None
    assert await argued.got() == 7
    async with session_factory() as db:
        order = await db.get(Order, argued.id)
        assert (order.status, order.refund["amount"]) == (OrderStatus.CANCELLED, 5)
