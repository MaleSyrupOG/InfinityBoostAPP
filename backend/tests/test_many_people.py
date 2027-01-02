"""What the API needs to answer a hundred people at once, in one process with one processor.

Covers:
- The garbage collector does not walk what the start made, nor everything each time that some hundred objects are new
- The connections of the database: a burst waits its turn for the ones that there are, and none is opened only for it
- Who opens the website or applies, an admin who answers, and a push, wait for Discord or for the bot without a connection: the others use it
- The server keeps a connection of the proxy open for longer than the proxy does
- The figures of the admins: the totals that the database adds up, the same as in the list with every order, in a few questions
"""

from __future__ import annotations

import asyncio
import gc
import inspect
import json
import os
import re
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import event, select, text
from sqlalchemy.ext.asyncio import create_async_engine

from app import main
from app.config import get_settings
from app.database import engine
from app.models.advertiser_payment import AdvertiserPayment, AdvertiserPaymentStatus
from app.models.booster_application import BoosterApplication
from app.models.advertiser_application import AdvertiserApplication
from app.models.booster_payment import BoosterPayment, PaymentStatus as PayoutStatus
from app.models.marketing import AdvertiserTier
from app.models.operations import SLAConfig
from app.models.order import BoosterRole, OrderBooster, OrderBoosterStatus, OrderStatus, PaymentStatus
from app.models.service import Service, ServiceCategory
from app.models.transaction import Transaction, TransactionType
from app.models.user import UserRole
from app.redis import redis_client
from app.services import push_service
from app.services.commission_service import waiting_commissions, waiting_commissions_of
from app.services.operations_service import operations_service
from tests.test_advertiser_collects import account  # noqa: F401  a fixture, and the one of test_team_invitations
from tests.test_application_reviews import asks
from tests.test_payment_deadline import _new_order, _now
from tests.test_push import CHROME, EDGE, network, saved  # noqa: F401  the last two are fixtures
from tests.test_sla import _deactivate_all_sla_configs
from tests.test_team_invitations import person  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")

REPOSITORY = Path(__file__).parents[2]


async def _ok(answer) -> dict:
    answer = await answer
    assert answer.status_code == 200, answer.text
    return answer.json()


@pytest.fixture
def add(db_session):
    async def save(*rows):
        db_session.add_all(rows)
        await db_session.commit()
        return rows if len(rows) > 1 else rows[0]
    return save


@pytest.fixture
def questions(db_engine):
    """What the database is asked from now on, without what only opens and ends each piece of work."""
    asked = []

    def record(_conn, _cursor, statement, *_):
        if not statement.startswith(("SAVEPOINT", "RELEASE", "ROLLBACK")):
            asked.append(statement)
    event.listen(db_engine.sync_engine, "before_cursor_execute", record)
    yield asked
    event.remove(db_engine.sync_engine, "before_cursor_execute", record)


# ------------------------------------------------------------------------------------------ the memory


async def test_the_collector_does_not_walk_what_the_start_made():
    before, frozen = gc.get_threshold(), gc.get_freeze_count()
    try:
        main.give_the_collector_less_to_do()

        assert gc.get_freeze_count() > frozen + 10_000  # every module of the app is there
        new, young, old = gc.get_threshold()
        assert new >= 10_000
        # And everything is still looked at in time: until then, what nobody uses and points at itself fills the memory
        assert new * young * old <= 2_000_000
        # What is made after that is still looked at, or the memory would only grow
        ring: list = []
        ring.append(ring)
        del ring
        assert gc.isenabled() and gc.collect() >= 1
    finally:
        gc.unfreeze()
        gc.set_threshold(*before)


async def test_it_is_told_so_when_all_of_the_start_is_there():
    # The tests never run the lifespan: without this, nobody would miss it
    start, _ = inspect.getsource(main.lifespan).split("\n    yield\n")

    assert start.rstrip().splitlines()[-1].strip() == "give_the_collector_less_to_do()"


# ------------------------------------------------------------------------- the connections of the database


