"""What the addon of an admin saw in their mailbox: a list to look at, and what they say yes to is written down as any other payment.

Covers:
- Pasting it writes nothing: it says of each mail whose it is, who sent it, what happens and what is left
- Who gave it is known when the advertiser sends it with a character of theirs. If not, the admin says it
- What is not as it should be has no tick, and its reason: a code of no order, an order that has ended, more gold than what is left,
  an order of the admin themselves, a mail that somebody wrote down already
- Each one is written down on its own, with the rules, the notices and the history of a payment
- The same mail is not written down twice: today or in a week, by one admin or by two, with the form or with a code. Two mails that are
  alike can be written if the admin says so
- The migration keeps who sent it and when it arrived

The codes are in test_addon_codes.py, and the addon in test_addon.py.
"""

from __future__ import annotations

import calendar
import re
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select, update

from app.config import get_settings
from app.models.booster_character import BoosterCharacter
from app.models.customer import Referral
from app.models.order import Order, OrderStatus, Region
from app.models.transaction import PaymentMethod, Transaction, TransactionType
from app.models.user import User
from app.permissions import GOLD_OF_YOUR_OWN
from app.services.addon_codes import ARRIVED
from app.wording import time_mark
from tests.test_addon_codes import made as coded
from tests.test_advertiser_collects import PAYING, account, made, places, us  # noqa: F401  fixtures
from tests.test_collects_at_once import apart  # noqa: F401  fixture
from tests.test_payment_deadline import MIGRATIONS
from tests.test_roll_expiry import _now
from tests.test_team_invitations import _ok, _refusal, as_user, person  # noqa: F401  fixtures
from tests.test_who_hears import channel, told  # noqa: F401  told is a fixture

pytestmark = pytest.mark.asyncio(loop_scope="session")

BRUNO = "Brunobank-Ragnaros"
WITH_THE_OTHERS = "This counts with the mails of this order that are before it here."
AN_HOUR_AGO = timedelta(hours=1)


def _at(when: datetime) -> int:
    return calendar.timegm(when.timetuple())


def mail(order: Order | str, gold: int, sender: str = BRUNO, ago: timedelta = AN_HOUR_AGO, silver: int = 0) -> dict:
    code = order if isinstance(order, str) else order.verification_code
    return {"sender": sender, "code": code, "copper": gold * 10_000 + silver * 100, "at": _at(_now() - ago)}


@pytest.fixture
def fresh(db_session):
    """Every real request has its own session. Here they share one, and what looks and undoes it forgets what the test had read."""
    async def read() -> None:
        for thing in list(db_session.identity_map.values()):
            await db_session.refresh(thing)
    return read


@pytest.fixture
def look(as_user, bot_client, us, fresh):  # noqa: F811
    """Paste it, and read what it would do."""
    async def ask(*mails: dict, by: User | None = None, side: str = "web") -> list[dict]:
        by, code = by or us.goldie, coded(ARRIVED, {"character": "Goldvault-Draenor", "mails": list(mails)})
        answer = await _ok(
            as_user(by).post("/addon/arrived", json={"code": code}) if side == "web"
            else bot_client.post("/bot/addon/arrived", params={"admin_discord_id": by.discord_id}, json={"code": code}))
        await fresh()
        return answer["mails"]
    return ask


def yes(row: dict, given_by: str | None = None) -> dict:
    """A mail that the admin ticks: with what the page showed of it."""
    return {
        **{name: row[name] for name in ("sender", "code", "copper", "at", "arrived_before")}, "given_by": given_by or row["given_by"],
        "sure": bool(row["doubts"]),
    }


@pytest.fixture
def write(as_user, bot_client, us, fresh):  # noqa: F811
    async def send(*ticked: dict, by: User | None = None, side: str = "web") -> dict:
        by, body = by or us.goldie, {"character": "Goldvault-Draenor", "mails": list(ticked)}
        answer = await _ok(
            as_user(by).post("/addon/arrived/write", json=body) if side == "web"
            else bot_client.post("/bot/addon/arrived/write", params={"admin_discord_id": by.discord_id}, json=body))
        await fresh()
        return answer
    return send


