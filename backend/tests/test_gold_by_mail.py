"""The lists of mails for the addon of the game, and the code that it gives back once they were sent.

Covers:
- An advertiser gets one mail for each order whose gold they have: what is left of it, to the character of the platform and with the code
  of the order. What cannot be in the list is said with its reason
- An admin gets one for each payout that they opened and nobody has sent, to the character for payouts of each one. The ones of another
  admin, their own and whoever has no character are left out, and it says so
- /payout-export opens the payouts before their gold goes out, once, also if two admins do it at the same moment
- The code that comes back does the same as I Handed It Over and Mark as Sent, for whoever can press them. Each mail has its answer, one
  that is refused stops neither the others nor what is said of them, and pasting it twice, or twice at once, changes nothing
- A payout whose code ran out meanwhile gets another one and is not paid again. Gold for one that was cancelled is told to the admins
- The admins hear of several hand-overs in one notice

What happens at the same moment has a connection for each one, as in production. The codes are in test_addon_codes.py.
"""

from __future__ import annotations

import asyncio
import base64
import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import delete, func, select, update

from app.models.advertiser_payment import AdvertiserPayment
from app.models.audit import AuditAction, AuditLog
from app.models.booster_character import BoosterCharacter
from app.models.booster_payment import BoosterPayment, PaymentStatus
from app.models.gold_receiver import GoldReceiver
from app.models.marketing import AdvertiserTier
from app.models.notification import Notification
from app.models.order import Order, OrderBooster, OrderStatus, Region
from app.models.user import User, UserRole
from app.permissions import MANAGE_PAYMENTS, NOBODY_PAYS_THEMSELVES
from app.routers import addon
from app.services.addon_codes import GOLD, SENT, RowOf, read_sent
from tests.test_addon_codes import NOW, made as coded
from tests.test_advertiser_collects import BANK, VAULT, _receiver, account, made, places, us  # noqa: F401  fixtures
from tests.test_booster_payments import BY_HAND, owes, saved  # noqa: F401  two of them are fixtures
from tests.test_collects_at_once import apart  # noqa: F401  fixture
from tests.test_friend_reward import bought  # noqa: F401  fixture
from tests.test_roll_expiry import _now
from tests.test_team_invitations import _ok, _refusal, as_user, person  # noqa: F401  fixtures
from tests.test_who_hears import channel, told  # noqa: F401  told is a fixture

pytestmark = pytest.mark.asyncio(loop_scope="session")

EXPORT, OPEN = "/booster-payments/bot/to-send", "/booster-payments/bot/open"
KINDS = ("booster", "advertiser")


def _list(answer: dict) -> list[dict]:
    """The mails of [IBGold:1]."""
    return json.loads(base64.b64decode(answer["code"].removeprefix(GOLD)))["rows"] if answer["code"] else []


def sent(*mails: tuple, **more) -> str:
    """[IBSent:1], as the addon makes it, of (id, gold)."""
    return coded(SENT, {"list": "0123456789ab", "character": "Brunobank-Ragnaros", "sent": [
        {"id": str(one), "gold": gold, "at": NOW} for one, gold in mails
    ], **more})


def _row(order: Order, arrived: int = 0) -> RowOf:
    return RowOf("order", order_number=order.order_number, arrived=arrived)


@pytest.fixture
def paste(as_user, bot_client):  # noqa: F811
    async def send(who: User, code: str, side: str = "web"):
        if side == "web":
            return await as_user(who).post("/addon/sent", json={"code": code})
        return await bot_client.post("/bot/addon/sent", json={"discord_id": who.discord_id, "code": code})
    return send


@pytest.fixture
def says(paste):
    async def send(who: User, code: str, side: str = "web") -> list[tuple[str, str]]:
        return [(row["outcome"], row["says"]) for row in (await _ok(paste(who, code, side)))["rows"]]
    return send


@pytest.fixture
def with_them(made):  # noqa: F811
    """An order whose gold is with Bruno: 100,000g, of which he hands over 80,000g."""
    async def add(**values) -> Order:
        return await made(**{"payment_submitted_at": _now(), "collected_at": _now(), **values})
    return add


@pytest.fixture
def character(db_session):
    async def link(who: User, name: str, region: str = "eu", **alt) -> None:
        db_session.add(BoosterCharacter(
            discord_id=who.discord_id, character_name=name, character_realm="Argent Dawn", region=region, faction="horde", **alt,
        ))
        await db_session.commit()
    return link


# ----------------------------------------------------------------------------------------- the list of an advertiser


@pytest.fixture
def his_list(as_user, bot_client, us):  # noqa: F811
    async def ask(side: str = "web", who: User | None = None, order: str | None = None) -> dict:
        who, which = who or us.bruno, {"order": order} if order else {}
        if side == "web":
            return await _ok(as_user(who).get("/addon/hand-overs", params=which))
        return await _ok(bot_client.get("/bot/addon/hand-overs", params={"discord_id": who.discord_id, **which}))
    return ask


@pytest.mark.parametrize("side", ["web", "discord"])
async def test_each_order_is_a_mail_with_its_code(side, his_list, with_them, places):  # noqa: F811
    whole = await with_them()
    part = await with_them(gold_paid=50_000, created_at=_now() + timedelta(minutes=1))

    answer = await his_list(side)

    assert _list(answer) == [
        {"id": f"o:{whole.order_number}:0", "to": "Goldvault-Draenor", "gold": 80_000, "subject": whole.verification_code},
        {"id": f"o:{part.order_number}:50000", "to": "Goldvault-Draenor", "gold": 30_000, "subject": part.verification_code},
    ]
    assert answer["mails"] == [
        {"what": order.order_number, "to": "Goldvault-Draenor", "gold": gold, "subject": order.verification_code}
        for order, gold in ((whole, 80_000), (part, 30_000))
    ]
    assert (answer["total"], answer["left_out"], len(answer["how"])) == (110_000, [], 3)
    assert answer["how"][0] == "In the game, with a character in EU, open a mailbox, type /ib gold-list and paste this code."
    assert "hour" in answer["how"][2]


async def test_a_cancelled_order_is_handed_over_whole(his_list, with_them, places):  # noqa: F811
    await with_them(status=OrderStatus.CANCELLED)

    assert [mail["gold"] for mail in _list(await his_list())] == [100_000]


