"""An admin who boosts too does not decide what they earn: another admin does it, or the owner.

Covers:
- Whoever does an order does not change its price, nor lets their team start with fewer, so their share is the one that somebody else decided
- Whoever leads a run does not write what its leader and its boosters get, nor makes themselves the leader of one where it is not the usual
- Whoever said that an order was paid, or raised its price after that, does not do it: with a roll, given to them, in its team or leading it
- Nor does whoever lowered how many boosters share its gold, until another admin says how many they are
- An order that has a booster is not taken by the admin who gives it, nor the place of somebody in a team
- The owner of the website can: they may be the only admin. And another admin can do each of them

Whoever does an order does not write down its gold either: each way of doing it is in test_gold_of_ones_own_order.py. The gold of a raid run is in
test_gold_of_a_raid_run.py.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import event, func, select

from app.config import get_settings
from app.models.order import AssemblyStatus, BoosterRole, Order, OrderBooster, OrderBoosterStatus, OrderRoll, OrderStatus
from app.models.raid import RaidRun
from app.models.user import User, UserRole
from app.permissions import MANAGE_ORDERS, MANAGE_PAYMENTS
from app.services.assembly_service import assembly_service
from tests.test_friend_reward import account, bought, web  # noqa: F401  fixtures
from tests.test_raid_prices import new_raid, raid  # noqa: F401  fixtures
from tests.test_raid_runs import _leads, edit, form, schedule  # noqa: F401  some are fixtures
from tests.test_raid_seats import at, buys, leo, seat_of  # noqa: F401  fixtures
from tests.test_rates_and_rewards import saved  # noqa: F401  the tiers of a new database
from tests.test_roll_expiry import _new_order, _now
from tests.test_team_invitations import _ok, _refusal, as_user, fresh_places, invite, person  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

SIDES = pytest.mark.parametrize("side", ["web", "discord"])
WHAT_THEY_DO = "You do this order, or rolled for it: another admin, or the owner, writes down its gold and its price."
THEIR_TEAM = "You are in this team: another admin, or the owner, lets it start with fewer."
THEIR_RUN = "You lead this run: another admin, or the owner, writes what its leader and its boosters get."
SAID_SO = "Goldie said that this order was paid, or raised its price after that, so somebody else does it"
YOU_SAID_SO = "You said that this order was paid, or raised its price after that, so somebody else does it"
HAS_ONE = "This order has a booster: another admin, or the owner, gives it to you."
HAS_A_LEADER = "This team has a leader: another admin, or the owner, makes you its leader."
SOMEBODY_LEFT = "Somebody was in this team before: its leader, or another admin, invites you"


@pytest.fixture
async def goldie(person) -> User:  # noqa: F811
    """She manages the orders and the payments, and boosts."""
    return await person(
        "Goldie", "booster", "admin", role=UserRole.ADMIN, admin_permissions=[MANAGE_ORDERS, MANAGE_PAYMENTS], discord_id="912345678901234567")


@pytest.fixture
def owns_it(monkeypatch, goldie):
    def now() -> None:
        monkeypatch.setattr(get_settings(), "owner_discord_id", goldie.discord_id)
    return now


async def _again(db_session, order: Order) -> Order:
    return await db_session.scalar(select(Order).where(Order.id == order.id).execution_options(populate_existing=True))


async def _places(db_session, order: Order) -> dict[str, tuple]:
    return {name: (place.status, place.payout_amount) for place, name in await db_session.execute(
        select(OrderBooster, User.discord_username).join(User, User.id == OrderBooster.booster_id).where(OrderBooster.order_id == order.id)
        .execution_options(populate_existing=True))}


# ----------------------------------------------------------------------------------- the price of what they do


@pytest.fixture
def raises(as_user, bot_client):  # noqa: F811
    """Another price for an order that is paid, with some gold more or without it."""
    async def ask(side: str, who: User, order: Order, price: int = 3_000_000):
        if side == "web":
            return await as_user(who).post("/transactions", json={
                "order_number": order.order_number, "type": "payment", "gold_amount": 1, "total_gold": price, "without_code": True,
                "arrived_before": order.gold_paid, "character_received": "Bank", "realm_received": "Area 52"})
        return await bot_client.patch(
            f"/bot/orders/{order.order_number}", json={"total_gold": price}, params={"admin_discord_id": who.discord_id})
    return ask


@SIDES
@pytest.mark.parametrize("how", ["she rolled for it", "she has to answer", "she plays it", "an admin gave it to her"])
async def test_who_does_an_order_is_paid_on_the_price_of_somebody_else(  # noqa: F811
    side, how, goldie, bought, customer_user, raises, as_user, admin_client, admin_user, db_session,
):
    order, she = await bought(customer_user, 100_000, status=OrderStatus.CONFIRMED, booster_id=None), as_user(goldie)
    if how == "an admin gave it to her":  # her share is not saved until it ends
        await _ok(admin_client.post(f"/admin/orders/{order.id}/assign", params={"booster_id": str(goldie.id)}))
    else:
        await _ok(admin_client.patch(f"/orders/{order.id}", json={"status": "rolling"}))
        await _ok(she.post(f"/orders/{order.id}/roll", json={"role": "mdps"}))
        if how != "she rolled for it":
            await _ok(admin_client.post(f"/orders/{order.id}/end-roll"))
        if how == "she plays it":
            await _ok(she.post(f"/orders/{order.id}/accept-assignment"))
    before = (await _again(db_session, order)).status

    assert _refusal(await raises(side, goldie, order)) == (403, WHAT_THEY_DO)

    order = await _again(db_session, order)
    assert (order.status, order.total_gold, order.gold_paid) == (before, 100_000, 100_000)
    if how == "an admin gave it to her":
        await _ok(admin_client.post(f"/orders/{order.id}/complete"))
        assert (await _places(db_session, order))["Goldie"] == (OrderBoosterStatus.COMPLETED, 65_000)
        return
    await _ok(raises(side, admin_user, order, 200_000))


@SIDES
async def test_the_owner_changes_the_price_of_what_they_do(side, goldie, owns_it, bought, customer_user, raises, db_session):  # noqa: F811
    order = await bought(customer_user, 100_000, booster_id=goldie.id)
    owns_it()

    await _ok(raises(side, goldie, order))

    assert (await _again(db_session, order)).total_gold == 3_000_000


@pytest.fixture
def team_of(customer_user, test_service, db_session):
    """A team of five where so many of the people are in already, the first one as its leader."""
    async def make(*people: User, invited: tuple = (), boosters: int = 5) -> Order:
        order = _new_order(customer_user.id, test_service.id, ends_in_seconds=None, required_boosters=boosters)
        order.status, order.assembly_status, order.booster_id = OrderStatus.CONFIRMED, AssemblyStatus.ASSEMBLING, people[0].id
        order.total_gold = order.gold_paid = 1_000_000
        db_session.add(order)
        await db_session.flush()
        for number, one in enumerate((*people, *invited)):
            db_session.add(OrderBooster(
                order_id=order.id, booster_id=one.id, role=BoosterRole.MDPS if number else BoosterRole.LEAD,
                status=OrderBoosterStatus.INVITED if one in invited else OrderBoosterStatus.ACCEPTED if number else OrderBoosterStatus.ACTIVE,
            ))
        await db_session.commit()
        return order
    return make


@pytest.mark.parametrize("how", ["leads it", "is in it", "is invited to it"])
async def test_who_is_in_a_team_does_not_share_its_gold_among_fewer(how, goldie, person, team_of, as_user, admin_client, owns_it, db_session):  # noqa: F811
    boris, mia = await person("Boris"), await person("Mia")
    order = await (team_of(goldie, boris) if how == "leads it" else team_of(boris, goldie) if how == "is in it" else team_of(boris, mia, invited=(goldie,)))
    path = f"/admin/orders/{order.id}/assembly/partial-approve"

    assert _refusal(await as_user(goldie).post(path)) == (403, THEIR_TEAM)

    assert (await _again(db_session, order)).required_boosters == 5
    if how == "is in it":
        owns_it()
        await _ok(as_user(goldie).post(path))
    else:
        await _ok(admin_client.post(path))
    assert (await _again(db_session, order)).required_boosters == 2


# ---------------------------------------------------------------------------------- what a run that they lead pays

PARTS = pytest.mark.parametrize("parts", [{"leader_extra_bp": 5000}, {"boosters_rate_bp": 10_000}], ids=["the leader", "the boosters"])


@PARTS
async def test_who_leads_a_run_does_not_write_what_it_pays(parts, form, goldie, admin_user, web, owns_it, db_session):  # noqa: F811
    hers = form(leader=_leads(goldie), **parts)

    assert _refusal(await web(goldie, "POST", "/admin/raids", json=hers)) == (403, THEIR_RUN)

    assert await db_session.scalar(select(func.count(RaidRun.id))) == 0
    await _ok(web(goldie, "POST", "/admin/raids", json=form(leader=_leads(goldie))))  # with what every run pays it is hers to write
    await _ok(web(goldie, "POST", "/admin/raids", json=form(leader=_leads(goldie), leader_extra_bp=500, boosters_rate_bp=6500)))
    await _ok(web(goldie, "POST", "/admin/raids", json=form(leader=_leads(admin_user), **parts)))
    await _ok(web(admin_user, "POST", "/admin/raids", json=hers))
    owns_it()
    await _ok(web(goldie, "POST", "/admin/raids", json=hers))


@PARTS
async def test_nor_changes_it_later(parts, schedule, edit, form, goldie, web, db_session):  # noqa: F811
    run = await schedule(leader=_leads(goldie), leader_extra_bp=1000)
    same = {name: run[name] for name in ("start_at", "cancel_until", "sales_close_at", "leader_extra_bp", "boosters_rate_bp", "version")}

    def sends(**changes):
        return web(goldie, "PUT", f"/admin/raids/{run['number']}", json=form(**{**same, "leader": _leads(goldie), **changes}))

    assert _refusal(await sends(**parts)) == (403, THEIR_RUN)
    assert _refusal(await sends(leader=None, **parts)) == (403, THEIR_RUN)  # nor as she leaves it: she could come back
    changed = await _ok(sends(seats=9))  # what another admin wrote stays, and the rest is hers to change
    assert (changed["seats"], changed["leader_extra_bp"], changed["boosters_rate_bp"]) == (9, 1000, 6500)
    await _ok(edit(changed, **parts))


@pytest.mark.parametrize("where", ["its form", "web", "discord"])
async def test_nor_makes_herself_the_leader_of_one_that_pays_another_thing(where, schedule, form, goldie, admin_user, web, bot_client, owns_it, db_session):  # noqa: F811
    run, usual = await schedule(leader_extra_bp=5000), await schedule()
    why = (
        f"What the leader or the boosters of {run['name']} get is not the usual: another admin, or the owner, makes you its leader")

    async def leads(who: User, one: dict):
        if where == "its form":
            same = {name: one[name] for name in ("start_at", "cancel_until", "sales_close_at", "leader_extra_bp", "boosters_rate_bp", "version")}
            return await web(who, "PUT", f"/admin/raids/{one['number']}", json=form(**same, leader=_leads(goldie)))
        if where == "web":
            return await web(who, "POST", f"/booster/raids/{one['number']}/leader", json=_leads(goldie))
        return await bot_client.post(f"/bot/raids/{one['number']}/leader", params={"discord_id": who.discord_id}, json=_leads(goldie))

    async def reads(who: User) -> dict[int, str | None]:
        """What the list says of whoever reads it, for the form."""
        return {one["number"]: one["cannot_lead"] for one in (await _ok(web(who, "GET", "/admin/raids")))["runs"]}

    assert await reads(goldie) == {run["number"]: why, usual["number"]: None}
    assert _refusal(await leads(goldie, run)) == (403, why)
    await _ok(leads(goldie, usual))
    await _ok(leads(admin_user, run))
    other = await schedule(leader_extra_bp=5000)
    assert (await reads(goldie))[run["number"]] is None  # it is hers now
    owns_it()
    assert (await reads(goldie))[other["number"]] is None
    await _ok(leads(goldie, other))


@SIDES
async def test_nor_changes_what_a_seat_of_it_costs(side, schedule, buys, leo, raises, goldie, admin_user, web, db_session):  # noqa: F811
    """It is a part of its gold, which another admin writes down (test_gold_of_a_raid_run.py)."""
    run = await schedule(leader=_leads(goldie))
    seat = await buys(leo, run)
    before = (await _again(db_session, seat)).total_gold
    why = f"You boost in {run['name']}, or signed up for it: another admin, or the owner, writes down the gold and the price of its seats."

    assert _refusal(await raises(side, goldie, seat, before + 5)) == (403, why)

    assert (await _again(db_session, seat)).total_gold == before
    await _ok(raises(side, admin_user, seat, before + 5))


# ------------------------------------------------------------------------------------- who said that it was paid


@pytest.fixture
def paid_by(as_user, admin_client, customer_user, test_service, bought, raises, db_session):  # noqa: F811
    """An order that waits for a booster, and what this admin said of its gold."""
    async def make(who: User, how: str = "created", **values) -> Order:
        if how == "created":
            made = await _ok(as_user(who).post("/admin/orders", json={
                "service_id": str(test_service.id), "customer_discord_id": customer_user.discord_id, "total_gold": 100_000,
                "character_name": "Leochar", "character_realm": "Draenor", "region": "eu", "faction": "horde", **values}))
            return await db_session.scalar(select(Order).where(Order.order_number == made["order_number"]))
        waits = how in ("confirmed", "the status", "wrote it down")
        order = await bought(customer_user, 100_000, booster_id=None, started_at=None, **{
            "status": OrderStatus.PENDING if waits else OrderStatus.CONFIRMED, "gold_paid": 0 if waits else 100_000,
            **({"payment_submitted_at": _now()} if how == "confirmed" else {}), **values})
        she = as_user(who)
        if how == "confirmed":
            await _ok(she.post(f"/admin/orders/{order.id}/confirm-payment", json={"left": 100_000, "without_code": True}))
        elif how == "the status":
            await _ok(she.patch(f"/orders/{order.id}", json={"status": "confirmed"}))
        elif how == "wrote it down":
            await _ok(she.post("/transactions", json={
                "order_number": order.order_number, "type": "payment", "gold_amount": 100_000, "without_code": True, "arrived_before": 0,
                "character_received": "Bank", "realm_received": "Area 52"}))
        else:
            await _ok(raises("discord", who, order))
        return await _again(db_session, order)
    return make


@pytest.fixture
def given(as_user, bot_client):  # noqa: F811
    """An admin names the booster of an order, in one of the ways."""
    async def ask(way: str, who: User, order: Order, booster: User):
        if way == "assign":
            return await as_user(who).post(f"/admin/orders/{order.id}/assign", params={"booster_id": str(booster.id)})
        if way == "reassign":
            return await as_user(who).post(f"/admin/orders/{order.id}/reassign", json={"new_booster_id": str(booster.id), "reason": "A shift"})
        if way == "the order":
            return await as_user(who).patch(f"/orders/{order.id}", json={"booster_id": str(booster.id)})
        return await bot_client.patch(
            f"/bot/orders/{order.order_number}", json={"booster_discord_id": booster.discord_id}, params={"admin_discord_id": who.discord_id})
    return ask


@pytest.mark.parametrize("how", ["created", "confirmed", "the status", "wrote it down", "raised its price"])
async def test_who_said_that_an_order_was_paid_does_not_do_it(how, goldie, person, paid_by, given, admin_user, db_session):  # noqa: F811
    order, boris = await paid_by(goldie, how), await person("Boris")

    assert _refusal(await given("assign", goldie, order, goldie)) == (400, YOU_SAID_SO)
    assert _refusal(await given("assign", admin_user, order, goldie)) == (400, SAID_SO)

    order = await _again(db_session, order)
    assert (order.booster_id, order.status) == (None, OrderStatus.CONFIRMED)
    await _ok(given("assign", goldie, order, boris))


@pytest.mark.parametrize("way", ["assign", "the order", "discord"])
async def test_in_each_way_of_giving_it(way, goldie, paid_by, given, admin_user, owns_it, db_session):
    order, of_another = await paid_by(goldie), await paid_by(admin_user)

    assert _refusal(await given(way, goldie, order, goldie)) == (400, YOU_SAID_SO)
    assert (await _again(db_session, order)).booster_id is None
    await _ok(given(way, goldie, of_another, goldie))  # nobody had it, and somebody else said that it was paid
    owns_it()
    await _ok(given(way, goldie, order, goldie))


@SIDES
async def test_nor_both_in_one_step(side, goldie, bought, customer_user, as_user, bot_client, admin_user, db_session):  # noqa: F811
    order = await bought(customer_user, 100_000, status=OrderStatus.PENDING, gold_paid=0, booster_id=None, started_at=None)

    async def sends(who: User):
        if side == "web":
            return await as_user(who).patch(f"/orders/{order.id}", json={"booster_id": str(goldie.id), "status": "confirmed"})
        return await bot_client.patch(
            f"/bot/orders/{order.order_number}", json={"booster_discord_id": goldie.discord_id, "status": "confirmed"},
            params={"admin_discord_id": who.discord_id})

    assert _refusal(await sends(goldie)) == (403, WHAT_THEY_DO)
    order = await _again(db_session, order)
    assert (order.booster_id, order.status) == (None, OrderStatus.PENDING)
    await _ok(sends(admin_user))


@pytest.mark.parametrize("status, does", [(OrderStatus.PENDING, True), (OrderStatus.CONFIRMED, False)], ids=["before it is paid", "after it"])
async def test_the_price_of_an_order_that_somebody_else_confirms_counts_for_nobody(status, does, goldie, bought, customer_user, raises, given, admin_user):  # noqa: F811
    """What a Custom Order costs is written before it is paid, and whoever confirms it looks at it."""
    order = await bought(customer_user, 100_000, status=status, gold_paid=100_000 if status == OrderStatus.CONFIRMED else 0, booster_id=None)
    await _ok(raises("discord", goldie, order, 200_000))

    answer = await given("assign", admin_user, order, goldie)

    assert (answer.status_code == 200) is does
    if not does:  # until another admin has looked at it
        await _ok(raises("discord", admin_user, order, 150_000))
        await _ok(given("assign", admin_user, order, goldie))


@SIDES
async def test_nor_rolls_for_it(side, goldie, person, paid_by, as_user, bot_client, admin_client, owns_it, db_session):  # noqa: F811
    order, boris = await paid_by(goldie), await person("Boris")
    await _ok(admin_client.patch(f"/orders/{order.id}", json={"status": "rolling"}))

    async def rolls(who: User):
        if side == "web":
            return await as_user(who).post(f"/orders/{order.id}/roll", json={"role": "mdps"})
        return await bot_client.post(f"/bot/orders/{order.order_number}/roll", json={"discord_id": who.discord_id, "role": "mdps"})

    assert _refusal(await rolls(goldie)) == (403, YOU_SAID_SO)
    assert await db_session.scalar(select(func.count(OrderRoll.id)).where(OrderRoll.order_id == order.id)) == 0
    await _ok(rolls(boris))
    owns_it()
    await _ok(rolls(goldie))


async def test_her_page_says_it_and_offers_no_roll(goldie, person, paid_by, as_user, admin_client):  # noqa: F811
    order = await paid_by(goldie)
    await _ok(admin_client.patch(f"/orders/{order.id}", json={"status": "rolling"}))

    async def reads(who: User) -> str | None:
        one, = [row for row in await _ok(as_user(who).get("/orders/rolling/active")) if row["id"] == str(order.id)]
        return one["cannot_roll"]

    assert (await reads(goldie), await reads(await person("Boris"))) == (YOU_SAID_SO, None)


async def test_the_list_says_it_of_each_order_and_asks_once(goldie, person, paid_by, bought, raises, customer_user, as_user, admin_client, admin_user, db_engine, db_session):  # noqa: F811
    """Every page of the open rolls reads it again each ten seconds."""
    asked = []

    def record(connection, cursor, statement, *rest):
        if "audit_logs" in statement or "order_transition_history" in statement:
            asked.append(statement)

    async def reads(who: User) -> tuple[dict[str, bool], int]:
        asked.clear()
        event.listen(db_engine.sync_engine, "before_cursor_execute", record)
        try:
            rows = await _ok(as_user(who).get("/orders/rolling/active"))
        finally:
            event.remove(db_engine.sync_engine, "before_cursor_execute", record)
        return {row["id"]: row["cannot_roll"] is not None for row in rows}, len(asked)

    orders = {"she said it": await paid_by(goldie), "she raised it": await paid_by(goldie, "raised its price")}
    orders |= {f"of another {number}": await paid_by(admin_user) for number in range(4)}
    for order in orders.values():
        await _ok(admin_client.patch(f"/orders/{order.id}", json={"status": "rolling"}))

    hers, times = await reads(goldie)
    assert hers == {str(order.id): name.startswith("she") for name, order in orders.items()}
    assert times <= 4  # who said it, who wrote a price, and the two of the one that she raised
    theirs, times = await reads(await person("Boris"))
    assert (set(theirs.values()), times) == ({False}, 0)


@pytest.fixture
def leader_named(as_user, bot_client):  # noqa: F811
    async def ask(side: str, by: User, order: Order, leader: User):
        if side == "web":
            return await as_user(by).post(f"/orders/{order.id}/team/leader", json={"booster_id": str(leader.id)})
        return await bot_client.post(f"/bot/orders/{order.order_number}/leader", json={
            "booster_discord_id": leader.discord_id, "changed_by_discord_id": by.discord_id})
    return ask


@SIDES
async def test_nor_is_in_its_team(side, goldie, person, team_of, raises, invite, leader_named, admin_user, as_user, bot_client, db_session):  # noqa: F811
    boris = await person("Boris")
    order = await team_of(boris)
    await _ok(raises("discord", goldie, order))

    refused = await invite(side, order, goldie, by=boris)
    if side == "web":
        assert _refusal(refused) == (409, SAID_SO)
        listed = (await _ok(as_user(boris).get(f"/orders/{order.id}/team")))["candidates"]
        assert "Goldie" not in [one["name"] for one in listed]
    else:
        assert refused.json() == {"invited": [], "errors": [{"discord_id": goldie.discord_id, "error": SAID_SO}]}
    assert _refusal(await leader_named(side, admin_user, order, goldie)) == (409, SAID_SO)

    assert list(await _places(db_session, order)) == ["Boris"]


async def test_the_recommended_boosters_are_the_ones_who_can(goldie, person, paid_by, as_user, admin_client):  # noqa: F811
    boris, order = await person("Boris"), await paid_by(goldie)

    names = [one["booster_name"] for one in (await _ok(admin_client.get(f"/operations/booster-recommendations/{order.id}")))["recommendations"]]

    assert boris.discord_username in names and "Goldie" not in names


# ------------------------------------------------------------------------------------- what somebody else has


@pytest.mark.parametrize("way", ["reassign", "discord"])
async def test_an_order_that_has_a_booster_is_not_taken_by_who_gives_it(way, goldie, person, bought, customer_user, given, admin_user, owns_it, db_session):  # noqa: F811
    boris, mia = await person("Boris"), await person("Mia")
    first, second = [await bought(customer_user, 100_000, booster_id=boris.id) for _ in range(2)]

    assert _refusal(await given(way, goldie, first, goldie)) == (403, HAS_ONE)

    order = await _again(db_session, first)
    assert (order.booster_id, order.status) == (boris.id, OrderStatus.IN_PROGRESS)
    await _ok(given(way, goldie, first, mia))
    await _ok(given(way, admin_user, first, goldie))
    owns_it()
    await _ok(given(way, goldie, second, goldie))


@SIDES
@pytest.mark.parametrize("from_the_team", [True, False], ids=["of the team", "from outside"])
async def test_nor_a_team_that_has_a_leader(side, from_the_team, goldie, person, team_of, leader_named, admin_user, owns_it, db_session):  # noqa: F811
    boris, mia = await person("Boris"), await person("Mia")
    first, second = [await team_of(boris, *([goldie] if from_the_team else [])) for _ in range(2)]

    assert _refusal(await leader_named(side, goldie, first, goldie)) == (403, HAS_A_LEADER)

    assert (await _again(db_session, first)).booster_id == boris.id
    await _ok(leader_named(side, goldie, first, mia))
    await _ok(leader_named(side, admin_user, first, goldie))
    owns_it()
    await _ok(leader_named(side, goldie, second, goldie))


@SIDES
async def test_nor_the_place_of_somebody_in_a_team(side, goldie, person, team_of, invite, as_user, db_session):  # noqa: F811
    """A place that nobody has had is hers to take. The one of somebody who was in it is given by the leader, or by another admin."""
    boris, mia = await person("Boris"), await person("Mia")
    free, order = await team_of(boris), await team_of(boris, mia)
    place = await db_session.scalar(select(OrderBooster).where(OrderBooster.order_id == order.id, OrderBooster.booster_id == mia.id))
    place.accepted_at = order.created_at
    await db_session.commit()
    await _ok(as_user(goldie).post(f"/orders/{order.id}/team/{place.id}/remove"))

    refused = await invite(side, order, goldie, by=goldie)

    if side == "web":
        assert _refusal(refused) == (409, SOMEBODY_LEFT)
    else:
        assert [one["error"] for one in refused.json()["errors"]] == [SOMEBODY_LEFT]
    assert "Goldie" not in await _places(db_session, order)
    await _ok(invite(side, free, goldie, by=goldie))
    await _ok(invite(side, order, goldie, by=boris))


async def _is_offered(who, order: Order) -> tuple[bool, str | None]:
    """Is Goldie in the menu of boosters of the team panel, and what it says of whoever reads it."""
    team = await _ok(who.get(f"/orders/{order.id}/team"))
    return "Goldie" in [one["name"] for one in team["candidates"]], team["cannot_join"]


@SIDES
@pytest.mark.parametrize("ends", ["it is withdrawn", "she says no", "its time runs out", "its time has just passed"])
async def test_nor_if_they_were_invited_again_and_it_came_to_nothing(side, ends, goldie, person, team_of, invite, as_user, db_session):  # noqa: F811
    boris, mia = await person("Boris"), await person("Mia")
    order = await team_of(boris, mia)
    place = await db_session.scalar(select(OrderBooster).where(OrderBooster.order_id == order.id, OrderBooster.booster_id == mia.id))
    place.accepted_at = order.created_at
    await db_session.commit()
    assert await _is_offered(as_user(goldie), order) == (True, None)
    await _ok(as_user(goldie).post(f"/orders/{order.id}/team/{place.id}/remove"))
    assert await _is_offered(as_user(goldie), order) == (False, SOMEBODY_LEFT)
    await _ok(invite(side, order, mia, by=goldie))
    place = await db_session.scalar(select(OrderBooster).where(OrderBooster.order_id == order.id, OrderBooster.booster_id == mia.id))
    if ends == "its time runs out":
        await assembly_service.expire_invitation(db_session, place)
        await db_session.commit()
    elif ends == "its time has just passed":  # and it is not marked as over yet
        place.invitation_expires_at = _now() - timedelta(seconds=1)
        await db_session.commit()
    else:
        who, what = (goldie, "remove") if ends == "it is withdrawn" else (mia, "decline")
        await _ok(as_user(who).post(f"/orders/{order.id}/team/{place.id}/{what}"))

    refused = await invite(side, order, goldie, by=goldie)

    if side == "web":
        assert _refusal(refused) == (409, SOMEBODY_LEFT)
    else:
        assert [one["error"] for one in refused.json()["errors"]] == [SOMEBODY_LEFT]
    assert "Goldie" not in await _places(db_session, order)
    assert (await _is_offered(as_user(goldie), order), await _is_offered(as_user(boris), order)) == ((False, SOMEBODY_LEFT), (True, None))
    await _ok(invite(side, order, goldie, by=boris))


# --------------------------------------------------------------------------------- who lowered how many share its gold

FEWER = "{} lowered how many boosters share the gold of this order, so somebody else does it"


@pytest.fixture
def for_so_many(bought, customer_user, web, db_session):  # noqa: F811
    """An order that is paid and waits for five boosters, and how many it needs after each admin changed it."""
    async def make(*changes: tuple[User, int]) -> Order:
        order = await bought(customer_user, 1_000_000, status=OrderStatus.CONFIRMED, booster_id=None, started_at=None, required_boosters=5)
        for who, boosters in changes:
            await _ok(web(who, "PUT", f"/admin/orders/{order.id}/team", json={"required_boosters": boosters}))
        return await _again(db_session, order)
    return make


@pytest.mark.parametrize("way", ["assign", "the order", "discord"])
async def test_who_lowered_how_many_boosters_share_it_is_not_given_it(way, goldie, person, for_so_many, given, admin_user, owns_it, db_session):  # noqa: F811
    order, boris = await for_so_many((goldie, 1)), await person("Boris")

    assert _refusal(await given(way, goldie, order, goldie)) == (400, FEWER.format("You"))
    assert _refusal(await given(way, admin_user, order, goldie)) == (400, FEWER.format("Goldie"))

    assert (await _again(db_session, order)).booster_id is None
    await _ok(given(way, goldie, order, boris))
    owns_it()
    await _ok(given(way, goldie, await for_so_many((goldie, 1)), goldie))


@pytest.mark.parametrize("how", [
    lambda she, other: ((she, 1), (other, 2), (other, 1)), lambda she, other: ((other, 1),), lambda she, other: ((other, 2), (she, 3), (she, 1)),
    lambda she, other: ((she, 1), (she, 5)),
], ids=["another admin said it after her", "another admin did it", "she raised it before", "she put it back"])
async def test_it_is_of_who_says_how_many_they_are_now(how, goldie, for_so_many, as_user, admin_client, admin_user, db_session):  # noqa: F811
    """As with the price: what another admin said since then is looked at."""
    order = await for_so_many(*how(goldie, admin_user))
    lowered = order.required_boosters == 1 and how(goldie, admin_user)[-1][0] is goldie
    await _ok(admin_client.patch(f"/orders/{order.id}", json={"status": "rolling"}))

    answer = await as_user(goldie).post(f"/orders/{order.id}/roll", json={"role": "mdps"})

    assert answer.status_code == (403 if lowered else 200), answer.text


@SIDES
async def test_nor_rolls_for_it_and_her_page_says_it(side, goldie, person, for_so_many, paid_by, as_user, bot_client, admin_client, owns_it, db_session):  # noqa: F811
    hers, said, boris = await for_so_many((goldie, 2)), await paid_by(goldie), await person("Boris")
    for order in (hers, said):
        await _ok(admin_client.patch(f"/orders/{order.id}", json={"status": "rolling"}))

    async def rolls(who: User):
        if side == "web":
            return await as_user(who).post(f"/orders/{hers.id}/roll", json={"role": "mdps"})
        return await bot_client.post(f"/bot/orders/{hers.order_number}/roll", json={"discord_id": who.discord_id, "role": "mdps"})

    async def reads(who: User) -> dict[str, str | None]:
        return {row["id"]: row["cannot_roll"] for row in await _ok(as_user(who).get("/orders/rolling/active"))}

    assert await reads(goldie) == {str(hers.id): FEWER.format("You"), str(said.id): YOU_SAID_SO}
    assert set((await reads(boris)).values()) == {None}
    assert _refusal(await rolls(goldie)) == (403, FEWER.format("You"))
    assert await db_session.scalar(select(func.count(OrderRoll.id)).where(OrderRoll.order_id == hers.id)) == 0
    await _ok(rolls(boris))
    owns_it()
    await _ok(rolls(goldie))


async def test_the_list_asks_once_who_lowered_it(goldie, for_so_many, as_user, admin_client, db_engine):  # noqa: F811
    orders = [await for_so_many((goldie, 2)) for _ in range(4)]
    for order in orders:
        await _ok(admin_client.patch(f"/orders/{order.id}", json={"status": "rolling"}))
    asked = []

    def record(connection, cursor, statement, *rest):
        if "audit_logs" in statement:
            asked.append(statement)

    event.listen(db_engine.sync_engine, "before_cursor_execute", record)
    try:
        rows = await _ok(as_user(goldie).get("/orders/rolling/active"))
    finally:
        event.remove(db_engine.sync_engine, "before_cursor_execute", record)

    assert {row["cannot_roll"] for row in rows} == {FEWER.format("You")} and len(rows) == 4
    assert len(asked) <= 2  # who changed something of them, and what it was


@SIDES
async def test_nor_takes_a_place_in_a_team_that_started_with_fewer(side, goldie, person, team_of, invite, leader_named, admin_user, as_user, db_session):  # noqa: F811
    """She let it start with the three that it had. One of them leaves, and she does not take their place."""
    boris, mia, leo = await person("Boris"), await person("Mia"), await person("Leo")
    order = await team_of(boris, mia, leo)
    await _ok(as_user(goldie).post(f"/admin/orders/{order.id}/assembly/partial-approve"))
    assert (await _again(db_session, order)).required_boosters == 3
    place = await db_session.scalar(select(OrderBooster).where(OrderBooster.order_id == order.id, OrderBooster.booster_id == mia.id))
    await _ok(as_user(boris).post(f"/orders/{order.id}/team/{place.id}/remove"))

    refused = await invite(side, order, goldie, role="mdps", by=boris)

    if side == "web":
        assert _refusal(refused) == (409, FEWER.format("Goldie"))
        assert await _is_offered(as_user(boris), order) == (False, None)
        assert await _is_offered(as_user(goldie), order) == (False, FEWER.format("You"))
    else:
        assert refused.json() == {"invited": [], "errors": [{"discord_id": goldie.discord_id, "error": FEWER.format("Goldie")}]}
    assert _refusal(await leader_named(side, admin_user, order, goldie)) == (409, FEWER.format("Goldie"))
    assert "Goldie" not in await _places(db_session, order)
    await _ok(invite(side, order, mia, role="mdps", by=boris))