@pytest.fixture
def ordinary(made):  # noqa: F811
    """An order that an admin collects, of 100,000g."""
    async def add(**values) -> Order:
        return await made(**{"advertiser_collects": False, "advertiser_id": None, "advertiser_commission_rate_bp": None, **values})
    return add


@pytest.fixture
def with_them(made):  # noqa: F811
    async def add(**values) -> Order:
        return await made(**{"payment_submitted_at": _now(), "collected_at": _now(), **values})
    return add


async def _ledger(db_session, order: Order) -> list[tuple[int, str]]:
    return [(gold, sender) for gold, sender in await db_session.execute(
        select(Transaction.gold_amount, Transaction.mail_sender).where(Transaction.order_id == order.id).order_by(Transaction.created_at))]


# ---------------------------------------------------------------------------------------------------- what it shows


@pytest.mark.parametrize("side", ["web", "discord"])
async def test_it_says_what_each_mail_does_and_writes_nothing(side, look, with_them, ordinary, places, db_session, us, told):  # noqa: F811
    whole, part, hers = await with_them(), await with_them(), await ordinary()

    first, second, third = await look(
        mail(whole, 80_000), mail(part, 50_000), mail(hers, 100_000, "Anabel-Draenor"), side=side)

    assert (first["order_number"], first["customer"], first["advertiser"], first["gold"]) == (whole.order_number, "Ana", "Bruno", 80_000)
    assert (first["given_by"], first["tick"], first["doubts"], first["why_not"]) == ("advertiser", True, [], None)
    assert [(one["given_by"], one["happens"], one["left"]) for one in first["outcomes"]] == [
        ("advertiser", "The order starts. Bruno keeps 20,000g.", 0),
        ("customer", None, None),
    ]
    assert first["outcomes"][1]["why_not"].startswith("This order says that its gold is with Bruno.")
    assert (second["outcomes"][0]["happens"], second["outcomes"][0]["left"], second["tick"]) == ("30,000g is left to hand over.", 30_000, True)
    assert datetime.fromisoformat(first["arrived_at"]) == datetime.fromtimestamp(first["at"], timezone.utc).replace(tzinfo=None)
    assert (third["given_by"], [one["given_by"] for one in third["outcomes"]]) == ("customer", ["customer"])
    assert (third["outcomes"][0]["happens"], third["tick"], third["advertiser"]) == ("The order starts.", True, None)

    assert await db_session.scalar(select(func.count(Transaction.id))) == 0
    for order in (whole, part, hers):
        await db_session.refresh(order)
        assert (order.status, order.gold_paid or 0) == (OrderStatus.PENDING, 0)
    assert told == []


async def test_two_parts_of_an_order_are_counted_one_after_the_other(look, with_them, places):  # noqa: F811
    order = await with_them()

    first, second = await look(mail(order, 30_000, ago=timedelta(hours=1)), mail(order, 50_000, ago=timedelta(hours=3)))

    # The one that arrived before is the first one. What the order had is what is written down of it now: nothing
    assert [(row["gold"], row["arrived_before"], row["outcomes"][0]["happens"], row["notes"]) for row in (first, second)] == [
        (50_000, 0, "30,000g is left to hand over.", []), (30_000, 0, "The order starts. Bruno keeps 20,000g.", [WITH_THE_OTHERS])]
    assert first["tick"] and second["tick"]


@pytest.mark.parametrize("values, gold, happens", [
    ({"status": OrderStatus.CANCELLED}, 100_000, "The order is cancelled: 100,000g goes back to Ana."),
    ({"status": OrderStatus.CANCELLED}, 80_000, "The order is cancelled: 100,000g goes back to Ana. Bruno kept 20,000g of it."),
    ({"status": OrderStatus.CANCELLED}, 50_000, "The order is cancelled, and 50,000g is still with Bruno. Give nothing back yet."),
])
async def test_a_cancelled_order_says_what_goes_back(values, gold, happens, look, with_them, places):  # noqa: F811
    row, = await look(mail(await with_them(**values), gold))

    assert (row["outcomes"][0]["happens"], row["tick"]) == (happens, True)


