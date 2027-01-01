"""An advertiser collects the gold of their customer and hands it over to an admin, less their commission.

Covers:
- Only an advertiser whom an admin allowed collects, for a region and a faction, and only in the orders that they book. Without
  that, no order shows a character of an advertiser
- The order starts when an admin has the gold. What was kept is the commission, and it is paid once
- Every example of docs/superpowers/specs/2026-12-29-cobro-del-anunciante-design.md, with its sums
- What each one can say of the gold, and when: the customer, the advertiser and an admin. And every door that is shut meanwhile
- Whoever may not collect any more has no order that waits for its payment
- Who reads what: the customer never reads the commission, and the boosters nothing of it
- The migration goes back only when no advertiser has the gold of a customer

What happens at the same moment is in test_collects_at_once.py, and who hears what in test_collects_notices.py.
"""

from __future__ import annotations

import ast
import json
import re
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError

from app import main
from app.config import get_settings
from app.models.advertiser_payment import AdvertiserPayment
from app.models.audit import AuditAction, AuditLog
from app.models.gold_receiver import GoldReceiver
from app.models.marketing import AdvertiserTier
from app.models.order import Faction, Order, OrderStatus, Region
from app.models.transaction import PaymentMethod, Transaction, TransactionType
from app.models.user import User, UserRole
from app.permissions import GOLD_OF_YOUR_OWN, MANAGE_PAYMENTS
from app.services import owed_gold
from app.services.collected_orders import KEPT, NOT_HANDED_OVER
from app.services.commission_service import waiting_commissions
from app.services.order_service import platform_earnings
from app.wording import time_mark
from tests.test_roll_expiry import _new_order, _now
from tests.test_team_invitations import _ok, _refusal, as_user, person  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

LIST = "/admin/gold-receivers"
SIDES = ("web", "discord")
VAULT = {"region": "eu", "faction": "horde", "character_name": "Goldvault", "character_realm": "Draenor"}
BANK = {"region": "eu", "faction": "horde", "character_name": "Brunobank", "character_realm": "Ragnaros"}
PAYING = {"character_received": "Goldvault", "realm_received": "Draenor"}
CHARACTER = {"character_name": "Anabel", "character_realm": "Draenor", "region": "eu", "faction": "horde"}


@pytest.fixture
def account(person):  # noqa: F811
    async def add(name: str, *roles: str, **values) -> User:
        return await person(name, *roles, **{"discord_id": f"9{uuid.uuid4().int % 10**17:017d}", **values})
    return add


@pytest.fixture
async def us(account, admin_user):
    """Ana buys, Bruno is her advertiser, with 20%, and Boris a booster. Goldie and the admin of the tests receive gold."""
    return SimpleNamespace(
        ana=await account("Ana", "customer", role=UserRole.CUSTOMER),
        bruno=await account("Bruno", "advertiser", role=UserRole.ADVERTISER, advertiser_tier=AdvertiserTier.SILVER),
        boris=await account("Boris"), admin=admin_user,
        goldie=await account("Goldie", "admin", role=UserRole.ADMIN, admin_permissions=[MANAGE_PAYMENTS]),
    )


def _receiver(where: dict, whose: User | None = None, **values) -> GoldReceiver:
    return GoldReceiver(**{
        **where, "region": Region(where["region"]), "faction": Faction(where["faction"]), "advertiser_id": whose and whose.id, **values,
    })


@pytest.fixture
async def places(db_session, us):
    """The character of the platform and the one of Bruno, in EU Horde."""
    vault, bank = _receiver(VAULT), _receiver(BANK, us.bruno)
    db_session.add_all([vault, bank])
    await db_session.commit()
    return SimpleNamespace(vault=vault, bank=bank)


@pytest.fixture
def book(as_user, bot_client, us, test_service):  # noqa: F811
    """Bruno, or somebody else, books an order for Ana."""
    def send(side: str = "web", who: User | None = None, **more):
        who = who or us.bruno
        if side == "web":
            return as_user(who).post("/advertiser/orders", json={
                **CHARACTER, "customer_discord_id": us.ana.discord_id, "service_id": str(test_service.id), "total_gold": 100_000,
                "advertiser_collects": True, **more,
            })
        return bot_client.post("/bot/orders", json={
            **CHARACTER, "discord_id": us.ana.discord_id, "discord_username": "Ana", "total_gold": 100_000,
            "service_name": "[ADVERTISER] A key", "advertiser_discord_id": who.discord_id, "advertiser_collects": True,
            "is_advertiser": "advertiser" in who.roles, **more,
        })
    return send


@pytest.fixture
def booked(book, db_session):
    async def make(side: str = "web", **more) -> Order:
        answer = await _ok(book(side, **more))
        return await db_session.scalar(select(Order).where(Order.order_number == answer["order_number"]))
    return make


@pytest.fixture
def made(db_session, us, test_service):
    """An order of Bruno as it is written here, collected by him unless it says otherwise."""
    async def make(**values) -> Order:
        order = _new_order(us.ana.id, test_service.id, ends_in_seconds=None)
        for name, value in {
            "status": OrderStatus.PENDING, "advertiser_id": us.bruno.id, "advertiser_commission_rate_bp": 2000, "advertiser_collects": True,
            "pay_to_character": "Brunobank", "pay_to_realm": "Ragnaros", **values,
        }.items():
            setattr(order, name, value)
        db_session.add(order)
        await db_session.commit()
        return order
    return make


def _name(pay_to: dict | None) -> str | None:
    return pay_to and f"{pay_to['character']}-{pay_to['realm']}"


# --------------------------------------------------------------------------------- an admin says who may collect


async def test_an_admin_lets_an_advertiser_collect_in_a_place(admin_client, us, db_session):
    await _ok(admin_client.post(LIST, json=VAULT))
    added = await _ok(admin_client.post(LIST, json={**BANK, "advertiser_id": str(us.bruno.id)}))

    assert added["advertiser"] == {"id": str(us.bruno.id), "name": "Bruno"}
    listed = await _ok(admin_client.get(LIST))
    # The first of the platform and the first of Bruno: each one is what an order of theirs shows
    assert [(row["character_name"], row["is_shown"], row["advertiser"] and row["advertiser"]["name"]) for row in listed["receivers"]] == [
        ("Goldvault", True, None), ("Brunobank", True, "Bruno"),
    ]
    assert {"id": str(us.bruno.id), "name": "Bruno"} in listed["advertisers"]
    entry = await db_session.scalar(select(AuditLog).where(AuditLog.resource_id == added["id"]))
    assert (entry.action, entry.details["advertiser"]) == (AuditAction.ADMIN_SETTING_CHANGED, "Bruno")


@pytest.mark.parametrize("who, status, says", [
    ({"roles": ("customer",)}, 400, "Nadia is not an advertiser. The role is given in Users."),
    ({"is_banned": True}, 400, "The account of Nadia is suspended."),
    ({"roles": ("advertiser", "admin"), "admin_permissions": [MANAGE_PAYMENTS]}, 400,
     "Nadia manages the payments, so they receive gold for the platform already."),
    (None, 404, "That advertiser is not here any more"),
], ids=["no role", "banned", "an admin of the payments", "nobody"])
async def test_who_cannot_be_let_to_collect(who, status, says, admin_client, account, db_session):
    who = who and {"roles": ("advertiser",), **who}
    nadia = str((await account("Nadia", *who.pop("roles"), **who)).id) if who else str(uuid.uuid4())

    assert _refusal(await admin_client.post(LIST, json={**BANK, "advertiser_id": nadia})) == (status, says)

    assert nadia not in [one["id"] for one in (await _ok(admin_client.get(LIST)))["advertisers"]]
    assert await db_session.scalar(select(func.count(GoldReceiver.id))) == 0


async def test_the_owner_does_not_collect_as_an_advertiser(admin_client, us, monkeypatch):
    monkeypatch.setattr(get_settings(), "owner_discord_id", us.bruno.discord_id)

    status, says = _refusal(await admin_client.post(LIST, json={**BANK, "advertiser_id": str(us.bruno.id)}))

    assert (status, says) == (400, "Bruno manages the payments, so they receive gold for the platform already.")


async def test_an_ordinary_order_never_shows_the_character_of_an_advertiser(admin_client, us, places, made, booked, db_session):
    """With his as the only one in that place."""
    await db_session.delete(places.vault)
    await db_session.commit()
    nobody = {"pay_to_character": None, "pay_to_realm": None, "advertiser_collects": False}

    new = await booked(advertiser_collects=False)  # when it is saved
    waiting = await made(**nobody)
    sent_back = await made(status=OrderStatus.CONFIRMED, **nobody)
    await _ok(admin_client.post(f"/admin/orders/{sent_back.id}/override-status", json={"status": "pending", "reason": "Not paid"}))
    await main.run_payment_deadlines(db_session)  # when somebody fills the ones that wait

    for order in (new, waiting, sent_back):
        await db_session.refresh(order)
        assert (order.pay_to, order.advertiser_collects) == (None, False)
    missing = (await _ok(admin_client.get(LIST)))["missing"]
    assert next(one["waiting"] for one in missing if (one["region"], one["faction"]) == ("eu", "horde")) == 3


# ------------------------------------------------------------------------------------------------ when they book


@pytest.mark.parametrize("side", SIDES)
async def test_the_customer_of_a_collected_order_pays_its_advertiser(side, book, places, us, db_session):
    answer = await _ok(book(side))

    order = await db_session.scalar(select(Order).where(Order.order_number == answer["order_number"]))
    assert (order.advertiser_collects, order.advertiser_id, order.advertiser_commission_rate_bp) == (True, us.bruno.id, 2000)
    assert (_name(order.pay_to), order.status, order.payment_submitted_at) == ("Brunobank-Ragnaros", OrderStatus.PENDING, None)
    assert order.payment_due_at > _now() + timedelta(hours=23)
    if side == "discord":  # what /book-order says
        said = answer["hand_over"]
        assert (said["state"], said["price"], said["keep"], said["left"]) == ("to_collect", 100_000, 20_000, 80_000)
        assert (_name(said["collect_with"]), _name(said["to"]), said["code"]) == (
            "Brunobank-Ragnaros", "Goldvault-Draenor", order.verification_code)


@pytest.mark.parametrize("side", SIDES)
async def test_an_admin_collects_unless_the_advertiser_says_otherwise(side, booked, places):
    order = await booked(side, advertiser_collects=False)

    assert (order.advertiser_collects, _name(order.pay_to)) == (False, "Goldvault-Draenor")


NOT_ALLOWED = ("You cannot collect gold in EU Horde: an admin has to allow it in Gold Receivers. Book it with an admin as the one who "
               "collects.")
AS_ADMIN = "You book it as an admin, so an admin collects its gold."
NO_ADMIN = ("No admin receives gold in EU Horde now, so you could not hand it over. Book it with an admin as the one who collects, or "
            "tell an admin.")


async def _is_not_there(db, us, places):
    await db.delete(places.bank)


async def _is_off(db, us, places):
    places.bank.is_active = False


async def _is_of_another_place(db, us, places):
    places.bank.faction = Faction.ALLIANCE


async def _nobody_of_the_platform(db, us, places):
    places.vault.is_active = False


async def _manages_the_payments(db, us, places):
    us.bruno.roles, us.bruno.admin_permissions = ["customer", "advertiser", "admin"], [MANAGE_PAYMENTS]


async def _is_an_admin(db, us, places):
    us.bruno.roles, us.bruno.role, us.bruno.admin_permissions = ["customer", "admin"], UserRole.ADMIN, ["MANAGE_ORDERS"]


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("change, status, says", [
    (_is_an_admin, 400, AS_ADMIN), (_manages_the_payments, 400, AS_ADMIN), (_is_not_there, 403, NOT_ALLOWED), (_is_off, 403, NOT_ALLOWED),
    (_is_of_another_place, 403, NOT_ALLOWED), (_nobody_of_the_platform, 409, NO_ADMIN),
], ids=lambda one: one.__name__.strip("_") if callable(one) else "")
async def test_who_cannot_collect_when_they_book(change, status, says, side, book, us, places, db_session):
    await change(db_session, us, places)
    await db_session.commit()

    assert _refusal(await book(side)) == (status, says)

    assert await db_session.scalar(select(func.count(Order.id)).where(Order.customer_id == us.ana.id)) == 0
    await _ok(book(side, advertiser_collects=False))  # with an admin it goes on