async def test_what_cannot_be_in_the_list_is_said(his_list, with_them, made, places, db_session):  # noqa: F811
    said = await with_them(handed_over_at=_now())
    much = await with_them(total_gold=20_000_000)
    fits = await with_them()
    far = await with_them(region=Region.US, created_at=_now() + timedelta(minutes=1))
    await made()  # nobody has paid it: there is nothing to say of it

    answer = await his_list()

    assert [mail["what"] for mail in answer["mails"]] == [fits.order_number]
    assert {row["what"]: row["why"] for row in answer["left_out"]} == {
        said.order_number: "You said already that you handed it over",
        much.order_number: "It is more than a mail takes, which is 9,999,999g: trade it",
        far.order_number: "No character receives gold in US Horde now. An admin will tell you which one",
    }


@pytest.mark.parametrize("change, why", [
    ({"handed_over_at": True, "payment_submitted_at": True}, "You said already that you handed it over"),
    ({"handed_over_at": True, "gold_paid": 100_000, "status": OrderStatus.CONFIRMED}, "An admin has its gold already"),
    ({}, "You have not said that you have its gold. Say it first"),
    ({"status": OrderStatus.CANCELLED}, "You do not collect it now, so it has no gold to hand over"),
    ({"advertiser_collects": False}, "An admin collects its gold"),
], ids=["said", "arrived", "to collect", "closed", "of an admin"])
async def test_of_one_order_it_says_why_there_is_nothing_to_send(change, why, his_list, made, places):  # noqa: F811
    order = await made(**{name: _now() if value is True else value for name, value in change.items()})

    answer = await his_list(order=order.order_number)

    assert (answer["code"], answer["mails"]) == (None, [])
    assert answer["left_out"] == [{"what": order.order_number, "gold": None, "why": why}]


@pytest.mark.parametrize("side", ["web", "discord"])
async def test_the_orders_of_somebody_else_are_not_there(side, his_list, with_them, places, us, as_user, bot_client):  # noqa: F811
    order = await with_them()

    assert (await his_list(side, us.goldie))["mails"] == []

    which = {"order": order.order_number}
    answer = await (
        as_user(us.goldie).get("/addon/hand-overs", params=which) if side == "web"
        else bot_client.get("/bot/addon/hand-overs", params={**which, "discord_id": us.goldie.discord_id}))
    assert _refusal(answer) == (404, "Order not found")


async def test_a_list_has_fifty_at_most(his_list, with_them, places):  # noqa: F811
    orders = [await with_them(payment_submitted_at=_now() - timedelta(minutes=60 - n)) for n in range(52)]

    answer = await his_list()

    assert [mail["what"] for mail in answer["mails"]] == [order.order_number for order in orders[:50]]
    assert [row["why"] for row in answer["left_out"]] == ["A list has 50 mails at most. Copy another one after these"] * 2


async def test_a_list_is_for_one_region(his_list, with_them, places, db_session):  # noqa: F811
    """The game sends them all from where whoever pastes it is playing, and there the other names are of somebody else."""
    db_session.add(_receiver({**VAULT, "region": "us"}))
    here = await with_them()
    there = await with_them(region=Region.US, created_at=_now() + timedelta(minutes=1))

    answer = await his_list()

    assert ([mail["what"] for mail in answer["mails"]], len(_list(answer)), answer["total"]) == ([here.order_number], 1, 80_000)
    assert answer["left_out"] == [{
        "what": there.order_number, "gold": 80_000, "why": "It is gold of US, and a list is for one region. Copy another one after these"}]
    here.handed_over_at = _now()
    await db_session.commit()
    for answer in (await his_list(), await his_list(order=there.order_number)):
        assert [mail["what"] for mail in answer["mails"]] == [there.order_number] and "with a character in US," in answer["how"][0]


# --------------------------------------------------------------------------------------------- the list of an admin


@pytest.fixture
def opened(db_session, us):  # noqa: F811
    """A payout that an admin opened, of an order that it names."""
    async def add(kind: str, who: User, amount: int, *orders: str, by: User | None = None, **values):
        model, column = (BoosterPayment, "booster_id") if kind == "booster" else (AdvertiserPayment, "advertiser_id")
        payment = model(**{
            column: who.id, "admin_id": (by or us.goldie).id, "amount": amount, "order_ids": json.dumps([str(one) for one in orders]),
            "status": PaymentStatus.PENDING if kind == "booster" else "pending", **values,
        })
        db_session.add(payment)
        await db_session.commit()
        return payment
    return add


@pytest.mark.parametrize("kind", KINDS)
async def test_the_open_payouts_of_an_admin(kind, opened, us, bought, customer_user, character, as_user):  # noqa: F811
    orders = [await bought(customer_user, order_number=f"WOW-{kind[0].upper()}0{n}") for n in (1, 2)]
    await character(us.boris, "Boris")
    await character(us.bruno, "Bruno", payment_character_name="Brunobank", payment_character_realm="Azjol-Nerub")
    first = await opened(kind, us.boris, 65_000, orders[1].id, orders[0].id)
    second = await opened(kind, us.bruno, 20_000, orders[0].id, created_at=_now() + timedelta(minutes=1))

    answer = await _ok(as_user(us.goldie).get(f"/addon/payouts/{kind}"))

    assert _list(answer) == [
        {"id": f"{kind[0]}:{first.id.hex}", "to": "Boris-Argent Dawn", "gold": 65_000,
         "subject": f"InfinityBoost {orders[0].order_number}, {orders[1].order_number}"},
        {"id": f"{kind[0]}:{second.id.hex}", "to": "Brunobank-Azjol-Nerub", "gold": 20_000, "subject": f"InfinityBoost {orders[0].order_number}"},
    ]
    assert [(mail["what"], mail["gold"]) for mail in answer["mails"]] == [("Boris", 65_000), ("Bruno", 20_000)]
    assert first.payment_code not in base64.b64decode(answer["code"].removeprefix(GOLD)).decode()  # that is their receipt
    only = await _ok(as_user(us.goldie).get(f"/addon/payouts/{kind}", params={"ids": str(second.id)}))
    assert [mail["what"] for mail in only["mails"]] == ["Bruno"]