async def test_a_burst_opens_no_connection_that_the_next_one_does_not_find():
    """Each connection is some MB of PostgreSQL, and prepares each question again. The ones over the size of the pool are closed as soon as they
    are given back, so a burst opened them each time."""
    opened = []
    pool = engine.pool
    ours = create_async_engine(
        os.environ["TEST_DATABASE_URL"], pool_size=pool.size(), max_overflow=pool._max_overflow, pool_timeout=pool._timeout,
    )
    event.listen(ours.sync_engine, "connect", lambda *_: opened.append(1))

    async def asks_something():
        async with ours.connect() as one:
            await one.execute(text("SELECT pg_sleep(0.01)"))
    try:
        for _ in range(3):
            await asyncio.gather(*(asks_something() for _ in range(80)))  # all of them are answered
        assert len(opened) == pool.size() <= 20
    finally:
        await ours.dispose()


def _keeps_one(session) -> bool:
    """A piece of work that has not asked the database anything yet has no connection."""
    begun = session.sync_session.get_transaction()
    return begun is not None and bool(begun._connections)


@pytest.fixture
def outside(db_session, monkeypatch):
    """Somebody outside is asked. What they find: is a connection of the database waiting for their answer?"""
    kept = []

    def asked(answer=None):
        async def ask(*_args, **_kwargs):
            kept.append(_keeps_one(db_session))
            return answer
        return ask

    monkeypatch.setattr("app.routers.applications.refuse_outside_the_server", asked())
    monkeypatch.setattr("app.routers.auth.get_discord_guild_member", asked({"roles": []}))
    for module in ("booster_applications", "advertiser_applications", "operations"):
        monkeypatch.setattr(f"app.routers.{module}.tell_bot", asked({}))
    return kept


async def test_who_opens_the_website_waits_for_discord_without_a_connection(outside, customer_client, customer_user):
    """Everybody is asked for their roles when they open it, once a minute."""
    await redis_client.delete(f"role_sync:{customer_user.discord_id}")
    try:
        await _ok(customer_client.get("/auth/me"))
    finally:
        await redis_client.delete(f"role_sync:{customer_user.discord_id}")

    assert outside == [False]


async def test_who_applies_waits_for_discord_without_one(outside, customer_client):
    assert (await customer_client.post("/applications", json=asks("booster"))).status_code == 200

    assert outside == [False]


@pytest.mark.parametrize("kind, model", [("booster", BoosterApplication), ("advertiser", AdvertiserApplication)])
async def test_an_admin_who_answers_an_application_waits_for_the_bot_without_one(kind, model, outside, customer_client, admin_client, db_session):
    assert (await customer_client.post("/applications", json=asks(kind))).status_code == 200
    one = await db_session.scalar(select(model.id))
    outside.clear()

    await _ok(admin_client.patch(f"/admin/{kind}-applications/{one}/review", json={"approved": False}))

    assert outside == [False]


async def test_who_opens_a_dispute_waits_for_its_channel_without_one(outside, admin_client, customer_user, test_service, db_session, add):
    order = await add(_new_order(customer_user.id, test_service.id, status=OrderStatus.CONFIRMED, gold_paid=100_000))
    asked = {"order_id": str(order.id), "category": "service_quality", "subject": "Not done", "description": "Nobody came to the dungeon that they paid."}
    db_session.expunge_all()  # as in a request of its own: nobody has read the customer yet

    await _ok(admin_client.post("/operations/disputes", json=asked))

    assert outside == [False]


async def test_a_push_waits_for_its_service_without_one(network, saved, db_session, customer_user, monkeypatch):  # noqa: F811
    """Five can be on their way at once, and each browser can take ten seconds to answer."""
    send, kept = push_service._send, []

    def waits(**sent):
        kept.append(_keeps_one(db_session))
        return send(**sent)
    monkeypatch.setattr(push_service, "_send", waits)
    await saved(CHROME, EDGE)

    result = await push_service.send_push_notification(db_session, customer_user.id, "Title", "Body")

    assert (result["sent"], kept) == (2, [False, False])