async def test_the_role_of_discord_lets_nobody_collect(book, account, places, db_session):
    """/book-order makes an account for whoever has it, and nobody can have allowed that one."""
    stranger = SimpleNamespace(discord_id="912345678901234567", roles=["advertiser"])
    assert _refusal(await book("discord", stranger)) == (403, NOT_ALLOWED)

    # Nor does an account that Discord says is one, if the web says that it is not
    former = await account("Former", "customer", role=UserRole.CUSTOMER)
    db_session.add(_receiver({**BANK, "character_name": "Formerbank"}, former))
    await db_session.commit()
    assert _refusal(await book("discord", former, is_advertiser=True)) == (403, NOT_ALLOWED)


async def test_a_customer_books_nothing_for_an_advertiser(bot_client, us, places, test_service):
    """In Discord a customer orders with the same route."""
    status, says = _refusal(await bot_client.post("/bot/orders", json={
        **CHARACTER, "discord_id": us.ana.discord_id, "discord_username": "Ana", "total_gold": 50_000, "service_name": test_service.name,
        "service_id": str(test_service.id), "advertiser_collects": True,
    }))

    assert (status, says) == (422, "Only an advertiser can collect the gold of an order that they book.")


async def test_an_order_that_waits_for_its_price_is_not_collected(book, places, us, db_session):
    """Nobody would know how much to collect, and how much to hand over."""
    asks = {"service_name": "[CUSTOM] A mount", "total_gold": 0}

    assert _refusal(await book("discord", **asks)) == (422, "This order needs a price: its advertiser collects it now.")

    assert await db_session.scalar(select(func.count(Order.id)).where(Order.customer_id == us.ana.id)) == 0
    await _ok(book("discord", advertiser_collects=False, **asks))


@pytest.mark.parametrize("what", ["submit-payment", "handed-over", "an admin"])
async def test_nobody_paid_an_order_without_a_price(what, made, us, as_user, db_session):  # noqa: F811
    order = await made(service_id=None, total_gold=0)

    answer = await (
        as_user(us.admin).post(f"/admin/hand-overs/{order.order_number}", json={"what": "paid", "reason": "She says so"}) if what == "an admin"
        else as_user(us.bruno).post(f"/orders/{order.id}/{what}"))

    assert _refusal(answer) == (400, "This order has no price yet. It needs one before it can be paid or confirmed.")
    await db_session.refresh(order)
    assert order.payment_submitted_at is None and order.handed_over_at is None


def _when(at: datetime) -> str:
    return time_mark(at)


@pytest.mark.parametrize("side", SIDES)
async def test_whoever_is_late_collects_no_other_order(side, book, made, places, us, db_session):
    since = _now() - timedelta(hours=25)
    order = await made(payment_submitted_at=since, collected_at=since)

    assert _refusal(await book(side)) == (
        409, f"You have had the gold of {order.order_number} since {_when(since)}. Hand it over before you collect another order.")

    order.collected_at = None
    await db_session.commit()
    assert _refusal(await book(side)) == (
        409, f"Ana says that they paid you for {order.order_number} on {_when(since)}. Hand it over, or tell an admin with /ticket if "
             "they did not.")

    order.handed_over_at = since + timedelta(hours=23)  # they said it in time, and what is left is of the admins
    await db_session.commit()
    await _ok(book(side))


@pytest.mark.parametrize("side", SIDES)
async def test_whoever_was_late_is_late_until_the_gold_is_written_down(side, book, desk, places, us, as_user, db_session):  # noqa: F811
    """What they say of it does not change how long they have had it, however many times they say it."""
    await desk.open()
    await _ok(desk.paid())
    order = await desk.fresh()
    order.payment_submitted_at = order.collected_at = since = _now() - timedelta(hours=25)
    await db_session.commit()
    says = f"You said that you handed over the gold of {order.order_number} when its day had passed. You can collect another order when an admin writes it down."

    await _ok(desk.handed())
    assert _refusal(await book(side, character_name="Another")) == (409, says)
    row, = (await _ok(as_user(us.admin).get("/admin/hand-overs")))["orders"]
    assert (row["hand_over"]["state"], row["hand_over"]["is_late"]) == ("handed_over", True)  # the admins read it too
    boss = as_user(us.admin)
    of_the_page, in_the_list = await _ok(boss.get(f"/orders/{order.id}")), (await _ok(boss.get("/orders/")))["orders"]
    assert [one["hand_over"]["is_late"] for one in (of_the_page, *in_the_list)] == [True, True]  # and wherever they open the order
    await desk.decide("not_arrived")
    assert _refusal(await book(side, character_name="Another"))[1].startswith(f"You have had the gold of {order.order_number} since {_when(since)}")
    await _ok(desk.handed())
    assert _refusal(await book(side, character_name="Another")) == (409, says)

    await desk.hand(80_000)
    await _ok(book(side, character_name="Another"))


@pytest.mark.parametrize("back, may", [("in time", True), ("late", False)])
async def test_whoever_said_it_in_time_says_it_again_in_time(back, may, book, made, places):
    since = _now() - timedelta(hours=30)
    said = since + (timedelta(hours=20) if back == "in time" else timedelta(hours=28))  # an admin did not find it, and they looked again
    await made(payment_submitted_at=since, collected_at=since, handed_over_at=said)

    assert (await book()).status_code == (200 if may else 409)


async def test_the_unpaid_orders_of_who_says_it_late_go_to_an_admin(booked, made, places, db_session):
    order, since = await booked(), _now() - timedelta(hours=30)
    await made(payment_submitted_at=since, collected_at=since, handed_over_at=_now(), character_name="Late")

    await main.run_payment_deadlines(db_session)

    await db_session.refresh(order)
    assert (order.advertiser_collects, _name(order.pay_to)) == (False, "Goldvault-Draenor")


async def test_a_day_is_what_they_have_to_hand_it_over(book, made, places):
    await made(payment_submitted_at=_now() - timedelta(hours=23), collected_at=_now())

    await _ok(book())


@pytest.mark.parametrize("side", SIDES)
async def test_whoever_owes_gold_collects_no_other_order(side, book, made, places, us, db_session):
    order = await made(status=OrderStatus.CANCELLED, gold_paid=100_000, handed_over_at=_now())
    db_session.add(AdvertiserPayment(
        advertiser_id=us.bruno.id, admin_id=us.admin.id, amount=20_000, status="confirmed", kept_order_id=order.id,
        order_ids=json.dumps([str(order.id)]),
    ))
    await db_session.commit()

    assert _refusal(await book(side)) == (
        409, "You owe 20,000g. Pay it back, or let an admin collect this order: its commission pays it.")

    await _ok(book(side, advertiser_collects=False))


async def test_an_order_that_is_asked_for_again_says_who_collects_it(book, places, db_session):
    """The page asks again with the same id when an answer is lost."""
    name = str(uuid.uuid4())
    first = await _ok(book(order_id=name))

    assert (await _ok(book(order_id=name)))["order_number"] == first["order_number"]
    status, says = _refusal(await book(order_id=name, advertiser_collects=False))
    assert status == 409 and "was already created with what you sent before" in says

    # An admin collects it since a moment ago: it is still the same order
    order = await db_session.get(Order, uuid.UUID(name))
    order.advertiser_collects, order.stopped_collecting_at = False, _now()
    await db_session.commit()
    assert (await _ok(book(order_id=name)))["order_number"] == first["order_number"]


async def test_an_order_keeps_the_character_that_it_showed(booked, places, us, admin_client, db_session):
    """Another one is added first, and then the old one goes away: whoever is about to pay reads no change."""
    order = await booked()

    await _ok(admin_client.post(LIST, json={**BANK, "character_name": "Newbank", "advertiser_id": str(us.bruno.id)}))
    await _ok(admin_client.delete(f"{LIST}/{places.bank.id}"))
    await main.run_payment_deadlines(db_session)

    await db_session.refresh(order)
    assert (order.advertiser_collects, _name(order.pay_to)) == (True, "Brunobank-Ragnaros")
    assert _name((await booked(character_name="Second")).pay_to) == "Newbank-Ragnaros"


# --------------------------------------------------------------------------------------------- the way of the gold


@pytest.fixture
def desk(as_user, bot_client, us, places, booked, db_session, test_service):  # noqa: F811
    """An order that Bruno collects, and everything that somebody can do with its gold, on the web or in Discord."""
    class Desk:
        side, order = "web", None

        async def open(self, side: str = "web", **more) -> None:
            self.side, self.order = side, await booked(side, **more)
            self.net_before, self.earned_before = (await self.summary())["net_gold"], await platform_earnings(db_session)

        async def fresh(self) -> Order:
            await db_session.refresh(self.order)
            return self.order

        async def summary(self) -> dict:
            return await _ok(as_user(us.admin).get("/transactions/stats/summary"))

        # ---- what the two of them say
        def paid(self, who: User | None = None, *, side: str | None = None, **more):
            who = who or us.bruno
            if (side or self.side) == "web":
                return as_user(who).post(f"/orders/{self.order.id}/submit-payment", json=more or None)
            return bot_client.post(f"/bot/orders/{self.order.order_number}/submit-payment", json={"discord_id": who.discord_id, **more})

        def handed(self, who: User | None = None):
            who = who or us.bruno
            if self.side == "web":
                return as_user(who).post(f"/orders/{self.order.id}/handed-over")
            return bot_client.post(f"/bot/orders/{self.order.order_number}/handed-over", json={"discord_id": who.discord_id})

        # ---- what an admin does
        async def write(self, gold: int, given_by: str | None = "advertiser", *, who: User | None = None, order: Order | None = None, **more):
            order, who = order or await self.fresh(), who or us.admin
            sent = {
                **PAYING, "order_number": order.order_number, "gold_amount": gold, "type": "payment", "payment_code": order.verification_code,
                "given_by": given_by, "arrived_before": order.gold_paid, **more,
            }
            if self.side == "web":
                return await as_user(who).post("/transactions", json=sent)
            return await bot_client.post("/bot/transactions", json={**sent, "confirmed_by_discord_id": who.discord_id})

        async def hand(self, gold: int) -> None:
            self.answer = await _ok(self.write(gold))

        async def customer_gives(self, gold: int) -> None:
            self.answer = await _ok(self.write(gold, "customer"))

        async def decide(self, what: str, reason: str = "I looked at it", who: User | None = None) -> dict:
            return await _ok(as_user(who or us.admin).post(f"/admin/hand-overs/{self.order.order_number}", json={"what": what, "reason": reason}))

        async def price(self, gold: int):
            return await _ok(bot_client.patch(f"/bot/orders/{self.order.order_number}", json={"total_gold": gold}))

        async def refund_by_hand(self, gold: int, **more) -> None:
            await _ok(self.write(gold, None, type="refund", payment_code=None, **more))

        async def cancel(self) -> None:
            await _ok(as_user(us.admin).patch(f"/orders/{self.order.id}", json={"status": "cancelled", "reason": "The raid is closed"}))

        async def give_back(self, gold: int) -> None:
            """The refund of a cancelled order, with the code that its customer confirms."""
            sent = await _ok(as_user(us.admin).post(f"/orders/{self.order.id}/refund/send", json={"amount": gold}))
            await _ok(as_user(us.ana).post(f"/orders/{self.order.id}/refund/confirm", json={"code": sent["code"]}))

        async def had(self) -> int:
            """What Bruno has had in all: the page of the admins says it."""
            return int(await db_session.scalar(select(func.sum(AdvertiserPayment.amount)).where(
                AdvertiserPayment.advertiser_id == us.bruno.id, AdvertiserPayment.status == "confirmed")) or 0)

        async def pays_back(self, gold: int) -> dict:
            return await _ok(as_user(us.admin).post("/advertiser-payments/paid-back", json={
                "advertiser_id": str(us.bruno.id), "amount": gold, "had": await self.had()}))

        async def complete(self) -> None:
            """Boris does it, and he is paid."""
            await _ok(as_user(us.admin).post(f"/admin/orders/{self.order.id}/assign", params={"booster_id": str(us.boris.id)}))
            await _ok(as_user(us.admin).post(f"/orders/{self.order.id}/complete"))
            order = await self.fresh()
            db_session.add(Transaction(
                order_id=order.id, type=TransactionType.PAYOUT, gold_amount=order.total_gold * 65 // 100, character_received="Boris",
                realm_received="Draenor",
            ))
            await db_session.commit()

        async def another(self, gold: int, rate_bp: int = 2000) -> Order:
            """An order of Bruno that an admin collected, and that is completed."""
            order = _new_order(us.ana.id, test_service.id, ends_in_seconds=None)
            order.status, order.total_gold, order.gold_paid = OrderStatus.COMPLETED, gold, gold
            order.advertiser_id, order.advertiser_commission_rate_bp, order.completed_at = us.bruno.id, rate_bp, _now()
            db_session.add(order)
            await db_session.commit()
            return order

        # ---- how it stands
        async def ledger(self) -> list[tuple]:
            """The gold of its customer: what an admin has, what its advertiser kept and what went back."""
            rows = (await db_session.scalars(
                select(Transaction).where(Transaction.order_id == self.order.id, Transaction.type != TransactionType.PAYOUT)
                .order_by(Transaction.created_at)
            )).all()
            return [("refund" if row.type == TransactionType.REFUND else {KEPT: "kept", NOT_HANDED_OVER: "covered"}.get(row.notes, "paid"),
                     row.gold_amount) for row in rows]

        async def view(self) -> dict | None:
            """What Bruno reads in the page of the order."""
            return (await _ok(as_user(us.bruno).get(f"/orders/lookup/{self.order.order_number}"))).get("hand_over")

        async def customer_reads(self) -> dict:
            return await _ok(as_user(us.ana).get(f"/orders/lookup/{self.order.order_number}"))

        async def money(self) -> tuple[int, int]:
            """What the platform owes to Bruno, and he to it, the same in every place that says it."""
            web = await _ok(as_user(us.bruno).get("/advertiser/earnings"))
            discord = await _ok(bot_client.get(f"/bot/advertiser/earnings/{us.bruno.discord_id}"))
            assert (web["unpaid"], web["owes"]) == (discord["unpaid"], discord["owes"])
            listed = [one for one in (await _ok(as_user(us.admin).get("/admin/advertiser-earnings")))["advertisers"] if one["id"] == str(us.bruno.id)]
            if listed:
                assert (listed[0]["unpaid"], listed[0]["owes"]) == (web["unpaid"], web["owes"])
            else:
                assert (web["unpaid"], web["owes"]) == (0, 0)
            # And the daily reminder, if nothing is on its way to him
            assert sum(gold for _, gold in await waiting_commissions(db_session, us.bruno)) == web["unpaid"]
            await self.sections()
            return web["unpaid"], web["owes"]

        async def sections(self) -> dict[str, int]:
            """His commissions, by how each one is: the totals of his page and of Discord, which are the sum of his orders."""
            web = await _ok(as_user(us.bruno).get("/advertiser/earnings"))
            discord = await _ok(bot_client.get(f"/bot/advertiser/earnings/{us.bruno.discord_id}"))
            orders = (await _ok(as_user(us.bruno).get("/advertiser/orders", params={"page_size": 100})))["orders"]
            left = [(one["commission_state"], one["advertiser_cut"] - one["commission_paid"]) for one in orders]
            assert web["commissions"] == discord["commissions"] and web["commissions"]["paid"] == sum(one["commission_paid"] for one in orders)
            assert web["commissions"]["not_done"] == sum(gold for state, gold in left if state == "not_done")
            # All of what is unpaid, also gold that he brought and that is the commission of no order
            waiting = sum(gold for state, gold in left if state == "waiting")
            assert web["commissions"]["waiting"] == web["unpaid"] >= waiting and (web["unpaid"] == waiting or not web["commissions"]["paid"])
            return web["commissions"]

        def pay(self, gold: int, *orders: Order):
            return as_user(us.admin).post("/advertiser-payments/initiate", json={
                "advertiser_id": str(us.bruno.id), "amount": gold, "order_ids": [str(one.id) for one in orders]})

        async def net(self) -> int:
            """What the admins have in the game more than before."""
            return (await self.summary())["net_gold"] - self.net_before

        async def earned(self) -> int:
            return await platform_earnings(db_session) - self.earned_before

        async def is_balanced(self) -> None:
            """What an order says that was paid is always in the ledger."""
            order = await self.fresh()
            assert order.gold_paid == sum(-gold if what == "refund" else gold for what, gold in await self.ledger())

    return Desk()