@pytest.mark.parametrize("kind", KINDS)
async def test_the_payouts_that_somebody_else_sends_are_left_out(kind, opened, us, account, character, as_user):  # noqa: F811
    nadia = await account("Nadia", "booster", "advertiser")
    for who in (us.boris, us.goldie, us.bruno):
        await character(who, who.discord_username)
    await opened(kind, us.boris, 1_000, by=us.admin)
    await opened(kind, us.goldie, 2_000)
    await opened(kind, nadia, 3_000)
    await opened(kind, us.bruno, 10_000_000)
    late, went = {"expires_at": _now() - timedelta(hours=1)}, {"sent_at": _now(), "status": "AWAITING_CONFIRMATION"}
    await opened(kind, us.boris, 5_000, **late)
    await opened(kind, us.boris, 6_000, **{**went, "status": PaymentStatus.AWAITING_CONFIRMATION if kind == "booster" else "awaiting_confirmation"})

    answer = await _ok(as_user(us.goldie).get(f"/addon/payouts/{kind}"))

    assert (answer["code"], answer["mails"]) == (None, [])
    assert [(row["what"], row["gold"], row["why"]) for row in answer["left_out"]] == [
        ("Boris", 1_000, "TestAdmin opened it, so they send it"),
        ("Goldie", 2_000, NOBODY_PAYS_THEMSELVES),
        ("Nadia", 3_000, "They have no character. They need /link-character in Discord"),
        ("Bruno", 10_000_000, "It is more than a mail takes, which is 9,999,999g: trade it"),
    ]


@pytest.mark.parametrize("kind", KINDS)
async def test_who_has_a_name_that_the_game_cannot_have_is_left_out(kind, opened, us, account, character, as_user):  # noqa: F811
    """Saved before anybody looked at it. The addon takes a list whole or not at all, and the others get their gold."""
    nadia, carla = await account("Nadia", "booster", "advertiser"), await account("Carla", "booster", "advertiser")
    await character(us.boris, "Boris")
    await character(us.bruno, "Bruno", payment_character_name="-Bruno", payment_character_realm="Ragnaros")
    await character(nadia, "Nadia-Draenor")
    await character(carla, "Carla", payment_character_name="Carla", payment_character_realm="R\nx")
    for gold, who in enumerate((us.bruno, us.boris, nadia, carla), 1_000):
        await opened(kind, who, gold)

    answer = await _ok(as_user(us.goldie).get(f"/addon/payouts/{kind}"))

    assert [mail["to"] for mail in _list(answer)] == ["Boris-Argent Dawn"]
    assert [(row["what"], row["gold"], row["why"]) for row in answer["left_out"]] == [
        (who, gold, f"The game has no character called {name}. They change it with /set-payout-alt in Discord")
        for who, gold, name in (("Bruno", 1_000, "-Bruno-Ragnaros"), ("Nadia", 1_002, "Nadia-Draenor-Argent Dawn"), ("Carla", 1_003, "Carla-R x"))]


@pytest.mark.parametrize("kind", KINDS)
async def test_who_has_no_character_where_the_gold_is_is_left_out(kind, opened, us, bought, customer_user, account, character, as_user):  # noqa: F811
    """What they did in America is paid in America, where the character with that name is of somebody else. A list is for one region."""
    here, there = [await bought(customer_user, region=region) for region in (Region.EU, Region.US)]
    nadia, carla = await account("Nadia", "booster", "advertiser"), await account("Carla", "booster", "advertiser")
    for who, region in ((us.boris, "EU"), (us.bruno, "eu"), (nadia, "us"), (carla, "us")):
        await character(who, who.discord_username, region=region)
    for gold, (who, orders) in enumerate((
        (us.boris, [here]), (us.bruno, [there]), (us.bruno, [here, there]), (nadia, [there]), (nadia, [here]), (carla, []),
    ), 1_000):
        await opened(kind, who, gold, *(order.id for order in orders), created_at=_now() + timedelta(minutes=gold - 1_000))

    answer = await _ok(as_user(us.goldie).get(f"/addon/payouts/{kind}"))

    assert [(mail["to"], mail["gold"]) for mail in _list(answer)] == [("Boris-Argent Dawn", 1_000)]
    in_eu, in_us = [f"Their character is in {one}, and this pays orders of {other}: trade it there, or correct it with /admin-link in Discord"
                    for one, other in (("EU", "US"), ("US", "EU"))]
    another = "It is gold of US, and a list is for one region. Copy another one after these"
    assert {(row["what"], row["gold"], row["why"]) for row in answer["left_out"]} == {
        ("Bruno", 1_001, in_eu), ("Bruno", 1_002, in_eu), ("Nadia", 1_003, another), ("Nadia", 1_004, in_us),
        ("Carla", 1_005, another),  # of before a payout named its orders: it is where they are
    }


async def test_a_character_that_receives_gold_with_such_a_name_is_left_out_too(his_list, with_them, places, db_session):  # noqa: F811
    order = await with_them()
    places.vault.character_name = "-Goldvault"
    await db_session.commit()

    answer = await his_list()

    assert (answer["code"], answer["mails"]) == (None, [])
    assert answer["left_out"] == [{
        "what": order.order_number, "gold": 80_000, "why": "The game has no character called -Goldvault-Draenor. An admin will tell you which one"}]


# ------------------------------------------------------------------------------------------------- /payout-export


@pytest.fixture
def export(bot_client, us):  # noqa: F811
    async def ask(*numbers: str, by: User | None = None) -> dict:
        return await _ok(bot_client.get(EXPORT, params={"orders": numbers, "admin_discord_id": (by or us.goldie).discord_id}))
    return ask


@pytest.fixture
def open_them(bot_client, us):  # noqa: F811
    async def ask(seen: dict, by: User | None = None):
        return await _ok(bot_client.post(OPEN, params={"admin_discord_id": (by or us.goldie).discord_id}, json={
            "items": [{name: one[name] for name in ("booster_id", "amount", "order_ids")} for one in seen["to_open"]],
            "open_already": [one["payment_id"] for one in seen["open_already"]],
        }))
    return ask


async def test_the_export_leaves_out_a_name_that_the_game_cannot_have(export, owes, us, character, db_session):  # noqa: F811
    await character(us.boris, "-Boris")
    number, = await _numbers(db_session, await owes(us.boris, 10_000))

    seen = await export(number)

    assert (seen["to_open"], seen["left_out"]) == ([], [{
        "order_number": number, "boosters": ["Boris"],
        "reason": "without a character that the game can have. They change it with /set-payout-alt"}])


