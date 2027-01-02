"""A part of what a seat cost goes back to its customer: when its run is closed, and later if a dispute decides it.

Covers:
- Gold first, then the loyalty balance and then the affiliate one: the balance at once, and the gold with the receipt of every refund
- A dispute before the close fills the line of the seat, and after it opens the return. The shares of the boosters stay as they were saved
- Two returns of one seat, one after the other: the second one begins when the customer has confirmed the first, and both are in the ledger
- "Full refund" is the gold and the balance too, and only its customer and the admins read how much a dispute gives back
- Two disputes before the close give back no more than the seat cost, and one of a seat that is cancelled no more than the gold that is still here
- Once the run is closed, a dispute that was solved before it says how much of it was balance
- A dispute is solved once: it does not open again
- The panel of the payments counts that gold as of the customers, and the daily reminder says who waits for it, since it was decided
- Gold that came twice is said apart from what goes back of the seat
- A seat whose gold all went back gives no reward for a friend, and the code counts for the next order
- The price of a seat that is reserved is what was paid for it: nobody writes another one, nor a refund, on its own
- With two connections at once: two admins who solve a dispute, one who solves it while the run is closed, and a receipt that is said twice
"""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from fastapi import HTTPException, Response
from sqlalchemy import delete, func, select, update

from app.models.audit import AuditLog
from app.models.customer import Referral
from app.models.marketing import Affiliate, AffiliateEarning, AffiliateReferral
from app.models.notification import Notification
from app.models.operations import Dispute, DisputeCategory, DisputeResolution, DisputeStatus
from app.models.order import Order, OrderBooster, OrderStatus, OrderTransitionHistory
from app.models.transaction import Transaction, TransactionType
from app.models.user import User
from app.routers.orders import refunds
from app.schemas.raid import RunClose
from app.services import owed_gold, raid_night, raid_seats
from app.services.operations_service import operations_service
from app.services.order_service import platform_earnings
from app.services.refunds_to_give import owed_refunds
from tests.test_friend_reward import account, bought, use, web  # noqa: F401  fixtures
from tests.test_payment_deadline import _now
from tests.test_raid_boosters import accepts, ask, bea, booster, cruz, done, signs_up  # noqa: F401  fixtures
from tests.test_raid_night import (  # noqa: F401  most of them are fixtures
    _orders, _shares, ana, closes, crew, its_hour, night, reports, said_of, started, twice,
)
from tests.test_raid_notices import _bell, _forget
from tests.test_raid_prices import new_raid, raid  # noqa: F401  fixtures
from tests.test_raid_runs import apart, form, schedule  # noqa: F401  fixtures
from tests.test_raid_seats import (  # noqa: F401  most of them are fixtures
    BOTH, _order, _seat, _second_waits, at, buys, confirm, eva, leo, mia, reserved, rush, seat_of, sent,
)
from tests.test_rates_and_rewards import saved  # noqa: F401  the tiers of a new database
from tests.test_team_invitations import pushes  # noqa: F401  a fixture
from tests.test_who_hears import emails, heard, hears, told  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.fixture
def gives_back(admin_client, web, db_session):  # noqa: F811
    """An admin gives back what is open of an order, and its customer confirms it."""
    async def do(order: Order, gold: int) -> Order:
        sent_ = await admin_client.post(f"/orders/{order.id}/refund/send", json={"amount": gold})
        assert sent_.status_code == 200, sent_.text
        who = await db_session.get(User, order.customer_id)
        got = await web(who, "POST", f"/orders/{order.id}/refund/confirm", json={"code": sent_.json()["code"]})
        assert got.status_code == 200, got.text
        return await _order(db_session, order.order_number)
    return do


@pytest.fixture
def disputes(web, admin_client):  # noqa: F811
    """The customer opens a dispute, and an admin solves it."""
    async def do(who: User, order: Order, how: str, gold: int | None = None):
        made = await web(who, "POST", "/operations/disputes", json={
            "order_id": str(order.id), "category": "service_quality", "subject": "It was not all of it", "description": "Two bosses were left alive",
        })
        assert made.status_code == 200, made.text
        return await admin_client.post(f"/operations/disputes/{made.json()['id']}/resolve", json={
            "resolution_type": how, "resolution_notes": "We looked at the logs of the raid", **({"refund_amount": gold} if gold else {}),
        })
    return do


async def _balances(db_session, who: User) -> tuple[int, int]:
    return (
        await db_session.scalar(select(User.loyalty_balance).where(User.id == who.id)),
        await db_session.scalar(select(Affiliate.available_balance).where(Affiliate.user_id == who.id)),
    )