@pytest.mark.parametrize("how", ["the one that they collect with", "the linked one", "the one for payouts", "another"])
async def test_who_gave_it_is_known_by_the_character(how, look, with_them, places, us, db_session):  # noqa: F811
    db_session.add(BoosterCharacter(
        discord_id=us.bruno.discord_id, character_name="Brunito", character_realm="Argent Dawn", region="eu", faction="horde",
        payment_character_name="Brunopay", payment_character_realm="Quel'Thalas",
    ))
    await db_session.commit()
    sender = {
        "the one that they collect with": "brunobank-RAGNAROS", "the linked one": "Brunito-ArgentDawn",
        "the one for payouts": "Brunopay-Quel'Thalas", "another": "Stranger-Draenor",
    }[how]

    row, = await look(mail(await with_them(), 80_000, sender))

    if how == "another":
        assert (row["given_by"], row["tick"]) == (None, False)
        assert row["notes"] == ["Stranger-Draenor is not a character of Bruno that we know. Say who gave it."]
        assert [one["given_by"] for one in row["outcomes"]] == ["advertiser", "customer"]
    else:
        assert (row["given_by"], row["tick"], row["notes"]) == ("advertiser", True, [])


@pytest.mark.parametrize("sender", ["Brunobank-Ragnaros", "Brunito-Argent Dawn", "Brunopay-Quel'Thalas"], ids=["they collect with it", "linked", "for payouts"])
async def test_a_character_is_theirs_in_its_region(sender, look, with_them, places, us, db_session):  # noqa: F811
    """A mail does not say its region, so it is the one of its order. Whoever has the same name in another one is somebody else."""
    db_session.add(BoosterCharacter(
        discord_id=us.bruno.discord_id, character_name="Brunito", character_realm="Argent Dawn", region="eu", faction="horde",
        payment_character_name="Brunopay", payment_character_realm="Quel'Thalas",
    ))
    await db_session.commit()

    here, there = await look(mail(await with_them(), 80_000, sender), mail(await with_them(region=Region.US), 80_000, sender))

    assert (here["given_by"], here["tick"]) == ("advertiser", True)
    assert (there["given_by"], there["tick"], there["notes"]) == (
        None, False, [f"{sender} is not a character of Bruno that we know. Say who gave it."])


@pytest.mark.parametrize("values, gold, doubt", [
    ({}, 120_000, "It is 20,000g more than what is left to pay."),
    ({"gold_paid": 100_000, "status": OrderStatus.IN_PROGRESS}, 5_000, "Nothing is left to pay of this order."),
    ({"gold_paid": 100_000, "status": OrderStatus.COMPLETED}, 5_000, "This order is completed already."),
    ({"status": OrderStatus.CANCELLED}, 50_000, "This order is cancelled: its gold goes back to its customer."),
], ids=["more", "paid", "completed", "cancelled"])
async def test_what_is_not_as_it_should_be_has_no_tick(values, gold, doubt, look, ordinary, places):  # noqa: F811
    row, = await look(mail(await ordinary(**values), gold, "Anabel-Draenor"))

    assert (row["doubts"], row["tick"], row["why_not"]) == ([doubt], False, None)