@pytest.mark.parametrize("starts", ["backend/Dockerfile", "whitelabel/templates/Dockerfile.backend", "local/compose.yaml"])
async def test_the_server_keeps_the_connections_of_the_proxy_for_longer_than_the_proxy(starts):
    """Caddy uses one again for 2 minutes. One that the API closes before can be closed just as a request goes out on it, and that one fails."""
    line, = re.findall(r"^.*uvicorn.*$", (REPOSITORY / starts).read_text(encoding="utf-8"), re.M)

    assert int(re.search(r'"--timeout-keep-alive", "(\d+)"', line)[1]) > 120


# ----------------------------------------------------------------------------------- the figures of the admins


@pytest.fixture
def share():
    """What one booster of `many` earns of this gold."""
    return lambda gold, many=1: gold * get_settings().booster_earnings_rate_bp // 10_000 // many


@pytest.fixture
async def paid_in_every_way(account, customer_user, admin_user, test_service, add, share):  # noqa: F811
    """Ana has done an order of each kind, and Bea only some. Returns what Booster Payouts has to say of each one."""
    ana, bea = await account("Ana"), await account("Bea")

    async def order(gold: int, *places, **changes) -> str:
        one = await add(_new_order(customer_user.id, test_service.id, total_gold=gold, **{
            "status": OrderStatus.COMPLETED, "gold_paid": gold, "completed_at": _now() - timedelta(hours=1), **changes}))
        for who, earns, state, *paid in places:
            await add(OrderBooster(
                order_id=one.id, booster_id=who.id, role=BoosterRole.LEAD if who is ana else BoosterRole.MDPS, status=state, payout_amount=earns,
                payment_status=PaymentStatus.PAID if paid else PaymentStatus.UNPAID, completed_at=_now() - timedelta(hours=1),
            ))
        return str(one.id)
    done, active, going = OrderBoosterStatus.COMPLETED, OrderBoosterStatus.ACTIVE, {"status": OrderStatus.IN_PROGRESS, "completed_at": None}
    unpaid = await order(10_000, (ana, 6_500, done))
    of_two = await order(40_000, (ana, 13_000, done), (bea, 13_000, done), required_boosters=2)
    of_bea = await order(20_000, (ana, 1_000, done, "paid"), (bea, 6_000, done), required_boosters=2)
    opened = await order(3_000, (ana, 1_950, done))
    await order(50_000, (ana, 32_500, done, "paid"))
    await order(0, (ana, 0, done))  # a sale took all of the price off: nobody is paid, and it is an order of theirs
    await order(70_000, (ana, 45_500, active), **going)
    # Without a share yet, it is what they will earn of all the price, and the balance of the customer is a part of it
    await order(30_001, (ana, None, active), (bea, None, active), **going, affiliate_balance_used=5_000, loyalty_balance_used=2_000, required_boosters=2)
    await order(9_000, (ana, 5_850, OrderBoosterStatus.REASSIGNED), (bea, 5_850, OrderBoosterStatus.INVITED))  # neither of them did it
    await add(BoosterPayment(
        booster_id=ana.id, admin_id=admin_user.id, amount=1_950, order_ids=json.dumps([opened]), status=PayoutStatus.AWAITING_CONFIRMATION,
        sent_at=_now(), expires_at=_now() + timedelta(hours=1),
    ))
    # From before a booster had a place: one that is paid by hand, one that is paid in part, and one that goes on
    for gold, written in ((8_000, 5_200), (20_000, 3_000)):
        old = await order(gold, booster_id=ana.id, affiliate_balance_used=1_000 if written == 3_000 else 0)
        await add(Transaction(
            order_id=uuid.UUID(old), type=TransactionType.PAYOUT, gold_amount=written, character_received="Alt", realm_received="Draenor"))
    await order(60_000, booster_id=bea.id, **going)
    await order(99_000, booster_id=bea.id, status=OrderStatus.CONFIRMED, completed_at=None)  # not started

    ongoing = share(37_001, 2)
    return {
        str(ana.id): {
            "booster_id": str(ana.id), "booster_name": "Ana", "booster_avatar": ana.discord_avatar,
            "total_earnings": 6_500 + 13_000 + 1_000 + 1_950 + 32_500 + share(8_000) + share(21_000), "total_paid": 1_000 + 32_500 + 5_200 + 3_000,
            "total_unpaid": 6_500 + 13_000, "pending_payout": 1_950, "legacy_unpaid": share(8_000) - 5_200 + share(21_000) - 3_000,
            "in_progress": 45_500 + ongoing, "order_count": 10, "unpaid_order_ids": sorted([unpaid, of_two]),
        },
        str(bea.id): {
            "booster_id": str(bea.id), "booster_name": "Bea", "booster_avatar": bea.discord_avatar, "total_earnings": 19_000, "total_paid": 0,
            "total_unpaid": 19_000, "pending_payout": 0, "legacy_unpaid": 0, "in_progress": ongoing + share(60_000), "order_count": 4,
            "unpaid_order_ids": sorted([of_two, of_bea]),
        },
    }