async def test_the_export_looks_at_where_the_order_was(export, open_them, owes, us, account, character, db_session):  # noqa: F811
    """The gold of one region does not go to another."""
    nadia = await account("Nadia")
    await character(us.boris, "Boris")
    await character(nadia, "Nadia", region="us")
    asked = [await owes(who, gold) for who, gold in ((us.boris, 10_000), (us.boris, 5_000), (nadia, 7_000))]
    here, there, hers = await _numbers(db_session, *asked)
    await db_session.execute(update(Order).where(Order.order_number.in_([there, hers])).values(region=Region.US))

    seen = await export(here, there, hers)

    assert {(one["name"], one["to"], one["amount"]) for one in seen["to_open"]} == {
        ("Boris", "Boris-Argent Dawn", 10_000), ("Nadia", "Nadia-Argent Dawn", 7_000)}
    left_out = [{
        "order_number": there, "boosters": ["Boris"],
        "reason": "with a character in EU, and this is gold of US: pay it in Booster Payouts, or correct it with /admin-link"}]
    assert seen["left_out"] == left_out

    first = await open_them(seen)  # each list is for one region
    assert (len(first["mails"]), [row["why"] for row in first["left_out"]]) == (1, [
        f"It is gold of {'US' if first['mails'][0]['what'] == 'Boris' else 'EU'}, and a list is for one region. Copy another one after these"])
    assert [mail["to"] for mail in (await open_them(await export(hers)))["mails"]] == ["Nadia-Argent Dawn"]


async def test_the_export_looks_at_every_order_of_an_open_payout(export, open_them, owes, us, character, db_session):  # noqa: F811
    """It is one mail, so it waits whole, whichever of its orders is asked for."""
    await character(us.boris, "Boris")
    here, there = await _numbers(db_session, await owes(us.boris, 10_000), await owes(us.boris, 5_000))
    await open_them(await export(here, there))
    assert [one["amount"] for one in (await export(here))["open_already"]] == [15_000]
    await db_session.execute(update(Order).where(Order.order_number == there).values(region=Region.US))

    for number in (here, there):
        seen = await export(number)
        assert (seen["to_open"], seen["open_already"], seen["left_out"]) == ([], [], [{
            "order_number": number, "boosters": ["Boris"],
            "reason": "with a character in EU, and their open payout has gold of US: pay it in Booster Payouts, or correct it with /admin-link"}])


async def _numbers(db_session, *asked: dict) -> list[str]:
    ids = [uuid.UUID(one) for item in asked for one in item["order_ids"]]
    numbers = {str(one): number for one, number in await db_session.execute(select(Order.id, Order.order_number).where(Order.id.in_(ids)))}
    return [numbers[str(one)] for one in ids]


async def test_the_export_says_what_it_opens_and_then_opens_it(export, open_them, owes, us, character, db_session):  # noqa: F811
    await character(us.boris, "Boris")
    first, second = await owes(us.boris, 10_000), await owes(us.boris, 5_000)
    numbers = await _numbers(db_session, first, second)

    seen = await export(*numbers)

    assert [(one["name"], one["to"], one["amount"], one["orders"]) for one in seen["to_open"]] == [
        ("Boris", "Boris-Argent Dawn", 15_000, [{"order_number": number, "amount": gold} for number, gold in zip(numbers, (10_000, 5_000))])]
    assert (seen["open_already"], seen["left_out"]) == ([], [])
    assert await db_session.scalar(select(func.count(BoosterPayment.id))) == 0  # nothing is open until the admin says it

    answer = await open_them(seen)

    payment = await db_session.scalar(select(BoosterPayment))
    assert (payment.amount, payment.admin_id, payment.sent_at) == (15_000, us.goldie.id, None)
    assert _list(answer) == [
        {"id": f"b:{payment.id.hex}", "to": "Boris-Argent Dawn", "gold": 15_000, "subject": f"InfinityBoost {', '.join(sorted(numbers))}"}]
    again = await export(*numbers)
    assert (again["to_open"], [one["payment_id"] for one in again["open_already"]]) == ([], [str(payment.id)])
    assert _list(await open_them(again)) == _list(answer)


async def test_whoever_cannot_be_paid_now_is_not_opened(export, open_them, owes, us, account, character, db_session):  # noqa: F811
    us.goldie.roles = [*us.goldie.roles, "booster"]
    nadia = await account("Nadia")
    await character(us.goldie, "Goldie")
    await character(us.boris, "Boris")
    asked = [await owes(who, 10_000) for who in (us.goldie, nadia, us.boris)]
    hers, of_nadia, of_boris = await _numbers(db_session, *asked)
    await export(of_boris, by=us.admin)
    await open_them(await export(of_boris, by=us.admin), us.admin)

    seen = await export(hers, of_nadia, of_boris)

    assert (seen["to_open"], seen["open_already"]) == ([], [])
    assert {(row["order_number"], row["reason"], *row["boosters"]) for row in seen["left_out"]} == {
        (hers, NOBODY_PAYS_THEMSELVES, "Goldie"), (of_nadia, "without a character. They need /link-character", "Nadia"),
        (of_boris, "TestAdmin opened their payout, so they send it", "Boris"),
    }


async def test_two_admins_at_once_open_it_once(session_factory, saved, admin_user, test_app):  # noqa: F811
    """The second one reads who has it."""
    from app.database import get_db
    import httpx

    booster, (item, _) = saved
    other = User(
        id=uuid.uuid4(), discord_id=f"9{uuid.uuid4().int % 10**17:017d}", discord_username="Goldie", role=UserRole.ADMIN,
        roles=["customer", "admin"], admin_permissions=[MANAGE_PAYMENTS], is_guild_member=True,
    )
    async with session_factory() as session:
        session.add_all([other, BoosterCharacter(
            discord_id=booster.discord_id, character_name="Saved", character_realm="Draenor", region="eu", faction="horde")])
        await session.commit()

    async def own_session():
        async with session_factory() as session:
            yield session

    test_app.dependency_overrides[get_db] = own_session
    body = {"items": [{"booster_id": str(item.booster_id), "amount": item.amount, "order_ids": item.order_ids}], "open_already": []}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=test_app), base_url="http://localhost", headers={"X-Bot-Key": "test-bot-api-key-12345"},
    ) as bot:
        answers = await asyncio.gather(*(
            _ok(bot.post(OPEN, params={"admin_discord_id": who.discord_id}, json=body)) for who in (admin_user, other)))

    try:
        assert sorted(len(_list(answer)) for answer in answers) == [0, 1]
        late = next(answer for answer in answers if not answer["code"])
        has_it = "Goldie" if answers.index(late) == 0 else "TestAdmin"
        assert late["left_out"][0]["what"] == "Saved" and late["left_out"][0]["why"].startswith(f"{has_it} opened a payout of WOW-")
        async with session_factory() as session:
            assert await session.scalar(select(func.count(BoosterPayment.id)).where(BoosterPayment.booster_id == booster.id)) == 1
    finally:
        async with session_factory() as session:
            await session.execute(delete(AuditLog))
            await session.execute(delete(BoosterPayment).where(BoosterPayment.booster_id == booster.id))
            await session.execute(delete(BoosterCharacter).where(BoosterCharacter.discord_id == booster.discord_id))
            await session.execute(delete(User).where(User.id == other.id))
            await session.commit()


