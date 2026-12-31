"""Transactions, the page of the admins of the payments: five figures, every movement of gold and the refunds that wait.

Covers:
- The figures are the sum of the rows, with orders of every kind, a refund of each kind, a payout of each kind, an order that its advertiser
  collected and a raid run. Each row says who received it and what it is in words, and is found by both
- Whom a payout with a code paid is saved, and the migration says it of the ones of before
- The refunds that wait: of a cancelled order, of a part of a seat and of a dispute, each one with what whoever gives it needs. They add up to
  what the page says that goes back, and whoever only manages the payments reads them and sends them
- The ones that nobody can give yet say why: the advertiser of the order has the gold, or its run is not closed
- What is given goes out of the list, and nobody writes down the gold of their own order from it
- The notice of a refund, and the reminder of each day, open the list with that refund. What a dispute gave back of an order is told as the
  others, once, and is in the reminder until all of it is written down
- Only characters are in the list of the ones that received the most gold
"""

from __future__ import annotations

from collections import Counter
from datetime import timedelta

import pytest
from fastapi import BackgroundTasks
from sqlalchemy import delete, func, select, text, update

from app.middleware import rate_limit_payment_mutations
from app.models.advertiser_payment import AdvertiserPayment, AdvertiserPaymentStatus
from app.models.notification import Notification
from app.models.operations import Dispute
from app.models.order import Order, OrderStatus
from app.models.transaction import Transaction, TransactionType
from app.models.user import User, UserRole
from app.permissions import GOLD_OF_YOUR_OWN, MANAGE_ORDERS, MANAGE_PAYMENTS
from app.routers import transactions
from app.services import owed_gold
from app.wording import time_mark
from tests.test_advertiser_collects import account, book, booked, desk, places, us  # noqa: F401  fixtures
from tests.test_booster_payments import owes  # noqa: F401  a fixture
from tests.test_dispute_refunds import FULL, paid_with, part, solve  # noqa: F401  solve and paid_with are fixtures
from tests.test_friend_reward import bought, web  # noqa: F401  fixtures
from tests.test_payment_deadline import _migration_sql, _now
from tests.test_raid_boosters import accepts, ask, bea, booster, cruz, done, signs_up  # noqa: F401  fixtures
from tests.test_raid_night import (  # noqa: F401  most of them are fixtures
    _orders, ana, closes, crew, its_hour, night, reports, said_of, started,
)
from tests.test_raid_prices import new_raid, raid  # noqa: F401  fixtures
from tests.test_raid_returns import disputes  # noqa: F401  a fixture
from tests.test_raid_runs import form, schedule  # noqa: F401  fixtures
from tests.test_raid_seats import _order, at, buys, confirm, eva, leo, mia, reserved, seat_of, sent  # noqa: F401  most of them are fixtures
from tests.test_rates_and_rewards import saved  # noqa: F401  the tiers of a new database
from tests.test_team_invitations import _ok, _refusal, as_user, person, pushes  # noqa: F401  fixtures
from tests.test_who_hears import emails, heard, told  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

REFUNDS = "/admin/payments/transactions?refund="


@pytest.fixture
async def clerk(person) -> User:  # noqa: F811
    """An admin who only manages the payments: the page of an order is not for them."""
    return await person("Clerk", "admin", role=UserRole.ADMIN, admin_permissions=[MANAGE_PAYMENTS])


@pytest.fixture
def rows(as_user, clerk):  # noqa: F811
    """Every row of the list, page by page."""
    async def read(**asked) -> list[dict]:
        found, page = [], 1
        while True:
            answer = await _ok(as_user(clerk).get("/transactions", params={"page": page, "page_size": 100, **asked}))
            found += answer["transactions"]
            if len(found) >= answer["total"]:
                assert len(found) == answer["total"] == len({one["id"] for one in found})
                return found
            page += 1
    return read


@pytest.fixture
def waiting(as_user, clerk):  # noqa: F811
    async def read(who: User | None = None) -> list[dict]:
        return (await _ok(as_user(who or clerk).get("/admin/refunds")))["refunds"]
    return read


@pytest.fixture
def summary(as_user, clerk):  # noqa: F811
    async def read() -> dict:
        return await _ok(as_user(clerk).get("/transactions/stats/summary"))
    return read


@pytest.fixture
def cancelled(bought, customer_user):  # noqa: F811
    """An order that was paid and that nobody is going to do."""
    async def make(gold: int = 40_000, **values) -> Order:
        return await bought(customer_user, gold, **{"status": OrderStatus.CANCELLED, "booster_id": None, **values})
    return make


# ----------------------------------------------------------------------------------------- the figures and the rows