async def _run(desk, *steps) -> None:
    for step in steps:
        await step
        await desk.is_balanced()


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("parts", [(80_000,), (50_000, 30_000), (40_000, 39_999, 1)], ids=["at once", "in two parts", "in three"])
async def test_what_did_not_arrive_is_the_commission(side, parts, desk):
    await desk.open(side)
    await _ok(desk.paid())
    *first, last = parts
    for number, gold in enumerate(first, 1):
        await _run(desk, desk.hand(gold))
        order, view = await desk.fresh(), await desk.view()
        assert (order.status, order.gold_paid) == (OrderStatus.PENDING, sum(parts[:number]))
        assert (view["state"], view["arrived"], view["left"], view["kept"]) == ("to_hand_over", sum(parts[:number]), 80_000 - sum(parts[:number]), 0)

    await _run(desk, desk.hand(last))

    order = await desk.fresh()
    assert (order.status, order.gold_paid, order.payment_submitted_at) == (OrderStatus.CONFIRMED, 100_000, None)
    assert await desk.ledger() == [*(("paid", gold) for gold in parts), ("kept", 20_000)]
    view = await desk.view()
    assert (view["state"], view["arrived"], view["left"], view["kept"], view["keep"]) == ("arrived", 80_000, 0, 20_000, 20_000)
    if side == "discord":
        assert (desk.answer["order_status"], desk.answer["fully_paid"], desk.answer["refund_open"], desk.answer["with_advertiser"]) == (
            "confirmed", True, False, 0)
    assert await desk.money() == (0, 0)

    await desk.complete()

    assert await desk.money() == (0, 0)
    assert await desk.net() == await desk.earned() == 15_000


async def test_the_part_that_was_kept_is_written_down_as_what_it_is(desk, us, db_session):
    await desk.open()

    await desk.hand(80_000)

    arrived, kept = (await db_session.scalars(
        select(Transaction).where(Transaction.order_id == desk.order.id).order_by(Transaction.created_at)
    )).all()
    assert (arrived.paid_by_discord_id, arrived.character_received) == (us.bruno.discord_id, "Goldvault")
    assert (kept.character_received, kept.realm_received, kept.payment_method, kept.confirmed_by) == (
        "Bruno", "N/A", PaymentMethod.OTHER, us.admin.id)
    payout = await db_session.scalar(select(AdvertiserPayment).where(AdvertiserPayment.advertiser_id == us.bruno.id))
    assert (payout.kind, payout.amount, payout.status, payout.kept_order_id, payout.admin_id) == (
        "kept", 20_000, "confirmed", desk.order.id, us.admin.id)
    assert json.loads(payout.order_ids) == [str(desk.order.id)] and payout.confirmed_at
    entry = await db_session.scalar(select(AuditLog).where(AuditLog.resource_id == str(arrived.id)))
    assert entry.details["kept_by_advertiser"] == 20_000
    # And no character of the platform has it
    top = (await desk.summary())["top_receiving_characters"]
    assert "Bruno" not in [one["character"] for one in top]
    order = await desk.fresh()
    assert _name(order.pay_to) == "Goldvault-Draenor"  # what a higher price leaves is paid there


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("brings, kept, unpaid", [(100_000, 0, 20_000), (90_000, 10_000, 10_000)])
async def test_whoever_brings_more_is_paid_the_rest_later(side, brings, kept, unpaid, desk, as_user, us):  # noqa: F811
    await desk.open(side)

    await _run(desk, desk.hand(brings))

    assert (await desk.fresh()).status == OrderStatus.CONFIRMED
    assert await desk.ledger() == [("paid", brings), *([("kept", kept)] if kept else [])]
    await desk.complete()
    assert await desk.money() == (unpaid, 0)
    assert await desk.sections() == {"not_done": 0, "waiting": unpaid, "paid": kept}
    assert await desk.earned() == 15_000 == await desk.net() - unpaid


async def test_the_part_that_was_kept_is_paid_since_the_hand_over(desk, as_user, us):  # noqa: F811
    """And the rest of the commission waits, as always: the order is in the two filters."""
    await desk.open()
    await desk.hand(90_000)

    assert await desk.sections() == {"not_done": 10_000, "waiting": 0, "paid": 10_000}
    for state, orders in (("not_done", [desk.order.order_number]), ("waiting", []), ("paid", [desk.order.order_number])):
        found = await _ok(as_user(us.bruno).get("/advertiser/orders", params={"commission": state}))
        assert [one["order_number"] for one in found["orders"]] == orders


@pytest.mark.parametrize("is_kept", [True, False], ids=["he kept it", "it was a payout"])
async def test_an_order_whose_gold_went_back_has_no_commission_to_wait_for(is_kept, desk, as_user, us, db_session):  # noqa: F811
    """There is no commission any more, but nobody waits for it either."""
    if is_kept:
        await desk.open()
        await _run(desk, desk.hand(80_000), desk.complete(), desk.refund_by_hand(100_000))
    else:
        order = await desk.another(100_000)
        db_session.add(AdvertiserPayment(
            advertiser_id=us.bruno.id, admin_id=us.admin.id, amount=20_000, status="confirmed", order_ids=json.dumps([str(order.id)])))
        order.gold_paid = 0
        await db_session.commit()

    assert await desk.sections() == {"not_done": 0, "waiting": 0, "paid": 0}
    listed, = (await _ok(as_user(us.bruno).get("/advertiser/orders")))["orders"]
    assert (listed["advertiser_cut"], listed["commission_state"]) == (0, None)


async def test_an_admin_sees_what_somebody_can_pay_back_before_their_order_ends(desk, as_user, us):  # noqa: F811
    """What he kept is not a debt yet, and it is his first order. He brings it, because he prefers to be paid at the end."""
    async def listed() -> list[tuple]:
        advertisers = (await _ok(as_user(us.admin).get("/admin/advertiser-earnings")))["advertisers"]
        return [(one["had"], one["total_paid"], one["unpaid"], one["owes"]) for one in advertisers if one["id"] == str(us.bruno.id)]

    await desk.open()
    assert await listed() == []

    await desk.hand(80_000)

    assert await listed() == [(20_000, 0, 0, 0)]
    await desk.pays_back(20_000)
    assert [had for had, *_ in await listed()] == [0]


async def test_the_commission_that_was_kept_can_be_brought_later(desk):
    await desk.open()

    await _run(desk, desk.hand(80_000), desk.pays_back(20_000), desk.complete())

    assert await desk.ledger() == [("paid", 80_000), ("kept", 20_000)]
    assert await desk.money() == (20_000, 0)


async def test_a_commission_that_was_paid_back_is_paid_when_its_order_is_completed(desk, as_user, us):  # noqa: F811
    """He prefers to be paid at the end, and meanwhile he is owed for another order. Nobody pays him both of them before."""
    await desk.open()
    other = await desk.another(100_000, rate_bp=1500)
    await desk.hand(80_000)
    assert await desk.sections() == {"not_done": 0, "waiting": 15_000, "paid": 20_000}

    assert await desk.pays_back(20_000) == {"amount": 20_000, "owes": 0, "unpaid": 15_000}

    assert await desk.money() == (15_000, 0)
    assert await desk.sections() == {"not_done": 20_000, "waiting": 15_000, "paid": 0}
    listed, = [one for one in (await _ok(as_user(us.admin).get("/admin/advertiser-earnings")))["advertisers"] if one["id"] == str(us.bruno.id)]
    assert (listed["total_paid"], listed["had"]) == (0, 0)
    view = await desk.view()
    assert (view["state"], view["arrived"], view["kept"], view["keep"]) == ("arrived", 100_000, 0, 20_000)
    assert _refusal(await desk.pay(15_001)) == (409, "Only 15,000g is left to pay to this advertiser")

    await desk.complete()

    assert await desk.money() == (35_000, 0)
    listed, = [one for one in (await _ok(as_user(us.admin).get("/admin/advertiser-earnings")))["advertisers"] if one["id"] == str(us.bruno.id)]
    assert sorted(listed["unpaid_order_ids"]) == sorted([str(desk.order.id), str(other.id)])
    assert _refusal(await desk.pay(35_001, desk.order, other)) == (409, "Only 35,000g is left to pay to this advertiser")
    await _ok(desk.pay(35_000, desk.order, other))