@pytest.mark.parametrize("first", ["the code", "another payout"])
async def test_a_payout_that_ran_out_and_another_one_at_once_leave_one(first, session_factory, saved, admin_user):  # noqa: F811
    """Its gold is out, and somebody opens a payout of the same order at that moment: only one of the two is alive in the end."""
    from app.routers import booster_payments

    booster, (item, _) = saved
    async with session_factory() as session:
        payment = BoosterPayment(
            booster_id=booster.id, admin_id=admin_user.id, amount=item.amount, order_ids=json.dumps(item.order_ids),
            status=PaymentStatus.PENDING, expires_at=_now() - timedelta(hours=1))
        session.add(payment)
        await session.commit()
        row = RowOf("booster", payout=payment.id)

    async def paste():
        async with session_factory() as session:
            admin = await session.get(User, admin_user.id)
            answer = await addon._say_sent(session, read_sent(sent((row, item.amount))), admin, BY_HAND, BackgroundTasks())
            return answer.rows[0].outcome

    async def open_another():
        async with session_factory() as session:
            try:
                await booster_payments.initiate_payment(item, BY_HAND, BackgroundTasks(), admin_user, session, None)
                return "done"
            except HTTPException as refused:
                await session.rollback()
                return refused.status_code

    ways = [paste, open_another]
    async with session_factory() as holding:  # the two of them wait for the place of the booster, in this order
        await holding.execute(select(OrderBooster.id).where(OrderBooster.booster_id == booster.id).with_for_update())
        tasks = []
        for do in ways if first == "the code" else ways[::-1]:
            tasks.append(asyncio.create_task(do()))
            await asyncio.wait(tasks, timeout=0.6)
        assert not any(task.done() for task in tasks)
        await holding.rollback()
    answers = await asyncio.wait_for(asyncio.gather(*tasks), timeout=20)

    async with session_factory() as session:
        alive = list(await session.scalars(select(BoosterPayment.id).where(
            BoosterPayment.booster_id == booster.id, BoosterPayment.status.in_([PaymentStatus.PENDING, PaymentStatus.AWAITING_CONFIRMATION]),
            BoosterPayment.expires_at > _now())))
    if first == "the code":
        assert (answers, alive) == (["done", 409], [row.payout])
    else:  # it was opened while the code waited: nobody lost anything, and pasting it again cancels that one
        assert answers == ["done", "refused"] and len(alive) == 1
        async with session_factory() as session:  # so no admin is told that this gold is out of place
            assert not await session.scalar(select(AuditLog.id).where(AuditLog.action == AuditAction.GOLD_OUT_OF_PLACE))
        assert await paste() == "done"
        async with session_factory() as session:
            assert (await session.get(BoosterPayment, row.payout)).status == PaymentStatus.AWAITING_CONFIRMATION
            assert (await session.get(BoosterPayment, alive[0])).status == PaymentStatus.CANCELLED


# --------------------------------------------------------------------------------- the code that comes back: orders


@pytest.mark.parametrize("side", ["web", "discord"])
async def test_the_code_says_what_was_handed_over_once(side, says, with_them, paste, places, us, db_session, told):  # noqa: F811
    first, second = await with_them(), await with_them(created_at=_now() + timedelta(minutes=1))
    code = sent((_row(first), 80_000), (_row(second), 80_000))

    answer = await _ok(paste(us.bruno, code, side))

    assert [(row["what"], row["outcome"], row["says"]) for row in answer["rows"]] == [
        (order.order_number, "done", "An admin looks for its 80,000g now.") for order in (first, second)]
    assert (answer["says"], answer["left"]) == ("2 written down.", "You have no gold left to hand over.")
    before = []
    for order in (first, second):
        await db_session.refresh(order)
        assert order.handed_over_at and order.gold_with_advertiser and order.status == OrderStatus.PENDING  # nobody has the gold yet
        before.append(order.handed_over_at)
    notice, = [one for one in channel(told) if one[0] == "Hand-over Marked as Sent"]

    again = await _ok(paste(us.bruno, code, side))

    assert [(row["outcome"], row["says"]) for row in again["rows"]] == [
        ("already", f"{order.order_number} was already said.") for order in (first, second)]
    assert again["says"] == "2 were there already."
    for order, at in zip((first, second), before):
        await db_session.refresh(order)
        assert order.handed_over_at == at
    assert [one for one in channel(told) if one[0] == "Hand-over Marked as Sent"] == [notice]


async def test_the_admins_read_all_of_them_in_one_notice(says, with_them, places, us, told):  # noqa: F811
    first, second = await with_them(), await with_them(created_at=_now() + timedelta(minutes=1))

    await says(us.bruno, sent((_row(first), 80_000), (_row(second), 80_000)))

    notice, = told.of("admin-notice")
    assert (notice["title"], notice["call_admins"], notice["ticket"]) == ("Hand-over Marked as Sent", True, None)
    assert notice["message"] == (
        "Bruno says that they mailed 160,000g of 2 orders. It can take an hour to arrive. Look for it in the mail, and write it down in "
        f"Advertiser Payouts.\n{first.order_number}: 80,000g to Goldvault-Draenor\n{second.order_number}: 80,000g to Goldvault-Draenor")