async def test_what_cannot_be_written_says_why(look, ordinary, with_them, made, places):  # noqa: F811
    no_price = await ordinary(service_id=None, total_gold=0)
    arrived = await made(gold_paid=100_000, handed_over_at=_now(), status=OrderStatus.CONFIRMED)
    too_much = await with_them()

    rows = await look(
        mail("PAY-NOBODY22", 5, ago=timedelta(hours=9)), mail(no_price, 5, ago=timedelta(hours=8)), mail(arrived, 5, ago=timedelta(hours=7)),
        mail(too_much, 100_001, ago=timedelta(hours=6)), mail(too_much, 0, silver=50, ago=timedelta(hours=5)))

    assert not any(row["tick"] for row in rows)
    assert (rows[0]["order_number"], rows[0]["why_not"]) == (None, "No order has this code.")
    assert "no price yet" in rows[1]["why_not"]
    # The hand-over is complete: what comes then is of the customer, if anybody's
    assert rows[2]["outcomes"][0]["why_not"].startswith("An admin has all the gold of this order already.")
    assert rows[3]["outcomes"][0]["why_not"] == "Only 100,000g can arrive for this order."
    assert rows[4]["why_not"] == "It is less than 1g."


async def test_silver_is_said_and_not_written(look, with_them, places):  # noqa: F811
    row, = await look(mail(await with_them(), 80_000, silver=37))

    assert (row["gold"], row["tick"], row["notes"]) == (80_000, True, ["It has some silver too, which is not written down."])


@pytest.mark.parametrize("which", ["customer_id", "advertiser_id"])
async def test_another_admin_writes_down_the_gold_of_ones_own_order(which, look, write, ordinary, places, us, monkeypatch):  # noqa: F811
    order = await ordinary(**{which: us.goldie.id})

    row, = await look(mail(order, 100_000))

    assert (row["why_not"], row["tick"]) == (GOLD_OF_YOUR_OWN, False)
    answer = await write(yes({**row, "given_by": "customer"}))
    assert [(one["outcome"], one["says"]) for one in answer["rows"]] == [("refused", GOLD_OF_YOUR_OWN)]

    monkeypatch.setattr(get_settings(), "owner_discord_id", us.goldie.discord_id)  # who may be the only admin
    row, = await look(mail(order, 100_000))
    assert (row["why_not"], row["doubts"], row["tick"]) == (None, ["It is your own order."], False)


# ------------------------------------------------------------------------------------------------- what is written


@pytest.mark.parametrize("side", ["web", "discord"])
async def test_what_is_ticked_is_a_payment_as_any_other(side, look, write, with_them, ordinary, places, us, db_session, told):  # noqa: F811
    collected, hers = await with_them(), await ordinary()
    rows = await look(mail(collected, 80_000), mail(hers, 60_000, "Anabel-Draenor"), side=side)

    answer = await write(*map(yes, rows), side=side)

    assert [(one["order_number"], one["outcome"], one["says"]) for one in answer["rows"]] == [
        (collected.order_number, "done", "80,000g written down. The order starts. Bruno keeps 20,000g."),
        (hers.order_number, "done", "60,000g written down. 40,000g is left to pay."),
    ]
    assert answer["says"] == "2 written down."
    first = await db_session.scalar(select(Transaction).where(Transaction.order_id == collected.id, Transaction.gold_amount == 80_000))
    assert (first.type, first.payment_method, first.confirmed_by, first.paid_by_discord_id) == (
        TransactionType.PAYMENT, PaymentMethod.MAIL, us.goldie.id, us.bruno.discord_id)
    assert (first.paid_by_character, first.paid_by_realm, first.character_received, first.realm_received) == (
        "Brunobank", "Ragnaros", "Goldvault", "Draenor")
    assert (first.mail_sender, _at(first.mail_arrived_at)) == (BRUNO, rows[0]["at"])
    for order, status, paid in ((collected, OrderStatus.CONFIRMED, 100_000), (hers, OrderStatus.PENDING, 60_000)):
        await db_session.refresh(order)
        assert (order.status, order.gold_paid) == (status, paid)
    heard = {(body["discord_id"], body["title"]) for body in told.of("notification")}
    assert {(us.bruno.discord_id, "Hand-over Received"), (us.ana.discord_id, "Payment Confirmed")} <= heard