async def test_a_part_of_a_commission_that_was_paid_back_waits_too(desk):
    await desk.open()
    await _run(desk, desk.hand(80_000), desk.pays_back(5_000))

    assert await desk.money() == (0, 0)
    assert await desk.sections() == {"not_done": 5_000, "waiting": 0, "paid": 15_000}
    assert ((await desk.view())["arrived"], (await desk.view())["kept"]) == (85_000, 15_000)
    await desk.complete()
    assert await desk.money() == (5_000, 0)


async def test_gold_that_is_paid_back_pays_the_debt_first(desk, booked):
    """He owes 20,000g of an order that was cancelled, and kept 20,000g of another one that goes on. What pays the debt is not taken off
    what he earns later with a third one."""
    await desk.open()
    second = await booked(character_name="Second")
    await _ok(desk.write(80_000, order=second))
    await desk.hand(80_000)
    await desk.cancel()
    assert await desk.money() == (0, 20_000)

    assert await desk.pays_back(30_000) == {"amount": 30_000, "owes": 0, "unpaid": 0}

    assert await desk.money() == (0, 0)
    await desk.another(150_000)
    assert await desk.money() == (30_000, 0)
    desk.order = second
    await desk.complete()
    assert await desk.money() == (40_000, 0)


async def test_what_is_above_the_debt_and_above_what_they_kept_is_paid_as_always(desk):
    """It was the commission of an order that is completed already."""
    await desk.open()
    await _run(desk, desk.hand(80_000), desk.complete())
    assert await desk.money() == (0, 0)

    assert await desk.pays_back(20_000) == {"amount": 20_000, "owes": 0, "unpaid": 20_000}
    assert await desk.money() == (20_000, 0)


async def test_a_commission_that_was_paid_back_is_no_debt_if_its_order_is_cancelled(desk):
    await desk.open()
    await _run(desk, desk.hand(80_000), desk.pays_back(20_000))

    await desk.cancel()

    assert await desk.money() == (0, 0)
    assert (await desk.view())["kept"] == 0
    await _run(desk, desk.give_back(100_000))
    assert await desk.money() == (0, 0)
    assert await desk.net() == 0


async def test_a_commission_that_was_paid_back_stays_so_if_the_hand_over_is_corrected(desk):
    await desk.open()
    await _run(desk, desk.hand(80_000), desk.pays_back(20_000), desk.decide("undo"))

    view = await desk.view()
    assert (view["state"], view["arrived"], view["kept"], view["left"]) == ("to_hand_over", 0, 0, 80_000)
    assert await desk.money() == (0, 0)
    await _run(desk, desk.hand(80_000), desk.complete())
    assert await desk.money() == (20_000, 0)


@pytest.mark.parametrize("then, unpaid, says", [
    ("he brings all of it", 40_000, "40,000g of {number} · since {since} · with 20,000g that they paid back"),
    ("nobody had paid", 20_000, "20,000g that they paid back · since {since}"),
])
async def test_what_was_paid_back_of_a_hand_over_that_was_undone_is_owed_too(then, unpaid, says, desk, db_session):
    """He did not keep it again, so it is above the commissions of his completed orders. The reminder has it when that order ends."""
    await desk.open()
    await _run(desk, desk.hand(80_000), desk.pays_back(20_000), desk.decide("undo"))
    assert await desk.money() == (0, 0)

    if then == "nobody had paid":
        await _run(desk, desk.cancel(), desk.decide("not_paid"))
    else:
        await _run(desk, desk.hand(100_000), desk.complete())

    assert await desk.money() == (unpaid, 0)
    assert await owed_gold._advertisers(db_session, _now() - timedelta(hours=1)) == []  # it has not been a day
    waiting, = await owed_gold._advertisers(db_session, _now() + timedelta(minutes=1))
    since = time_mark(waiting.since)
    assert str(waiting) == f"Bruno (advertiser) · {says.format(number=desk.order.order_number, since=since)}"
    await _ok(desk.pay(unpaid))
    assert _refusal(await desk.pay(unpaid + 1)) == (409, f"Only {unpaid:,}g is left to pay to this advertiser")


async def test_what_was_paid_back_waits_since_its_order_ended(desk, db_session):
    """And not since they brought it: until then it was the commission of an order that went on."""
    await desk.open()
    await _run(desk, desk.hand(80_000), desk.pays_back(20_000), desk.decide("undo"), desk.cancel(), desk.decide("not_paid"))
    await db_session.execute(update(AdvertiserPayment).where(AdvertiserPayment.amount < 0).values(confirmed_at=_now() - timedelta(days=9)))
    await db_session.commit()

    assert await owed_gold._advertisers(db_session, _now() - timedelta(hours=1)) == []


@pytest.mark.parametrize("side", SIDES)
async def test_a_customer_who_pays_an_admin_instead(side, desk, us, db_session):
    await desk.open(side)

    await _run(desk, desk.customer_gives(80_000))

    order = await desk.fresh()
    assert (order.advertiser_collects, order.status, order.gold_paid) == (False, OrderStatus.PENDING, 80_000)
    assert (order.hand_over_state.value, _name(order.pay_to)) == ("moved", "Goldvault-Draenor")
    paid = await db_session.scalar(select(Transaction).where(Transaction.order_id == order.id))
    assert paid.paid_by_discord_id == us.ana.discord_id

    await _run(desk, desk.customer_gives(20_000), desk.complete())
    assert await desk.ledger() == [("paid", 80_000), ("paid", 20_000)]
    assert await desk.money() == (20_000, 0)


@pytest.mark.parametrize("parts", [(80_000,), (79_999, 1)])
async def test_what_does_not_divide_is_of_the_platform(parts, desk):
    await desk.open(total_gold=99_999)
    view = await desk.view()
    assert (view["keep"], view["left"]) == (19_999, 80_000)

    for gold in parts:
        assert (await desk.fresh()).status == OrderStatus.PENDING
        await _run(desk, desk.hand(gold))

    assert await desk.ledger() == [*(("paid", gold) for gold in parts), ("kept", 19_999)]
    assert (await desk.fresh()).status == OrderStatus.CONFIRMED


async def test_another_price_before_anybody_pays(desk):
    await desk.open()

    await desk.price(120_000)

    view = await desk.view()
    assert (view["state"], view["price"], view["keep"], view["left"]) == ("to_collect", 120_000, 24_000, 96_000)
    await _run(desk, desk.hand(96_000))
    assert await desk.ledger() == [("paid", 96_000), ("kept", 24_000)]


async def test_a_higher_price_after_the_hand_over_is_paid_to_an_admin(desk, us, db_session):
    await desk.open()
    await desk.hand(80_000)
    await desk.price(120_000)

    await _run(desk, desk.customer_gives(20_000), desk.complete())

    assert await desk.ledger() == [("paid", 80_000), ("kept", 20_000), ("paid", 20_000)]
    order = await desk.fresh()
    assert order.advertiser_collects  # they had handed it over: it is no other order
    assert await desk.money() == (4_000, 0)
    db_session.add(AdvertiserPayment(advertiser_id=us.bruno.id, admin_id=us.admin.id, amount=4_000, status="confirmed"))
    await db_session.commit()
    assert await desk.net() == await desk.earned() == 18_000


async def test_a_higher_price_and_then_a_cancellation(desk):
    await desk.open()
    await desk.hand(80_000)
    await desk.price(120_000)
    await desk.cancel()

    await _run(desk, desk.customer_gives(20_000))

    assert (await desk.fresh()).refund["amount"] == 120_000
    await _run(desk, desk.give_back(120_000))
    assert await desk.money() == (0, 20_000)


async def test_a_lower_price_after_the_hand_over(desk):
    await desk.open()
    await desk.hand(80_000)

    await _run(desk, desk.refund_by_hand(10_000, total_gold=90_000), desk.complete())

    assert ((await desk.fresh()).gold_paid, await desk.ledger()) == (90_000, [("paid", 80_000), ("kept", 20_000), ("refund", 10_000)])
    assert await desk.money() == (0, 2_000)


async def test_gold_that_goes_back_after_the_end_lowers_the_commission(desk):
    await desk.open()
    await _run(desk, desk.hand(80_000), desk.complete())

    await _run(desk, desk.refund_by_hand(30_000))

    assert await desk.money() == (0, 6_000)
    assert await desk.net() == -15_000
    assert await desk.pays_back(6_000) == {"amount": 6_000, "owes": 0, "unpaid": 0}
    assert await desk.net() == await desk.earned() == -9_000


# ------------------------------------------------------------------------------------------- a cancelled order


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("parts, kept, owes", [
    ((100_000,), 0, 0), ((80_000,), 20_000, 20_000), ((50_000, 30_000), 20_000, 20_000), ((50_000, 50_000), 0, 0),
])
async def test_a_cancelled_order_gives_everything_back(side, parts, kept, owes, desk, as_user, us):  # noqa: F811
    await desk.open(side)
    await _ok(desk.paid(us.ana))
    await _ok(as_user(us.ana).post(f"/orders/{desk.order.id}/cancel"))
    view = await desk.view()
    assert (view["state"], view["is_cancelled"], view["keep"], view["commission"], view["left"]) == ("to_hand_over", True, 0, 20_000, 100_000)

    *first, last = parts
    for gold in first:
        await _run(desk, desk.hand(gold))
        assert (await desk.fresh()).refund is None  # nobody gives back a part
        refused = await as_user(us.admin).post(f"/orders/{desk.order.id}/refund/send", json={"amount": gold})
        assert _refusal(refused) == (409, "Bruno still has 50,000g of this order. Write it down first.")
        if side == "discord":
            assert (desk.answer["refund_open"], desk.answer["with_advertiser"]) == (False, 50_000)
    await _run(desk, desk.hand(last))

    order = await desk.fresh()
    assert (order.status, order.refund["status"], order.refund["amount"]) == (OrderStatus.CANCELLED, "pending", 100_000)
    if side == "discord":
        assert (desk.answer["order_status"], desk.answer["refund_open"], desk.answer["with_advertiser"]) == ("cancelled", True, 0)
    await _run(desk, desk.give_back(100_000))
    assert await desk.ledger() == [*(("paid", gold) for gold in parts), *([("kept", kept)] if kept else []), ("refund", 100_000)]
    assert await desk.money() == (0, owes)
    assert await desk.net() == -owes


async def test_what_comes_after_an_order_was_closed_is_another_refund(desk, us):
    """He brings a part and says that there is no more. A week later he brings the rest."""
    await desk.open()
    await _ok(desk.paid())
    await desk.cancel()
    await _run(desk, desk.hand(20_000), desk.decide("not_paid", "He says that there is no more"))
    assert ((await desk.fresh()).refund["amount"], (await desk.view())["state"]) == (20_000, "closed")
    await _run(desk, desk.give_back(20_000))

    await _run(desk, desk.hand(80_000))

    assert (await desk.fresh()).refund["amount"] == 80_000
    await _run(desk, desk.give_back(80_000))
    assert await desk.ledger() == [("paid", 20_000), ("refund", 20_000), ("paid", 80_000), ("refund", 80_000)]
    assert await desk.money() == (0, 0)


async def test_the_platform_gives_back_what_its_advertiser_does_not_bring(desk, us):
    await desk.open()
    await _ok(desk.paid())
    await desk.cancel()

    row = await desk.decide("covered", "He left the server")

    await desk.is_balanced()
    assert (row["refund"]["amount"], row["hand_over"]["state"], row["hand_over"]["owes"]) == (100_000, "arrived", 100_000)
    await _run(desk, desk.give_back(100_000))
    assert await desk.ledger() == [("covered", 100_000), ("refund", 100_000)]
    assert await desk.money() == (0, 100_000)
    assert await desk.net() == -100_000
    # What he brings later is of his debt
    assert _refusal(await desk.write(100_000)) == (
        409, "An admin has all the gold of this order already. What Bruno pays back is written down in Advertiser Payouts.")


async def test_a_debt_comes_off_the_next_commissions(desk):
    """And the gold that he had mailed meanwhile is owed to him again."""
    await desk.open()
    await desk.hand(80_000)
    await desk.cancel()
    await _run(desk, desk.give_back(100_000))
    assert await desk.money() == (0, 20_000)

    await desk.another(150_000)
    assert await desk.money() == (10_000, 0)

    assert await desk.pays_back(20_000) == {"amount": 20_000, "owes": 0, "unpaid": 30_000}
    assert await desk.money() == (30_000, 0)