async def test_one_that_is_refused_does_not_stop_the_others(says, with_them, made, places, us, db_session):  # noqa: F811
    has_it = await with_them(gold_paid=100_000, handed_over_at=_now(), payment_submitted_at=None, status=OrderStatus.CONFIRMED)
    a_part = await with_them(gold_paid=50_000)
    closed = await made(status=OrderStatus.CANCELLED)
    good = await with_them()
    number = has_it.order_number

    rows = await says(us.bruno, sent(
        ("o:WOW-NONE:0", 5), (_row(has_it), 80_000), (_row(a_part), 80_000), (_row(closed), 80_000), ("x:1", 5), (_row(good), 80_000)))

    assert rows == [
        ("refused", "You booked no order with this number."),
        ("already", f"An admin has the gold of {number} already."),
        ("refused", "An admin wrote down a part of it since you copied the list. 30,000g is left to hand over: copy the list again."),
        ("refused", "You do not collect this order. If you have its gold, say it first with I Have the Gold."),
        ("refused", "No list has this mail."),
        ("done", "An admin looks for its 80,000g now."),
    ]
    await db_session.refresh(a_part)
    assert a_part.handed_over_at is None


async def test_an_order_that_was_cancelled_while_its_gold_was_on_its_way(says, with_them, places, us, told):  # noqa: F811
    order = await with_them(status=OrderStatus.CANCELLED)

    assert await says(us.bruno, sent((_row(order), 80_000))) == [
        ("done", "An admin looks for its 80,000g now. 100,000g had to be handed over.")]
    notice, = told.of("admin-notice")
    assert notice["message"].startswith(f"Bruno says that they mailed 80,000g of order {order.order_number} to Goldvault-Draenor. It can take")


@pytest.mark.parametrize("side", ["web", "discord"])
async def test_the_code_of_somebody_else_does_nothing(side, says, with_them, opened, places, us, db_session):  # noqa: F811
    order, payout = await with_them(), await opened("booster", us.boris, 5_000)

    rows = await says(us.boris, sent((_row(order), 80_000), (RowOf("booster", payout=payout.id), 5_000)), side)

    assert [outcome for outcome, _ in rows] == ["refused"] * 2
    assert rows[0][1] == "You booked no order with this number."
    assert "Only an admin with permission to manage payments can do this." in rows[1][1]
    await db_session.refresh(order)
    await db_session.refresh(payout)
    assert (order.handed_over_at, payout.sent_at) == (None, None)


@pytest.mark.parametrize("side", ["web", "discord"])
async def test_what_is_no_code_is_refused(side, paste, us):  # noqa: F811
    status, why = _refusal(await paste(us.bruno, "I sent it", side))
    assert status == 400 and why.startswith("This is not the code that goes here")

    status, why = _refusal(await paste(us.bruno, SENT + "A" * 100_000, side))
    assert status == 400 and why.startswith("This is too long to be a code of the addon")


async def test_the_same_code_pasted_twice_at_once_is_said_once(apart):  # noqa: F811
    """On the web and in Discord."""
    await apart.set(payment_submitted_at=_now())
    code = sent((RowOf("order", order_number=apart.number, arrived=0), 80_000))

    first, second = await apart.one_after_the_other(
        lambda: apart.bruno.post("/addon/sent", json={"code": code}),
        lambda: apart.bot.post("/bot/addon/sent", json={"discord_id": apart.people["bruno"].discord_id, "code": code}))

    assert [one.json()["rows"][0]["outcome"] for one in (first, second)] == ["done", "already"]
    assert (await apart.heard("bruno"), (await apart.read()).gold_paid) == ([], 0)


# -------------------------------------------------------------------------------- the code that comes back: payouts


@pytest.fixture
def to_send(owes, bought, customer_user, us, as_user):  # noqa: F811
    """A payout of 10,000g that Goldie opened with the route of the panel, to Boris or to Bruno."""
    async def add(kind: str) -> tuple:
        if kind == "booster":
            asked = await owes(us.boris, 10_000)
        else:
            order = await bought(
                customer_user, 100_000, advertiser_id=us.bruno.id, advertiser_commission_rate_bp=1000, status=OrderStatus.COMPLETED)
            asked = {"advertiser_id": str(us.bruno.id), "amount": 10_000, "order_ids": [str(order.id)]}
        answer = await _ok(as_user(us.goldie).post(f"/{kind}-payments/initiate", json=asked))
        return asked, RowOf(kind, payout=uuid.UUID(answer["id"]))
    return add


def _model(kind: str):
    return BoosterPayment if kind == "booster" else AdvertiserPayment


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("side", ["web", "discord"])
async def test_the_code_marks_the_payouts_as_sent_once(side, kind, to_send, says, paste, us, db_session, told):  # noqa: F811
    _, row = await to_send(kind)
    name = "Boris" if kind == "booster" else "Bruno"

    answer = await _ok(paste(us.goldie, sent((row, 10_000)), side))

    assert [(one["what"], one["outcome"], one["says"]) for one in answer["rows"]] == [
        (name, "done", "Its 10,000g is marked as sent. They confirm it with their code once they have it.")]
    assert answer["left"] == "No payout that you opened is left to send."
    payment = await db_session.get(_model(kind), row.payout, populate_existing=True)
    assert (payment.status, payment.sent_at is not None) == ("awaiting_confirmation", True)
    route = "payment-initiated" if kind == "booster" else "advertiser-payout-sent"
    assert [body["payment_code"] for body in told.of(route)] == [payment.payment_code]  # and they get their code, as with the button
    at = payment.sent_at

    assert await says(us.goldie, sent((row, 10_000)), side) == [("already", f"The 10,000g for {name} was already marked as sent.")]
    await db_session.refresh(payment)
    assert payment.sent_at == at and len(told.of(route)) == 1