async def _returned(db_session, order: Order) -> list[int]:
    return list(await db_session.scalars(select(Transaction.gold_amount).where(
        Transaction.order_id == order.id, Transaction.type == TransactionType.REFUND).order_by(Transaction.created_at)))


@BOTH
async def test_gold_goes_back_first_and_then_the_balances(side, crew, account, reserved, eva, done, ana, admin_user, ask, at, gives_back, db_session):  # noqa: F811
    """400,000 of which 100,000 are gold, 200,000 of loyalty and 100,000 of an affiliate. Half of it goes back, and then a bit more."""
    run = await crew()
    who = await account("Mix", loyalty_balance=200_000)
    db_session.add(Affiliate(user_id=who.id, referral_code="MIXED", available_balance=100_000))
    await db_session.commit()
    order = await reserved(who, run, use_loyalty_balance=True, use_affiliate_balance=True)
    assert (order.total_gold, order.loyalty_balance_used, order.affiliate_balance_used) == (100_000, 200_000, 100_000)
    await db_session.execute(update(Affiliate).where(Affiliate.user_id == who.id).values(owes=20_000))
    await db_session.commit()
    await its_hour(db_session, run)
    page = await done(side, ana, "POST", run, "start", json={})
    page = await done(side, ana, "PUT", run, "report", json=said_of(page))

    closed = await ask(side, admin_user, "POST", run, "close", json={
        "version": page["version"], "returns": [{"seat_id": str(order.id), "gold": 350_000}],
    })

    assert closed.status_code == 200, closed.text
    order = await _order(db_session, order.order_number)
    assert (order.total_gold, order.loyalty_balance_used, order.affiliate_balance_used, order.booster_pay_base) == (0, 0, 50_000, 50_000)
    assert await _balances(db_session, who) == (200_000, 30_000)  # they owed 20,000 as an affiliate
    said = await db_session.scalar(select(Notification.message).where(Notification.user_id == who.id, Notification.title == f"{run['name']} Is Over"))
    assert "230,000g of balance is in your account again, and 20,000g paid what you owed as an affiliate." in said
    assert (order.refund["status"], order.refund["amount"], order.gold_paid) == ("pending", 100_000, 100_000)
    # 32,500 of 50,000, and 1,625 of them are of who leads
    assert sum(gold for *_, gold in (await _shares(db_session, order)).values()) == 10_291 * 3 + 1_625
    async def is_back():
        return (await at(side, who, "GET", run)).json()["seat"]["is_back"]

    assert await is_back() is False  # the balance is, and its gold waits for them
    order = await gives_back(order, 100_000)
    assert (order.gold_paid, order.refund["status"], await _returned(db_session, order)) == (0, "refunded", [100_000])
    assert await is_back() is True
    written = await db_session.scalar(select(AuditLog.details).where(AuditLog.action == "raid_seat_returned"))
    assert {name: written[name] for name in ("gold", "loyalty_balance", "affiliate_balance")} == {
        "gold": 100_000, "loyalty_balance": 200_000, "affiliate_balance": 50_000}


@pytest.mark.parametrize("gold, used_up", [(300_000, False), (350_000, False), (299_999, True)], ids=["all its gold", "and some balance", "a part of it"])
async def test_a_seat_whose_gold_all_went_back_leaves_the_code_of_a_friend(  # noqa: F811
    gold, used_up, crew, account, use, reserved, done, ana, admin_user, admin_client, ask, bought, db_session,
):
    """The reward is a part of the gold, and a balance paid the rest of the seat. The code counts for the next order, as with any other one."""
    run, friend, who = await crew(), await account("Fran"), await account("Mix", loyalty_balance=100_000)
    assert (await use("web", who, friend.referral_code)).status_code == 200
    order = await reserved(who, run, use_loyalty_balance=True)
    assert (order.total_gold, order.loyalty_balance_used) == (300_000, 100_000)
    await its_hour(db_session, run)
    page = await done("web", ana, "POST", run, "start", json={})
    page = await done("web", ana, "PUT", run, "report", json=said_of(page))

    closed = await ask("web", admin_user, "POST", run, "close", json={
        "version": page["version"], "returns": [{"seat_id": str(order.id), "gold": gold}]})

    assert closed.status_code == 200, closed.text
    referral = await db_session.scalar(select(Referral).where(Referral.referred_id == who.id).execution_options(populate_existing=True))
    assert (referral.reward_claimed, referral.reward_amount) == (used_up, 0)
    another = await bought(who, 200_000)
    assert (await admin_client.post(f"/orders/{another.id}/complete")).status_code == 200
    assert await db_session.scalar(select(User.loyalty_balance).where(User.id == friend.id)) == (0 if used_up else 20_000)