async def test_the_five_figures_are_the_sum_of_the_rows(  # noqa: F811
    desk, us, owes, bought, cancelled, solve, started, reports, closes, night, bea, eva, customer_user, as_user, web, admin_client, rows, summary,
    db_session,
):
    def a_minute_later() -> None:
        """Nobody does all of this in one minute."""
        rate_limit_payment_mutations._hits.clear()

    async def pays_a_booster(who: User, asked: dict) -> None:
        a_minute_later()
        opened = await _ok(admin_client.post("/booster-payments/initiate", json=asked))
        await _ok(admin_client.post(f"/booster-payments/{opened['id']}/mark-sent"))
        await _ok(as_user(who).post("/booster-payments/confirm", json={"payment_code": opened["payment_code"]}))

    async def gives_back(order: Order, gold: int) -> None:
        a_minute_later()
        sent_ = await _ok(admin_client.post(f"/orders/{order.id}/refund/send", json={"amount": gold}))
        whose = await db_session.get(User, order.customer_id)
        await _ok(as_user(whose).post(f"/orders/{order.id}/refund/confirm", json={"code": sent_["code"]}))

    async def writes(order: Order, kind: str, gold: int, **more) -> None:
        await _ok(admin_client.post("/transactions", json={
            "order_id": str(order.id), "type": kind, "gold_amount": gold, "character_received": "Friendly", "realm_received": "Silvermoon",
            "arrived_before": 0 if kind == "payout" else order.gold_paid, **more}))

    # Orders of every status, one that its advertiser collects, and what he pays back of it
    for status in OrderStatus:
        order = await bought(customer_user, 50_000, status=status, gold_paid=0 if status == OrderStatus.PENDING else 50_000)
        db_session.add(Transaction(
            order_id=order.id, type=TransactionType.PAYMENT, gold_amount=order.gold_paid or 1, character_received="Vault", realm_received="Draenor"))
    await db_session.commit()
    # An admin who confirms what the customer says that they sent does not write the character that has it
    said = await bought(customer_user, 30_000, status=OrderStatus.PENDING, gold_paid=0, booster_id=None, payment_submitted_at=_now())
    await _ok(admin_client.post(f"/admin/orders/{said.id}/confirm-payment", json={"without_code": True, "left": 30_000}))
    await desk.open()
    await _ok(desk.paid())
    await desk.hand(80_000)
    await desk.pays_back(5_000)
    # A payout of each kind: with a code, by hand of an order that names nobody, and of an advertiser
    await pays_a_booster(us.boris, await owes(us.boris, 10_000))
    old = await bought(customer_user, 100_000, booster_id=None, status=OrderStatus.COMPLETED)
    await writes(old, "payout", 65_000, booster_discord_id=us.boris.discord_id)
    paid = await desk.another(50_000)
    opened = await _ok(desk.pay(10_000, paid))
    await _ok(admin_client.post(f"/advertiser-payments/{opened['id']}/mark-sent"))
    await _ok(as_user(us.bruno).post("/advertiser-payments/confirm", json={"payment_code": opened["payment_code"]}))
    # A refund of each kind: of a cancelled order, of a dispute and of a part of a seat
    await gives_back(await cancelled(), 40_000)
    disputed = await bought(customer_user, 60_000, status=OrderStatus.COMPLETED)
    assert (await solve(disputed, part(20_000))).status_code == 200
    await writes(disputed, "refund", 20_000)
    # And a run, with its boosters paid
    await started()
    await reports(item="not_given")
    assert (await closes()).status_code == 200
    first, _ = await _orders(db_session, night)
    await gives_back(first, 200_000)
    line = next(one for one in (await _ok(admin_client.get("/booster-payments/queue")))["queue"] if one["booster_id"] == str(bea.id))
    await pays_a_booster(bea, {
        "booster_id": str(bea.id), "amount": line["total_unpaid_gold"], "order_ids": line["unpaid_orders"][0]["order_ids"]})

    # The ones that he has not confirmed moved no gold yet, or never did
    db_session.add_all([AdvertiserPayment(advertiser_id=us.bruno.id, admin_id=us.admin.id, amount=7_000, status=one.value)
                        for one in AdvertiserPaymentStatus if one != AdvertiserPaymentStatus.CONFIRMED])
    await db_session.commit()

    listed, says = await rows(), await summary()

    gold = Counter()
    for one in listed:
        gold[one["type"]] += one["gold_amount"]
    assert set(gold) == {"payment", "refund", "payout", "advertiser_payout", "commission_kept", "paid_back"}
    advertisers = gold["advertiser_payout"] + gold["commission_kept"] + gold["paid_back"]
    assert says == {
        "total_payments_received": gold["payment"], "total_refunds": gold["refund"], "total_payouts": gold["payout"],
        "total_advertiser_payouts": advertisers, "net_gold": gold["payment"] - gold["refund"] - gold["payout"] - advertisers,
        "pending_refunds": says["pending_refunds"], "top_receiving_characters": says["top_receiving_characters"],
    }
    assert (gold["commission_kept"], gold["paid_back"], gold["advertiser_payout"]) == (20_000, -5_000, 10_000)
    # Nothing that is saved is out of the list
    saved = dict((await db_session.execute(select(Transaction.type, func.sum(Transaction.gold_amount)).group_by(Transaction.type))).all())
    assert {kind.value: total for kind, total in saved.items()} == {kind: gold[kind] for kind in ("payment", "refund", "payout")}
    # Who has it now, and what it is. Never "Booster Payout-N/A"
    assert Counter((one["type_name"], one["received_by"]) for one in listed if one["type"] not in ("payment", "refund")) == {
        ("Booster Payout", "Boris"): 2, ("Booster Payout", "Bea"): 2, ("Advertiser Payout", "Bruno"): 1, ("Commission Kept", "Bruno"): 1,
        ("Paid Back", "The platform, from Bruno"): 1,
    }
    # Who confirmed it is the same one by its name and by its id
    assert {(one["type"], one["confirmed_by"], one["confirmed_by_discord_username"]) for one in listed if one["type"] in (
        "advertiser_payout", "commission_kept", "paid_back")} == {
        ("advertiser_payout", str(us.bruno.id), "Bruno"), *((kind, str(us.admin.id), us.admin.discord_username) for kind in ("commission_kept", "paid_back"))}
    assert {(one["type_name"], one["received_by"], one["received_with"]) for one in listed if one["type"] == "refund"} == {
        ("Refund", "TestCustomer", "Friendly-Silvermoon"), ("Refund", eva.discord_username, f"{first.character_name}-{first.character_realm}")}
    assert {one["received_with"] for one in listed if one["type"] == "payout"} == {None, "Friendly-Silvermoon"}
    # What he kept reached nobody else
    assert {one["received_by"] for one in listed if one["type"] == "payment"} >= {"Vault-Draenor", "Bruno", "The platform"}
    assert not [one for one in listed if "N/A" in one["received_by"]]


