"""The characters that receive the gold of the customers: a list that the admins of the payments fill, by region and faction.

Covers:
- Only they change it, with the names that the game takes, and all of them hear of each change and find it in the audit log
- An order shows the first one that is on for its region and faction, whatever made the order, and keeps the one that it showed
- Without one, the customer waits for an admin in the ticket. When there is one, the orders that were waiting get it and say it,
  with the whole time to pay. Whoever says that they paid already is not called to pay again
- The code and the character are for the customer and for the ticket where they pay, and for nobody else in the order
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import delete, select, update

from app import main
from app.config import get_settings
from app.models.audit import AuditAction, AuditLog
from app.models.gold_receiver import GoldReceiver
from app.models.notification import Notification
from app.models.order import BoosterRole, Faction, Order, OrderBooster, OrderBoosterStatus, OrderStatus, Region
from app.models.user import UserRole
from app.permissions import ALL_PERMISSIONS
from app.routers.admin import gold_receivers
from app.services import bot_webhook
from tests.test_order_price import CHARACTER, _order
from tests.test_roll_expiry import _new_order, _now
from tests.test_team_invitations import _messages, _ok, _refusal, as_user, pages, person, pushes  # noqa: F401  fixtures
from tests.test_who_hears import emails, told  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

LIST = "/admin/gold-receivers"
NEW = {"region": "eu", "faction": "horde", "character_name": "Bankalt", "character_realm": "Draenor"}
SHOWN = {"character": "Bankalt", "realm": "Draenor", "region": "eu", "faction": "horde"}


@pytest.fixture
def add(admin_client):
    async def do(**changes) -> dict:
        return await _ok(admin_client.post(LIST, json={**NEW, **changes}))
    return do


@pytest.fixture
def waiting(db_session, customer_user, test_service):
    """An order that has to be paid, of before there was a list."""
    async def make(**changes) -> Order:
        order = _new_order(customer_user.id, test_service.id, ends_in_seconds=None)
        order.status = OrderStatus.PENDING
        for name, value in changes.items():
            setattr(order, name, value)
        db_session.add(order)
        await db_session.commit()
        return order
    return make


async def _pays_to(db_session, order: Order) -> str | None:
    await db_session.refresh(order)
    return order.pay_to and f"{order.pay_to['character']}-{order.pay_to['realm']}"


# ------------------------------------------------------------------------------------------ the list of the panel


async def test_the_panel_lists_them_and_what_is_missing(add, admin_client, waiting):
    await waiting(faction=Faction.ALLIANCE, region=Region.US)
    await waiting(faction=Faction.ALLIANCE, region=Region.US, gold_paid=100_000)  # there is nothing left to pay
    first = await add()
    second = await add(character_name="Otherbank")

    read = await _ok(admin_client.get(LIST))

    assert [(one["character_name"], one["is_active"], one["is_shown"]) for one in read["receivers"]] == [
        ("Bankalt", True, True), ("Otherbank", True, False),
    ]
    assert [one["id"] for one in read["receivers"]] == [first["id"], second["id"]]
    missing = {(one["region"], one["faction"]): one["waiting"] for one in read["missing"]}
    assert ("eu", "horde") not in missing and len(missing) == 7
    assert (missing["us", "alliance"], missing["us", "horde"]) == (1, 0)


@pytest.mark.parametrize("granted, status", [(["MANAGE_PAYMENTS"], 200), (["MANAGE_ORDERS", "MANAGE_USERS"], 403)])
async def test_only_who_manages_the_payments_changes_the_list(granted, status, as_user, person, add):  # noqa: F811
    one = await add()
    who = as_user(await person("Clerk", "admin", role=UserRole.ADMIN, admin_permissions=granted))

    answers = [
        await who.get(LIST), await who.post(LIST, json={**NEW, "character_name": "Mine"}),
        await who.patch(f"{LIST}/{one['id']}", json={"is_active": False}), await who.delete(f"{LIST}/{one['id']}"),
    ]

    assert [answer.status_code for answer in answers] == [status] * 4


@pytest.mark.parametrize("wrong, says", [
    ({"character_name": "B"}, "name of a character"), ({"character_name": "[Character Name]"}, "name of a character"),
    ({"character_name": "Goldbank2"}, "name of a character"), ({"character_name": "Goldbank-Draenor"}, "Its realm goes apart"),
    ({"character_realm": "<b>"}, "realm"), ({"region": "moon"}, None), ({"faction": "pandaren"}, None),
])
async def test_the_names_follow_the_rules_of_the_game(wrong, says, admin_client, db_session):
    answer = await admin_client.post(LIST, json={**NEW, **wrong})

    assert answer.status_code == 422 and (says is None or says in answer.text), answer.text
    assert (await db_session.scalars(select(GoldReceiver))).all() == []


async def test_the_same_character_added_twice_at_once_is_there_once(db_session, session_factory, admin_user):
    """Turning off one of the two would leave the other one on, and the gold would go on arriving there."""
    async def one(session):
        return await gold_receivers.add_receiver(
            gold_receivers.ReceiverCreate(**NEW), SimpleNamespace(client=None), BackgroundTasks(), admin_user, session,
        )
    try:
        async with session_factory() as first, session_factory() as second:
            first.add(GoldReceiver(**{**NEW, "region": Region.EU, "faction": Faction.HORDE, "character_name": "BANKALT"}))
            await first.flush()  # it is not saved yet, so nobody else sees it
            waiting = asyncio.create_task(one(second))
            await asyncio.wait({waiting}, timeout=1)
            await first.commit()

            with pytest.raises(HTTPException) as refused:
                await asyncio.wait_for(waiting, timeout=10)
            assert (refused.value.status_code, refused.value.detail) == (409, "That character is already in the list for EU Horde")
    finally:
        async with session_factory() as session:
            await session.execute(delete(GoldReceiver))
            await session.commit()


async def test_a_name_is_kept_as_the_game_writes_it(add):
    one = await add(character_name="  Mígüel ", character_realm="Aggra (Português)")

    assert (one["character_name"], one["character_realm"]) == ("Mígüel", "Aggra (Português)")


async def test_the_same_character_is_not_there_twice(add, admin_client):
    await add()

    refused = await admin_client.post(LIST, json={**NEW, "character_name": "BANKALT"})

    assert _refusal(refused) == (409, "That character is already in the list for EU Horde")
    await add(faction="alliance")  # in another list it can be


async def test_what_is_not_there_is_not_found(admin_client):
    for answer in (
        await admin_client.patch(f"{LIST}/{uuid.uuid4()}", json={"is_active": False}), await admin_client.delete(f"{LIST}/{uuid.uuid4()}"),
    ):
        assert answer.status_code == 404


# ---------------------------------------------------------------------------- everybody who can change it hears of it


@pytest.mark.parametrize("change, says, action", [
    ("add", "An admin added Bankalt-Draenor to the characters that receive the gold of EU Horde. New orders there are paid to "
            "Bankalt-Draenor now.", "added"),
    ("off", "An admin turned off Bankalt-Draenor, a character that receives the gold of EU Horde. New orders there are paid to "
            "Otherbank-Draenor now.", "turned off"),
    ("on", "An admin turned on Bankalt-Draenor, a character that receives the gold of EU Horde. New orders there are paid to "
           "Bankalt-Draenor now.", "turned on"),
    ("remove", "An admin removed Bankalt-Draenor from the characters that receive the gold of EU Horde. New orders there are "
               "paid to Otherbank-Draenor now.", "removed"),
    ("the last one", "An admin removed Bankalt-Draenor from the characters that receive the gold of EU Horde. There is none "
                     "now: the customers of new orders wait for an admin in their ticket.", "removed"),
])
async def test_each_change_is_told_to_every_admin_of_the_payments(
    change, says, action, add, admin_client, admin_user, as_user, person, db_session, told, pages,  # noqa: F811
):
    """Whoever changes the list sends the gold of every customer somewhere else."""
    clerk = await person("Clerk", "admin", role=UserRole.ADMIN, admin_permissions=["MANAGE_PAYMENTS"])
    recruiter = await person("Recruiter", "admin", role=UserRole.ADMIN, admin_permissions=["MANAGE_RECRUITMENT"])
    former = await person("Former", "admin", role=UserRole.ADMIN, admin_permissions=ALL_PERMISSIONS, is_banned=True)
    if change != "add":
        one = await add()
        if change != "the last one":
            await add(character_name="Otherbank")
        if change == "on":
            await _ok(admin_client.patch(f"{LIST}/{one['id']}", json={"is_active": False}))
    page = await pages(clerk)
    told.clear()

    if change == "add":
        await add()
    elif change in ("on", "off"):
        await _ok(admin_client.patch(f"{LIST}/{one['id']}", json={"is_active": change == "on"}))
    else:
        await _ok(admin_client.delete(f"{LIST}/{one['id']}"))

    async def bell(who):
        return (await db_session.scalars(
            select(Notification.message).where(Notification.user_id == who.id).order_by(Notification.created_at.desc()).limit(1)
        )).first()
    assert (await bell(clerk), await bell(admin_user)) == (says, says)  # also whoever did it: it could be somebody with their session
    assert await bell(recruiter) is None and await bell(former) is None
    in_discord = told.of("notification")
    assert {body["discord_id"] for body in in_discord} == {clerk.discord_id, admin_user.discord_id}
    assert {(body["title"], body["message"], body["url"]) for body in in_discord} == {("Gold Receivers Changed", says, "/admin/payments/receivers")}
    assert [notice["title"] for notice in _messages(page, "notification")] == ["Gold Receivers Changed"]

    entry = (await db_session.scalars(
        select(AuditLog).where(AuditLog.resource_type == "gold_receiver").order_by(AuditLog.created_at.desc()).limit(1)
    )).one()
    assert (entry.action, entry.user_id, entry.resource_name) == (AuditAction.ADMIN_SETTING_CHANGED, admin_user.id, "Bankalt-Draenor")
    assert (entry.details["change"], entry.details["region"], entry.details["faction"]) == (action, "eu", "horde")


async def test_turning_on_what_is_on_says_nothing(add, admin_client, told):  # noqa: F811
    one = await add()
    told.clear()

    await _ok(admin_client.patch(f"{LIST}/{one['id']}", json={"is_active": True}))

    assert told == []


# --------------------------------------------------------------------------------------- what an order shows


async def test_an_order_shows_the_first_one_that_is_on(add, admin_client, customer_client, test_service):
    first = await add()
    await add(character_name="Otherbank")
    await add(character_name="Elsewhere", faction="alliance")
    await add(character_name="Farbank", region="us")

    shown = [(await _ok(_order(customer_client, test_service)))["pay_to"]]
    await _ok(admin_client.patch(f"{LIST}/{first['id']}", json={"is_active": False}))
    shown.append((await _ok(_order(customer_client, test_service)))["pay_to"])
    shown.append((await _ok(_order(customer_client, test_service, faction="alliance")))["pay_to"])

    assert shown == [SHOWN, {**SHOWN, "character": "Otherbank"}, {**SHOWN, "character": "Elsewhere", "faction": "alliance"}]


async def test_an_order_keeps_the_one_that_its_customer_was_shown(add, admin_client, customer_client, test_service, db_session):
    """Somebody would pay the old one without knowing that it changed."""
    one = await add()
    made = await _ok(_order(customer_client, test_service))

    await _ok(admin_client.delete(f"{LIST}/{one['id']}"))
    await add(character_name="Otherbank")

    for path in (f"/orders/{made['id']}", f"/orders/lookup/{made['order_number']}"):
        assert (await _ok(customer_client.get(path)))["pay_to"] == SHOWN


@pytest.fixture
def every_way(admin_client, customer_client, advertiser_client, bot_client, test_service, db_session, customer_user, monkeypatch):
    """Whatever makes an order that has to be paid."""
    async def in_the_server(discord_id):
        return None
    for module in ("bot", "advertiser"):
        monkeypatch.setattr(f"app.routers.{module}.refuse_outside_the_server", in_the_server)
    service = str(test_service.id)

    async def favourite():
        saved = await _ok(customer_client.post("/customer/favorites", json={**CHARACTER, "name": "Again", "service_id": service}))
        return await _ok(customer_client.post(f"/customer/favorites/{saved['id']}/reorder"))

    async def file():
        row = f"service_name,character_name,character_realm,region,faction,customer_discord_id\n" \
              f"{test_service.name},Imported,Silvermoon,eu,horde,{customer_user.discord_id}\n"
        await _ok(admin_client.post("/admin/bulk-import/orders", files={"file": ("orders.csv", row, "text/csv")}))
        return {"order_number": await db_session.scalar(select(Order.order_number).where(Order.character_name == "Imported"))}
    return {
        "the order window": lambda: _ok(_order(customer_client, test_service)), "a favourite": favourite, "a file": file,
        "an advertiser": lambda: _ok(advertiser_client.post("/advertiser/orders", json={
            **CHARACTER, "service_id": service, "customer_discord_id": customer_user.discord_id, "total_gold": 70_000,
        })),
        "Discord": lambda: _ok(bot_client.post("/bot/orders", json={
            **{key: value for key, value in CHARACTER.items()}, "discord_id": customer_user.discord_id, "discord_username": "C",
            "service_id": service, "service_name": test_service.name, "total_gold": test_service.price_eu,
        })),
    }


@pytest.mark.parametrize("way", ["the order window", "a favourite", "a file", "an advertiser", "Discord"])
async def test_every_order_that_has_to_be_paid_gets_one(way, every_way, add, db_session):
    await add()

    made = await every_way[way]()

    order = await db_session.scalar(select(Order).where(Order.order_number == made["order_number"]))
    assert await _pays_to(db_session, order) == "Bankalt-Draenor"


async def test_an_order_that_is_paid_already_gets_none(add, admin_client, db_session, test_service, customer_user):
    await add()

    made = await _ok(admin_client.post("/admin/orders", json={
        **CHARACTER, "service_id": str(test_service.id), "customer_discord_id": customer_user.discord_id, "total_gold": 50_000,
    }))

    order = await db_session.get(Order, uuid.UUID(made["id"]))
    assert await _pays_to(db_session, order) is None
    # An admin sends it back: now somebody has to pay it.
    await db_session.execute(update(Order).where(Order.id == order.id).values(gold_paid=0))
    await _ok(admin_client.post(f"/admin/orders/{order.id}/override-status", json={"status": "pending", "reason": "Not paid"}))
    assert await _pays_to(db_session, order) == "Bankalt-Draenor"


@pytest.mark.parametrize("way", ["/admin setprice", "/admin confirm", "a transaction"])
async def test_a_custom_order_gets_the_one_of_the_day_of_its_price(
    way, add, admin_client, bot_client, db_session, waiting, admin_user,
):
    """Before, there is nothing to pay, and the list can change meanwhile."""
    first = await add()
    order = await waiting(total_gold=0, service_id=None, notes="Custom Request: A raid")
    assert await _pays_to(db_session, order) is None
    await _ok(admin_client.delete(f"{LIST}/{first['id']}"))
    await add(character_name="Otherbank")
    gold = {"character_received": "Bank", "realm_received": "Draenor", "without_code": True, "gold_amount": 10, "total_gold": 70_000, "arrived_before": 0}

    if way == "/admin setprice":
        await _ok(bot_client.patch(f"/bot/orders/{order.order_number}", json={"total_gold": 70_000}))
    elif way == "/admin confirm":
        await _ok(bot_client.post("/bot/transactions", json={
            **gold, "order_number": order.order_number, "confirmed_by_discord_id": admin_user.discord_id,
        }))
    else:
        await _ok(admin_client.post("/transactions", json={**gold, "order_id": str(order.id), "type": "payment"}))

    assert await _pays_to(db_session, order) == "Otherbank-Draenor"


# --------------------------------------------------------------------------------- when there was none, and now there is


@pytest.mark.parametrize("how", ["added", "turned on"])
async def test_the_orders_that_waited_for_one_get_it_and_say_it(
    how, add, admin_client, waiting, db_session, told, pages, customer_user,  # noqa: F811
):
    if how == "turned on":
        one = await add()
        await _ok(admin_client.patch(f"{LIST}/{one['id']}", json={"is_active": False}))
    mine = await waiting(discord_channel_id="4242")
    others = [
        await waiting(faction=Faction.ALLIANCE), await waiting(region=Region.US), await waiting(gold_paid=100_000),
        await waiting(status=OrderStatus.CONFIRMED), await waiting(status=OrderStatus.CANCELLED), await waiting(total_gold=0),
        # An admin named another character in the ticket, and the gold went there
        await waiting(payment_submitted_at=_now(), discord_channel_id="4343"),
    ]
    page = await pages(customer_user)
    told.clear()

    if how == "added":
        await add()
    else:
        await _ok(admin_client.patch(f"{LIST}/{one['id']}", json={"is_active": True}))

    assert await _pays_to(db_session, mine) == "Bankalt-Draenor"
    assert [await _pays_to(db_session, other) for other in others] == [None] * 7
    # Their ticket said to wait for an admin: now it says who to pay, and so does the open page.
    assert told.of("payment-details") == [{"order_number": mine.order_number}] and told.early == []
    assert str(mine.id) in [change.get("order_id") for change in _messages(page, "order_update")]


@pytest.mark.parametrize("before, whole", [
    ({}, True), ({"scheduled_for": timedelta(days=5)}, True), ({"gold_paid": 30_000}, False), ({"payment_due_at": None}, False),
])
async def test_whoever_did_not_know_whom_to_pay_has_the_whole_time_since_they_do(before, whole, add, waiting, db_session):
    """The time counts from when they can pay. One without a deadline does not get one, nor who has paid a part of it."""
    late = _now().replace(microsecond=0) + timedelta(minutes=5)
    if when := before.get("scheduled_for"):
        before = {"scheduled_for": late + when}
    order = await waiting(**{"payment_due_at": late, **before})
    if "payment_due_at" in before:  # saved without a value, it would get the one of a new order
        await db_session.execute(update(Order).where(Order.id == order.id).values(payment_due_at=None))
        await db_session.commit()

    await add()

    await db_session.refresh(order)
    if whole:
        hours = order.scheduled_for or _now() + timedelta(hours=get_settings().payment_deadline_hours)
        assert abs(order.payment_due_at - hours) < timedelta(minutes=1)
    else:
        assert order.payment_due_at == before.get("payment_due_at", late)


async def test_a_payment_that_was_not_found_asks_for_it_with_the_character(add, admin_client, waiting, db_session, told):  # noqa: F811
    """It was marked as sent when the list was empty. Now it has to be sent, and somebody has to say where."""
    order = await waiting(payment_submitted_at=_now(), payment_due_at=_now(), discord_channel_id="4242")
    await add()
    assert [one["waiting"] for one in (await _ok(admin_client.get(LIST)))["missing"]] == [0] * 7
    assert await _pays_to(db_session, order) is None

    await _ok(admin_client.post(f"/admin/orders/{order.id}/reject-payment", json={"reason": "No trade arrived"}))
    await main.run_payment_deadlines(db_session)

    assert await _pays_to(db_session, order) == "Bankalt-Draenor"
    assert told.of("payment-details") == [{"order_number": order.order_number}]


async def test_a_bot_that_is_starting_is_asked_again(add, waiting, told, monkeypatch):  # noqa: F811
    """Nothing else tells that ticket: it would say to wait for an admin for ever."""
    order = await waiting(discord_channel_id="4242")
    told.refuses["payment-details"] = 503

    async def no_wait(seconds):
        return None
    monkeypatch.setattr(bot_webhook, "asyncio", SimpleNamespace(sleep=no_wait))

    await add()

    assert told.of("payment-details") == [{"order_number": order.order_number}] * 3


async def test_a_list_that_cannot_be_read_does_not_lose_the_notices_of_the_deadline(waiting, db_session, told, monkeypatch):  # noqa: F811
    """What the deadline cancels is only found once."""
    order = await waiting(
        payment_due_at=_now() - timedelta(minutes=1), required_boosters=3, pay_to_character="Bankalt", pay_to_realm="Draenor",
    )
    before = []

    async def fail(db):
        before.extend(told.of("team-update"))
        raise RuntimeError("deadlock detected")
    monkeypatch.setattr("app.services.gold_receivers.fill_waiting", fail)

    with pytest.raises(RuntimeError):  # payment_deadline_task writes it down, and the next pass tries again
        await main.run_payment_deadlines(db_session)

    assert [(notice["order_number"], notice["action"]) for notice in before] == [(order.order_number, "cancel")]


async def test_an_order_made_at_the_same_moment_gets_it_in_the_next_pass(waiting, db_session, told):  # noqa: F811
    """It was saved while the character was, and neither saw the other."""
    order = await waiting(payment_due_at=_now() + timedelta(hours=2), discord_channel_id="4242")
    db_session.add(GoldReceiver(region=Region.EU, faction=Faction.HORDE, character_name="Bankalt", character_realm="Draenor"))
    await db_session.commit()

    await main.run_payment_deadlines(db_session)
    await main.run_payment_deadlines(db_session)

    assert await _pays_to(db_session, order) == "Bankalt-Draenor"
    assert told.of("payment-details") == [{"order_number": order.order_number}]


# ------------------------------------------------------------------------------- who reads where the gold goes


async def test_only_the_customer_and_the_admins_read_it_in_the_order(
    add, as_user, waiting, person, db_session, customer_user, admin_user,  # noqa: F811
):
    await add()
    booster, seller = await person("Doer"), await person("Seller", "advertiser", role=UserRole.ADVERTISER)
    order = await waiting(booster_id=booster.id, advertiser_id=seller.id)
    db_session.add(OrderBooster(order_id=order.id, booster_id=booster.id, role=BoosterRole.LEAD, status=OrderBoosterStatus.ACTIVE))
    await db_session.commit()

    for who, reads in ((customer_user, True), (admin_user, True), (booster, False), (seller, False)):
        for path in (f"/orders/{order.id}", f"/orders/lookup/{order.order_number}"):
            answer = await as_user(who).get(path)
            assert answer.status_code == 200 and ("Bankalt" in answer.text) == reads, (who.discord_username, path)


async def test_the_ticket_of_the_payment_reads_what_to_pay(add, waiting, bot_client):
    """The code of the payment proves whose the gold is. The bot asks for it only to write it in that ticket."""
    await add()
    order = await waiting(gold_paid=30_000)

    read = await _ok(bot_client.get(f"/bot/orders/{order.order_number}/payment"))

    assert read == {
        "order_number": order.order_number, "left": 70_000, "pay_to": SHOWN, "code": order.verification_code, "is_sent": False,
        "waits": False, "collected_by": None, "hold": False,
    }
    everything_else = await bot_client.get(f"/bot/orders/{order.order_number}")
    assert order.verification_code not in everything_else.text


@pytest.mark.parametrize("paid, waits", [(0, True), (30_000, False)])
async def test_the_ticket_reads_that_no_time_runs_without_a_character(paid, waits, waiting, bot_client):
    """Not for who has paid a part: an admin told them whom, and nobody cancels their order."""
    order = await waiting(gold_paid=paid)

    read = await _ok(bot_client.get(f"/bot/orders/{order.order_number}/payment"))

    assert (read["left"], read["pay_to"], read["waits"]) == (100_000 - paid, None, waits)


async def test_the_bot_knows_that_a_payment_was_marked_as_sent(add, waiting, bot_client):
    """The page of the order asks for nothing then, and Discord cannot call them to pay again."""
    await add()
    order = await waiting(payment_submitted_at=_now())

    read = await _ok(bot_client.get(f"/bot/orders/{order.order_number}/payment"))

    assert (read["left"], read["is_sent"], read["pay_to"], read["code"]) == (0, True, None, None)


@pytest.mark.parametrize("change", [{"status": OrderStatus.CONFIRMED}, {"gold_paid": 100_000}, {"total_gold": 0}])
async def test_an_order_with_nothing_to_pay_has_no_details(change, add, waiting, bot_client):
    await add()
    order = await waiting(**change)

    read = await _ok(bot_client.get(f"/bot/orders/{order.order_number}/payment"))

    assert (read["left"], read["pay_to"], read["code"]) == (0, None, None)
    assert (await bot_client.get("/bot/orders/WOW-NONE/payment")).status_code == 404