async def test_a_dispute_before_the_close_fills_its_line(started, night, reports, closes, disputes, leo, done, admin_user, db_session):  # noqa: F811
    await started()
    order = (await _orders(db_session, night))[1]
    assert (await disputes(leo, order, "partial_refund", 150_000)).status_code == 200
    order = await _order(db_session, order.order_number)
    assert (order.status, order.total_gold, order.refund) == (OrderStatus.IN_PROGRESS, 400_000, None)  # nothing moves until then
    assert await owed_refunds(db_session) == 150_000

    await reports(killed=6)

    line = (await done("web", admin_user, "GET", night, "crew"))["closing"]["seats"][1]
    assert (line["gives_back"], line["why"], line["dispute"]) == (150_000, "A dispute decided it", None)  # and not the part of the bosses
    assert line["by_report"] == 100_000  # which is there to be read: an admin can write more
    assert (await closes()).status_code == 200
    order = await _order(db_session, order.order_number)
    assert (order.total_gold, order.refund["amount"]) == (250_000, 150_000)


@pytest.mark.parametrize("closed", [True, False])
async def test_a_dispute_that_is_solved_does_not_open_again(closed, started, night, reports, closes, disputes, leo, admin_client, web, db_session):  # noqa: F811
    """Somebody who has the page of before would solve it once more, and it would go back twice."""
    await started()
    await reports()
    if closed:
        await closes()
    order = (await _orders(db_session, night))[1]
    assert (await disputes(leo, order, "partial_refund", 50_000)).status_code == 200
    path = f"/operations/disputes/{(await web(leo, 'GET', '/operations/disputes/my')).json()['disputes'][0]['id']}"

    for status in ("open", "under_review", "awaiting_response", "escalated", "closed", "resolved"):
        refused = await admin_client.patch(f"{path}/status", json={"status": status})
        assert (refused.status_code, refused.json()["detail"]) == (409, "Dispute is already resolved or closed"), status
    again = await admin_client.post(f"{path}/resolve", json={
        "resolution_type": "partial_refund", "resolution_notes": "We looked at the logs of the raid", "refund_amount": 50_000})
    assert again.status_code == 400

    if not closed:
        await closes()
    assert (await _order(db_session, order.order_number)).refund["amount"] == 50_000


@pytest.mark.parametrize("closed, says", [
    (True, "50,000g goes back to you. A dispute decided it. An admin gives you 50,000g in the game, with a code to confirm that you have it."),
    (False, "50,000g goes back to you when {run} is closed."),
])
async def test_only_its_customer_reads_how_much_a_dispute_gives_back(closed, says, started, night, reports, closes, disputes, leo, told, db_session):  # noqa: F811
    """The channel of the dispute has the boosters of the run. The private message says the same as the bell."""
    await started()
    await reports()
    if closed:
        await closes()
    await _forget(db_session, told)

    await disputes(leo, (await _orders(db_session, night))[1], "partial_refund", 50_000)

    end, = told.of("dispute-resolved")
    says = says.format(run=night["name"])
    assert (end["refund_amount"], end["for_customer"]) == (None, says)
    assert (await _bell(db_session, leo)).message.endswith(says)


async def test_an_open_dispute_is_said_before_the_close(started, night, reports, web, leo, done, admin_user, db_session):  # noqa: F811
    await started()
    await reports()
    read = await done("web", admin_user, "GET", night, "crew")
    order = (await _orders(db_session, night))[1]
    made = await web(leo, "POST", "/operations/disputes", json={
        "order_id": str(order.id), "category": "service_quality", "subject": "It was not all of it", "description": "Two bosses were left alive",
    })

    seats = (await done("web", admin_user, "GET", night, "crew"))["closing"]["seats"]

    assert [one["dispute"] for one in seats] == [None, "It was not all of it"]
    # Before it is closed only the admins look at it: nobody is named
    alone = (await web(admin_user, "GET", f"/operations/disputes/{made.json()['id']}")).json()
    listed = next(one for one in (await web(admin_user, "GET", "/operations/disputes")).json()["disputes"] if one["id"] == alone["id"])
    assert alone["booster"] is None and alone["run"] == listed["run"] and alone["run"]["name"] == night["name"]
    # What it costs is not for who boosts in it, nor for its customer to read there
    assert "run" not in (await web(leo, "GET", f"/operations/disputes/{alone['id']}")).json()
    assert read["closing"]["seats"][1]["dispute"] is None