@pytest.mark.parametrize("side", ["web", "discord"])
async def test_with_several_at_once_each_one_hears_of_theirs(side, to_send, character, paste, us, db_session, told):  # noqa: F811
    before = datetime.fromtimestamp(NOW - 60, timezone.utc).replace(tzinfo=None)
    await character(us.boris, "Boris", updated_at=before)
    await character(us.bruno, "Bruno", payment_character_name="Brunobank", payment_character_realm="Draenor", updated_at=before)
    rows = [(await to_send(kind))[1] for kind in ("booster", "advertiser")]
    told.clear()

    answer = await _ok(paste(us.goldie, sent(*((row, 10_000) for row in rows)), side))

    assert [one["outcome"] for one in answer["rows"]] == ["done", "done"]
    codes = [(await db_session.get(_model(row.kind), row.payout, populate_existing=True)).payment_code for row in rows]
    assert [(route, body.get("booster_discord_id") or body["discord_id"], body["character"], body["payment_code"]) for route, body in told] == [
        ("payment-initiated", us.boris.discord_id, "Boris-Argent Dawn", codes[0]),
        ("advertiser-payout-sent", us.bruno.discord_id, "Brunobank-Draenor", codes[1]),
    ]
    for who, to in ((us.boris, "Boris-Argent Dawn"), (us.bruno, "Brunobank-Draenor")):
        said = list(await db_session.scalars(select(Notification.message).where(Notification.user_id == who.id, Notification.title == "Payout Sent")))
        assert len(said) == 1 and said[0].startswith(f"Your payout of 10,000g was sent to {to}.") and not any(code in said[0] for code in codes)


@pytest.mark.parametrize("kind", KINDS)
async def test_a_character_of_after_the_mail_does_not_have_its_gold(kind, to_send, character, says, us, told):  # noqa: F811
    """The code of the addon can be pasted long after its mails went out, and says when that was."""
    await character(us.boris if kind == "booster" else us.bruno, "Later", updated_at=datetime.fromtimestamp(NOW + 60, timezone.utc).replace(tzinfo=None))
    _, row = await to_send(kind)
    told.clear()

    assert [outcome for outcome, _ in await says(us.goldie, sent((row, 10_000)))] == ["done"]

    (_, body), = told
    assert body["character"] is None


@pytest.fixture
async def paste_apart(session_factory, admin_user):
    """An admin pastes a code with a session of their own, as in production: a refusal forgets what that one had read, and the one that
    the tests share does not. Returns what happened to each mail, once everything that goes after the answer was said."""
    async def paste(*mails: tuple) -> list[str]:
        async with session_factory() as session:
            tasks = BackgroundTasks()
            answer = await addon._say_sent(session, read_sent(sent(*mails)), await session.get(User, admin_user.id), BY_HAND, tasks)
            await tasks()
            return [row.outcome for row in answer.rows]
    yield paste
    async with session_factory() as session:
        await session.execute(delete(Notification).where(Notification.user_id == admin_user.id))
        await session.execute(delete(AuditLog).where(AuditLog.action == AuditAction.GOLD_OUT_OF_PLACE))
        await session.commit()


@pytest.fixture
def open_apart(session_factory, saved, admin_user):  # noqa: F811
    """A payout of one of the two orders of a booster, saved for every session."""
    booster, items = saved

    async def add(which: int, **values) -> BoosterPayment:
        item = items[which]
        async with session_factory() as session:
            payment = BoosterPayment(**{
                "booster_id": booster.id, "admin_id": admin_user.id, "amount": item.amount, "order_ids": json.dumps(item.order_ids),
                "status": PaymentStatus.PENDING, **values})
            session.add(payment)
            await session.commit()
            return payment
    return add


async def test_what_is_refused_takes_no_notice_from_the_others(open_apart, paste_apart, saved, told):  # noqa: F811
    """The booster needs the code to say that they got the gold, and pasting it again would not send it: it is marked as sent already. And
    the admins hear once of the gold that nobody waits for."""
    booster, _ = saved
    first, second = await open_apart(0), await open_apart(1)

    outcomes = await paste_apart(
        (RowOf("booster", payout=first.id), first.amount), (RowOf("booster", payout=second.id), second.amount + 1),
        (RowOf("booster", payout=uuid.uuid4()), 5_000))

    assert outcomes == ["done", "refused", "refused"]
    assert [(body["booster_discord_id"], body["payment_code"]) for body in told.of("payment-initiated")] == [
        (booster.discord_id, first.payment_code)]
    assert [body["title"] for body in told.of("admin-notice")] == ["Gold Out of Place"]


@pytest.mark.parametrize("what", ["open", "cancelled", "of nobody"])
async def test_the_same_payout_pasted_twice_at_once_is_said_once(what, open_apart, paste_apart, session_factory, told):  # noqa: F811
    """On the web and in Discord. The second one waits for the first."""
    payout = uuid.uuid4() if what == "of nobody" else (
        await open_apart(0, **({"status": PaymentStatus.CANCELLED} if what == "cancelled" else {}))).id
    waits_for = func.pg_advisory_xact_lock(func.hashtextextended(f"gold out of place {payout}", 0)) if what == "of nobody" else BoosterPayment.id
    held = select(waits_for) if what == "of nobody" else select(waits_for).where(BoosterPayment.id == payout).with_for_update()

    async with session_factory() as holding:
        await holding.execute(held)
        tasks = [asyncio.create_task(paste_apart((RowOf("booster", payout=payout), 10_000))) for _ in range(2)]
        done, _ = await asyncio.wait(tasks, timeout=1)
        assert not done
        await holding.rollback()
    outcomes = await asyncio.wait_for(asyncio.gather(*tasks), timeout=20)

    assert sorted(outcomes) == ([["already"], ["done"]] if what == "open" else [["refused"]] * 2)
    assert len(told.of("payment-initiated")) == (what == "open") and len(told.of("admin-notice")) == (what != "open")


@pytest.mark.parametrize("kind", KINDS)
async def test_the_gold_has_to_be_the_one_of_the_payout(kind, to_send, says, us, db_session):  # noqa: F811
    _, row = await to_send(kind)

    assert await says(us.goldie, sent((row, 9_000))) == [("refused", "9,000g was sent, and this payout is of 10,000g.")]

    assert (await db_session.get(_model(kind), row.payout, populate_existing=True)).sent_at is None