async def test_two_parts_are_written_one_after_the_other(look, write, with_them, places, db_session):  # noqa: F811
    order = await with_them()
    rows = await look(mail(order, 50_000, ago=timedelta(hours=3)), mail(order, 30_000))

    answer = await write(*map(yes, rows))

    assert [one["outcome"] for one in answer["rows"]] == ["done", "done"]
    await db_session.refresh(order)
    assert (order.status, order.gold_paid) == (OrderStatus.CONFIRMED, 100_000)


@pytest.mark.parametrize("side", ["web", "discord"])
@pytest.mark.parametrize("whose", ["collected", "ordinary"])
async def test_of_two_parts_the_admin_can_write_down_only_the_second(whose, side, look, write, with_them, ordinary, places, db_session):  # noqa: F811
    """They take the tick off the first one, and nothing of the order has changed."""
    order = await (with_them() if whose == "collected" else ordinary())
    _, second = await look(mail(order, 50_000, ago=timedelta(hours=3)), mail(order, 30_000), side=side)

    answer = await write(yes(second), side=side)

    left = "50,000g is left to hand over." if whose == "collected" else "70,000g is left to pay."
    assert [(one["outcome"], one["says"]) for one in answer["rows"]] == [("done", f"30,000g written down. {left}")]
    assert await _ledger(db_session, order) == [(30_000, BRUNO)]


async def test_a_part_that_somebody_wrote_down_meanwhile_stops_both(look, write, ordinary, places, db_session, us):  # noqa: F811
    order = await ordinary()
    rows = await look(mail(order, 50_000, ago=timedelta(hours=3)), mail(order, 30_000))
    await write(yes((await look(mail(order, 10_000, ago=timedelta(hours=8))))[0]), by=us.admin)

    answer = await write(*map(yes, rows))

    assert [(one["outcome"], one["says"]) for one in answer["rows"]] == [
        ("refused", "10,000g of this order was written down a moment ago. Look at it again before you write more.")] * 2
    assert [gold for gold, _ in await _ledger(db_session, order)] == [10_000]


async def test_gold_of_a_cancelled_order_is_written_once_although_it_has_a_doubt(look, write, ordinary, places, db_session):  # noqa: F811
    """Whoever says that they are sure of a mail did not see the one that was written meanwhile."""
    order = await ordinary(status=OrderStatus.CANCELLED)
    row, = await look(mail(order, 50_000))
    assert yes(row)["sure"]

    outcomes = [(await write(yes(row)))["rows"][0]["outcome"] for _ in range(2)]

    assert outcomes == ["done", "refused"]
    assert [gold for gold, _ in await _ledger(db_session, order)] == [50_000]


async def test_an_admin_who_brought_the_customer_can_look_at_their_mail(look, ordinary, places, us, db_session):  # noqa: F811
    """What is tried of a completed order gives them their reward, and undoing it forgets what was read of them."""
    db_session.add(Referral(referrer_id=us.goldie.id, referred_id=us.ana.id, referral_code="GOLDIE1", reward_rate_bp=1000, reward_limit=50_000))
    await db_session.commit()
    completed, other = await ordinary(status=OrderStatus.COMPLETED, gold_paid=60_000), await ordinary()

    first, second = await look(mail(completed, 40_000, "Anabel-Draenor", ago=timedelta(hours=2)), mail(other, 100_000, "Anabel-Draenor"))

    assert (first["outcomes"][0]["happens"], first["doubts"]) == ("The order is paid.", ["This order is completed already."])
    assert (second["outcomes"][0]["happens"], second["tick"]) == ("The order starts.", True)
    assert (us.goldie.loyalty_balance or 0, us.ana.loyalty_balance or 0) == (0, 0)


async def test_who_gave_it_can_be_said_by_the_admin(look, write, with_them, places, db_session):  # noqa: F811
    order = await with_them()
    row, = await look(mail(order, 80_000, "Stranger-Draenor"))

    unsaid = await write(yes(row))
    assert unsaid["rows"][0]["outcome"] == "refused" and unsaid["rows"][0]["says"].startswith("Say who gave you this gold")

    said = await write(yes(row, "advertiser"))

    assert said["rows"][0]["outcome"] == "done"
    assert await _ledger(db_session, order) == [(80_000, "Stranger-Draenor"), (20_000, None)]