@pytest.fixture
def argues(web, admin_client):  # noqa: F811
    """The customer opens a dispute. Returns how an admin solves it, and what they read before."""
    async def do(who: User, order: Order):
        made = await web(who, "POST", "/operations/disputes", json={
            "order_id": str(order.id), "category": "service_quality", "subject": "It was not all of it", "description": "Two bosses were left alive",
        })
        assert made.status_code == 200, made.text
        path = f"/operations/disputes/{made.json()['id']}"

        async def solve(how: str, gold: int | None = None):
            return await admin_client.post(f"{path}/resolve", json={
                "resolution_type": how, "resolution_notes": "We looked at the logs of the raid", **({"refund_amount": gold} if gold else {}),
            })

        async def reads() -> dict:
            listed = next(one for one in (await admin_client.get("/operations/disputes")).json()["disputes"] if one["id"] == made.json()["id"])
            page = (await admin_client.get(path)).json()
            assert (page["run"], page["gives_back"]) == (listed["run"], listed["gives_back"])
            return page["gives_back"]

        async def balance() -> tuple[int | None, int | None]:
            """What its customer reads of it once it is solved."""
            mine = next(one for one in (await web(who, "GET", "/operations/disputes/my")).json()["disputes"] if one["id"] == made.json()["id"])
            return mine["refund_amount"], mine["refund_balance"]

        return solve, reads, balance
    return do


async def test_two_disputes_before_the_close_give_back_no_more_than_the_seat_cost(started, night, reports, closes, argues, leo, db_session):  # noqa: F811
    await started()
    order = (await _orders(db_session, night))[1]
    solve, reads, _ = await argues(leo, order)
    assert await reads() == {"gold": 400_000, "balance": 0, "is_cancelled": False, "cancel_first": False, "is_recorded": True}
    assert (await solve("partial_refund", 150_000)).status_code == 200

    solve, reads, balance = await argues(leo, order)

    assert await reads() == {"gold": 250_000, "balance": 0, "is_cancelled": False, "cancel_first": False, "is_recorded": True}
    too_much = await solve("partial_refund", 250_001)
    assert (too_much.status_code, too_much.json()["detail"]) == (
        400, "Only 250,000g can go back: 250,000g of gold and 0g of balance. The rest was not paid, or went back already",
    )
    assert (await solve("full_refund")).json()["refund_amount"] == 250_000
    solve, reads, _ = await argues(leo, order)
    assert await reads() == {"gold": 0, "balance": 0, "is_cancelled": False, "cancel_first": False, "is_recorded": True}
    nothing = await solve("full_refund")
    assert (nothing.status_code, nothing.json()["detail"]) == (
        400, "Nothing is left to give back of this order. Choose another answer, or write 0 as the refund",
    )
    await reports(killed=6)
    assert (await closes()).status_code == 200
    order = await _order(db_session, order.order_number)
    assert (order.total_gold, order.refund["amount"], await balance()) == (0, 400_000, (250_000, 0))


@pytest.mark.parametrize("has_it", [False, True])
async def test_a_dispute_of_a_seat_that_is_cancelled_gives_back_only_its_gold(  # noqa: F811
    has_it, crew, account, reserved, argues, gives_back, admin_client, told, db_session,
):
    """All of it goes back with the cancellation: the balance did at once, and the gold has the receipt of every cancelled order."""
    run, who = await crew(), await account("Mix", loyalty_balance=100_000)
    order = await reserved(who, run, use_loyalty_balance=True)
    solve, reads, balance = await argues(who, order)
    assert await reads() == {"gold": 300_000, "balance": 100_000, "is_cancelled": False, "cancel_first": False, "is_recorded": True}
    cancelled = await admin_client.post(f"/admin/orders/{order.id}/override-status", json={"status": "cancelled", "reason": "They cannot come"})
    assert cancelled.status_code == 200, cancelled.text
    if has_it:
        await gives_back(order, 300_000)
    left = 0 if has_it else 300_000
    assert await reads() == {"gold": left, "balance": 0, "is_cancelled": True, "cancel_first": False, "is_recorded": True}
    await _forget(db_session, told)

    solved = await solve("full_refund")

    assert await _balances(db_session, who) == (100_000, None)
    if has_it:
        assert (solved.status_code, solved.json()["detail"].partition(".")[0]) == (400, "Nothing is left to give back of this order")
        assert (await solve("no_action")).status_code == 200
        assert (await _bell(db_session, who)).message.endswith("has been resolved.")
        return
    assert (solved.status_code, solved.json()["refund_amount"], await balance()) == (200, 300_000, (300_000, 0))
    says = "300,000g goes back to you. A dispute decided it. An admin gives you 300,000g in the game, with a code to confirm that you have it."
    assert (await _bell(db_session, who)).message.endswith(says) and told.of("dispute-resolved")[0]["for_customer"] == says
    order = await _order(db_session, order.order_number)
    assert (order.refund["amount"], order.gold_paid, order.booster_pay_base) == (300_000, 300_000, 400_000)
    assert await owed_refunds(db_session) == 300_000