@pytest.mark.parametrize("asked", [{"only": "totals"}, {}], ids=["only the totals", "with every order"])
async def test_what_each_booster_earned_is_paid_and_waits(asked, paid_in_every_way, admin_client):
    said = await _ok(admin_client.get("/admin/booster-earnings", params=asked))

    totals = {one["booster_id"]: {**one, "unpaid_order_ids": sorted(one["unpaid_order_ids"])} for one in said["booster_totals"]}
    assert {who: totals[who] for who in paid_in_every_way} == paid_in_every_way
    if asked:
        assert said["orders"] == []


async def test_every_order_adds_up_to_the_totals(paid_in_every_way, admin_client):
    """By Order shows the lines, and By Booster their sums."""
    lines = (await _ok(admin_client.get("/admin/booster-earnings")))["orders"]

    for who, total in paid_in_every_way.items():
        theirs = [one for one in lines if one["booster_id"] == who]
        done = [one for one in theirs if one["status"] == "completed"]
        assert len(theirs) == total["order_count"]
        assert sum(one["booster_earnings"] for one in done) == total["total_earnings"]
        assert sum(one["paid_out"] for one in done) == total["total_paid"]
        assert sum(one["unpaid"] for one in done) == total["total_unpaid"] + total["pending_payout"] + total["legacy_unpaid"]
        assert sum(one["unpaid"] for one in done if one.get("payout_status")) == total["pending_payout"]
        assert sum(one["booster_earnings"] for one in theirs if one["status"] == "in_progress") == total["in_progress"]


async def test_a_gold_that_was_paid_now_is_in_the_next_answer(paid_in_every_way, admin_client, db_session):
    """Nothing is kept between two answers: what an admin reads before they pay is never from before."""
    who, before = next(iter(paid_in_every_way.items()))
    row = await db_session.scalar(select(OrderBooster).where(
        OrderBooster.order_id == uuid.UUID(before["unpaid_order_ids"][0]), OrderBooster.booster_id == uuid.UUID(who)))
    row.payment_status = PaymentStatus.PAID
    await db_session.commit()

    now, = [one for one in (await _ok(admin_client.get("/admin/booster-earnings?only=totals")))["booster_totals"] if one["booster_id"] == who]

    assert (now["total_unpaid"], now["total_paid"]) == (before["total_unpaid"] - row.payout_amount, before["total_paid"] + row.payout_amount)