async def test_what_was_kept_is_not_taken_off_other_orders_until_this_one_ends(desk):
    """Before, it is the same gold as the commission that they will earn."""
    await desk.open()
    await desk.another(100_000, rate_bp=1500)

    await desk.hand(80_000)

    assert await desk.money() == (15_000, 0)
    await desk.complete()
    assert await desk.money() == (15_000, 0)


# ------------------------------------------------------------------------------------------- it was a mistake


@pytest.mark.parametrize("rolls", [False, True], ids=["confirmed", "in a roll"])
async def test_a_hand_over_that_was_written_down_by_mistake(rolls, desk, as_user, us, db_session):  # noqa: F811
    """80,000g were written down and only 50,000g arrived."""
    await desk.open()
    await desk.hand(80_000)
    if rolls:
        await _ok(as_user(us.admin).patch(f"/orders/{desk.order.id}", json={"status": "rolling"}))
        await _ok(as_user(us.boris).post(f"/orders/{desk.order.id}/roll", json={"role": "tank"}))

    await _run(desk, desk.decide("undo", "Only 50,000g arrived"))

    order = await desk.fresh()
    assert (order.status, order.gold_paid, order.roll_ends_at) == (OrderStatus.PENDING, 0, None)
    assert order.gold_with_advertiser and order.handed_over_at is None and _name(order.pay_to) == "Brunobank-Ragnaros"
    assert await desk.ledger() == [] and await desk.money() == (0, 0)
    entry = await db_session.scalar(select(AuditLog).where(AuditLog.action == AuditAction.HAND_OVER, AuditLog.resource_id == str(order.id)))
    assert (entry.details["step"], entry.details["reason"]) == ("undone", "Only 50,000g arrived")
    assert [(row["gold"], row["character"], row["written_by"], row["from"]) for row in entry.details["rows"]] == [
        (80_000, "Goldvault-Draenor", "TestAdmin", "advertiser"), (20_000, "Bruno-N/A", "TestAdmin", "advertiser")]

    await _run(desk, desk.hand(50_000))
    assert (await desk.view())["left"] == 30_000
    await _run(desk, desk.hand(30_000), desk.complete())
    assert await desk.ledger() == [("paid", 50_000), ("paid", 30_000), ("kept", 20_000)]
    assert await desk.money() == (0, 0)


@pytest.mark.parametrize("side", SIDES)
async def test_the_gold_of_the_advertiser_that_was_written_down_as_the_one_of_the_customer(side, desk):
    await desk.open(side)
    await _run(desk, desk.customer_gives(80_000))

    await _run(desk, desk.decide("undo"))

    order = await desk.fresh()
    assert (order.status, order.gold_paid, order.hand_over_state.value) == (OrderStatus.PENDING, 0, "moved")
    assert order.payment_due_at > _now() + timedelta(hours=23) and _name(order.pay_to) == "Goldvault-Draenor"
    await _run(desk, desk.hand(80_000), desk.complete())
    assert await desk.ledger() == [("paid", 80_000), ("kept", 20_000)]
    assert await desk.money() == (0, 0)


async def test_a_refund_that_the_platform_gave_can_be_undone_until_it_is_sent(desk):
    await desk.open()
    await _ok(desk.paid())
    await desk.cancel()
    await desk.decide("covered")

    await _run(desk, desk.decide("undo", "He is back with the gold"))

    order = await desk.fresh()
    assert (order.status, order.hand_over_state.value, order.refund) == (OrderStatus.CANCELLED, "to_hand_over", None)
    assert await desk.money() == (0, 0)


@pytest.mark.parametrize("then, says", [
    ("complete", "This order has started, and what is written down stays. Get the difference from its advertiser, or cancel the order."),
    ("refund_by_hand", "Some of its gold was given back already, so what is written down stays."),
    ("nothing", "No gold is written down in this order."),
])
async def test_what_cannot_be_undone(then, says, desk, as_user, us):  # noqa: F811
    await desk.open()
    if then != "nothing":
        await desk.hand(80_000)
        await (desk.complete() if then == "complete" else desk.refund_by_hand(10_000))
    before = await desk.ledger()

    answer = await as_user(us.admin).post(f"/admin/hand-overs/{desk.order.order_number}", json={"what": "undo", "reason": "A mistake"})

    assert _refusal(answer) == (409, says)
    assert await desk.ledger() == before


async def test_the_list_of_the_transactions_says_what_can_be_undone(desk, as_user, us):  # noqa: F811
    async def rows():
        listed = await _ok(as_user(us.admin).get("/transactions", params={"order_id": str(desk.order.id)}))
        return {row["can_undo"] for row in listed["transactions"] if row["type"] == "payment"}

    await desk.open()
    await desk.hand(80_000)
    assert await rows() == {True}
    await desk.complete()
    assert await rows() == {False}


# ------------------------------------------------------------------------------------- the commission is paid once


@pytest.mark.parametrize("when_", ["after the hand-over", "after it is completed"])
@pytest.mark.parametrize("how", ["with its order", "without any order", "in a batch"])
async def test_the_commission_that_was_kept_is_not_paid_again(when_, how, desk, as_user, us, db_session):  # noqa: F811
    await desk.open()
    await desk.hand(80_000)
    if when_ == "after it is completed":
        await desk.complete()
    item = {"advertiser_id": str(us.bruno.id), "amount": 20_000, "order_ids": [] if how == "without any order" else [str(desk.order.id)]}

    if how == "in a batch":
        result, = (await _ok(as_user(us.admin).post("/advertiser-payments/initiate-bulk", json={"items": [item]})))["results"]
        says = result["error"]
    else:
        status, says = _refusal(await as_user(us.admin).post("/advertiser-payments/initiate", json=item))
        assert status == 409

    assert says == ("Nothing is left to pay to this advertiser" if how == "without any order" else
                    f"{desk.order.order_number} is already paid to this advertiser")
    assert await db_session.scalar(select(func.count(AdvertiserPayment.id)).where(AdvertiserPayment.advertiser_id == us.bruno.id)) == 1


async def test_what_is_left_of_a_commission_is_paid_as_always(desk, as_user, us):  # noqa: F811
    await desk.open()
    await _run(desk, desk.hand(90_000), desk.complete())

    status, says = _refusal(await as_user(us.admin).post("/advertiser-payments/initiate", json={
        "advertiser_id": str(us.bruno.id), "amount": 10_001}))
    assert (status, says) == (409, "Only 10,000g is left to pay to this advertiser")
    await _ok(as_user(us.admin).post("/advertiser-payments/initiate", json={"advertiser_id": str(us.bruno.id), "amount": 10_000}))


async def test_the_payouts_say_what_each_one_is(desk, as_user, us, db_session):  # noqa: F811
    await desk.open()
    await desk.hand(80_000)
    await desk.cancel()
    await desk.pays_back(5_000)
    db_session.add(AdvertiserPayment(advertiser_id=us.bruno.id, admin_id=us.admin.id, amount=7_000, status="confirmed"))
    await db_session.commit()

    mine = await _ok(as_user(us.bruno).get("/advertiser-payments/my-payments"))

    number = desk.order.order_number
    assert sorted((one["kind"], one["amount"], one["kept_order_number"], one["kept_order_cancelled"]) for one in mine["confirmed"]) == [
        ("kept", 20_000, number, True), ("paid_back", -5_000, None, False), ("payout", 7_000, None, False)]
    assert mine["total_earned"] == 7_000  # what an admin gave him
    listed = await _ok(as_user(us.admin).get("/advertiser-payments", params={"advertiser_id": str(us.bruno.id)}))
    assert {(one["kind"], one["kept_order_number"], one["kept_order_id"]) for one in listed["payments"]} == {
        ("kept", number, str(desk.order.id)), ("paid_back", None, None), ("payout", None, None)}


async def test_gold_that_is_paid_back_says_of_which_orders_it_was_kept(desk, as_user, us, booked):  # noqa: F811
    """A debt is of all of them, so it is of none."""
    await desk.open()
    second, third = await booked(character_name="Second"), await booked(character_name="Third")
    for order in (second, third):
        await _ok(desk.write(80_000, order=order))
    await desk.hand(80_000)
    await desk.cancel()

    await desk.pays_back(45_000)

    for path in ("/advertiser-payments/my-payments", "/advertiser-payments"):
        answer = await _ok(as_user(us.bruno if path.endswith("my-payments") else us.admin).get(path))
        rows = answer.get("confirmed") or answer["payments"]
        assert sorted((one["amount"], one["kept_order_number"] or "") for one in rows if one["kind"] == "paid_back") == sorted([
            (-20_000, ""), (-20_000, second.order_number), (-5_000, third.order_number)])


# ----------------------------------------------------------------------------------------------- gold paid back


@pytest.mark.parametrize("gold, who, status, says", [
    (20_001, "admin", 409, "Bruno has had 20,000g in all, so they cannot pay back more."),
    (1, "bruno", 403, "Another admin writes down the gold that you pay back."),
])
async def test_what_cannot_be_paid_back(gold, who, status, says, desk, as_user, us, db_session):  # noqa: F811
    await desk.open()
    await desk.hand(80_000)
    if who == "bruno":  # who got the permission later
        us.bruno.roles, us.bruno.admin_permissions = [*us.bruno.roles, "admin"], [MANAGE_PAYMENTS]
        await db_session.commit()

    answer = await as_user(getattr(us, who)).post("/advertiser-payments/paid-back", json={
        "advertiser_id": str(us.bruno.id), "amount": gold, "had": await desk.had()})

    assert _refusal(answer) == (status, says)


async def test_the_owner_writes_down_what_they_pay_back(desk, as_user, us, monkeypatch, db_session):  # noqa: F811
    """They may be the only admin, as with the rest of the gold of their orders."""
    await desk.open()
    await desk.hand(80_000)
    us.bruno.roles = [*us.bruno.roles, "admin"]
    await db_session.commit()
    monkeypatch.setattr(get_settings(), "owner_discord_id", us.bruno.discord_id)

    await _ok(as_user(us.bruno).post("/advertiser-payments/paid-back", json={"advertiser_id": str(us.bruno.id), "amount": 5_000, "had": 20_000}))


async def test_gold_that_was_paid_back_is_in_the_audit_log(desk, us, db_session):
    await desk.open()
    await desk.hand(80_000)
    await desk.pays_back(5_000)

    entry = await db_session.scalar(select(AuditLog).where(AuditLog.action == AuditAction.GOLD_PAID_BACK))
    assert (entry.resource_name, entry.details, entry.user_id) == ("Bruno", {"amount": 5_000}, us.admin.id)


# ------------------------------------------------------------------------------------------- what is not written down

SAY_WHO = "Say who gave you this gold: its customer or its advertiser. If you do not see that question, load the page again."


@pytest.fixture
def refused(desk):
    """Gold that is not written down: neither the order nor the ledger change."""
    async def look(status: int, says: str, gold: int = 80_000, given_by: str | None = "advertiser", **more) -> None:
        before, ledger = await desk.fresh(), await desk.ledger()
        was = (before.status, before.gold_paid, before.total_gold, before.payment_submitted_at, before.handed_over_at)
        assert _refusal(await desk.write(gold, given_by, **more)) == (status, says)
        order = await desk.fresh()
        assert (order.status, order.gold_paid, order.total_gold, order.payment_submitted_at, order.handed_over_at) == was
        assert await desk.ledger() == ledger
    return look


@pytest.mark.parametrize("side", SIDES)
async def test_an_admin_says_who_gave_the_gold_and_what_they_saw(side, desk, refused):
    """An old page or an old bot does not ask it: 80,000g of the customer would read as the hand-over."""
    await desk.open(side)

    await refused(409, SAY_WHO, given_by=None)
    await refused(409, "Nothing says how much was written down when you looked at this order. Load the page again.", arrived_before=None)
    await desk.hand(40_000)
    await refused(
        409, "40,000g of this order was written down a moment ago. Look at it again before you write more.", 40_000, arrived_before=0)
    await desk.decide("undo")
    await refused(
        409, "The gold of this order changed a moment ago. Look at it again before you write more.", 40_000, arrived_before=40_000)


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("is_marked", [True, False], ids=["with the mark", "without it"])
async def test_the_price_does_not_change_with_the_hand_over(side, is_marked, desk, refused):
    """It would come down to what arrived: the boosters would earn less, and the commission would be owed again."""
    await desk.open(side)
    if is_marked:
        await _ok(desk.paid())

    await refused(409, "Change the price on its own, before the gold is written down.", total_gold=80_000)

    await _ok(desk.write(80_000, total_gold=100_000))  # the one that it has is no change