@pytest.mark.parametrize("returns, says", [
    (None, [(50_000, 0), (100_000, 50_000), (100_000, 100_000)]), (120_000, [(50_000, 0), (100_000, 20_000), (100_000, 0)]),
    (0, [(50_000, 0), (100_000, 0), (100_000, 0)]),
], ids=["as they decided", "an admin wrote less", "an admin wrote nothing"])
async def test_a_dispute_that_waited_for_the_close_says_what_was_balance(  # noqa: F811
    returns, says, crew, account, reserved, done, ana, admin_user, ask, argues, db_session,
):
    """100,000 of its 400,000 are gold, which goes first."""
    run, who = await crew(), await account("Mix", loyalty_balance=300_000)
    order = await reserved(who, run, use_loyalty_balance=True)
    solved = []
    for gold in (50_000, 100_000, 100_000):
        solve, _, balance = await argues(who, order)
        assert (await solve("partial_refund", gold)).status_code == 200
        assert await balance() == (gold, None)  # none of it is in their account yet
        solved.append(balance)
    await its_hour(db_session, run)
    page = await done("web", ana, "POST", run, "start", json={})
    page = await done("web", ana, "PUT", run, "report", json=said_of(page))

    closed = await ask("web", admin_user, "POST", run, "close", json={
        "version": page["version"], "returns": [] if returns is None else [{"seat_id": str(order.id), "gold": returns}],
    })

    assert closed.status_code == 200, closed.text
    assert [await balance() for balance in solved] == says
    assert await _balances(db_session, who) == (sum(balance for _, balance in says), None)


async def test_two_returns_of_one_seat_one_after_the_other(started, night, reports, closes, disputes, gives_back, eva, admin_client, web, heard, told, db_session):  # noqa: F811
    await started()
    await reports(item="not_given")
    await closes()
    first = (await _orders(db_session, night))[0]
    shares = await _shares(db_session, first)
    sent_ = await admin_client.post(f"/orders/{first.id}/refund/send", json={"amount": 200_000})  # it waits for its customer
    await _forget(db_session, told)

    assert (await disputes(eva, first, "partial_refund", 300_000)).status_code == 200

    order = await _order(db_session, first.order_number)
    assert (order.total_gold, order.refund["status"], order.refund["amount"]) == (900_000, "awaiting_confirmation", 200_000)
    assert await _shares(db_session, order) == shares  # it is of the platform
    assert await owed_refunds(db_session) == 500_000
    assert "300,000g goes back to you" in (await _bell(db_session, eva)).message
    assert (await admin_client.post(f"/orders/{order.id}/refund/send", json={"amount": 300_000})).status_code == 409
    assert (await web(eva, "POST", f"/orders/{order.id}/refund/confirm", json={"code": sent_.json()["code"]})).json()["status"] == "pending"
    order = await _order(db_session, first.order_number)
    assert (order.refund["amount"], order.refund["sent_at"], order.gold_paid) == (300_000, None, 1_200_000)

    order = await gives_back(order, 300_000)

    assert (order.refund["status"], order.gold_paid, await _returned(db_session, order)) == ("refunded", 900_000, [200_000, 300_000])
    seat = await _seat(db_session, order)
    assert (seat.returned, seat.return_why) == (500_000, "The item did not drop. A dispute decided it")
    assert await owed_refunds(db_session) == 0