@pytest.mark.parametrize("looked_for, finds", [
    ("bruno", {"Advertiser Payout", "Commission Kept", "Payment"}), ("booster payout", {"Booster Payout"}), ("COMMISSION KEPT", {"Commission Kept"}),
    ("boris", {"Booster Payout"}), ("Refund", {"Refund"}),
])
async def test_a_row_is_found_by_who_received_it_and_by_what_it_is(  # noqa: F811
    looked_for, finds, desk, us, customer_user, bought, admin_client, as_user, rows, db_session,
):
    await desk.open()
    await _ok(desk.paid())
    await desk.hand(80_000)
    await desk.complete()
    (await db_session.scalar(select(Transaction).where(Transaction.type == TransactionType.PAYOUT, Transaction.order_id == desk.order.id))).booster_id = us.boris.id
    other = await desk.another(50_000)
    opened = await _ok(desk.pay(10_000, other))
    await _ok(admin_client.post(f"/advertiser-payments/{opened['id']}/mark-sent"))
    await _ok(as_user(us.bruno).post("/advertiser-payments/confirm", json={"payment_code": opened["payment_code"]}))
    db_session.add(Transaction(order_id=other.id, type=TransactionType.REFUND, gold_amount=5, character_received="Alt", realm_received="Draenor"))
    await db_session.commit()

    assert {one["type_name"] for one in await rows(search=looked_for)} == finds
    kinds = {one["type"] for one in await rows(search=looked_for)}
    for kind in kinds:
        assert {one["type"] for one in await rows(type=kind)} == {kind}


async def test_the_payouts_of_the_advertisers_are_in_the_order_of_the_list(desk, us, admin_client, as_user, rows):  # noqa: F811
    """Mixed with the others, by the day, the gold and the kind, also over the pages."""
    await desk.open()
    await _ok(desk.paid())
    await desk.hand(80_000)
    await desk.pays_back(5_000)

    for sort, by in (("created_at", "created_at"), ("gold_amount", "gold_amount"), ("type", "type_name")):
        up, down = await rows(sort=sort, page_size=2), await rows(sort=sort, direction="desc", page_size=2)
        assert [one["id"] for one in down] == [one["id"] for one in reversed(up)]
        assert [one[by] for one in up] == sorted(one[by] for one in up)
    newest = await rows()
    assert (newest[0]["type_name"], newest[0]["order_number"], newest[0]["gold_amount"]) == ("Paid Back", desk.order.order_number, -5_000)