async def test_one_that_is_refused_does_not_stop_the_others(look, write, with_them, places, db_session):  # noqa: F811
    first, second = await with_them(), await with_them()
    rows = await look(mail(first, 80_000), mail(second, 80_000))
    number = second.order_number

    answer = await write({**yes(rows[0]), "arrived_before": 5}, {**yes(rows[0]), "code": "PAY-NOBODY22"}, yes(rows[1]))

    assert [(one["order_number"], one["outcome"]) for one in answer["rows"]][1:] == [(None, "refused"), (number, "done")]
    assert answer["rows"][0]["says"].startswith("The gold of this order changed a moment ago.")
    assert answer["says"] == "1 written down, 2 refused."


# ------------------------------------------------------------------------------------------- the same mail, twice


async def _looks_like(db_session, order, who: str) -> str:
    written = await db_session.scalar(select(Transaction.created_at).where(Transaction.order_id == order.id).order_by(Transaction.created_at).limit(1))
    return f"It looks like the one that {who} wrote down on {time_mark(written)}."


async def test_a_mail_that_was_written_down_has_no_tick(look, write, with_them, places, db_session):  # noqa: F811
    """With parts the amount alone does not stop it: 30,000g twice would be the whole hand-over."""
    order = await with_them()
    seen = mail(order, 40_000)
    row, = await look(seen)
    await write(yes(row))

    again, = await look({**seen, "sender": "Brunobank-Ragnaros", "at": seen["at"] + 1_800})  # another computer works it out a bit later

    doubt = await _looks_like(db_session, order, "Goldie")
    assert (again["doubts"], again["tick"]) == ([doubt], False)
    refused = await write({**yes(again), "sure": False})
    assert [(one["outcome"], one["says"]) for one in refused["rows"]] == [("refused", doubt)]
    assert await _ledger(db_session, order) == [(40_000, BRUNO)]

    other_day, = await look({**seen, "at": seen["at"] - 86_400})
    assert (other_day["doubts"], other_day["tick"]) == ([], True)
    of_another, = await look({**seen, "sender": "Stranger-Draenor"})
    assert of_another["doubts"] == []


async def test_one_that_was_written_with_the_form_is_known_too(look, with_them, as_user, us, places, db_session):  # noqa: F811
    order = await with_them()
    await _ok(as_user(us.admin).post("/transactions", json={
        **PAYING, "order_number": order.order_number, "gold_amount": 40_000, "payment_code": order.verification_code, "given_by": "advertiser",
        "arrived_before": 0, "payment_method": "mail",
    }))

    row, = await look(mail(order, 40_000))

    assert row["doubts"] == [await _looks_like(db_session, order, "TestAdmin")]


async def test_one_of_other_days_is_another_one(look, with_them, as_user, us, places, db_session):  # noqa: F811
    """The form does not say when the mail arrived, only when it was written down: this one had not arrived yet."""
    order = await with_them()
    await _ok(as_user(us.admin).post("/transactions", json={
        **PAYING, "order_number": order.order_number, "gold_amount": 40_000, "payment_code": order.verification_code, "given_by": "advertiser",
        "arrived_before": 0, "payment_method": "mail",
    }))
    await db_session.execute(update(Transaction).values(created_at=_now() - timedelta(days=2)))
    await db_session.commit()

    row, = await look(mail(order, 40_000))

    assert (row["doubts"], row["tick"]) == ([], True)


async def test_what_the_advertiser_kept_is_not_a_mail(look, write, with_them, places, db_session):  # noqa: F811
    """They kept 20,000g, which are in the ledger. The price went up, and the customer sends 20,000g more."""
    order = await with_them()
    await write(yes((await look(mail(order, 80_000)))[0]))
    assert [gold for gold, _ in await _ledger(db_session, order)] == [80_000, 20_000]
    order.total_gold = 120_000
    await db_session.commit()

    row, = await look(mail(order, 20_000, "Anabel-Draenor"))

    assert row["doubts"] == []
    assert next(one["happens"] for one in row["outcomes"] if one["given_by"] == "customer") == "The order is paid."