@pytest.fixture
async def brought(account, customer_user, admin_user, test_service, add):  # noqa: F811
    """Advertisers in every state. Returns them by their name, and what Advertiser Payouts has to say of each one."""
    async def advertiser(name: str):
        return await account(name, "advertiser", role=UserRole.ADVERTISER, advertiser_tier=AdvertiserTier.SILVER)
    people = {name: await advertiser(name) for name in ("Bruno", "Dora", "Eva", "Gus")}
    bruno, dora, eva, gus = people.values()

    async def order(who, gold: int, hours: int, **changes) -> str:
        return str((await add(_new_order(customer_user.id, test_service.id, total_gold=gold, advertiser_id=who.id, **{
            "status": OrderStatus.COMPLETED, "gold_paid": gold, "advertiser_commission_rate_bp": 2000, "created_at": _now() - timedelta(hours=hours + 1),
            "completed_at": _now() - timedelta(hours=hours), **changes}))).id)

    async def payout(who, gold: int, orders: list[str] | None, **changes):
        await add(AdvertiserPayment(**{
            "advertiser_id": who.id, "admin_id": admin_user.id, "amount": gold, "order_ids": orders and json.dumps(orders),
            "status": AdvertiserPaymentStatus.CONFIRMED.value, "sent_at": _now(), "confirmed_at": _now(), "expires_at": _now() + timedelta(hours=1), **changes}))
    oldest, second = await order(bruno, 100_000, 9), await order(bruno, 50_000, 8)
    older_rule = await order(bruno, 10_001, 7, advertiser_commission_rate_bp=None, commission_rate_at_completion=0.25)
    by_their_tier = await order(bruno, 1_000, 6, advertiser_commission_rate_bp=None)
    await order(bruno, 70_000, 5, status=OrderStatus.IN_PROGRESS, completed_at=None)
    await order(bruno, 80_000, 4, status=OrderStatus.CANCELLED, completed_at=None)
    await payout(bruno, 20_000, [oldest])
    sent = await order(dora, 30_000, 3)
    waits = await order(dora, 10_000, 2)
    await payout(dora, 6_000, [sent], status=AdvertiserPaymentStatus.AWAITING_CONFIRMATION.value, confirmed_at=None)
    await payout(eva, 500, None)  # paid without any order: they owe it
    await order(gus, 5_000, 1)
    await payout(gus, 1_000, None)
    return people, {
        "Bruno": {
            "total_earnings": 20_000 + 10_000 + 2_500 + 200, "total_paid": 20_000, "had": 20_000, "unpaid": 12_700, "owes": 0, "completed_orders": 4,
            "in_progress_orders": 1, "unpaid_order_ids": [by_their_tier, older_rule, second], "waiting": 12_700,
            "waiting_order_ids": [second, older_rule, by_their_tier],
        },
        "Dora": {
            "total_earnings": 8_000, "total_paid": 0, "had": 0, "unpaid": 8_000, "owes": 0, "completed_orders": 2, "in_progress_orders": 0,
            "unpaid_order_ids": [waits, sent], "waiting": 2_000, "waiting_order_ids": [waits],
        },
        "Eva": {
            "total_earnings": 0, "total_paid": 500, "had": 500, "unpaid": 0, "owes": 500, "completed_orders": 0, "in_progress_orders": 0,
            "unpaid_order_ids": [], "waiting": 0, "waiting_order_ids": [],
        },
    }


@pytest.mark.parametrize("asked", [{"only": "totals"}, {}], ids=["only the totals", "with every order"])
async def test_what_each_advertiser_earned_was_paid_and_waits(asked, brought, admin_client):
    people, expected = brought
    said = await _ok(admin_client.get("/admin/advertiser-earnings", params=asked))

    found = {one["discord_username"]: one for one in said["advertisers"] if one["id"] in {str(who.id) for who in people.values()}}
    for name, figures in expected.items():
        assert (name, {what: found[name][what] for what in figures}) == (name, figures)
        assert (found[name]["id"], found[name]["advertiser_tier"], found[name]["is_advertiser"], found[name]["is_banned"]) == (
            str(people[name].id), "silver", True, False)
    # All of it was paid, without saying of which order: it is settled, and that order can still be named
    assert (found["Gus"]["unpaid"], found["Gus"]["waiting"], len(found["Gus"]["unpaid_order_ids"])) == (0, 0, 1)
    if asked:
        assert said["orders"] == []
    else:
        lines = [one for one in said["orders"] if one["advertiser_id"] == str(people["Bruno"].id)]
        assert [(one["status"], one["commission_rate"], one["advertiser_earnings"]) for one in lines] == [
            ("in_progress", 0.2, 14_000), ("completed", 0.2, 200), ("completed", 0.25, 2_500), ("completed", 0.2, 10_000), ("completed", 0.2, 20_000)]


async def test_an_unknown_part_of_the_figures_is_refused(admin_client):
    for path in ("booster-earnings", "advertiser-earnings"):
        assert (await admin_client.get(f"/admin/{path}?only=something")).status_code == 422