async def test_a_payout_with_a_code_says_whom_it_paid_and_so_do_the_ones_of_before(owes, us, admin_client, bot_client, as_user, rows, db_session):  # noqa: F811
    """The ledger only said "Booster Payout-N/A", also of a team, where the order does not say it."""
    asked = await owes(us.boris, 10_000)
    opened = await _ok(admin_client.post("/booster-payments/initiate", json=asked))
    await _ok(admin_client.post(f"/booster-payments/{opened['id']}/mark-sent"))
    await _ok(as_user(us.boris).post("/booster-payments/confirm", json={"payment_code": opened["payment_code"]}))
    paid = Transaction.order_id == asked["order_ids"][0]
    assert await db_session.scalar(select(Transaction.booster_id).where(paid)) == us.boris.id
    row, = await rows(order_id=asked["order_ids"][0])
    assert (row["received_by"], row["received_with"], row["confirmed_by_discord_username"]) == ("Boris", None, "Boris")
    number = await db_session.scalar(select(Order.order_number).where(Order.id == asked["order_ids"][0]))
    discord, = (await _ok(bot_client.get(f"/bot/transactions/{number}")))["transactions"]
    assert discord["booster_discord_username"] == "Boris"

    await db_session.execute(update(Transaction).where(paid).values(booster_id=None))
    by_hand = Transaction(order_id=asked["order_ids"][0], type=TransactionType.PAYOUT, gold_amount=5, character_received="Alt", realm_received="Draenor", notes="Friday")
    db_session.add(by_hand)
    await db_session.commit()
    await db_session.execute(text(_migration_sql("086_whom_each_payout_paid", "UPGRADE")))
    said = dict((await db_session.execute(select(Transaction.gold_amount, Transaction.booster_id).where(paid))).all())
    assert said == {10_000: us.boris.id, 5: None}  # nobody guesses it of one that was written by hand


async def test_only_characters_are_in_the_ones_that_received_the_most(bought, customer_user, test_service, admin_client, summary, db_session):  # noqa: F811
    """An admin who confirms a payment, or creates an order that was paid, writes no character: it was one called "Admin confirmation-N/A"."""
    waits, order = [await bought(customer_user, 90_000, status=OrderStatus.PENDING, gold_paid=0, booster_id=None, payment_submitted_at=_now()) for _ in range(2)]
    await _ok(admin_client.post(f"/admin/orders/{waits.id}/confirm-payment", json={"without_code": True, "left": 90_000}))
    await _ok(admin_client.post("/admin/orders", json={
        "service_id": str(test_service.id), "total_gold": 70_000, "customer_discord_id": customer_user.discord_id, "character_name": "Thrall",
        "character_realm": "Draenor", "faction": "horde", "region": "eu"}))
    db_session.add_all([
        Transaction(order_id=order.id, type=TransactionType.PAYMENT, gold_amount=gold, character_received=who, realm_received="Draenor", notes=notes)
        for who, gold, notes in (("Vault", 20_000, None), ("Vault", 10_000, "On Friday"), ("Bankalt", 5_000, None))])
    await db_session.commit()

    says = await summary()

    assert says["top_receiving_characters"] == [
        {"character": "Vault", "realm": "Draenor", "total_gold": 30_000, "transaction_count": 2},
        {"character": "Bankalt", "realm": "Draenor", "total_gold": 5_000, "transaction_count": 1},
    ]
    assert says["total_payments_received"] == 195_000  # their gold is still in the figures


async def test_a_row_that_is_undone_while_the_list_is_read_is_left_out(bought, customer_user, clerk, db_session):  # noqa: F811
    """An admin says that an order was a mistake, and its rows go. Whoever reads the page at that moment gets the others."""
    order = await bought(customer_user, 50_000)
    stays, goes = (Transaction(order_id=order.id, type=TransactionType.PAYMENT, gold_amount=gold, character_received="Vault", realm_received="Draenor")
                   for gold in (20_000, 30_000))
    db_session.add_all([stays, goes])
    await db_session.commit()
    read = (await db_session.execute(select(*transactions._ROW).where(transactions._ROW.order_id == order.id))).all()
    await db_session.execute(delete(Transaction).where(Transaction.id == goes.id))

    assert len(read) == 2 and [one.id for one in await transactions._shown(db_session, clerk, read)] == [stays.id]


# ----------------------------------------------------------------------------------------- the refunds that wait


