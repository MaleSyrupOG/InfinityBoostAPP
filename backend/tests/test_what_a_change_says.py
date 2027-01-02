"""Each page hears which of the lists of everybody a change of an order can have changed, and if the order is theirs.

Every open page heard that something had changed and asked for all of its lists again, at the same moment and for the order of somebody else.

Covers:
- `lists` in order_update: the queue, the open rolls and what is owed. Without it nobody knows, and a page asks for everything as before
- `yours` only in the copy of who is in the order, or was: its customer, its advertiser, its booster and whoever had a place in it
- rolling_update: how many rolls there are while the round goes on, and the lists that change when it opens, closes or goes away, or when the time that
  is left of it is another one: the first roll, and the round that an admin opened by hand
- Nobody stops hearing anything, each page hears it once, and no field of before is missing
- Who had a place in an order and works here no more does not hear of it
- What is saved is told also when the database does not answer after that
"""

from __future__ import annotations

from contextlib import suppress
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import update

from app import main
from app.models.gold_receiver import GoldReceiver
from app.models.marketing import AdvertiserTier
from app.models.order import (
    BoosterRole, BoostStep, Faction, Order, OrderBooster, OrderBoosterStatus, OrderRoll, OrderStatus, Region,
)
from app.models.user import UserRole
from app.services.order_notices import everybody_in
from app.services.roll_service import ROLL_MINUTES
from app.websocket import ConnectionManager, manager
from tests.test_friend_reward import account, web  # noqa: F401  fixtures
from tests.test_payment_deadline import _new_order, _now
from tests.test_team_invitations import FakeSocket, _messages, pages  # noqa: F401  the last one is a fixture

pytestmark = pytest.mark.asyncio(loop_scope="session")

INSIDE = ("customer", "advertiser", "booster", "former", "invited")  # who is in the order of these tests, or was
OUTSIDE = ("another booster", "another advertiser", "admin")
WON = {"status": OrderStatus.CONFIRMED, "gold_paid": 100_000, "place": OrderBoosterStatus.INVITED}


@pytest.fixture
async def world(account, admin_user, test_service, db_session, web, bot_client, pages):  # noqa: F811
    """An order as it is asked for, with everybody who is in it or was, and the open pages of them and of others. Nobody has heard anything."""
    async def booster(name: str):
        return await account(name, role=UserRole.BOOSTER, roles=["customer", "booster"])

    async def advertiser(name: str):
        return await account(name, role=UserRole.ADVERTISER, roles=["customer", "advertiser"], advertiser_tier=AdvertiserTier.SILVER)
    people = {
        "customer": await account("Carla"), "advertiser": await advertiser("Ada"), "booster": await booster("Boris"), "former": await booster("Fede"),
        "invited": await booster("Ivy"), "another booster": await booster("Otto"), "another advertiser": await advertiser("Olga"), "admin": admin_user,
    }

    db_session.add(GoldReceiver(character_name="Goldvault", character_realm="Draenor", region=Region.EU, faction=Faction.HORDE))

    async def make(**values):
        place, rolled, collects = values.pop("place", None), values.pop("rolled", ()), values.get("advertiser_collects")
        order = _new_order(people["customer"].id, test_service.id, **{
            "advertiser_id": people["advertiser"].id, "advertiser_commission_rate_bp": 2000, **values})
        if place:
            order.booster_id = people["booster"].id
        db_session.add(order)
        if collects:
            db_session.add(GoldReceiver(
                character_name="Adabank", character_realm="Ragnaros", region=Region.EU, faction=Faction.HORDE, advertiser_id=people["advertiser"].id))
        await db_session.flush()
        states = {"former": OrderBoosterStatus.REASSIGNED, "invited": OrderBoosterStatus.DECLINED, **({"booster": place} if place else {})}
        db_session.add_all([OrderBooster(
            order_id=order.id, booster_id=people[who].id, role=BoosterRole.MDPS, status=state,
            invitation_expires_at=_now() + timedelta(minutes=10) if state == OrderBoosterStatus.INVITED else None,
        ) for who, state in states.items()])
        db_session.add_all([OrderRoll(order_id=order.id, booster_id=people[who].id, roll_value=value, role="mdps") for who, value in rolled])
        await db_session.commit()

        async def ask(who: str, method: str, path: str, **sent):
            answer = await web(people[who], method, path, **sent)
            assert answer.status_code == 200, answer.text
            await db_session.refresh(order)

        async def bot(path: str, **sent):
            answer = await bot_client.post(f"/bot/orders/{order.order_number}/{path}", json=sent)
            assert answer.status_code == 200, answer.text
            await db_session.refresh(order)
        opened = {name: await pages(who) for name, who in people.items()}
        return SimpleNamespace(
            order=order, id=order.id, number=order.order_number, people=people, pages=opened, ask=ask, bot=bot, db=db_session,
            heard=lambda who, kind="order_update": _messages(opened[who], kind),
        )
    return make