@pytest.mark.parametrize("side", SIDES)
async def test_gold_that_is_not_there_is_not_of_the_customer_either(side, desk, us, refused):
    await desk.open(side)
    await _ok(desk.paid(us.ana))

    await refused(
        409, "This order says that its gold is with Bruno. If Ana never paid them, close it with Nobody Paid first.", given_by="customer")


@pytest.mark.parametrize("side", SIDES)
async def test_nobody_hands_gold_over_to_themselves(side, desk, us, refused, as_user, db_session):  # noqa: F811
    """He got the permission after he booked it."""
    await desk.open(side)
    await _ok(desk.paid())
    us.bruno.roles, us.bruno.admin_permissions = [*us.bruno.roles, "admin"], [MANAGE_PAYMENTS]
    await db_session.commit()

    await refused(403, GOLD_OF_YOUR_OWN, who=us.bruno)
    for what in ("paid", "not_paid", "covered", "undo", "not_arrived"):
        answer = await as_user(us.bruno).post(f"/admin/hand-overs/{desk.order.order_number}", json={"what": what, "reason": "Mine"})
        assert _refusal(answer) == (403, GOLD_OF_YOUR_OWN)


@pytest.mark.parametrize("side", SIDES)
async def test_no_more_gold_arrives_than_what_is_left(side, desk, refused):
    await desk.open(side)

    await refused(409, "Only 100,000g can arrive for this order.", 100_001)
    await desk.hand(50_000)
    await refused(409, "Only 50,000g can arrive for this order.", 50_001)
    await desk.hand(30_000)
    await refused(
        409, "An admin has all the gold of this order already. What Bruno pays back is written down in Advertiser Payouts.", 20_000)


@pytest.mark.parametrize("side", SIDES)
async def test_an_ordinary_order_has_no_hand_over(side, desk, as_user, us):  # noqa: F811
    await desk.open(side, advertiser_collects=False)

    assert _refusal(await desk.write(80_000)) == (409, "An admin collects the gold of this order, so its customer gives it.")
    assert _refusal(await desk.handed()) == (409, "You do not collect this order. If you have its gold, say it first with I Have the Gold.")
    assert _refusal(await desk.paid()) == (403, "Not authorized")
    assert _refusal(await as_user(us.admin).post(f"/admin/hand-overs/{desk.order.order_number}", json={"what": "paid", "reason": "x"})) == (
        409, "An admin collects the gold of this order.")
    await _ok(desk.write(100_000, None))
    assert (await desk.fresh()).status == OrderStatus.CONFIRMED


# ----------------------------------------------------------------------------------------------- the doors


CONFIRMED_LATER = "The gold of this order is with its advertiser. It is confirmed when an admin with Manage Payments records it."
IN_ITS_PLACE = ("Its advertiser collects the gold of this order. An admin with Manage Payments records what they hand over, or closes it, in "
                "Advertiser Payouts.")
HAS_PAID = ("Ana has paid 100,000g to Bruno already. An admin with Manage Payments records the hand-over first, and then the price can "
            "change.")
STILL_HAS = "Bruno still has 100,000g of this order. Write it down first."


def _to_status(d, status: str):
    return d.admin.post(f"/admin/orders/{d.id}/override-status", json={"status": status, "reason": "By hand"})


DOORS = {
    "Override Status": (lambda d: _to_status(d, "confirmed"), CONFIRMED_LATER),
    "the status": (lambda d: d.admin.patch(f"/orders/{d.id}", json={"status": "confirmed"}), CONFIRMED_LATER),
    "the status in Discord": (lambda d: d.bot.patch(f"/bot/orders/{d.number}", json={"status": "confirmed"}), CONFIRMED_LATER),
    "Confirm Payment": (lambda d: d.admin.post(f"/admin/orders/{d.id}/confirm-payment", json={"without_code": True}), IN_ITS_PLACE),
    "Reject Payment": (lambda d: d.admin.post(f"/admin/orders/{d.id}/reject-payment", json={"reason": "No trade arrived"}), IN_ITS_PLACE),
}
WITH_THE_GOLD = {
    "/admin setprice": (lambda d: d.bot.patch(f"/bot/orders/{d.number}", json={"total_gold": 80_000}), HAS_PAID),
    "a refund by hand": (lambda d: d.admin.post("/transactions", json={**PAYING, "order_id": d.id, "gold_amount": 1, "type": "refund", "arrived_before": d.paid}), None),
    "a refund by hand in Discord": (lambda d: d.bot.post("/bot/transactions", json={
        **PAYING, "order_number": d.number, "gold_amount": 1, "type": "refund", "arrived_before": d.paid,
        "confirmed_by_discord_id": d.us.admin.discord_id}), None),
}


@pytest.fixture
def door(desk, as_user, bot_client, us):  # noqa: F811
    def open_it(do):
        return do(SimpleNamespace(admin=as_user(us.admin), bot=bot_client, id=str(desk.order.id), number=desk.order.order_number, us=us, paid=desk.order.gold_paid or 0))
    return open_it


@pytest.mark.parametrize("name, is_marked", [
    *((name, is_marked) for name in DOORS for is_marked in (True, False)), *((name, True) for name in WITH_THE_GOLD),
])
async def test_the_doors_that_are_shut_while_nobody_of_the_platform_has_the_gold(name, is_marked, desk, door):
    await desk.open()
    if is_marked:
        await _ok(desk.paid())
        if "refund" in name:  # a part of it arrived: it does not go back alone
            await desk.hand(10_000)
    do, says = {**DOORS, **WITH_THE_GOLD}[name]

    status, said = _refusal(await door(do))

    assert (status, said) == (409, says or STILL_HAS.replace("100,000", "90,000"))
    assert (await desk.fresh()).status == OrderStatus.PENDING


@pytest.mark.parametrize("side", SIDES)
async def test_the_refund_of_a_cancelled_order_waits_for_the_hand_over(side, desk, as_user, bot_client, us):  # noqa: F811
    await desk.open()
    await _ok(desk.paid())
    await desk.cancel()

    answer = await (
        as_user(us.admin).post(f"/orders/{desk.order.id}/refund/send", json={"amount": 100_000}) if side == "web" else
        bot_client.post(f"/bot/orders/{desk.order.order_number}/refund/send", json={"amount": 100_000}))

    assert _refusal(answer) == (409, STILL_HAS)


async def test_an_order_that_was_handed_over_does_not_go_back_to_wait_for_its_payment(desk, door):
    await desk.open()
    await desk.hand(80_000)

    assert _refusal(await door(lambda d: _to_status(d, "pending"))) == (
        409, "If its gold has to go back, cancel the order. If the hand-over was a mistake, undo it in Transactions.")


async def test_the_deadline_leaves_alone_whoever_has_the_mark(desk, db_session, us):
    """It would not bring the gold back."""
    await desk.open()
    await _ok(desk.paid(us.ana))
    order = await desk.fresh()
    order.payment_due_at = _now() - timedelta(days=3)
    await db_session.commit()

    await main.run_payment_deadlines(db_session)
    assert (await desk.fresh()).status == OrderStatus.PENDING

    order.payment_submitted_at = None
    await db_session.commit()
    await main.run_payment_deadlines(db_session)
    assert (await desk.fresh()).status == OrderStatus.CANCELLED


# ------------------------------------------------------------------------------------- what the two of them say


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("who", ["ana", "bruno"])
async def test_any_of_the_two_says_that_it_was_paid(who, side, desk, us):
    await desk.open(side)

    await _ok(desk.paid(getattr(us, who)))

    order, view = await desk.fresh(), await desk.view()
    assert order.gold_with_advertiser and order.gold_paid == 0 and await desk.ledger() == []
    assert (order.collected_at is None) == (who == "ana") == view["only_customer_says"]
    assert (view["state"], view["left"], view["is_late"]) == ("to_hand_over", 80_000, False)
    assert datetime.fromisoformat(view["before"]) - datetime.fromisoformat(view["since"]) == timedelta(hours=24)
    assert _refusal(await desk.paid(us.ana)) == _refusal(await desk.paid()) == (409, "It was said already that this order is paid.")


@pytest.mark.parametrize("side", SIDES)
async def test_the_advertiser_says_that_they_handed_it_over(side, desk, us):
    await desk.open(side)
    await _ok(desk.paid(us.ana))
    assert _refusal(await desk.handed(us.ana)) == (403, "Not authorized")

    await _ok(desk.handed())

    order, view = await desk.fresh(), await desk.view()
    assert (view["state"], view["only_customer_says"], view["is_late"]) == ("handed_over", False, False)
    assert order.gold_with_advertiser and order.collected_at and order.handed_over_at
    assert _refusal(await desk.handed()) == (409, "You said it already. An admin is checking it.")
    await desk.hand(50_000)  # what he said was about this part
    assert (await desk.view())["state"] == "to_hand_over"
    await _ok(desk.handed())
    await desk.hand(30_000)
    assert _refusal(await desk.handed()) == (409, "An admin has the gold of this order already.")


async def test_whoever_handed_it_over_at_once_says_it_once(desk):
    await desk.open()

    await _ok(desk.handed())

    order = await desk.fresh()
    assert order.hand_over_state.value == "handed_over" and order.collected_at == order.handed_over_at


async def test_nobody_asks_the_advertiser_for_their_role(desk, us, db_session, bot_client):
    """It is their order, and they can lose it with the gold in their hands."""
    await desk.open()
    us.bruno.roles, us.bruno.role = ["customer"], UserRole.CUSTOMER
    await db_session.commit()

    await _ok(desk.paid())
    said = await _ok(bot_client.get(f"/bot/orders/{desk.order.order_number}/hand-over", params={"discord_id": us.bruno.discord_id}))
    assert (said["state"], said["customer"], said["left"], _name(said["to"])) == ("to_hand_over", "Ana", 80_000, "Goldvault-Draenor")
    await _ok(desk.handed())


SAID = "paid_advertiser"
TOO_LATE = "This cannot be said of this order any more. If something is wrong, tell an admin with /ticket in Discord."


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("who", ["ana", "bruno"])
@pytest.mark.parametrize("since", ["moved", "cancelled"])
async def test_it_can_be_said_afterwards_that_it_had_been_paid(since, who, side, desk, us, places, as_user, db_session):  # noqa: F811
    """Ana trades the gold and presses nothing, and a minute later an admin collects the order or somebody cancels it."""
    await desk.open(side)
    if since == "moved":
        await _ok(as_user(us.admin).delete(f"{LIST}/{places.bank.id}"))
        assert (await desk.fresh()).hand_over_state.value == "moved"
    else:
        await desk.cancel()
        assert (await desk.fresh()).hand_over_state.value == "closed"
    said = await desk.customer_reads()
    assert said["collected_by"]["can_say_paid"] and (await desk.view())["can_say_paid"]

    await _ok(desk.paid(getattr(us, who), **({SAID: True} if who == "ana" else {})))

    order = await desk.fresh()
    assert order.advertiser_collects and order.gold_with_advertiser
    assert (await desk.customer_reads())["collected_by"]["has"] == 100_000
    listed = (await _ok(as_user(us.admin).get("/admin/hand-overs")))["orders"]
    assert [(one["order_number"], one["advertiser"]["name"], one["customer"]) for one in listed] == [(order.order_number, "Bruno", "Ana")]
    assert [listed[0][name] for name in ("service_id", "bundle_id", "booster_id", "required_boosters")] == [
        order.service_id and str(order.service_id), None, None, 1]  # for how many its roll opens


async def test_a_customer_who_pays_the_platform_afterwards_says_it_as_always(desk, us, places, as_user):  # noqa: F811
    """The order is an ordinary one, and its button is the one of always."""
    await desk.open()
    await _ok(as_user(us.admin).delete(f"{LIST}/{places.bank.id}"))

    await _ok(desk.paid(us.ana))

    order = await desk.fresh()
    assert (order.advertiser_collects, order.gold_with_advertiser, order.payment_submitted_at is not None) == (False, False, True)
    assert _refusal(await desk.paid(us.ana, **{SAID: True})) == (409, TOO_LATE)
    # Only an admin says now that it was Bruno who was paid
    await desk.decide("paid", "She shows a screenshot")
    assert (await desk.fresh()).gold_with_advertiser