async def test_two_mails_that_are_alike_can_be_two(look, write, with_them, places, db_session):  # noqa: F811
    """They sent 40,000g twice, one after the other."""
    order = await with_them()

    first, second = await look(mail(order, 40_000), mail(order, 40_000, ago=timedelta(minutes=55)))

    assert (first["tick"], second["tick"], second["doubts"]) == (True, False, ["It looks like another one of this code."])
    answer = await write(yes(first), yes(second))
    assert [one["outcome"] for one in answer["rows"]] == ["done", "done"]
    assert [gold for gold, _ in await _ledger(db_session, order)] == [40_000, 40_000, 20_000]


async def test_two_admins_at_once_write_it_once(apart):  # noqa: F811
    """The second one waits for the first, and reads who wrote it."""
    await apart.set(payment_submitted_at=_now())
    code = (await apart.read()).verification_code
    ticked = {"sender": BRUNO, "code": code, "copper": 400_000_000, "at": _at(_now() - AN_HOUR_AGO), "arrived_before": 0,
              "given_by": "advertiser", "sure": False}
    body = {"character": "Goldvault-Draenor", "mails": [ticked]}

    first, second = await apart.one_after_the_other(
        lambda: apart.admin.post("/addon/arrived/write", json=body),
        lambda: apart.bot.post("/bot/addon/arrived/write", params={"admin_discord_id": apart.admin_user.discord_id}, json=body))

    assert [one.json()["rows"][0]["outcome"] for one in (first, second)] == ["done", "refused"]
    assert re.fullmatch(r"It looks like the one that TestAdmin wrote down on <t:\d+:f>\.", second.json()["rows"][0]["says"])
    assert await apart.ledger() == [("payment", 40_000, False)]


async def test_two_who_look_at_the_same_orders_do_not_wait_for_ever(apart, session_factory):  # noqa: F811
    """Each one in another order. Looking at them locks them for a moment."""
    import asyncio

    _, other = await apart.another()
    await apart.set(payment_submitted_at=_now())
    async with session_factory() as session:
        codes = list(await session.scalars(select(Order.verification_code).where(Order.order_number.in_([apart.number, other]))))
    ways = [[mail(one, 5_000, ago=timedelta(hours=n)) for n, one in enumerate(some, 1)] for some in (codes, codes[::-1])]

    answers = await asyncio.gather(*(
        apart.admin.post("/addon/arrived", json={"code": coded(ARRIVED, {"character": "Goldvault-Draenor", "mails": way})})
        for way in ways * 4))

    assert [one.status_code for one in answers] == [200] * 8
    assert await apart.ledger() == []


# ------------------------------------------------------------------------------------------------- who can use it


@pytest.mark.parametrize("path, body", [("/addon/arrived", {"code": "x"}), ("/addon/arrived/write", {"character": "A-B", "mails": []})])
async def test_only_the_admins_of_the_payments_use_it(path, body, as_user, us, bot_client):  # noqa: F811
    assert (await as_user(us.bruno).post(path, json=body)).status_code == 403
    answer = await bot_client.post(f"/bot{path}", params={"admin_discord_id": us.bruno.discord_id}, json=body)
    assert answer.status_code == 403


async def test_what_is_no_code_is_refused(as_user, us):  # noqa: F811
    status, why = _refusal(await as_user(us.goldie).post("/addon/arrived", json={"code": "80,000g from Bruno"}))

    assert status == 400 and why.startswith("This is not the code that goes here")


def test_the_migration_comes_after_the_last_one():
    text = (MIGRATIONS / "076_mail_of_a_payment.py").read_text(encoding="utf-8")

    assert 'down_revision = "075_commission_paid_back"' in text
    assert "mail_sender" in text and "mail_arrived_at" in text