def _confirms(w, left: int = 100_000):
    return w.ask("admin", "POST", f"/admin/orders/{w.id}/confirm-payment", json={"payment_code": w.order.verification_code, "left": left})


def _writes_down(w, gold: int, **who):
    return w.ask("admin", "POST", "/transactions", json={
        "order_id": str(w.id), "type": "payment", "gold_amount": gold, "character_received": "Goldvault", "realm_received": "Draenor",
        "arrived_before": w.order.gold_paid, "payment_code": w.order.verification_code, **who})


async def _runs_out(w):
    w.order.payment_due_at = _now() - timedelta(minutes=5)
    await w.db.commit()
    await main.run_payment_deadlines(w.db)


async def _time_is_up(w):
    await w.db.execute(update(OrderBooster).where(
        OrderBooster.order_id == w.id, OrderBooster.status == OrderBoosterStatus.INVITED).values(invitation_expires_at=_now() - timedelta(minutes=1)))
    await w.db.commit()


async def _nobody_answers(w):
    await _time_is_up(w)
    await main.expire_assignments(w.db)


SENT = {"payment_submitted_at": _now()}
WITH_ADA = {"advertiser_collects": True, "pay_to_character": "Adabank", "pay_to_realm": "Ragnaros"}
CHANGES = {
    # what happens: (how the order was, what somebody does, the lists of everybody that it can have changed)
    "the customer says that they paid": ({}, lambda w: w.ask("customer", "POST", f"/orders/{w.id}/submit-payment"), []),
    "the customer paid the advertiser": (WITH_ADA, lambda w: w.ask("customer", "POST", f"/orders/{w.id}/submit-payment"), []),
    "the advertiser has the gold": (WITH_ADA, lambda w: w.ask("advertiser", "POST", f"/orders/{w.id}/submit-payment"), []),
    "the advertiser handed it over": ({**WITH_ADA, **SENT}, lambda w: w.ask("advertiser", "POST", f"/orders/{w.id}/handed-over"), []),
    "the winner takes it": (WON, lambda w: w.ask("booster", "POST", f"/orders/{w.id}/accept-assignment"), ["owed"]),
    "the payment is confirmed": (SENT, _confirms, ["queue"]),
    "the winner does not want it": (WON, lambda w: w.ask("booster", "POST", f"/orders/{w.id}/decline-assignment"), ["queue"]),
    "the winner does not answer": (WON, _nobody_answers, ["queue"]),
    "its roll opens": ({"status": OrderStatus.CONFIRMED, "gold_paid": 100_000}, lambda w: w.bot("start-roll", roll_duration_minutes=10), ["queue", "rolls"]),
    "its roll closes": (
        {"status": OrderStatus.ROLLING, "gold_paid": 100_000, "roll_ends_at": _now() + timedelta(hours=1)},
        lambda w: w.ask("admin", "POST", f"/orders/{w.id}/end-roll"), ["queue", "rolls"],
    ),
    "it is completed": (
        {"status": OrderStatus.IN_PROGRESS, "gold_paid": 100_000, "current_step": BoostStep.WAITING_COMPLETION, "place": OrderBoosterStatus.ACTIVE},
        lambda w: w.ask("booster", "POST", f"/orders/{w.id}/complete"), ["owed"],
    ),
    "the customer cancels it": ({}, lambda w: w.ask("customer", "POST", f"/orders/{w.id}/cancel"), ["queue", "rolls", "owed"]),
    "nobody paid it in time": ({}, _runs_out, ["queue", "rolls", "owed"]),
    "an admin has what the advertiser handed over": (
        {**WITH_ADA, **SENT, "handed_over_at": _now()},
        lambda w: _writes_down(w, 80_000, given_by="advertiser"), ["queue", "owed"],
    ),
    "gold arrives for one that is cancelled": ({"status": OrderStatus.CANCELLED}, lambda w: _writes_down(w, 100_000), ["queue", "owed"]),
}


@pytest.mark.parametrize("change", CHANGES)
async def test_each_page_hears_what_a_change_can_have_changed(change, world):
    before, happens, lists = CHANGES[change]
    w = await world(**before)

    await happens(w)

    inside = [who for who in INSIDE if who != "booster" or "place" in before]
    for who in w.pages:
        told = [one for one in w.heard(who) if "lists" in one]
        assert told == w.heard(who), f"{who} does not hear what changed"
        assert len(told) >= 1, f"{who} hears nothing"
        for one in told:
            assert (who, one["lists"], one.get("yours")) == (who, lists, True if who in inside else None)
            assert (one["order_id"], one["order_number"]) == (str(w.id), w.number)
    assert len({len(w.heard(who)) for who in w.pages}) == 1, "each page hears it as many times as the others"