async def test_whoever_only_manages_the_payments_gives_back_each_kind_from_the_list(  # noqa: F811
    cancelled, bought, solve, started, reports, closes, night, eva, customer_user, clerk, as_user, waiting, summary, db_session,
):
    gone, disputed = await cancelled(), await bought(customer_user, 60_000, status=OrderStatus.COMPLETED)
    assert (await solve(disputed, part(20_000))).status_code == 200
    await started()
    await reports(item="not_given")
    assert (await closes()).status_code == 200
    seat, _ = await _orders(db_session, night)
    assert _refusal(await as_user(clerk).get(f"/orders/{gone.id}"))[0] == 403  # its page is still not for them

    listed = {one["order_number"]: one for one in await waiting()}

    assert {number: (one["gold"], one["how"], one["customer"]) for number, one in listed.items()} == {
        gone.order_number: (40_000, "receipt", "TestCustomer"), disputed.order_number: (20_000, "by_hand", "TestCustomer"),
        seat.order_number: (200_000, "receipt", "Eva"),
    }
    assert (await summary())["pending_refunds"] == 260_000
    one = listed[gone.order_number]
    assert {name: one[name] for name in ("id", "status", "character_name", "character_realm", "region", "faction", "service_name", "customer_id")} == {
        "id": str(gone.id), "status": "cancelled", "character_name": "Friendly", "character_realm": "Silvermoon", "region": "eu", "faction": "horde",
        "service_name": "Mythic+ 10 Carry", "customer_id": str(customer_user.id)}
    assert (one["refund"]["status"], one["refund"]["amount"], one["gold_to_give"]) == ("pending", 40_000, 0)
    assert (listed[disputed.order_number]["refund"], listed[disputed.order_number]["gold_to_give"]) == (None, 20_000)
    assert (listed[seat.order_number]["seat"]["run_name"], listed[seat.order_number]["seat"]["return_why"]) == (night["name"], "The item did not drop")

    sent_ = await _ok(as_user(clerk).post(f"/orders/{gone.id}/refund/send", json={"amount": 40_000}))
    assert {one["order_number"]: one["refund"] and one["refund"]["status"] for one in await waiting()}[gone.order_number] == "awaiting_confirmation"
    await _ok(as_user(customer_user).post(f"/orders/{gone.id}/refund/confirm", json={"code": sent_["code"]}))
    for gold, left in ((5_000, 15_000), (15_000, None)):
        await _ok(as_user(clerk).post("/transactions", json={
            "order_id": str(disputed.id), "type": "refund", "gold_amount": gold, "character_received": "Friendly", "realm_received": "Silvermoon",
            "arrived_before": disputed.gold_paid}))
        assert {one["order_number"]: one["gold"] for one in await waiting()} == {
            seat.order_number: 200_000, **({disputed.order_number: left} if left else {})}


async def test_the_gold_of_an_order_that_goes_on_is_in_it_too(bought, solve, customer_user, waiting):  # noqa: F811
    """A dispute can give back a part of it while somebody does it."""
    order = await bought(customer_user, 60_000)
    assert (await solve(order, part(10_000))).status_code == 200

    one, = await waiting()

    assert (one["order_number"], one["gold"], one["how"], one["status"]) == (order.order_number, 10_000, "by_hand", "in_progress")


async def test_what_nobody_can_give_yet_says_why(desk, us, started, night, disputes, leo, waiting, summary, db_session):  # noqa: F811
    """Its advertiser has a part of the gold, or its run is not closed. It is of the customers all the same, so it is in the sum."""
    await desk.open()
    await _ok(desk.paid())
    await desk.hand(50_000)
    await desk.cancel()
    await started()
    seat = (await _orders(db_session, night))[1]
    assert (await disputes(leo, seat, "partial_refund", 150_000)).status_code == 200

    listed = {one["order_number"]: (one["gold"], one["how"], one["advertiser"], one["seat"] and one["seat"]["run_name"]) for one in await waiting()}

    assert listed == {
        desk.order.order_number: (50_000, "advertiser", "Bruno", None), seat.order_number: (150_000, "after_run", None, night["name"])}
    assert (await summary())["pending_refunds"] == 200_000

    await desk.hand(50_000)  # all of it is here. Advertiser Payouts gives it back, with what he had kept
    one = next(one for one in await waiting() if one["order_number"] == desk.order.order_number)
    assert (one["gold"], one["how"]) == (100_000, "advertiser")


async def test_who_has_waited_most_is_the_first_also_once_it_is_sent(cancelled, admin_client, waiting):  # noqa: F811
    """Its code is only shown once, so its row does not go anywhere at that moment."""
    first, second, third = [await cancelled(created_at=_now() - timedelta(days=days)) for days in (9, 5, 2)]
    await _ok(admin_client.post(f"/orders/{first.id}/refund/send", json={"amount": 40_000}))

    listed = await waiting()

    assert [one["order_number"] for one in listed] == [first.order_number, second.order_number, third.order_number]
    assert listed[0]["since"] == first.created_at.isoformat() and listed[0]["refund"]["status"] == "awaiting_confirmation"


async def test_nobody_gives_the_gold_of_their_own_order_from_the_list(cancelled, bought, solve, clerk, as_user, waiting):  # noqa: F811
    own, disputed = await cancelled(customer_id=clerk.id), await bought(clerk, 60_000, status=OrderStatus.COMPLETED)
    assert (await solve(disputed, part(20_000))).status_code == 200

    assert {one["customer_id"] for one in await waiting()} == {str(clerk.id)}  # the page says that another admin does it

    sends = await as_user(clerk).post(f"/orders/{own.id}/refund/send", json={"amount": 40_000})
    writes = await as_user(clerk).post("/transactions", json={
        "order_id": str(disputed.id), "type": "refund", "gold_amount": 20_000, "character_received": "Friendly", "realm_received": "Silvermoon"})
    assert _refusal(sends) == _refusal(writes) == (403, GOLD_OF_YOUR_OWN)