async def test_all_of_it_is_the_gold_and_the_balance(crew, account, reserved, done, ana, admin_user, ask, disputes, admin_client, web, db_session):  # noqa: F811
    """And the commission of who brought the customer goes too, as with every full refund."""
    run, brought = await crew(), await account("Friend")
    who = await account("Mix", loyalty_balance=100_000)
    affiliate = Affiliate(user_id=brought.id, referral_code="BROUGHT", available_balance=0)
    db_session.add(affiliate)
    await db_session.flush()
    db_session.add(AffiliateReferral(affiliate_id=affiliate.id, referred_user_id=who.id, referral_code_used="BROUGHT"))
    await db_session.commit()
    order = await reserved(who, run, use_loyalty_balance=True)
    await its_hour(db_session, run)
    page = await done("web", ana, "POST", run, "start", json={})
    page = await done("web", ana, "PUT", run, "report", json=said_of(page))
    assert (await ask("web", admin_user, "POST", run, "close", json={"version": page["version"], "returns": []})).status_code == 200
    earning = await db_session.scalar(select(AffiliateEarning).where(AffiliateEarning.order_id == order.id))
    assert earning.order_gold == 300_000

    too_much = await disputes(who, order, "partial_refund", 400_001)
    assert too_much.status_code == 400
    dispute = (await web(who, "GET", "/operations/disputes/my")).json()["disputes"][0]["id"]
    solved = await admin_client.post(f"/operations/disputes/{dispute}/resolve", json={
        "resolution_type": "full_refund", "resolution_notes": "They did not get anything of it"})

    assert solved.status_code == 200, solved.text
    order = await _order(db_session, order.order_number)
    assert (order.total_gold, order.booster_pay_base, order.refund["amount"], await _balances(db_session, who)) == (0, 0, 300_000, (100_000, None))
    assert (await db_session.get(AffiliateEarning, earning.id, populate_existing=True)).status == "cancelled"


async def test_the_panel_counts_it_as_of_the_customers(started, night, reports, closes, gives_back, admin_client, db_session):  # noqa: F811
    before = (await admin_client.get("/transactions/stats/summary")).json()
    await started()
    await reports(killed=6, item="not_given")
    await closes()

    after = (await admin_client.get("/transactions/stats/summary")).json()

    assert after["pending_refunds"] - before["pending_refunds"] == 600_000
    assert before["net_gold"] == after["net_gold"]  # it is still here
    earned = await platform_earnings(db_session)
    # 1,200,000 stays: 780,000 of the boosters, less what does not divide, and the rest is of the platform
    shares = await db_session.scalar(select(func.sum(OrderBooster.payout_amount)))
    assert earned == 1_200_000 - shares
    first, second = await _orders(db_session, night)
    await gives_back(first, 500_000)
    await gives_back(second, 100_000)
    assert ((await admin_client.get("/transactions/stats/summary")).json()["pending_refunds"], await platform_earnings(db_session)) == (
        before["pending_refunds"], earned)


async def test_the_reminder_of_each_day_says_who_waits_for_a_part(started, night, reports, closes, db_session):  # noqa: F811
    await started()
    await reports(item="not_given")
    await closes()
    first = (await _orders(db_session, night))[0]
    late = _now() + timedelta(hours=25)

    waiting = [one for one in await owed_gold._customers(db_session, late) if one.name == "Eva"]

    assert [(one.gold, one.of, one.page) for one in waiting] == [(200_000, f"as the refund of {first.order_number}", f"/admin/payments/transactions?refund={first.order_number}")]
    boosters = {one.name: (one.gold, one.of) for one in await owed_gold._boosters(db_session, late)}
    assert boosters["Bea"] == (329_333, f"of {night['name']}")  # its two seats are one job


async def test_what_a_dispute_decided_later_waits_since_then(started, night, reports, closes, disputes, leo, db_session):  # noqa: F811
    """And not since the run was closed, three weeks ago."""
    await started()
    await reports()
    await closes()
    order, before = (await _orders(db_session, night))[1], _now() - timedelta(days=21)
    for table in (OrderTransitionHistory, Transaction):
        await db_session.execute(update(table).where(table.order_id == order.id).values(created_at=before))
    await db_session.commit()
    await disputes(leo, order, "partial_refund", 50_000)

    async def waiting(until):
        return [one for one in await owed_gold._customers(db_session, until) if one.name == "Leo"]

    assert await waiting(_now() - timedelta(hours=1)) == []
    one, = await waiting(_now() + timedelta(hours=1))
    assert (one.gold, one.since > _now() - timedelta(minutes=5)) == (50_000, True)