@pytest.mark.parametrize("sent_counts", [True, False])
async def test_what_waits_of_several_advertisers_is_what_waits_of_each_one(sent_counts, brought, db_session):
    people = list(brought[0].values())

    together = await waiting_commissions_of(db_session, people, sent_counts=sent_counts)

    assert {who.id: [(order.id, gold) for order, gold in together[who.id]] for who in people} == {
        who.id: [(order.id, gold) for order, gold in await waiting_commissions(db_session, who, sent_counts=sent_counts)] for who in people}
    assert any(together.values())


@pytest.mark.parametrize("path", ["/admin/booster-earnings?only=totals", "/admin/advertiser-earnings?only=totals", "/admin/owed", "/operations/sla/active"])
async def test_more_people_and_more_orders_are_not_more_questions(path, questions, account, customer_user, test_service, admin_client, add):  # noqa: F811
    """They asked once or twice for each advertiser, and three times for each order that goes on."""
    async def some(number: int) -> None:
        for one in range(number):
            eva = await account(f"Eva{number}{one}", "advertiser", role=UserRole.ADVERTISER, advertiser_tier=AdvertiserTier.SILVER)
            ana = await account(f"Ana{number}{one}")
            order, _ = await add(
                _new_order(customer_user.id, test_service.id, status=OrderStatus.COMPLETED, gold_paid=100_000, advertiser_id=eva.id, completed_at=_now() - timedelta(hours=1)),
                _new_order(customer_user.id, test_service.id, status=OrderStatus.CONFIRMED, gold_paid=100_000),
            )
            await add(OrderBooster(
                order_id=order.id, booster_id=ana.id, role=BoosterRole.LEAD, status=OrderBoosterStatus.COMPLETED, payout_amount=65_000, completed_at=_now()))
    await some(2)
    await _ok(admin_client.get(path))
    questions.clear()
    await _ok(admin_client.get(path))
    with_two = len(questions)

    await some(5)
    questions.clear()
    await _ok(admin_client.get(path))

    assert len(questions) == with_two <= 15, "\n".join(questions)


# -------------------------------------------------------------------------------------------- the time limits


async def test_each_order_goes_by_its_own_time_limits(db_session, admin_client, customer_user, test_service, add):
    """They are read once for all of the orders. The closest rule is the one: of its service, of its category, or the one of everything."""
    await _deactivate_all_sla_configs(db_session)
    other, alone = [Service(
        id=uuid.uuid4(), game_id=test_service.game_id, name=name, category=category, description="", price_eu=1, price_us=1, is_active=True,
    ) for name, category in (("Another dungeon", test_service.category), ("A level", ServiceCategory.LEVELING))]
    await add(other, alone)
    await add(
        SLAConfig(max_assignment_time=1_000, max_start_time=60, is_active=True),
        SLAConfig(category=test_service.category.value, max_assignment_time=2_000, max_start_time=60, is_active=True),
        SLAConfig(service_id=test_service.id, max_assignment_time=3_000, max_start_time=60, is_active=True),
        SLAConfig(service_id=alone.id, max_assignment_time=9_000, max_start_time=60, is_active=False),  # deleted
    )
    orders = {name: await add(_new_order(customer_user.id, service and service.id, status=OrderStatus.CONFIRMED, gold_paid=1)) for name, service in (
        ("its service", test_service), ("its category", other), ("everything", alone), ("a request", None))}

    said = {one["order_id"]: one["config"]["max_assignment_time"] for one in (await _ok(admin_client.get("/operations/sla/active?limit=200")))["orders"]}

    found = {name: said[str(order.id)] for name, order in orders.items()}
    assert found == {"its service": 3_000, "its category": 2_000, "everything": 1_000, "a request": 1_000}
    # The monitor asks for one at a time, and finds the same
    for name, order in orders.items():
        (read, paid_at), = await operations_service.get_sla_orders(db_session, order.id)
        assert (name, (await operations_service.check_order_sla(db_session, read, paid_at))["config"]["max_assignment_time"]) == (name, found[name])