async def test_what_a_dispute_gave_back_is_written_down_from_the_list_in_parts(bought, solve, customer_user, clerk, as_user, waiting):  # noqa: F811
    """Whoever only manages the payments has nothing else to say how much they saw with: the page of the order is not for them."""
    disputed = await bought(customer_user, 60_000, status=OrderStatus.COMPLETED)
    assert (await solve(disputed, part(20_000))).status_code == 200

    for part_of_it, saw in ((15_000, 60_000), (5_000, 45_000)):
        row = (await waiting())[0]
        assert (row["how"], row["gold_paid"]) == ("by_hand", saw)
        await _ok(as_user(clerk).post("/transactions", json={
            "order_id": row["id"], "type": "refund", "gold_amount": part_of_it, "character_received": "Friendly", "realm_received": "Silvermoon",
            "arrived_before": row["gold_paid"]}))

    assert await waiting() == []


async def test_the_list_is_for_who_manages_the_payments(person, as_user, customer_client):  # noqa: F811
    other = await person("Planner", "admin", role=UserRole.ADMIN, admin_permissions=[MANAGE_ORDERS])

    assert (await as_user(other).get("/admin/refunds")).status_code == (await customer_client.get("/admin/refunds")).status_code == 403


# ------------------------------------------------------------------------------------------ what opens the list


async def test_the_notice_of_a_refund_opens_it_in_the_list(started, reports, closes, night, disputes, leo, clerk, told, db_session):  # noqa: F811
    """It opened the page of the order, which is not for whoever only manages the payments."""
    await started()
    await reports(killed=6, item="not_given")
    assert (await closes()).status_code == 200
    title = "Gold to Give Back"

    async def last() -> tuple[str, str]:
        return (await db_session.execute(select(Notification.url, Notification.message).where(
            Notification.user_id == clerk.id, Notification.title == title).order_by(Notification.created_at.desc()).limit(1))).one()

    url, message = await last()
    assert url == REFUNDS + night["name"] and message.endswith(  # two of its seats
        "Give each one back with its code: in Transactions on the website, or /admin refund and its number in Discord.")

    seat = (await _orders(db_session, night))[1]
    assert (await disputes(leo, seat, "partial_refund", 50_000)).status_code == 200
    url, message = await last()
    assert url == REFUNDS + seat.order_number
    assert message.endswith(f"Give it back with its code: in Transactions on the website, or /admin refund {seat.order_number} in Discord.")
    assert {one["url"] for one in told.of("admin-notice") if one["title"] == title} == {REFUNDS + night["name"], REFUNDS + seat.order_number}


async def test_the_reminder_of_each_day_opens_it_too(cancelled, desk, us, bought, solve, customer_user, db_session):  # noqa: F811
    """The ones that nobody has sent, as before. An order that its advertiser collected is given back in Advertiser Payouts."""
    late = _now() + timedelta(hours=25)
    order = await cancelled()
    await desk.open()
    await _ok(desk.paid())
    await desk.hand(80_000)
    await desk.cancel()

    waits = await owed_gold._customers(db_session, late)

    assert {(one.gold, one.of, one.page, one.how) for one in waits} == {
        (40_000, f"as the refund of {order.order_number}", REFUNDS + order.order_number, f"/admin refund {order.order_number}"),
        (100_000, f"as the refund of {desk.order.order_number}", "/admin/payments/advertiser#gold-with-advertisers",
         f"/admin refund {desk.order.order_number}"),
    }
    assert await owed_gold._customers(db_session, _now() - timedelta(hours=1)) == []


@pytest.fixture
def hears_of_gold(clerk, told, db_session):  # noqa: F811
    """The notices of gold that goes back, the oldest first: what the bell of the clerk has, which is the same as their channel in Discord."""
    async def read() -> list[str]:
        title = "Gold to Give Back"
        bell = (await db_session.execute(select(Notification.message, Notification.url).where(
            Notification.user_id == clerk.id, Notification.title == title).order_by(Notification.created_at))).all()
        channel = [one for one in told.of("admin-notice") if one["title"] == title]
        assert [(one["message"], one["url"]) for one in channel] == [tuple(one) for one in bell]
        assert all(one["call_admins"] for one in channel)
        assert [url for _, url in bell] == [REFUNDS + message.partition("customer: ")[2].partition(" ")[0] for message, _ in bell]
        return [message for message, _ in bell]
    return read


def _goes_back(order: Order, gold: int, whose: str = "Leo") -> str:
    return (
        f"{gold:,}g that a dispute gave back is still to be given to its customer: {order.order_number} ({whose}) {gold:,}g. Give it in the game, "
        "and write it down in Transactions on the website."
    )


@pytest.mark.parametrize("status", [OrderStatus.CONFIRMED, OrderStatus.IN_PROGRESS, OrderStatus.COMPLETED], ids=lambda one: one.value)
@pytest.mark.parametrize("answer, gold", [(FULL, 60_000), (part(5_000), 5_000), (part(70_000, "redo_service"), 60_000)], ids=[
    "all of it", "a part", "gold and balance"])