@pytest.mark.parametrize("killed, says", [
    (6, "is over: 6 of 8 bosses died. 100,000g goes back to you. An admin gives you 100,000g in the game, with a code to confirm that you have it. "
        "You had also paid 10,000g too much, so it is 110,000g in all. Tell us how it went"),
    (8, "is over: 8 of 8 bosses died. You had paid 10,000g too much, so an admin gives it back to you in the game, with a code to confirm that you have it. Tell us how it went"),
])
async def test_gold_that_came_twice_is_said_apart(killed, says, started, night, reports, closes, admin_client, leo, told, db_session):  # noqa: F811
    await started()
    order = (await _orders(db_session, night))[1]
    wrote = await admin_client.post("/transactions", json={
        "order_number": order.order_number, "character_received": "Bank", "realm_received": "Draenor", "without_code": True, "type": "payment",
        "gold_amount": 10_000, "arrived_before": order.gold_paid})
    assert wrote.status_code == 200, wrote.text
    await reports(killed=killed)
    await _forget(db_session, told)

    await closes()

    message = (await _bell(db_session, leo)).message
    assert says in message and "of balance" not in message, message


@pytest.mark.parametrize("when", ["reserved", "played", "closed"])
async def test_the_price_of_a_reserved_seat_is_what_was_paid(when, started, night, reports, closes, admin_client, bot_client, db_session):  # noqa: F811
    if when != "reserved":
        await started()
    if when == "closed":
        await reports()
        await closes()
    order = (await _orders(db_session, night))[1]
    write = {"order_number": order.order_number, "character_received": "Bank", "realm_received": "Draenor", "without_code": True, "arrived_before": 400_000}

    for body in (
        {**write, "type": "refund", "gold_amount": 100_000}, {**write, "type": "payment", "gold_amount": 5, "total_gold": 500_000},
        {**write, "type": "refund", "gold_amount": 100_000, "total_gold": 300_000}, {**write, "type": "payout", "gold_amount": 5, "arrived_before": 0},
    ):
        refused = await admin_client.post("/transactions", json=body)
        assert refused.status_code == 409, (body, refused.text)
    assert (await bot_client.patch(f"/bot/orders/{order.order_number}", json={"total_gold": 5})).status_code == 409
    after = await _order(db_session, order.order_number)
    assert (after.total_gold, after.gold_paid, after.refund) == (400_000, 400_000, None)
    # Gold that came twice goes back as always
    assert (await admin_client.post("/transactions", json={**write, "type": "payment", "gold_amount": 7})).status_code == 200
    extra = await _order(db_session, order.order_number)
    if when == "closed":
        assert extra.refund["amount"] == 7
    else:
        assert (await admin_client.post("/transactions", json={**write, "type": "refund", "gold_amount": 7, "arrived_before": 400_007})).status_code == 200


async def test_an_unpaid_seat_with_another_price_gives_back_no_more_than_it(crew, buys, sent, confirm, eva, ana, admin_client, done, admin_user, db_session):  # noqa: F811
    """200,000 of its price were of the item. An admin agreed 150,000 for all of it."""
    run = await crew()
    order = await buys(eva, run, "Shared loot", "Voidheart")
    paid = await admin_client.post("/transactions", json={
        "order_number": order.order_number, "character_received": "Bank", "realm_received": "Draenor", "without_code": True, "type": "payment",
        "gold_amount": 150_000, "total_gold": 150_000, "arrived_before": 0,
    })
    assert paid.status_code == 200, paid.text
    await its_hour(db_session, run)
    page = await done("web", ana, "POST", run, "start", json={})
    await done("web", ana, "PUT", run, "report", json=said_of(page, item="not_given", killed=4))

    closing = (await done("web", admin_user, "GET", run, "crew"))["closing"]

    assert (closing["seats"][0]["price"], closing["seats"][0]["gives_back"], closing["stays"]) == (150_000, 150_000, 0)


# --------------------------------------------------------------------------------- two at the same moment


@pytest.fixture
async def argued(twice, session_factory):  # noqa: F811
    """The seat of the run that other connections see, with a dispute. `solve`: an admin gives back 1 of its gold, as the route does."""
    async with session_factory() as db:
        dispute = Dispute(
            order_id=twice.order, customer_id=twice.customers[0].id, category=DisputeCategory.SERVICE_QUALITY, subject="Bosses", description="They were left alive")
        db.add(dispute)
        await db.commit()

    async def solve(db):
        try:
            await operations_service.resolve_dispute(db, dispute.id, DisputeResolution.PARTIAL_REFUND, "We looked at it", 1)
        except ValueError as e:
            raise HTTPException(400, str(e))
        await raid_seats.decide_return(db, await db.get(Order, twice.order), 1, await db.get(User, twice.admin_id))

    twice.solve, twice.dispute = solve, dispute.id
    yield twice
    async with session_factory() as db:
        await db.execute(delete(Dispute).where(Dispute.id == dispute.id))
        await db.commit()