@pytest.mark.parametrize("what, does", [
    ("the payment was not found", lambda w: w.ask("admin", "POST", f"/admin/orders/{w.id}/reject-payment", json={"reason": "Not in the mail"})),
    ("another status by hand", lambda w: w.ask("admin", "POST", f"/admin/orders/{w.id}/override-status", json={"status": "confirmed", "reason": "It was paid in cash"})),
    ("its team", lambda w: w.ask("admin", "PUT", f"/admin/orders/{w.id}/team", json={"required_boosters": 2})),
])
async def test_what_nobody_has_looked_at_says_nothing_of_the_lists(what, does, world):
    """A page asks for everything then, as it did: a word that is missing would leave a list with what was before."""
    w = await world(**SENT)

    await does(w)

    for who in (*OUTSIDE, "customer"):
        told = w.heard(who)
        assert told and not any({"lists", "yours"} & one.keys() for one in told), (what, who)


async def test_who_wins_a_roll_hears_that_it_is_theirs(world):
    w = await world(status=OrderStatus.ROLLING, gold_paid=100_000, roll_ends_at=_now() + timedelta(hours=1), rolled=[("another booster", 70)])

    await w.ask("admin", "POST", f"/orders/{w.id}/end-roll")

    assert [one.get("yours") for one in w.heard("another booster")] == [True]


# ------------------------------------------------------------------------------------------------ a roll


@pytest.mark.parametrize("side", ["web", "Discord"])
async def test_a_roll_says_how_many_there_are(side, world):
    w = await world(status=OrderStatus.ROLLING, gold_paid=100_000, roll_ends_at=_now() + timedelta(hours=1), rolled=[("another booster", 70)])

    if side == "web":
        await w.ask("booster", "POST", f"/orders/{w.id}/roll", json={"role": "mdps"})
    else:
        await w.bot("roll", discord_id=w.people["booster"].discord_id, role="mdps")

    for who in ("booster", "another booster", "former", "another advertiser", "admin"):
        assert w.heard(who, "rolling_update") == [{"order_id": str(w.id), "order_number": w.number, "rolls": 2}], who
    assert w.heard("customer", "rolling_update") == []  # they hear of the order, and not of each roll


@pytest.mark.parametrize("side", ["web", "Discord"])
async def test_the_first_roll_says_that_the_list_of_the_rolls_has_changed(side, world):
    """It changes when the round ends, and only that list says it: with no more than the number, the others would read minutes where there are seconds."""
    w = await world(status=OrderStatus.ROLLING, gold_paid=100_000, roll_ends_at=_now() + timedelta(hours=1))
    ends = [w.order.roll_ends_at]

    for who in ("booster", "another booster"):
        if side == "web":
            await w.ask(who, "POST", f"/orders/{w.id}/roll", json={"role": "mdps"})
        else:
            await w.bot("roll", discord_id=w.people[who].discord_id, role="mdps")
        ends.append(w.order.roll_ends_at)

    assert ends[0] - ends[1] > timedelta(minutes=50) and ends[1] == ends[2]
    of_it = {"order_id": str(w.id), "order_number": w.number}
    assert w.heard("another booster", "rolling_update") == [{**of_it, "rolls": 1, "lists": ["rolls"]}, {**of_it, "rolls": 2}]


async def test_the_time_of_a_round_that_an_admin_opened_by_hand_is_told(world):
    """It has none until the next pass, and who read the list before that reads that the roll has ended."""
    w = await world(status=OrderStatus.CONFIRMED, gold_paid=100_000)
    await w.ask("admin", "POST", f"/admin/orders/{w.id}/override-status", json={"status": "rolling", "reason": "The bot is not there"})
    assert w.order.roll_ends_at is None and w.heard("booster", "rolling_update") == []

    await main.run_roll_expiry(w.db)
    await main.run_roll_expiry(w.db)

    await w.db.refresh(w.order)
    assert w.order.roll_ends_at > _now() + timedelta(minutes=ROLL_MINUTES - 1)
    assert w.heard("booster", "rolling_update") == [{"order_id": str(w.id), "order_number": w.number, "lists": ["rolls"]}]