async def test_who_pays_hears_the_gold_that_a_dispute_gave_back(answer, gold, status, paid_with, solve, hears_of_gold, waiting):  # noqa: F811
    """Nobody did: it was in the list, and somebody had to look at it."""
    _, order = await paid_with(status=status)

    assert (await solve(order, answer)).status_code == 200

    assert await hears_of_gold() == [_goes_back(order, gold)]
    assert [(one["order_number"], one["gold"]) for one in await waiting()] == [(order.order_number, gold)]  # what it opens


@pytest.mark.parametrize("way", ["Cancel", "/admin cancel"])
async def test_who_pays_hears_the_gold_of_an_order_that_is_cancelled(  # noqa: F811
    way, bought, customer_user, admin_client, bot_client, hears_of_gold, waiting,
):
    """Only the reminder of the next day said it. Once, however it is cancelled, and it opens its refund."""
    order = await bought(customer_user, 60_000, status=OrderStatus.CONFIRMED, booster_id=None)
    number = order.order_number

    if way == "Cancel":
        await _ok(admin_client.patch(f"/orders/{order.id}", json={"status": "cancelled"}))
    else:
        await _ok(bot_client.patch(f"/bot/orders/{number}", json={"status": "cancelled"}))

    assert await hears_of_gold() == [
        f"60,000g of an order that is cancelled goes back to its customer: {number} (TestCustomer) 60,000g. Give it back with its code: in "
        f"Transactions on the website, or /admin refund {number} in Discord."]
    assert [(one["order_number"], one["gold"], one["how"]) for one in await waiting()] == [(number, 60_000, "receipt")]


@pytest.mark.parametrize("gold, more", [(60_000, False), (5_000, True)], ids=["all of it", "a part"])
async def test_gold_that_a_dispute_gave_back_is_not_told_again_when_the_order_is_cancelled(  # noqa: F811
    gold, more, paid_with, solve, admin_client, hears_of_gold,
):
    """Only if more of it goes back with that."""
    _, order = await paid_with(status=OrderStatus.IN_PROGRESS)
    assert (await solve(order, part(gold))).status_code == 200

    await _ok(admin_client.patch(f"/orders/{order.id}", json={"status": "cancelled"}))

    first, *then = await hears_of_gold()
    assert first == _goes_back(order, gold)
    assert [message.partition(" goes back")[0] for message in then] == (["60,000g of an order that is cancelled"] if more else [])


async def test_gold_that_nobody_has_to_give_is_not_told(paid_with, solve, hears_of_gold, admin_client, waiting, db_session):  # noqa: F811
    """An order that only the balance paid, one without a refund, gold that was given before the dispute was solved, and an order that is cancelled:
    its gold goes back with that, and not with the dispute."""
    async def given_before() -> None:
        leo, order = await paid_with(status=OrderStatus.IN_PROGRESS)
        dispute = Dispute(order_id=order.id, customer_id=leo.id, category="other", subject="Late", description="Nobody has come")
        db_session.add(dispute)
        await db_session.commit()
        await _ok(admin_client.post("/transactions", json={
            "order_id": str(order.id), "type": "refund", "gold_amount": 60_000, "character_received": "Friendly", "realm_received": "Silvermoon",
            "arrived_before": 60_000}))
        await _ok(admin_client.post(f"/operations/disputes/{dispute.id}/resolve", json={"resolution_notes": "They have it already", **FULL}))

    assert (await solve((await paid_with(gold=0))[1], FULL)).status_code == 200
    assert (await solve((await paid_with())[1], {"resolution_type": "no_action"})).status_code == 200
    await given_before()
    assert await waiting() == []
    assert (await solve((await paid_with(status=OrderStatus.CANCELLED))[1], FULL)).status_code == 200

    assert await hears_of_gold() == []


async def test_a_second_dispute_is_told_only_if_it_gives_more_gold(paid_with, solve, hears_of_gold, waiting, admin_client):  # noqa: F811
    """With all that waits then, which is what an admin gives and writes down."""
    _, order = await paid_with()
    for gold in (20_000, 15_000):
        assert (await solve(order, part(gold))).status_code == 200
    first, second = _goes_back(order, 20_000), _goes_back(order, 35_000)
    assert await hears_of_gold() == [first, second]

    await _ok(admin_client.post("/transactions", json={
        "order_id": str(order.id), "type": "refund", "gold_amount": 35_000, "character_received": "Friendly", "realm_received": "Silvermoon",
        "arrived_before": 60_000}))
    assert (await solve(order, part(25_000))).status_code == 200  # the rest of the gold
    third = _goes_back(order, 25_000)
    assert await hears_of_gold() == [first, second, third]
    assert (await solve(order, part(10_000))).status_code == 200  # there is only balance left

    assert await hears_of_gold() == [first, second, third]
    assert [one["gold"] for one in await waiting()] == [25_000]