async def test_two_admins_who_solve_it_at_once_give_it_back_once(argued, session_factory):
    await argued.goes_on(argued.start, argued.follows, argued.report, argued.close, argued.follows)

    refused = await _second_waits(session_factory, argued.solve, argued.solve)

    assert (refused.status_code, refused.detail) == (400, "Dispute is already resolved or closed")
    async with session_factory() as db:
        order = await db.get(Order, argued.order)
        assert (order.total_gold, order.refund["amount"]) == (2, 3)  # of 5: 2 when it was closed, and 1 of the dispute


async def test_a_dispute_does_not_open_again_while_another_admin_solves_it(argued, session_factory):
    async def looks_at_it(db):
        try:
            await operations_service.update_dispute_status(db, argued.dispute, DisputeStatus.UNDER_REVIEW)
        except ValueError as e:
            raise HTTPException(409, str(e))

    refused = await _second_waits(session_factory, argued.solve, looks_at_it)

    assert (refused.status_code, refused.detail) == (409, "Dispute is already resolved or closed")


@pytest.mark.parametrize("closes_first", [True, False])
async def test_a_dispute_that_is_solved_while_an_admin_closes_the_run_is_in_it(closes_first, argued, session_factory):
    """Or the run is closed and it goes back on top of that, or the admin reads it before they close it."""
    await argued.goes_on(argued.start, argued.follows, argued.report)

    refused = await _second_waits(session_factory, *((argued.close, argued.solve) if closes_first else (argued.solve, argued.close)))

    if closes_first:
        assert refused is None
    else:
        assert (refused.status_code, refused.detail.partition(" meanwhile")[0]) == (409, f"Somebody has changed RUN-{argued.number}")
        await argued.goes_on()  # they read it again
        await argued.goes_on(argued.close)
    await argued.goes_on(argued.follows)
    async with session_factory() as db:
        order = await db.get(Order, argued.order)
        assert (order.status, order.total_gold, order.refund["amount"]) == ((OrderStatus.COMPLETED, 2, 3) if closes_first else (OrderStatus.COMPLETED, 4, 1))


async def test_a_dispute_counts_what_an_admin_writes_for_the_seat_at_that_moment(argued, session_factory):
    """They close the run with 4 of its 5 back, and nobody has given them yet: the dispute gives back the one that is left and no more."""
    await argued.goes_on(argued.start, argued.follows, argued.report)

    async def closes_with_more(db):
        await raid_night.close_run(
            db, argued.number, RunClose(version=argued.read, returns=[{"seat_id": argued.order, "gold": 4}]), await db.get(User, argued.admin_id))

    async def all_of_it(db):
        solved = await operations_service.resolve_dispute(db, argued.dispute, DisputeResolution.FULL_REFUND, "We looked at it")
        await raid_seats.decide_return(db, await db.get(Order, argued.order), solved.refund_amount, await db.get(User, argued.admin_id))

    assert await _second_waits(session_factory, closes_with_more, all_of_it) is None

    async with session_factory() as db:
        assert (await db.get(Dispute, argued.dispute)).refund_amount == 1
    await argued.goes_on(argued.follows)
    async with session_factory() as db:
        assert (await db.get(Order, argued.order)).refund["amount"] == 5


async def test_a_return_that_waits_for_its_customer_is_confirmed_once(argued, session_factory):
    await argued.goes_on(argued.start, argued.follows, argued.report, argued.close, argued.follows)
    async with session_factory() as db:
        order = await db.scalar(select(Order).where(Order.id == argued.order).with_for_update())
        sent_ = await refunds._send(db, order, refunds.SendRefund(amount=2), await db.get(User, argued.admin_id), "web", Response())

    async def confirms(db):
        order = await refunds._locked_order(db, Order.id == argued.order)
        await refunds._confirm(db, order, await db.get(User, argued.customers[0].id), sent_["code"], "web")

    async with session_factory() as one, session_factory() as other:
        answers = await asyncio.gather(confirms(one), confirms(other), return_exceptions=True)

    assert sorted(getattr(one, "status_code", 200) for one in answers) == [200, 409]
    async with session_factory() as db:
        order = await db.get(Order, argued.order)
        assert (order.gold_paid, order.refund["status"], await _returned(db, order)) == (3, "refunded", [2])