async def test_a_round_that_opens_closes_or_goes_away_says_which_lists(world, admin_user):
    opens = await world(status=OrderStatus.CONFIRMED, gold_paid=100_000)
    await opens.bot("start-roll", roll_duration_minutes=10)
    assert opens.heard("another booster", "rolling_update") == [{"order_id": str(opens.id), "lists": ["queue", "rolls"]}]

    await opens.ask("admin", "POST", f"/orders/{opens.id}/end-roll")
    assert opens.heard("another booster", "rolling_update")[1:] == [
        {"order_id": str(opens.id), "order_number": opens.number, "lists": ["queue", "rolls"]}]

    gone = await world(status=OrderStatus.ROLLING, gold_paid=100_000, roll_ends_at=_now() + timedelta(hours=1))
    await gone.ask("admin", "POST", f"/admin/orders/{gone.id}/assign?booster_id={gone.people['another booster'].id}")
    assert gone.heard("former", "rolling_update") == [{"order_id": str(gone.id), "order_number": gone.number, "lists": ["queue", "rolls"]}]


# ----------------------------------------------------------------------------------------- who is in an order


async def test_everybody_in_an_order_is_who_has_it_or_had_it(world, db_session):
    w = await world(place=OrderBoosterStatus.ACTIVE, status=OrderStatus.IN_PROGRESS)

    assert sorted(await everybody_in(db_session, w.id)) == sorted(w.people[who].discord_id for who in INSIDE)
    alone = _new_order(w.people["customer"].id, None)
    db_session.add(alone)
    await db_session.commit()
    assert await everybody_in(db_session, alone.id) == [w.people["customer"].discord_id]


async def test_who_had_a_place_in_an_order_and_works_here_no_more_hears_nothing_of_it(world, db_session):
    """They cannot open it. Whoever has a place in it can, whatever they are now."""
    w = await world(place=OrderBoosterStatus.ACTIVE)
    for who in ("former", "booster"):
        w.people[who].role, w.people[who].roles = UserRole.CUSTOMER, ["customer"]
        manager.give_roles(w.people[who].discord_id, ["customer"])
    await db_session.commit()

    await w.ask("customer", "POST", f"/orders/{w.id}/submit-payment")

    assert w.heard("former") == []
    assert [one.get("yours") for who in ("booster", "invited") for one in w.heard(who)] == [True, True]


@pytest.mark.parametrize("before, due, does", [
    (WON, _time_is_up, main.expire_assignments), ({"payment_due_at": _now() - timedelta(minutes=5)}, None, main.run_payment_deadlines),
], ids=["an assignment that nobody answered", "an order that nobody paid"])
async def test_what_is_saved_is_told_also_when_the_database_does_not_answer(before, due, does, world, monkeypatch):
    """All the connections can be taken, or the database can be away. Nobody would know that the order changed, and the next pass does not find it."""
    w = await world(**before)
    if due:
        await due(w)
    saves, reads, saved, failed = w.db.commit, w.db.scalars, [], []

    async def commit():
        await saves()
        saved.append(True)

    async def scalars(*args, **more):
        if saved and not failed:
            failed.append(True)
            raise TimeoutError("QueuePool limit")
        return await reads(*args, **more)
    monkeypatch.setattr(w.db, "commit", commit)
    monkeypatch.setattr(w.db, "scalars", scalars)

    with suppress(TimeoutError):  # the rest of the pass can fail: its task says so, and comes again
        await does(w.db)

    assert saved
    for who in ("customer", "another booster", "admin"):
        assert len(w.heard(who)) == 1, who


async def test_a_page_gets_one_copy_and_the_id_of_the_order_is_always_there():
    """Of two tabs each one gets it, and somebody who is named twice gets it once."""
    here = ConnectionManager()
    tabs, other = [FakeSocket(), FakeSocket()], FakeSocket()
    for page, who in ((tabs[0], "ana"), (tabs[1], "ana"), (other, "bea")):
        await here.connect(page, who, roles=["booster"], account_id=f"account-{who}")
    try:
        await here.notify_order_update({"id": "7", "status": "cancelled"}, "account-ana", "ana", lists=["queue"], people=["ana", None, "gone"])

        data = {"id": "7", "order_id": "7", "status": "cancelled", "lists": ["queue"]}
        assert [_messages(page, "order_update") for page in tabs] == [[{**data, "yours": True}]] * 2
        assert _messages(other, "order_update") == [data]

        await here.notify_order_update({"id": "8"}, "ana")
        assert [_messages(page, "order_update")[1:] for page in (*tabs, other)] == [[{"id": "8"}]] * 3
    finally:
        for page, who in ((tabs[0], "ana"), (tabs[1], "ana"), (other, "bea")):
            here.disconnect(page, who)


async def test_a_saved_answer_does_not_fail_for_a_notice(world, monkeypatch):
    """The order is accepted and saved when the pages are told: an error would say that it is not."""
    w = await world(**WON)

    async def fails(*_args, **_kwargs):
        raise RuntimeError("socket")
    monkeypatch.setattr(manager, "send_to", fails)

    await w.ask("booster", "POST", f"/orders/{w.id}/accept-assignment")

    assert (await w.db.get(Order, w.id)).status == OrderStatus.IN_PROGRESS