async def test_the_reminder_counts_what_a_dispute_gave_back_until_it_is_written_down(  # noqa: F811
    cancelled, paid_with, solve, admin_client, clerk, told, started, night, disputes, leo, db_session,
):
    _, order = await paid_with()
    assert (await solve(order, part(20_000))).status_code == 200
    gone = await cancelled(created_at=_now() - timedelta(days=3))
    await started()
    assert (await disputes(leo, (await _orders(db_session, night))[1], "partial_refund", 50_000)).status_code == 200  # it waits for its run
    decided = await db_session.scalar(select(Dispute.resolved_at).where(Dispute.order_id == order.id))

    async def reads(days: int) -> tuple[str, list[str]]:
        """The notice of that day: whom it counts, and its lines about an order that a dispute gave gold back of."""
        told.clear()
        tasks = BackgroundTasks()
        await owed_gold.remind_owed(db_session, tasks, (_now() + timedelta(days=days)).replace(hour=12))
        await tasks()
        note, = told.of("admin-notice")
        said = await db_session.scalar(select(Notification.message).where(
            Notification.user_id == clerk.id, Notification.title == note["title"]).order_by(Notification.created_at.desc()).limit(1))
        assert said == note["message"]
        first, *lines = said.splitlines()
        return first, [line for line in lines if order.order_number in line]

    line = "Leo · {gold}g as the refund of {number} · since {since} · give it in the game and write it down in Transactions"
    first, lines = await reads(2)
    assert first == "2 people have waited for their gold for more than 24 hours: 60,000g in all."
    assert lines == [line.format(gold="20,000", number=order.order_number, since=time_mark(decided))]

    for day, gold, says, left in ((3, 5_000, "2 people have waited for their gold for more than 24 hours: 55,000g in all.", "15,000"),
                                  (4, 15_000, "1 person has waited for their gold for more than 24 hours: 40,000g in all.", None)):
        await _ok(admin_client.post("/transactions", json={
            "order_id": str(order.id), "type": "refund", "gold_amount": gold, "character_received": "Friendly", "realm_received": "Silvermoon",
            "arrived_before": order.gold_paid}))
        assert await reads(day) == (says, [line.format(gold=left, number=order.order_number, since=time_mark(decided))] if left else [])
    assert gone.order_number in told.of("admin-notice")[0]["message"]


async def test_the_reminder_of_only_that_gold_opens_it(paid_with, solve, db_session, told):  # noqa: F811
    _, order = await paid_with()
    assert (await solve(order, part(20_000))).status_code == 200
    tasks = BackgroundTasks()

    await owed_gold.remind_owed(db_session, tasks, (_now() + timedelta(days=2)).replace(hour=12))
    await tasks()

    assert [one["url"] for one in told.of("admin-notice") if one["title"] == "Payouts Are Waiting"] == [REFUNDS + order.order_number]


async def test_that_gold_waits_since_the_oldest_dispute_that_nobody_has_given(paid_with, solve, waiting, admin_client, db_session):  # noqa: F811
    """It was since the last dispute of the order, so the next one took what waited already out of the reminder for a day, also if it gave back
    only balance."""
    _, order = await paid_with()
    decided = [_now() - timedelta(days=days) for days in (5, 3, 0)]
    for gold, at in zip((20_000, 40_000, 10_000), decided):  # the last one is balance: all the gold went back before
        await _ok(solve(order, part(gold)))
        dispute = await db_session.scalar(select(Dispute.id).where(Dispute.order_id == order.id).order_by(Dispute.created_at.desc()).limit(1))
        await db_session.execute(update(Dispute).where(Dispute.id == dispute).values(created_at=at - timedelta(hours=1), resolved_at=at))
        await db_session.commit()

    async def waits() -> list[tuple]:
        late = [(one.gold, one.since) for one in await owed_gold._customers(db_session, _now() - owed_gold.LATE)]
        assert [(one["gold"], one["since"]) for one in await waiting()] == [(gold, since.isoformat()) for gold, since in late]  # as in the list
        return late

    assert await waits() == [(60_000, decided[0])]
    for given, left in ((5_000, [(55_000, decided[0])]), (15_000, [(40_000, decided[1])]), (10_000, [(30_000, decided[1])]), (30_000, [])):
        await _ok(admin_client.post("/transactions", json={
            "order_id": str(order.id), "type": "refund", "gold_amount": given, "character_received": "Friendly", "realm_received": "Silvermoon",
            "arrived_before": order.gold_paid}))
        assert await waits() == left


async def test_what_a_dispute_gave_back_of_an_order_that_its_advertiser_collected_opens_the_list_too(desk, solve, hears_of_gold, db_session):  # noqa: F811
    """They handed it over, so an admin has it. Advertiser Payouts has the refund of a collected order only if it is cancelled."""
    await desk.open()
    await _ok(desk.paid())
    await desk.hand(80_000)

    assert (await solve(desk.order, part(30_000))).status_code == 200

    assert await hears_of_gold() == [_goes_back(desk.order, 30_000, "Ana")]
    one, = await owed_gold._customers(db_session, _now() + timedelta(hours=1))
    assert (one.gold, one.page) == (30_000, REFUNDS + desk.order.order_number)
    assert str(one).endswith(" · give it in the game and write it down in Transactions")