async def test_what_was_not_found_before_does_not_shut_the_door_of_a_cancelled_order(desk, us):
    await desk.open()
    await _ok(desk.paid(us.ana))
    await desk.decide("not_paid", "She had the wrong character")
    order = await desk.fresh()
    assert (order.payment_rejection_reason, order.hand_over_state.value) == ("She had the wrong character", "to_collect")
    assert order.payment_due_at > _now() + timedelta(hours=23) and _name(order.pay_to) == "Brunobank-Ragnaros"
    await desk.cancel()

    await _ok(desk.paid(us.ana, **{SAID: True}))
    await desk.decide("not_paid", "It was another order")

    # Now an admin has looked at it since it was cancelled
    assert _refusal(await desk.paid(us.ana, **{SAID: True})) == (
        409, "An admin has looked at the gold of this order already. Tell them with /ticket in Discord.")
    assert not (await desk.customer_reads())["collected_by"]["can_say_paid"]
    await desk.decide("paid", "She was right")  # and only an admin changes it
    assert (await desk.fresh()).gold_with_advertiser


async def test_gold_that_somebody_wrote_down_is_not_said_again(desk, us):
    await desk.open()
    await desk.customer_gives(40_000)

    assert _refusal(await desk.paid(us.ana, **{SAID: True})) == (409, TOO_LATE)
    await desk.cancel()
    assert _refusal(await desk.paid(us.ana, **{SAID: True})) == (409, TOO_LATE)


async def test_nobody_else_says_it(desk, us):
    await desk.open()

    assert _refusal(await desk.paid(us.boris)) == _refusal(await desk.handed(us.boris)) == (403, "Not authorized")


# ------------------------------------------------------------------------------------- what else an admin can say


@pytest.fixture
def decides(desk, as_user, us):  # noqa: F811
    def ask(what: str, reason: str = "I looked"):
        return as_user(us.admin).post(f"/admin/hand-overs/{desk.order.order_number}", json={"what": what, "reason": reason})
    return ask


async def test_a_hand_over_that_did_not_arrive_waits_again(desk, decides):
    await desk.open()
    await _ok(desk.handed())
    since = (await desk.fresh()).payment_submitted_at

    row = await _ok(decides("not_arrived"))

    order = await desk.fresh()
    assert (row["hand_over"]["state"], order.handed_over_at, order.payment_submitted_at) == ("to_hand_over", None, since)
    assert _refusal(await decides("not_arrived")) == (409, "Its advertiser does not say that they handed it over.")


async def test_nobody_paid_an_order_that_an_admin_had_taken(desk, us, places, as_user, decides):  # noqa: F811
    await desk.open()
    await _ok(as_user(us.admin).delete(f"{LIST}/{places.bank.id}"))
    until = (await desk.fresh()).stopped_collecting_at
    await _ok(desk.paid(us.ana, **{SAID: True}))

    await _ok(decides("not_paid"))

    order = await desk.fresh()
    assert (order.hand_over_state.value, order.stopped_collecting_at, _name(order.pay_to)) == ("moved", until, "Goldvault-Draenor")


async def test_an_order_of_which_a_part_arrived_was_paid_by_somebody(desk, decides):
    await desk.open()
    await desk.hand(10_000)

    assert _refusal(await decides("not_paid")) == (
        409, "10,000g of this order has arrived, so somebody paid it. If it has to end, cancel it.")


@pytest.mark.parametrize("what, says", [
    ("not_paid", "This order does not say that its gold is with its advertiser."),
    ("covered", "Only the gold of a cancelled order that is with its advertiser can be given back by the platform."),
    ("not_arrived", "Its advertiser does not say that they handed it over."), ("undo", "No gold is written down in this order."),
])
async def test_what_an_admin_cannot_say_of_an_order_that_nobody_paid(what, says, desk, decides):
    await desk.open()

    assert _refusal(await decides(what)) == (409, says)


async def test_the_platform_starts_no_order_with_gold_that_it_has_not(desk, decides):
    await desk.open()
    await _ok(desk.paid())

    assert _refusal(await decides("covered"))[0] == 409
    assert _refusal(await decides("paid")) == (409, "This order says already that its gold is with its advertiser.")


@pytest.mark.parametrize("then", ["handed over", "given back"])
async def test_an_admin_does_not_say_that_it_was_paid_when_there_is_gold(then, desk, decides):
    await desk.open()
    await desk.hand(80_000)
    if then == "given back":
        await desk.cancel()
        await desk.give_back(100_000)

    assert _refusal(await decides("paid")) == (409, "An admin has gold of this order, or it has gone on. Look at it again.")


@pytest.mark.parametrize("reason", ["", "   ", None])
async def test_an_admin_always_says_why(reason, desk, us, as_user):  # noqa: F811
    await desk.open()
    await _ok(desk.paid())

    answer = await as_user(us.admin).post(f"/admin/hand-overs/{desk.order.order_number}", json={"what": "not_paid", "reason": reason})

    assert answer.status_code == 422 and (await desk.fresh()).gold_with_advertiser


@pytest.mark.parametrize("granted, status", [(["MANAGE_ORDERS"], 403), ([MANAGE_PAYMENTS], 200)])
async def test_only_who_manages_the_payments_sees_and_decides(granted, status, desk, account, as_user):  # noqa: F811
    await desk.open()
    await _ok(desk.paid())
    someone = as_user(await account("Someone", "admin", role=UserRole.ADMIN, admin_permissions=granted))

    assert (await someone.get("/admin/hand-overs")).status_code == status
    assert (await someone.post(f"/admin/hand-overs/{desk.order.order_number}", json={"what": "not_paid", "reason": "No"})).status_code == status


# ------------------------------------------------------------------------------- when they may not collect any more


async def _removed(w):
    await _ok(w.admin.delete(f"{LIST}/{w.places.bank.id}"))


async def _turned_off(w):
    await _ok(w.admin.patch(f"{LIST}/{w.places.bank.id}", json={"is_active": False}))


async def _without_the_role(w):
    w.us.bruno.roles, w.us.bruno.role = ["customer"], UserRole.CUSTOMER


async def _banned(w):
    w.us.bruno.is_banned = True


async def _an_admin_of_the_payments(w):
    w.us.bruno.roles, w.us.bruno.admin_permissions = [*w.us.bruno.roles, "admin"], [MANAGE_PAYMENTS]


async def _late(w):
    since = _now() - timedelta(hours=25)
    await w.made(payment_submitted_at=since, collected_at=since, character_name="Late")


@pytest.mark.parametrize("change", [_removed, _turned_off, _without_the_role, _banned, _an_admin_of_the_payments, _late],
                         ids=lambda one: one.__name__.strip("_"))
async def test_the_orders_that_nobody_paid_go_to_an_admin(change, booked, made, places, us, as_user, db_session):  # noqa: F811
    order = await booked()
    paid = await made(payment_submitted_at=_now(), character_name="Paid")
    order.payment_due_at = _now() + timedelta(hours=1)
    await db_session.commit()

    await change(SimpleNamespace(admin=as_user(us.admin), places=places, us=us, made=made))
    await db_session.commit()
    for _ in range(2):
        await main.run_payment_deadlines(db_session)

    for one in (order, paid, us.bruno):
        await db_session.refresh(one)
    assert (order.advertiser_collects, order.hand_over_state.value, _name(order.pay_to)) == (False, "moved", "Goldvault-Draenor")
    assert order.stopped_collecting_at and order.payment_due_at > _now() + timedelta(hours=23)  # the whole time to pay
    assert (order.advertiser_id, order.advertiser_commission_rate_bp) == (us.bruno.id, 2000)  # and his commission, later
    assert paid.gold_with_advertiser and not paid.stopped_collecting_at  # it is still his to hand over
    steps = [entry.details["step"] for entry in await db_session.scalars(
        select(AuditLog).where(AuditLog.action == AuditAction.HAND_OVER, AuditLog.resource_id == str(order.id)))]
    assert steps == ["moved"]


async def test_the_orders_of_the_others_stay_with_them(booked, places, us, account, as_user, db_session):  # noqa: F811
    clara = await account("Clara", "advertiser", role=UserRole.ADVERTISER)
    db_session.add(_receiver({**BANK, "character_name": "Clarabank"}, clara))
    await db_session.commit()
    order, hers = await booked(), await booked(who=clara)

    await _ok(as_user(us.admin).delete(f"{LIST}/{places.bank.id}"))
    await main.run_payment_deadlines(db_session)

    for one in (order, hers):
        await db_session.refresh(one)
    assert (order.advertiser_collects, hers.advertiser_collects) == (False, True)


@pytest.mark.parametrize("how", ["ban", "role"])
async def test_an_admin_who_takes_an_advertiser_out_reads_what_they_have(how, desk, us, as_user, made):  # noqa: F811
    await desk.open()
    await desk.hand(80_000)
    await desk.cancel()  # he owes 20,000g
    await made(payment_submitted_at=_now(), character_name="Second")
    await made(payment_submitted_at=_now(), character_name="Third", gold_paid=30_000)

    if how == "ban":
        said = await _ok(as_user(us.admin).post(f"/admin/users/{us.bruno.id}/ban"))
    else:
        said = await _ok(as_user(us.admin).patch(f"/admin/users/{us.bruno.id}", json={"roles": ["customer"]}))

    assert said["has_gold"] == "Bruno has 170,000g of 1 customer, and owes 20,000g. See Advertiser Payouts."
    listed = {one["id"]: one for one in (await _ok(as_user(us.admin).get("/admin/advertiser-earnings")))["advertisers"]}
    bruno = listed[str(us.bruno.id)]  # with no order that goes on
    assert (bruno["owes"], bruno["is_banned"], bruno["is_advertiser"]) == (20_000, how == "ban", how == "ban")


async def test_an_admin_who_takes_somebody_else_out_reads_as_always(us, as_user, account):  # noqa: F811
    nadia = await account("Nadia", "advertiser", role=UserRole.ADVERTISER)

    assert (await _ok(as_user(us.admin).patch(f"/admin/users/{nadia.id}", json={"roles": ["customer"]})))["has_gold"] is None
    assert (await _ok(as_user(us.admin).post(f"/admin/users/{nadia.id}/ban")))["has_gold"] is None


# ------------------------------------------------------------------------------------------------ who reads what


@pytest.fixture
async def on_every_page(desk, us, as_user, bot_client, db_session):  # noqa: F811
    """An order that was handed over with Boris in it, and everything that each one can read of it."""
    await desk.open()
    await desk.hand(80_000)
    await _ok(as_user(us.admin).post(f"/admin/orders/{desk.order.id}/assign", params={"booster_id": str(us.boris.id)}))
    order = await desk.fresh()

    async def read(who: User) -> dict:
        web, said = as_user(who), {}
        for path in (f"/orders/lookup/{order.order_number}", f"/orders/{order.id}", "/orders/", f"/transactions/order/{order.order_number}",
                     f"/orders/{order.id}/history"):
            answer = await web.get(path)
            said[path] = answer.json() if answer.status_code == 200 else None
        for path in (f"/bot/orders/{order.order_number}/payment", f"/bot/orders/{order.order_number}"):  # the tickets, and Payment Info
            said[path] = await _ok(bot_client.get(path))
        return said
    return read


def _amounts(said: dict, *gold: int) -> set[str]:
    """Which of these amounts are in what somebody read, as whole numbers: a random id can have the same digits in the middle."""
    return {str(one) for one in gold if re.search(rf"(?<!\w){one}(?!\w)", json.dumps(said))}


async def test_the_customer_never_reads_the_commission(on_every_page, us, desk):
    said = await on_every_page(us.ana)

    text = json.dumps(said)
    assert _amounts(said, 20_000, 80_000) == set() and "hand_over\": {" not in text and KEPT not in text
    who = said[f"/orders/lookup/{desk.order.order_number}"]["collected_by"]
    assert (who["name"], who["has"], who["can_say_paid"]) == ("Bruno", 0, False)
    assert said[f"/transactions/order/{desk.order.order_number}"] == []