@pytest.mark.parametrize("kind", KINDS)
async def test_nobody_marks_their_own_payout_as_sent(kind, to_send, says, us):  # noqa: F811
    _, row = await to_send(kind)
    who = us.boris if kind == "booster" else us.bruno
    who.roles, who.admin_permissions = [*who.roles, "admin"], [MANAGE_PAYMENTS]

    assert await says(who, sent((row, 10_000))) == [("refused", NOBODY_PAYS_THEMSELVES)]


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("known", [False, True], ids=["nobody looked at it", "marked as expired"])
async def test_a_payout_whose_code_ran_out_is_sent_with_another_one(known, kind, to_send, says, us, db_session, as_user):  # noqa: F811
    """Its gold is on its way: back in the queue, it would be paid again."""
    asked, row = await to_send(kind)
    model = _model(kind)
    payment = await db_session.get(model, row.payout, populate_existing=True)
    old = payment.payment_code
    payment.expires_at = _now() - timedelta(hours=1)
    if known:
        payment.expire()
    await db_session.commit()

    assert await says(us.goldie, sent((row, 10_000))) == [(
        "done", "Its 10,000g is marked as sent. Its code had run out, so it has a new one, which they get in Discord. They confirm it with their "
        "code once they have it.")]

    await db_session.refresh(payment)
    assert (payment.status, payment.payment_code != old, payment.is_expired) == ("awaiting_confirmation", True, False)
    refused = await as_user(us.goldie).post(f"/{kind}-payments/initiate", json=asked)
    assert refused.status_code == 409
    if kind == "advertiser":
        assert (await _ok(as_user(us.goldie).get(f"/{kind}-payments/{row.payout}/code")))["payment_code"] == payment.payment_code
    await _ok(as_user(us.boris if kind == "booster" else us.bruno).post(
        f"/{kind}-payments/confirm", json={"payment_code": payment.payment_code}))


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("known", [False, True], ids=["nobody looked at it", "marked as expired"])
async def test_what_was_opened_again_meanwhile_is_cancelled(known, kind, to_send, says, us, admin_client, db_session):  # noqa: F811
    """The gold that went out pays it."""
    asked, row = await to_send(kind)
    status = {"status": PaymentStatus.EXPIRED if kind == "booster" else "expired"} if known else {}
    await db_session.execute(update(_model(kind)).where(_model(kind).id == row.payout).values(expires_at=_now() - timedelta(hours=1), **status))
    await db_session.commit()
    again = await _ok(admin_client.post(f"/{kind}-payments/initiate", json=asked))

    (outcome, text), = await says(us.goldie, sent((row, 10_000)))

    assert outcome == "done" and text.endswith("The one of 10,000g that TestAdmin had opened meanwhile is cancelled: do not send it.")
    statuses = {str(one): status for one, status in await db_session.execute(select(_model(kind).id, _model(kind).status))}
    assert statuses == {str(row.payout): "awaiting_confirmation", again["id"]: "cancelled"}


@pytest.mark.parametrize("kind", KINDS)
async def test_whoever_pastes_the_code_the_new_one_goes_to_who_gets_the_gold(kind, to_send, says, us, admin_user, db_session, told):  # noqa: F811
    """Only the admin who opened the payout sees it on the website, and another one can paste what was sent."""
    _, row = await to_send(kind)
    await db_session.execute(update(_model(kind)).values(expires_at=_now() - timedelta(hours=1)))
    await db_session.commit()
    told.clear()

    (_, text), = await says(admin_user, sent((row, 10_000)))

    code = (await db_session.get(_model(kind), row.payout, populate_existing=True)).payment_code
    assert "so it has a new one, which they get in Discord." in text and code not in text
    (route, body), = told
    assert (body.get("booster_discord_id") or body["discord_id"], body["title"], body["payment_code"]) == (
        (us.boris if kind == "booster" else us.bruno).discord_id, "New Payout Code", code)


async def test_who_opened_again_what_they_had_sent_reads_that_it_was_them(to_send, says, us, as_user, db_session):  # noqa: F811
    asked, row = await to_send("booster")
    await db_session.execute(update(BoosterPayment).values(expires_at=_now() - timedelta(hours=1)))
    await db_session.commit()
    await _ok(as_user(us.goldie).post("/booster-payments/initiate", json=asked))

    (_, text), = await says(us.goldie, sent((row, 10_000)))

    assert text.endswith("The one of 10,000g that you had opened meanwhile is cancelled: do not send it.")


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("what", ["cancelled", "of nobody", "paid again"])
async def test_gold_that_nobody_waits_for_is_told_to_the_admins(what, kind, to_send, says, us, admin_client, db_session, told):  # noqa: F811
    asked, row = await to_send(kind)
    name = "Boris" if kind == "booster" else "Bruno"
    if what == "cancelled":
        await _ok(admin_client.post(f"/{kind}-payments/{row.payout}/cancel"))
        why = "this payout was cancelled"
    elif what == "of nobody":
        row, name, why = RowOf(kind, payout=uuid.uuid4()), "Somebody", "this payout was cancelled"
    else:
        await db_session.execute(update(_model(kind)).where(_model(kind).id == row.payout).values(expires_at=_now() - timedelta(hours=1)))
        await db_session.commit()
        again = await _ok(admin_client.post(f"/{kind}-payments/initiate", json=asked))
        await _ok(admin_client.post(f"/{kind}-payments/{again['id']}/mark-sent"))
        why = None
    told.clear()

    (outcome, text), = await says(us.goldie, sent((row, 10_000)))

    assert outcome == "refused" and text.startswith("Its gold was sent, and ") and text.endswith(" The admins with Manage Payments know it.")
    if why:
        assert text == f"Its gold was sent, and {why}. The admins with Manage Payments know it."
    notice, = told.of("admin-notice")
    assert (notice["title"], notice["call_admins"], notice["url"]) == ("Gold Out of Place", True, f"/admin/payments/{kind}")
    assert notice["message"].startswith(f"Goldie sent 10,000g to {name}, and ")
    entry, = await db_session.scalars(select(AuditLog).where(AuditLog.action == AuditAction.GOLD_OUT_OF_PLACE))
    assert (entry.user_id, entry.resource_id, entry.details["amount"]) == (us.goldie.id, str(row.payout), 10_000)

    assert await says(us.goldie, sent((row, 10_000))) == [(outcome, text)]  # and nobody hears it twice
    assert len(told.of("admin-notice")) == 1


async def test_what_breaks_one_does_not_stop_the_others(to_send, says, us, monkeypatch, db_session):  # noqa: F811
    from app.routers import booster_payments

    (_, first), (_, second) = await to_send("booster"), await to_send("advertiser")

    async def breaks(*_args, **_more):
        raise RuntimeError("The database went away")
    monkeypatch.setattr(booster_payments, "mark_sent", breaks)

    rows = await says(us.goldie, sent((first, 10_000), (second, 10_000)))

    assert [outcome for outcome, _ in rows] == ["refused", "done"]
    assert rows[0][1] == "It could not be written down. Paste the code again."
