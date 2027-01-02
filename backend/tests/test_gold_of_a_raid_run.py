"""The gold of a raid run is written down by an admin who earns nothing in it, and whoever wrote it down does not boost in it.

Covers:
- Whoever leads a run, boosts in it or waits for an answer leaves the gold and the price of its seats to another admin: in each way of writing it
  down, on the web, in Discord and with the addon, and in the refunds
- Whoever said that one of its seats was paid does not sign up for it, is not put in it and does not lead it, and its page says it
- Who boosts in a run that has started is made its leader by another admin
- Whoever wrote what a run pays, if it is not the usual, is put in it by another admin. Not who only saved its form, nor after another one wrote it.
  And whoever has a place in it does not write that
- Booster Payouts and /payout-export say it if whoever is paid confirmed the gold that pays them
- The owner does all of it: a run with no other admin goes from its first day to its payouts
- With two connections at once: nobody signs up while they write down the gold of a seat

What an order has of this is in test_gold_of_ones_own_order.py and test_nobody_decides_their_own_gold.py.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import delete, event, func, select

from app.config import get_settings
from app.models.audit import AuditLog
from app.models.operations import Dispute, DisputeCategory
from app.models.order import Order, OrderStatus
from app.models.raid import RaidSignup
from app.models.transaction import Transaction
from app.models.user import User, UserRole
from app.permissions import MANAGE_ORDERS, MANAGE_PAYMENTS
from app.services import raid_crew
from app.services.addon_codes import ARRIVED
from tests.test_addon_codes import made as coded
from tests.test_arrived_mail import fresh, mail, yes  # noqa: F401  fresh is a fixture
from tests.test_booster_payments import owes  # noqa: F401  a fixture
from tests.test_friend_reward import account, web  # noqa: F401  fixtures
from tests.test_gold_by_mail import character  # noqa: F401  a fixture
from tests.test_gold_of_ones_own_order import WAYS, does  # noqa: F401  does is a fixture
from tests.test_raid_boosters import (  # noqa: F401  most of them are fixtures
    BOTH, MAGE, PRIEST, _status, accepts, ask, bea, booster, cruz, done, signs_up,
)
from tests.test_raid_night import _orders, ana, closes, crew, its_hour, night, reports, said_of, started  # noqa: F401  fixtures
from tests.test_raid_payouts import export  # noqa: F401  a fixture
from tests.test_raid_prices import buy, new_raid, raid  # noqa: F401  fixtures
from tests.test_raid_runs import _leads, _row, apart, edit, form, schedule  # noqa: F401  fixtures
from tests.test_raid_seats import (  # noqa: F401  most of them are fixtures
    _confirm, _second_waits, at, buys, confirm, eva, leo, reserved, rush, seat_of, sent,
)
from tests.test_rates_and_rewards import saved  # noqa: F401  the tiers of a new database
from tests.test_team_invitations import _ok, _refusal, as_user, pushes  # noqa: F401  fixtures
from tests.test_who_hears import emails, heard, told  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

SMALL = {"boosters": 4, "roles": None, "armor": None}


def boosts_in(run: dict) -> str:
    return f"You boost in {run['name']}, or signed up for it: another admin, or the owner, writes down the gold and the price of its seats."


def said_so(run: dict, name: str = "You") -> str:
    return f"{name} said that a seat of {run['name']} was paid, so somebody else boosts in it"


def wrote_it(run: dict, name: str = "You") -> str:
    return f"{name} wrote what {run['name']} pays, and it is not the usual: another admin, or the owner, puts {'you' if name == 'You' else 'them'} in it"


@pytest.fixture
async def goldie(account) -> User:  # noqa: F811
    """She manages the orders and the payments, and boosts."""
    return await account(
        "Goldie", role=UserRole.ADMIN, roles=["customer", "booster", "admin"], admin_permissions=[MANAGE_ORDERS, MANAGE_PAYMENTS])


@pytest.fixture
def owns_it(monkeypatch, goldie):
    def now(who: User = goldie) -> None:
        monkeypatch.setattr(get_settings(), "owner_discord_id", who.discord_id)
    return now


async def _becomes_admin(db_session, who: User) -> None:
    who.role, who.roles, who.admin_permissions = UserRole.ADMIN, [*who.roles, "admin"], [MANAGE_ORDERS, MANAGE_PAYMENTS]
    await db_session.commit()


# ----------------------------------------------------------------------------- who is in it does not write its gold


@pytest.fixture
def with_her(schedule, ana, goldie, signs_up, accepts):  # noqa: F811
    """A run where she is, in one of the ways."""
    async def make(how: str, **changes) -> dict:
        run = await schedule(**{**SMALL, "leader": _leads(goldie if how == "leads it" else ana), **changes})
        if how not in ("leads it", "is not in it"):
            await signs_up(goldie, run)
        if how == "boosts in it":
            await accepts(ana, run, goldie)
        return run
    return make


@pytest.fixture
def seat_in(buy, db_session):  # noqa: F811
    """A seat of somebody else that waits for its payment of 100,000g, unless the test says otherwise."""
    async def make(run: dict, **before) -> Order:
        return await buy(await _row(db_session, run), "Shared loot", **{"status": OrderStatus.PENDING, "gold_paid": 0, **before})
    return make


OF_A_SEAT = {name: way for name, way in WAYS.items() if name not in (  # these are of an order that is reserved, or that an advertiser collects
    "a refund by hand", "a refund by hand in Discord", "It Was Paid to its advertiser")}


@pytest.mark.parametrize("before, way", OF_A_SEAT.values(), ids=OF_A_SEAT)
@pytest.mark.parametrize("how", ["leads it", "boosts in it", "waits for an answer"])
async def test_another_admin_writes_down_the_gold_of_a_seat(how, before, way, with_her, seat_in, does, goldie, admin_user, db_session):  # noqa: F811
    run = await with_her(how)
    seat = await seat_in(run, **before)
    told_of_it = select(func.count(AuditLog.id)).where(AuditLog.resource_name.contains(seat.order_number))
    was = (seat.status, seat.gold_paid, seat.total_gold, seat.payment_submitted_at, seat.refund_sent_at, seat.refund_code_digest, seat.version)

    assert _refusal(await does(goldie, seat, way)) == (403, boosts_in(run))

    await db_session.refresh(seat)
    assert was == (seat.status, seat.gold_paid, seat.total_gold, seat.payment_submitted_at, seat.refund_sent_at, seat.refund_code_digest, seat.version)
    assert await db_session.scalar(select(func.count(Transaction.id)).where(Transaction.order_id == seat.id)) == 0
    assert await db_session.scalar(told_of_it) == 0
    await _ok(does(admin_user, seat, way))


@pytest.mark.parametrize("before, way", OF_A_SEAT.values(), ids=OF_A_SEAT)
async def test_an_admin_who_is_not_in_it_writes_it_down_as_before(before, way, with_her, seat_in, does, goldie):  # noqa: F811
    await _ok(does(goldie, await seat_in(await with_her("is not in it"), **before), way))


@pytest.mark.parametrize("before, way", OF_A_SEAT.values(), ids=OF_A_SEAT)
async def test_and_so_does_the_owner_who_leads_it(before, way, with_her, seat_in, does, goldie, owns_it):  # noqa: F811
    seat = await seat_in(await with_her("leads it"), **before)
    owns_it()

    await _ok(does(goldie, seat, way))


@pytest.mark.parametrize("status, writes", [
    ("declined", True), ("withdrawn", True), ("absent", False), ("left", False), ("finished", False),
])
async def test_who_is_out_of_it_before_it_starts_writes_it_down(status, writes, with_her, seat_in, does, goldie, db_session):  # noqa: F811
    """Whoever had a place once it started can still be paid for it."""
    run = await with_her("boosts in it")
    signup = await db_session.scalar(select(RaidSignup).where(RaidSignup.booster_id == goldie.id))
    signup.status = status
    await db_session.commit()

    answer = await does(goldie, await seat_in(run), OF_A_SEAT["Record Payment"][1])

    assert (answer.status_code == 200) is writes, answer.text
    if not writes:
        assert _refusal(answer) == (403, boosts_in(run))


@BOTH
async def test_the_mail_that_arrived_is_for_another_admin_too(side, with_her, seat_in, goldie, admin_user, web, bot_client, fresh, db_session):  # noqa: F811
    run = await with_her("boosts in it")
    seat = await seat_in(run)

    async def asks(who: User, path: str, body: dict) -> dict:
        answer = await _ok(web(who, "POST", f"/addon{path}", json=body) if side == "web" else bot_client.post(
            f"/bot/addon{path}", params={"admin_discord_id": who.discord_id}, json=body))
        await fresh()
        return answer

    code = {"code": coded(ARRIVED, {"character": "Goldvault-Draenor", "mails": [mail(seat, 100_000)]})}
    row, = (await asks(goldie, "/arrived", code))["mails"]
    assert (row["why_not"], row["tick"]) == (boosts_in(run), False)
    ticked = {"character": "Goldvault-Draenor", "mails": [yes(row, "customer")]}
    written, = (await asks(goldie, "/arrived/write", ticked))["rows"]
    assert (written["outcome"], written["says"]) == ("refused", boosts_in(run))
    row, = (await asks(admin_user, "/arrived", code))["mails"]
    assert (row["why_not"], row["tick"]) == (None, True)
    written, = (await asks(admin_user, "/arrived/write", ticked))["rows"]
    assert written["outcome"] == "done", written


async def test_the_pages_say_who_does_it(with_her, seat_in, as_user, bot_client, goldie, admin_user):  # noqa: F811
    """Where the button would be, and in Discord before anybody writes a code for nothing."""
    run = await with_her("boosts in it")
    seat = await seat_in(run, status=OrderStatus.CANCELLED, gold_paid=40_000)

    for who, another in ((goldie, boosts_in(run)), (admin_user, None)):
        assert (await _ok(as_user(who).get(f"/orders/{seat.id}")))["another_writes"] == another
        rows = (await _ok(as_user(who).get("/admin/refunds")))["refunds"]
        assert {row["order_number"]: row["another_writes"] for row in rows} == {seat.order_number: another}
        seats = (await _ok(as_user(who).get(f"/booster/raids/{run['number']}/crew")))["seats"]
        assert {row["order_number"]: row["another_writes"] for row in seats} == {seat.order_number: another}
        read = await bot_client.get(f"/bot/orders/{seat.order_number}/gold", params={"admin_discord_id": who.discord_id})
        assert read.status_code == 200 if another is None else _refusal(read) == (403, another)


async def test_who_has_a_seat_in_the_run_leaves_only_theirs(with_her, seat_in, as_user, goldie, db_session):  # noqa: F811
    run = await with_her("is not in it")
    hers = await seat_in(run)
    hers.customer_id = goldie.id
    await db_session.commit()
    other = await seat_in(run)

    seats = (await _ok(as_user(goldie).get(f"/booster/raids/{run['number']}/crew")))["seats"]

    assert {row["order_number"]: row["another_writes"] for row in seats} == {
        hers.order_number: "It is your own order: another admin, or the owner, writes down its gold and its price.", other.order_number: None}


async def test_a_list_asks_once_for_all_of_its_seats(with_her, seat_in, as_user, goldie, db_engine, db_session):  # noqa: F811
    runs = [await with_her("boosts in it"), await with_her("is not in it"), await with_her("waits for an answer")]
    seats = [await seat_in(run, status=OrderStatus.CANCELLED, gold_paid=40_000) for run in runs]
    asked = []

    def record(connection, cursor, statement, *rest):
        if "raid_signups.status IN" in statement:  # the others say how each seat is, for everybody
            asked.append(statement)

    event.listen(db_engine.sync_engine, "before_cursor_execute", record)
    try:
        rows = (await _ok(as_user(goldie).get("/admin/refunds")))["refunds"]
    finally:
        event.remove(db_engine.sync_engine, "before_cursor_execute", record)

    says = {row["order_number"]: row["another_writes"] for row in rows}
    assert says == {seat.order_number: another for seat, another in zip(seats, (boosts_in(runs[0]), None, boosts_in(runs[2])))}
    assert len(asked) == 1


async def test_what_goes_back_of_a_run_that_is_closed_is_given_by_another_admin(  # noqa: F811
    night, started, reports, closes, bea, eva, admin_user, web, bot_client, db_session,
):
    """The refund of a seat, on both sides."""
    await _becomes_admin(db_session, bea)
    await started()
    await reports()
    eva_seat = next(one for one in await _orders(db_session, night) if one.customer_id == eva.id)
    closed = await closes(returns={str(eva_seat.id): 400_000})
    assert closed.status_code == 200, closed.text
    body = {"amount": 400_000, "reissue": False}

    async def sends(who: User, side: str):
        if side == "web":
            return await web(who, "POST", f"/orders/{eva_seat.id}/refund/send", json=body)
        return await bot_client.post(f"/bot/orders/{eva_seat.order_number}/refund/send", params={"admin_discord_id": who.discord_id}, json=body)

    for side in ("web", "discord"):
        assert _refusal(await sends(bea, side)) == (403, boosts_in(night))
    await _ok(sends(admin_user, "web"))


@pytest.mark.parametrize("how", ["boosts in it", "waits for an answer"])
async def test_nor_does_she_decide_what_a_dispute_gives_back_of_a_seat(how, with_her, seat_in, web, goldie, admin_user, db_session):  # noqa: F811
    run = await with_her(how)
    seat = await seat_in(run, status=OrderStatus.CONFIRMED, gold_paid=100_000)
    db_session.add(dispute := Dispute(
        order_id=seat.id, customer_id=seat.customer_id, category=DisputeCategory.OTHER, subject="Late", description="They moved it twice"))
    await db_session.commit()
    path, notes = f"/operations/disputes/{dispute.id}", {"resolution_notes": "We looked at it together"}
    a_part = {**notes, "resolution_type": "partial_refund", "refund_amount": 5_000}

    for who, another in ((goldie, boosts_in(run)), (admin_user, None)):
        assert (await _ok(web(who, "GET", path)))["another_writes"] == another
    # Whoever has a place in it solves nothing of it, as of any order that they did
    refusal = boosts_in(run) if how == "waits for an answer" else "You did this order, or led it, so another admin solves its dispute."
    assert _refusal(await web(goldie, "POST", f"{path}/resolve", json=a_part)) == (403, refusal)
    await _ok(web(admin_user, "POST", f"{path}/resolve", json=a_part))


# ------------------------------------------------------------------------------- who wrote it down does not boost in it


@pytest.fixture
def paid_by(seat_in, does, with_her, goldie):  # noqa: F811
    """A run where she is not, and what she said of one of its seats."""
    async def make(how: str = "Confirm Payment", **changes) -> tuple[dict, Order]:
        run = await with_her("is not in it", **changes)
        before, way = OF_A_SEAT[how]
        seat = await seat_in(run, **before)
        await _ok(does(goldie, seat, way))
        return run, seat
    return make


@pytest.fixture
def leads_it(ask, web, edit, form):  # noqa: F811
    """An admin makes somebody the leader of a run, in one of the ways."""
    async def send(where: str, by: User, run: dict, who: User):
        if where != "its form":
            return await ask(where, by, "POST", run, "leader", json=_leads(who))
        same = {name: run[name] for name in ("start_at", "cancel_until", "sales_close_at", "leader_extra_bp", "boosters_rate_bp", "version")}
        return await web(by, "PUT", f"/admin/raids/{run['number']}", json=form(**{**SMALL, **same, "leader": _leads(who)}))
    return send


SAID = ["Confirm Payment", "Record Payment", "/admin confirm", "Override Status", "the status", "the status in Discord"]


@BOTH
@pytest.mark.parametrize("how", SAID)
async def test_who_said_that_a_seat_was_paid_does_not_sign_up(how, side, paid_by, ask, done, goldie, bea, db_session):  # noqa: F811
    run, _ = await paid_by(how)

    page = await done(side, goldie, "GET", run, "crew")
    assert (page["cannot_sign_up"], page["kept_out"]) == (said_so(run),) * 2
    assert _refusal(await ask(side, goldie, "PUT", run, "signup", json=MAGE)) == (409, said_so(run))

    assert await _status(db_session, run) == {"Ana": "accepted"}
    page = await done(side, bea, "PUT", run, "signup", json=MAGE)
    assert (page["me"]["status"], page["cannot_sign_up"], page["kept_out"]) == ("applied", None, None)


@BOTH
async def test_nor_is_she_put_in_it(side, with_her, seat_in, does, ask, done, signs_up, accepts, ana, bea, goldie, admin_user, owns_it, db_session):  # noqa: F811
    """She was not chosen, and after that she confirmed a payment: neither the leader, nor an admin, nor she herself."""
    run = await with_her("waits for an answer")
    await done(side, ana, "POST", run, f"boosters/{goldie.id}/decline")
    await signs_up(bea, run)
    await accepts(ana, run, bea)
    page = await done(side, ana, "GET", run, "crew")
    assert {row["name"]: row["kept_out"] for row in page["table"]} == {"Ana": None, "Bea": None, "Goldie": None}
    await _ok(does(goldie, await seat_in(run), OF_A_SEAT["Record Payment"][1]))

    for by in (ana, admin_user, goldie):
        name = "You" if by is goldie else "Goldie"
        page = await done(side, by, "GET", run, "crew")
        assert {row["name"]: row["kept_out"] for row in page["table"]} == {"Ana": None, "Bea": None, "Goldie": said_so(run, name)}
        for body in ({}, {"instead_of": str(bea.id)}):
            assert _refusal(await ask(side, by, "POST", run, f"boosters/{goldie.id}/accept", json=body)) == (403, said_so(run, name))

    assert await _status(db_session, run) == {"Ana": "accepted", "Bea": "accepted", "Goldie": "declined"}
    owns_it()  # they may be the only admin
    assert (await done(side, goldie, "GET", run, "crew"))["kept_out"] is None
    await done(side, ana, "POST", run, f"boosters/{goldie.id}/accept", json={})


@pytest.mark.parametrize("where", ["its form", "web", "discord"])
async def test_nor_leads_it(where, paid_by, leads_it, schedule, web, goldie, bea, admin_user, owns_it, db_session):  # noqa: F811
    run, _ = await paid_by()
    other = await schedule(**SMALL)

    listed = {one["number"]: one["cannot_lead"] for one in (await _ok(web(goldie, "GET", "/admin/raids")))["runs"]}
    assert listed == {run["number"]: said_so(run), other["number"]: None}
    assert (await _ok(web(goldie, "GET", f"/booster/raids/{run['number']}/crew")))["cannot_lead"] == said_so(run)
    assert _refusal(await leads_it(where, goldie, run, goldie)) == (403, said_so(run))
    assert _refusal(await leads_it(where, admin_user, run, goldie)) == (403, said_so(run, "Goldie"))

    assert (await _row(db_session, run)).leader_id != goldie.id
    await _ok(leads_it(where, goldie, other, goldie))
    owns_it()
    await _ok(leads_it(where, goldie, run, goldie))


async def test_a_seat_that_was_cancelled_pays_nobody(paid_by, does, signs_up, goldie, admin_user):  # noqa: F811
    run, seat = await paid_by()
    await _ok(does(admin_user, seat, lambda order, who: ("PATCH", f"/orders/{order.id}", {"status": "cancelled", "reason": "They cannot come"})))

    assert (await signs_up(goldie, run))["me"]["status"] == "applied"


async def test_who_has_a_place_from_before_corrects_what_they_play(with_her, seat_in, done, signs_up, goldie, admin_user, db_session):  # noqa: F811
    """An admin named her the leader, and she writes her character. That gives her no place."""
    run = await with_her("leads it")
    seat = await seat_in(run, status=OrderStatus.CONFIRMED, gold_paid=100_000)
    db_session.add(Transaction(
        order_id=seat.id, type="PAYMENT", gold_amount=100_000, character_received="Bank", realm_received="Draenor", confirmed_by=goldie.id))
    await db_session.commit()

    page = await done("web", goldie, "GET", run, "crew")

    assert (page["cannot_sign_up"], page["kept_out"]) == (None, None)
    assert (await signs_up(goldie, run, plays=PRIEST))["me"]["character_name"] == PRIEST["character_name"]


@BOTH
async def test_nor_is_who_has_a_place_in_it_made_its_leader(  # noqa: F811
    side, night, started, reports, bea, admin_user, ask, done, owns_it, db_session,
):
    """She boosts in it and confirmed one of its payments. Before it starts, while they play and once it has its report."""
    await _becomes_admin(db_session, bea)
    await _confirmed_by(db_session, bea, (await _orders(db_session, night))[0])

    async def cannot_lead() -> dict:
        return {row["name"]: row["cannot_lead"] for row in (await done(side, admin_user, "GET", night, "crew"))["table"]}

    for goes_on in (None, started, reports):
        if goes_on:
            await goes_on()
        assert await cannot_lead() == {"Ana": None, "Bea": said_so(night, "Bea"), "Cruz": None}
        lead = {"user_id": str(bea.id), "keep": goes_on is not reports}
        assert _refusal(await ask(side, admin_user, "POST", night, "leader", json=lead)) == (403, said_so(night, "Bea"))
    assert {row["name"]: row["cannot_lead"] for row in (await done(side, bea, "GET", night, "crew"))["table"]}["Bea"] is None  # her page says it to her
    owns_it(bea)
    assert await cannot_lead() == {"Ana": None, "Bea": None, "Cruz": None}
    assert (await done(side, admin_user, "POST", night, "leader", json=lead))["leader"] == "Bea"


async def test_the_list_of_the_runs_asks_once_for_all_of_them(with_her, seat_in, web, goldie, db_engine):  # noqa: F811
    asked, how_many = [], []

    def record(connection, cursor, statement, *rest):
        asked.append(statement)

    for how in ("boosts in it", "is not in it", "waits for an answer"):
        await seat_in(await with_her(how))
        asked.clear()
        event.listen(db_engine.sync_engine, "before_cursor_execute", record)
        try:
            await _ok(web(goldie, "GET", "/admin/raids"))
        finally:
            event.remove(db_engine.sync_engine, "before_cursor_execute", record)
        how_many.append(len(asked))

    assert sum("order_transition_history" in statement for statement in asked) == 1
    assert how_many[0] == how_many[1] == how_many[2], how_many


# ---------------------------------------------------------------------------------------- once it has started


@BOTH
async def test_who_boosts_in_a_run_that_started_is_made_its_leader_by_another_admin(  # noqa: F811
    side, night, started, bea, cruz, goldie, admin_user, ask, done, owns_it, db_session,
):
    await _becomes_admin(db_session, bea)
    assert (await done(side, bea, "GET", night, "crew"))["cannot_lead"] is None  # before it starts it is hers to choose
    await started()
    why = f"{night['name']} has started and you have been in it, so another admin makes you its leader"
    lead = {"user_id": str(bea.id), "keep": True}

    assert (await done(side, bea, "GET", night, "crew"))["cannot_lead"] == why
    assert _refusal(await ask(side, bea, "POST", night, "leader", json=lead)) == (403, why)
    await done(side, bea, "POST", night, "withdraw")
    assert _refusal(await ask(side, bea, "POST", night, "leader", json=lead)) == (403, why)  # nor by leaving it first

    page = await done(side, admin_user, "POST", night, "leader", json=lead)
    assert page["leader"] == "Bea"
    page = await done(side, admin_user, "POST", night, "leader", json={"user_id": str(cruz.id), "keep": True})
    assert page["leader"] == "Cruz"
    # Somebody who is not in it leads it as before
    taken = await done(side, goldie, "GET", night, "crew")
    assert (taken["cannot_lead"], taken["leader"]) == (None, "Cruz")
    owns_it(bea)
    assert (await done(side, bea, "POST", night, "leader", json=lead))["leader"] == "Bea"


# ------------------------------------------------------------------------------------------- who wrote what it pays

PARTS = pytest.mark.parametrize("parts", [{"leader_extra_bp": 5000}, {"boosters_rate_bp": 9000}], ids=["the leader", "the boosters"])


@pytest.fixture
def writes_pay(web, form, ana):  # noqa: F811
    """An admin schedules a run with what it pays, or changes that in its form."""
    async def send(who: User, run: dict | None = None, **parts) -> dict:
        if run is None:
            return await _ok(web(who, "POST", "/admin/raids", json=form(**SMALL, leader=_leads(ana), **parts)))
        same = {name: run[name] for name in ("start_at", "cancel_until", "sales_close_at", "leader_extra_bp", "boosters_rate_bp", "version")}
        return await _ok(web(who, "PUT", f"/admin/raids/{run['number']}", json=form(**{**SMALL, **same, "leader": _leads(ana), **parts})))
    return send


@BOTH
@PARTS
async def test_who_wrote_what_a_run_pays_does_not_sign_up_for_it(parts, side, writes_pay, ask, done, signs_up, goldie, bea, owns_it, db_session):  # noqa: F811
    first, second, usual = await writes_pay(goldie, **parts), await writes_pay(goldie), await writes_pay(goldie)
    second = await writes_pay(goldie, second, **parts)

    for run in (first, second):
        page = await done(side, goldie, "GET", run, "crew")
        assert (page["cannot_sign_up"], page["kept_out"]) == (wrote_it(run),) * 2
        assert _refusal(await ask(side, goldie, "PUT", run, "signup", json=MAGE)) == (409, wrote_it(run))
        assert await _status(db_session, run) == {"Ana": "accepted"}
    assert (await signs_up(goldie, usual, side))["me"]["status"] == "applied"
    assert (await signs_up(bea, first, side))["me"]["status"] == "applied"
    owns_it()
    assert (await signs_up(goldie, second, side))["me"]["status"] == "applied"


@BOTH
async def test_another_admin_puts_them_in_it(side, writes_pay, ask, done, goldie, ana, bea, admin_user, db_session):  # noqa: F811
    """They name them its leader, or give them a place after that. Its leader, who earns with it too, does not."""
    run = await writes_pay(goldie, boosters_rate_bp=9000)
    lead = {"keep": False, **_leads(goldie)}

    assert (await done(side, admin_user, "POST", run, "leader", json=lead))["leader"] == "Goldie"
    await done(side, admin_user, "POST", run, "leader", json={"keep": False, **_leads(bea)})
    assert (await _status(db_session, run))["Goldie"] == "declined"

    path = f"boosters/{goldie.id}/accept"
    for by, name in ((goldie, "You"), (bea, "Goldie")):
        page = await done(side, by, "GET", run, "crew")
        assert {row["name"]: row["kept_out"] for row in page["table"]}["Goldie"] == wrote_it(run, name)
        assert _refusal(await ask(side, by, "POST", run, path, json={})) == (403, wrote_it(run, name))
    page = await done(side, admin_user, "GET", run, "crew")
    assert {row["name"]: row["kept_out"] for row in page["table"]}["Goldie"] is None
    await done(side, admin_user, "POST", run, path, json={})
    assert (await _status(db_session, run))["Goldie"] == "accepted"


async def test_it_is_of_who_wrote_what_it_pays_now(writes_pay, signs_up, ask, goldie, admin_user, db_session):  # noqa: F811
    of_another = await writes_pay(goldie, await writes_pay(admin_user, boosters_rate_bp=9000), seats=9)  # she only saves its form again
    changed = await writes_pay(admin_user, await writes_pay(goldie, boosters_rate_bp=9000), boosters_rate_bp=8000)
    half = await writes_pay(admin_user, await writes_pay(goldie, boosters_rate_bp=9000), leader_extra_bp=600)
    back = await writes_pay(admin_user, await writes_pay(goldie, boosters_rate_bp=9000), boosters_rate_bp=6500)

    for run in (of_another, changed, back):
        assert (await signs_up(goldie, run))["me"]["status"] == "applied"
    assert _refusal(await ask("web", goldie, "PUT", half, "signup", json=MAGE)) == (409, wrote_it(half))


async def test_nor_does_whoever_boosts_in_a_run_write_what_it_pays(schedule, edit, form, done, web, ana, goldie, admin_user, owns_it, db_session):  # noqa: F811
    """An admin named her its leader, and then somebody else: she has a place, and nobody has read what it pays."""
    run = await schedule(**SMALL, leader=_leads(goldie))
    await done("web", admin_user, "POST", run, "leader", json={"keep": True, **_leads(ana)})
    assert await _status(db_session, run) == {"Ana": "accepted", "Goldie": "accepted"}

    async def listed(who: User) -> dict:
        return next(one for one in (await _ok(web(who, "GET", "/admin/raids")))["runs"] if one["number"] == run["number"])

    async def sends(**changes):
        now = await listed(goldie)
        same = {name: now[name] for name in ("start_at", "cancel_until", "sales_close_at", "leader_extra_bp", "boosters_rate_bp", "version")}
        return await web(goldie, "PUT", f"/admin/raids/{run['number']}", json=form(**{**SMALL, **same, "leader": _leads(ana), **changes}))

    why = "You boost in this run: another admin, or the owner, writes what its leader and its boosters get."
    for parts in ({"leader_extra_bp": 5000}, {"boosters_rate_bp": 9000}):
        assert _refusal(await sends(**parts)) == (403, why)
    assert [(await listed(who))["cannot_write_pay"] for who in (goldie, admin_user)] == [why, None]
    await _ok(sends(seats=9))  # the rest is hers to change
    owns_it()
    assert (await listed(goldie))["cannot_write_pay"] is None
    await _ok(sends(boosters_rate_bp=9000))


async def test_the_audit_log_is_only_asked_for_a_run_that_does_not_pay_the_usual(writes_pay, done, goldie, bea, db_engine):  # noqa: F811
    usual, asked = await writes_pay(goldie), []

    def record(connection, cursor, statement, *rest):
        if "audit_logs" in statement:
            asked.append(statement)

    event.listen(db_engine.sync_engine, "before_cursor_execute", record)
    try:
        for who in (goldie, bea):
            await done("web", who, "GET", usual, "crew")
    finally:
        event.remove(db_engine.sync_engine, "before_cursor_execute", record)

    assert asked == []


# -------------------------------------------------------------------------------------------- before they are paid


async def _confirmed_by(db_session, who: User, *orders: Order) -> None:
    db_session.add_all([Transaction(
        order_id=order.id, type="PAYMENT", gold_amount=1, character_received="Bank", realm_received="Draenor", confirmed_by=who.id) for order in orders])
    await db_session.commit()


async def test_booster_payouts_says_it_if_they_confirmed_the_gold_that_pays_them(  # noqa: F811
    night, started, reports, closes, bea, cruz, goldie, owes, admin_client, web, export, character, owns_it, db_session,
):
    """The owner can do both, and it is said of everybody: in the queue and in the payouts that are open, next to what it is of. It stops nothing."""
    await started()
    await reports()
    assert (await closes()).status_code == 200
    hers, other = await owes(goldie, 10_000), await owes(goldie, 20_000)
    await _confirmed_by(db_session, goldie, await db_session.get(Order, uuid.UUID(hers["order_ids"][0])), (await _orders(db_session, night))[0])
    await _confirmed_by(db_session, bea, (await _orders(db_session, night))[1])
    owns_it()

    queue = {one["booster_name"]: {row["order_number"]: row["confirmed_its_gold"] for row in one["unpaid_orders"]}
             for one in (await _ok(admin_client.get("/booster-payments/queue")))["queue"]}

    of_the_run = f"{night['name']} (2 seats)"
    numbers = [(await db_session.get(Order, uuid.UUID(one["order_ids"][0]))).order_number for one in (hers, other)]
    assert queue == {"Ana": {of_the_run: False}, "Bea": {of_the_run: True}, "Cruz": {of_the_run: False}, "Goldie": dict(zip(numbers, (True, False)))}
    for who in (goldie, bea, cruz):
        await character(who, f"Alt{who.discord_username.lower()}")
    seen = await export(*numbers, night["name"])
    assert {one["name"]: one["confirmed_gold_of"] for one in seen["to_open"]} == {"Goldie": numbers[:1], "Bea": [of_the_run], "Cruz": []}
    await _ok(admin_client.post("/booster-payments/initiate", json={
        "booster_id": hers["booster_id"], "amount": 30_000, "order_ids": [*hers["order_ids"], *other["order_ids"]]}))
    payout, = (await _ok(admin_client.get("/booster-payments/queue")))["active_payments"]
    assert {one["order_number"]: one["confirmed_its_gold"] for one in payout["orders"]} == dict(zip(numbers, (True, False)))
    assert {one["name"]: one["confirmed_gold_of"] for one in (await export(*numbers))["open_already"]} == {"Goldie": numbers[:1]}
    of_bea = next(one for one in (await _ok(admin_client.get("/booster-payments/queue")))["queue"] if one["booster_name"] == "Bea")
    await _ok(admin_client.post("/booster-payments/initiate", json={
        "booster_id": of_bea["booster_id"], "amount": of_bea["total_unpaid_gold"], "order_ids": of_bea["unpaid_orders"][0]["order_ids"]}))
    payouts = (await _ok(admin_client.get("/booster-payments/queue")))["active_payments"]
    assert next(one["orders"] for one in payouts if one["booster_name"] == "Bea") == [
        {"order_number": of_the_run, "order_id": None, "run_number": night["number"], "confirmed_its_gold": True}]


async def test_the_queue_asks_once_for_all_of_them(owes, goldie, bea, admin_client, db_engine):  # noqa: F811
    for who in (goldie, bea):
        for gold in (10_000, 20_000, 30_000):
            await owes(who, gold)
    asked = []

    def record(connection, cursor, statement, *rest):
        if "order_transition_history" in statement:
            asked.append(statement)

    event.listen(db_engine.sync_engine, "before_cursor_execute", record)
    try:
        assert len((await _ok(admin_client.get("/booster-payments/queue")))["queue"]) == 2
    finally:
        event.remove(db_engine.sync_engine, "before_cursor_execute", record)

    assert len(asked) == 1


# ------------------------------------------------------------------------------------------------ with only the owner


@pytest.fixture
async def alone(goldie, admin_user, owns_it, db_session):  # noqa: F811
    """She owns the website, and nobody else is an admin."""
    owns_it()
    before = admin_user.role, admin_user.roles, admin_user.admin_permissions
    admin_user.role, admin_user.roles, admin_user.admin_permissions = UserRole.CUSTOMER, ["customer"], []
    await db_session.commit()
    yield goldie
    admin_user.role, admin_user.roles, admin_user.admin_permissions = before
    await db_session.commit()


@BOTH
async def test_a_run_whose_only_admin_is_the_owner_is_never_stuck(  # noqa: F811
    side, alone, form, web, bot_client, bea, eva, leo, buys, sent, done, signs_up, saved, db_session,
):
    """She writes what it pays, signs up, confirms its seats, leads it, says how it went, closes it, and gives back what goes back."""
    run = await _ok(web(alone, "POST", "/admin/raids", json=form(**SMALL, boosters_rate_bp=9000, leader_extra_bp=1000)))
    for who, plays in ((alone, MAGE), (bea, PRIEST)):
        await signs_up(who, run, side, plays=plays)
        await done(side, alone, "POST", run, f"boosters/{who.id}/accept", json={})
    seats = [await sent(who, await buys(who, run, seat)) for who, seat in ((eva, "VIP"), (leo, "Shared loot"))]
    for seat in seats:
        await _ok(web(alone, "POST", f"/admin/orders/{seat.id}/confirm-payment", json={"without_code": True, "left": seat.total_gold}))
    await done(side, alone, "POST", run, "leader", json={"user_id": str(bea.id), "keep": True})
    await its_hour(db_session, run)
    await done(side, alone, "POST", run, "start", json={})

    page = await done(side, alone, "POST", run, "leader", json={"user_id": str(alone.id), "keep": True})

    assert [page[why] for why in ("cannot_lead", "cannot_report", "cannot_sign_up", "kept_out")][:2] == [None, None] and page["kept_out"] is None
    page = await done(side, alone, "PUT", run, "report", json=said_of(page, killed=6))
    await done(side, alone, "POST", run, "close", json={"version": page["version"], "returns": [{"seat_id": str(seats[0].id), "gold": 200_000}]})
    back = {"amount": 200_000, "reissue": False}
    if side == "web":
        await _ok(web(alone, "POST", f"/orders/{seats[0].id}/refund/send", json=back))
    else:
        await _ok(bot_client.post(f"/bot/orders/{seats[0].order_number}/refund/send", params={"admin_discord_id": alone.discord_id}, json=back))
    queue = (await _ok(web(alone, "GET", "/booster-payments/queue")))["queue"]
    assert {one["booster_name"] for one in queue} == {"Goldie", "Bea"}
    mine = next(one for one in queue if one["booster_name"] == "Goldie")
    await _ok(web(alone, "POST", "/booster-payments/initiate", json={
        "booster_id": str(alone.id), "amount": mine["total_unpaid_gold"], "order_ids": mine["unpaid_orders"][0]["order_ids"]}))


# ------------------------------------------------------------------------------------------------------- at once


@pytest.fixture
async def helper(session_factory):
    """An admin who boosts, whom every connection sees."""
    who = User(
        id=uuid.uuid4(), discord_id=f"9{uuid.uuid4().int % 10**17:017d}", discord_username="Helper", role=UserRole.ADMIN,
        roles=["customer", "booster", "admin"], is_guild_member=True, admin_permissions=[MANAGE_ORDERS, MANAGE_PAYMENTS])
    async with session_factory() as db:
        db.add(who)
        await db.commit()
    yield who
    async with session_factory() as db:
        await db.execute(delete(RaidSignup).where(RaidSignup.booster_id == who.id))
        await db.execute(delete(AuditLog).where(AuditLog.user_id == who.id))
        await db.execute(delete(Transaction).where(Transaction.confirmed_by == who.id))
        await db.execute(delete(User).where(User.id == who.id))
        await db.commit()


@pytest.mark.parametrize("first", ["the gold", "the sign-up"])
async def test_nobody_signs_up_while_they_write_down_the_gold_of_a_seat(first, helper, rush, session_factory):  # noqa: F811
    order_id, = await rush.orders(rush.customers[0])

    async def writes(db):
        await _confirm(db, order_id, await db.get(User, helper.id))

    async def signs(db):
        await raid_crew.sign_up(db, rush.number, raid_crew.SignupWrite(**MAGE), await db.get(User, helper.id))

    one, other = (writes, signs) if first == "the gold" else (signs, writes)
    refused = await _second_waits(session_factory, one, other)

    run = {"name": f"RUN-{rush.number}"}
    assert (refused.status_code, refused.detail) == ((409, said_so(run)) if first == "the gold" else (403, boosts_in(run)))
    assert await rush.status(order_id) == ["confirmed" if first == "the gold" else "pending"]