async def test_a_booster_reads_nothing_of_it(on_every_page, us, desk):
    said = await on_every_page(us.boris)

    lookup = said[f"/orders/lookup/{desk.order.order_number}"]
    assert "hand_over" not in lookup and "collected_by" not in lookup and "verification_code" not in lookup
    text = json.dumps(said)
    assert desk.order.verification_code not in text and KEPT not in text and _amounts(said, 20_000) == set()
    assert said[f"/orders/{desk.order.id}"]["hand_over"] is None
    assert said[f"/transactions/order/{desk.order.order_number}"] == []


async def test_the_advertiser_reads_the_code_of_the_orders_that_they_collect(desk, us, as_user, booked, db_session):  # noqa: F811
    await desk.open()
    ordinary = await booked(advertiser_collects=False, character_name="Ordinary")
    bruno = as_user(us.bruno)

    said = await _ok(desk.paid())  # the answer of the button is the one of their page
    assert said["hand_over"]["code"] == desk.order.verification_code
    for answer in (said, await _ok(bruno.get(f"/orders/lookup/{desk.order.order_number}")), await _ok(bruno.get(f"/orders/{desk.order.id}"))):
        assert not {"refund", "payment_rejection_reason", "loyalty_discount_gold", "affiliate_balance_used", "collected_by"} & answer.keys()
    page = await bruno.get(f"/orders/lookup/{ordinary.order_number}")
    assert ordinary.verification_code not in page.text and "hand_over" not in page.json()

    # Nor of one that an admin collects since
    order = await desk.fresh()
    order.advertiser_collects, order.stopped_collecting_at, order.payment_submitted_at = False, _now(), None
    await db_session.commit()
    assert "code" not in await desk.view()


async def test_the_lists_say_where_the_gold_is(desk, us, as_user, bot_client, booked):  # noqa: F811
    """And the ones whose gold they have come first."""
    await desk.open()
    await _ok(desk.paid())
    newer = await booked(advertiser_collects=False, character_name="Newer")

    web = (await _ok(as_user(us.bruno).get("/advertiser/orders")))["orders"]
    discord = (await _ok(bot_client.get(f"/bot/advertiser/orders/{us.bruno.discord_id}")))["orders"]

    for listed in (web, discord):
        assert [one["order_number"] for one in listed] == [desk.order.order_number, newer.order_number]
        assert listed[1]["hand_over"] is None and listed[0]["hand_over"].keys() == {"state", "is_cancelled", "kept", "left", "before", "is_late"}
        assert (listed[0]["hand_over"]["state"], listed[0]["hand_over"]["left"]) == ("to_hand_over", 80_000)
    theirs, = [one for one in (await _ok(as_user(us.ana).get("/orders/", params={"my_orders": True})))["orders"]
               if one["order_number"] == desk.order.order_number]
    assert (theirs["collected_by"]["has"], theirs["hand_over"]) == (100_000, None)
    admins, = [one for one in (await _ok(as_user(us.admin).get("/orders/")))["orders"] if one["order_number"] == desk.order.order_number]
    assert (admins["collected_by"]["name"], admins["hand_over"]["state"]) == ("Bruno", "to_hand_over")
    bot, = [one for one in (await _ok(bot_client.get("/bot/orders", params={"status": "pending"})))["orders"]
            if one["order_number"] == desk.order.order_number]
    assert bot["collected_by"]["has"] == 100_000


async def test_the_earnings_say_what_to_hand_over_and_where_they_collect(desk, us, as_user, bot_client):  # noqa: F811
    await desk.open()
    await _ok(desk.paid())
    web, discord = as_user(us.bruno), f"/bot/advertiser/earnings/{us.bruno.discord_id}"

    for earnings in (await _ok(web.get("/advertiser/earnings")), await _ok(bot_client.get(discord))):
        assert (earnings["to_hand_over"], earnings["owes"], earnings["pay_back_to"]) == ({"gold": 80_000, "orders": 1}, 0, None)
    assert [_name(one) for one in (await _ok(web.get("/advertiser/earnings")))["collects_in"]] == ["Brunobank-Ragnaros"]

    await _ok(desk.handed())  # it is of the admins now
    assert (await _ok(web.get("/advertiser/earnings")))["to_hand_over"] == {"gold": 0, "orders": 0}
    await desk.hand(80_000)
    await desk.cancel()
    for earnings in (await _ok(web.get("/advertiser/earnings")), await _ok(bot_client.get(discord))):
        assert (earnings["owes"], _name(earnings["pay_back_to"])) == (20_000, "Goldvault-Draenor")


async def test_an_order_of_somebody_else_has_no_hand_over(desk, us, bot_client):
    await desk.open()
    path = f"/bot/orders/{desk.order.order_number}/hand-over"

    for stranger in (us.ana.discord_id, us.boris.discord_id, "912345678901234567"):
        assert _refusal(await bot_client.get(path, params={"discord_id": stranger})) == (404, "Order not found")


async def test_the_ticket_reads_who_collects(desk, us, bot_client):
    await desk.open()
    path = f"/bot/orders/{desk.order.order_number}/payment"

    before = await _ok(bot_client.get(path))
    assert (before["left"], _name(before["pay_to"]), before["collected_by"]["name"], before["collected_by"]["has"]) == (
        100_000, "Brunobank-Ragnaros", "Bruno", 0)
    await _ok(desk.paid(us.ana))
    after = await _ok(bot_client.get(path))
    assert (after["left"], after["is_sent"], after["code"], after["collected_by"]["has"]) == (0, True, None, 100_000)
    gold = await _ok(bot_client.get(f"/bot/orders/{desk.order.order_number}/gold"))
    assert (gold["hand_over"]["left"], gold["hand_over"]["keep"], gold["collected_by"]["name"]) == (80_000, 20_000, "Bruno")
    order = await _ok(bot_client.get(f"/bot/orders/{desk.order.order_number}"))  # /my-status: the customer reads what it says
    assert (order["collected_by"]["name"], order["collected_by"]["has"], order["hand_over"]) == ("Bruno", 100_000, None)


async def test_whoever_says_that_it_was_paid_reads_how_the_order_is(desk, us, bot_client):
    """The answer of the button is another one if it was cancelled meanwhile: that gold comes back."""
    await desk.open("discord")
    assert (await _ok(desk.paid(us.ana)))["status"] == "pending"
    await desk.decide("not_paid")
    await desk.cancel()

    said = await _ok(desk.paid(us.ana, paid_advertiser=True))

    assert (said["status"], said["collected_by"]["has"]) == ("cancelled", 100_000)


@pytest.mark.parametrize("how, name, has, kept", [
    ("nobody paid", "Bruno", 0, 0), ("he has it", "Bruno", 100_000, 0), ("a part arrived", "Bruno", 50_000, 0),
    ("an admin has it", "Bruno", 0, 20_000), ("ordinary", None, None, None),
])
async def test_an_admin_who_cancels_in_discord_reads_where_the_gold_is(how, name, has, kept, desk, bot_client):
    """Whoever manages the orders cannot read the gold of one (BotGold), and has to know that some has to go back."""
    await desk.open(advertiser_collects=how != "ordinary")
    if how not in ("nobody paid", "ordinary"):
        await _ok(desk.paid())
    if arrives := {"a part arrived": 50_000, "an admin has it": 80_000}.get(how):
        await desk.hand(arrives)

    said = await _ok(bot_client.patch(f"/bot/orders/{desk.order.order_number}", json={"status": "cancelled", "reason": "The raid is closed"}))

    assert {"success": True, "order_number": desk.order.order_number, "status": "cancelled"}.items() <= said.items()
    if how == "ordinary":
        assert len(said) == 3
    else:
        assert (said["collected_by"]["name"], said["collected_by"]["has"], said["kept"]) == (name, has, kept)


async def test_the_list_of_what_has_to_be_collected_or_handed_over(desk, us, bot_client, booked, made):
    """/hand-over without a number. It is whole, also if they have booked many others since."""
    path = f"/bot/advertiser/orders/{us.bruno.discord_id}"
    await desk.open()
    unpaid = await booked(character_name="Unpaid")
    for order in (await booked(character_name="Arrived"), desk.order):
        await _ok(desk.write(80_000 if order is not desk.order else 50_000, order=order))
    cancelled = await made(status=OrderStatus.CANCELLED, payment_submitted_at=_now(), character_name="Cancelled")
    await made(status=OrderStatus.CANCELLED, character_name="Closed")
    for number in range(21):
        await made(advertiser_collects=False, character_name=f"Ordinary{'abcdefghijklmnopqrstu'[number]}")

    listed = (await _ok(bot_client.get(path, params={"to_do": True})))["orders"]

    assert [(one["order_number"], one["hand_over"]["state"], one["hand_over"]["left"]) for one in listed] == [
        (cancelled.order_number, "to_hand_over", 100_000), (desk.order.order_number, "to_hand_over", 30_000),
        (unpaid.order_number, "to_collect", 80_000)]
    assert len((await _ok(bot_client.get(path)))["orders"]) == 20


async def test_the_list_of_the_admins_has_what_their_page_needs(desk, us, as_user, made):  # noqa: F811
    """An admin who only manages the payments cannot open the page of an order."""
    await desk.open()
    await _ok(desk.paid(us.ana))
    late = await made(payment_submitted_at=_now() - timedelta(hours=30), character_name="Late")
    given_back = await made(status=OrderStatus.CANCELLED, gold_paid=100_000, handed_over_at=_now(), character_name="Cancelled")
    await made(status=OrderStatus.CONFIRMED, gold_paid=100_000, handed_over_at=_now(), character_name="Done")
    goldie = as_user(us.goldie)
    assert (await goldie.get(f"/orders/{late.id}")).status_code == 403

    listed = (await _ok(goldie.get("/admin/hand-overs")))["orders"]

    assert [one["order_number"] for one in listed] == [late.order_number, desk.order.order_number, given_back.order_number]
    assert [(one["hand_over"]["state"], one["hand_over"]["is_late"]) for one in listed] == [
        ("to_hand_over", True), ("to_hand_over", False), ("arrived", False)]
    assert listed[0]["hand_over"]["code"] == late.verification_code
    assert listed[2]["refund"]["status"] == "pending"


# ------------------------------------------------------------------------------------------------ the migration

MIGRATION = Path(__file__).parent.parent / "alembic" / "versions" / "074_advertiser_collects.py"


def _in_migration(name: str):
    """Under pytest the ``alembic/`` folder of the project hides the package that the migration imports."""
    for node in ast.parse(MIGRATION.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and node.targets[0].id == name:
            return ast.literal_eval(node.value)
    raise AssertionError(f"{name} not found in the migration")


async def test_going_back_is_refused_while_an_advertiser_has_the_gold_of_a_customer(desk, us, booked, db_session):
    await desk.open()
    await _ok(desk.paid())
    unpaid = await booked(character_name="Unpaid")
    kept = await booked(character_name="Kept")
    await _ok(desk.write(80_000, order=kept))

    refuses, *rest = _in_migration("DOWNGRADE")
    with pytest.raises(DBAPIError, match="An advertiser has the gold of an order"):
        async with db_session.begin_nested():
            await db_session.execute(text(refuses))

    await desk.hand(80_000)
    for statement in (refuses, *rest):
        await db_session.execute(text(statement))
    # Nobody goes on being told to pay him. What was paid stays, and so does what he has had
    rows = dict((await db_session.execute(text("SELECT order_number, pay_to_character FROM orders"))).all())
    assert (rows[unpaid.order_number], rows[kept.order_number]) == (None, "Goldvault")
    assert (await db_session.execute(text("SELECT character_name FROM gold_receivers"))).scalars().all() == ["Goldvault"]
    assert await db_session.scalar(text("SELECT sum(amount) FROM advertiser_payments WHERE status = 'confirmed'")) == 40_000

    for statement in _in_migration("UPGRADE"):
        await db_session.execute(text(statement))
    assert await db_session.scalar(text("SELECT count(*) FROM orders WHERE advertiser_collects")) == 0


@pytest.mark.parametrize("statement", [
    "UPDATE orders SET advertiser_collects = true, advertiser_id = NULL", "UPDATE orders SET advertiser_commission_rate_bp = NULL",
    "UPDATE advertiser_payments SET amount = 0", "UPDATE advertiser_payments SET paid_back_order_id = kept_order_id",
])
async def test_the_database_refuses_what_cannot_be(statement, desk, db_session):
    await desk.open()
    await desk.hand(80_000)

    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            await db_session.execute(text(statement))
