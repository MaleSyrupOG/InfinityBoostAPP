"""A team that can recover: somebody else leads it, somebody is replaced, it has more time or starts with fewer.

Covers:
- An admin changes the leader, on the web and in Discord, before and after the start
- An admin replaces a member of a team that plays: who leaves is not paid, and the shares are locked again
- An order that goes back to Confirmed or Pending has a team that can start again
- The hour to build a team: who is told, once on each side, and what an admin can do then
- A cancelled order closes its team, whoever cancels it
- The customer is told that their team starts, and that the order ended, with whatever button
- The leader is told of every answer and departure
- Whoever cannot boost any more stops the start of the team
- Who moves the stages, and who reads and adds to the progress of an order
"""

from __future__ import annotations

import asyncio
import re
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.ext.asyncio import async_object_session

from app import main
from app.config import get_settings
from app.database import get_db
from app.models.audit import AuditLog
from app.models.customer import OrderProgress
from app.models.notification import Notification
from app.models.order import (
    AssemblyStatus, BoosterRole, BoostStep, Order, OrderBooster, OrderBoosterStatus, OrderStatus,
    OrderTransitionHistory,
)
from app.models.transaction import Transaction, TransactionType
from app.models.user import User, UserRole
from app.routers import bot
from app.routers.admin import orders as admin_orders
from app.services import team_sync
from app.services.auth import NOT_A_BOOSTER
from tests.conftest import make_token
from tests.test_disputes import VALID_PNG
from tests.test_payment_deadline import MIGRATIONS
from tests.test_roll_expiry import _new_order, _now, _slots
from tests.test_team_invitations import (  # noqa: F401  most of them are fixtures
    FIVE, SIDES, _bell, _messages, _ok, _place, _pushed, _refusal, as_user, build, discord, fresh_places, invite,
    invited, pages, person, pushes,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")

THREE = {"tank": 1, "healer": 1, "mdps": 1}
OUT = "Out of the Team"
ACTIVE, ACCEPTED, REASSIGNED = OrderBoosterStatus.ACTIVE, OrderBoosterStatus.ACCEPTED, OrderBoosterStatus.REASSIGNED


@pytest.fixture
def team(build, invited, bot_client, as_user, booster_user, person):  # noqa: F811
    """A team of three with its leader as Tank. It plays, or it is as it was when the last one accepted."""
    async def make(playing: bool = True, roles: dict | None = THREE, mates=("healer", "mdps"), boosters: int = 3, **values):
        order = await build(boosters=boosters, roles=roles, **values)
        members = []
        for role in mates:
            mate = await person(f"Mate-{role}")
            await _ok(bot_client.post(f"/bot/assembly/accept/{(await invited(order, mate, role)).id}"))
            members.append(mate)
        if playing:
            await _ok(as_user(booster_user).post(f"/orders/{order.id}/team/start"))
        return order, *members
    return make


@pytest.fixture
def lead(as_user, bot_client, admin_user):  # noqa: F811
    """An admin, or whoever `by` is, gives the team to somebody on one of the two sides. Returns the answer."""
    async def send(side: str, order: Order, to: User, role: str | None = None, by: User = admin_user):
        if side == "web":
            return await as_user(by).post(f"/orders/{order.id}/team/leader", json={"booster_id": str(to.id), "role": role})
        return await bot_client.post(f"/bot/orders/{order.order_number}/leader", json={
            "booster_discord_id": to.discord_id, "role": role, "changed_by_discord_id": by.discord_id,
        })
    return send


@pytest.fixture
def take_out(as_user, bot_client, admin_user, db_session):  # noqa: F811
    async def send(side: str, order: Order, who: User, by: User = admin_user):
        if side == "web":
            slot = await _place(db_session, order, who)
            return await as_user(by).post(f"/orders/{order.id}/team/{slot.id}/remove")
        return await bot_client.post(f"/bot/orders/{order.order_number}/remove", json={
            "booster_discord_id": who.discord_id, "removed_by_discord_id": by.discord_id,
        })
    return send


async def _places_of(db_session, order: Order) -> dict:
    return {slot.booster_id: slot for slot in await _slots(db_session, order)}


async def _state(db_session, order: Order) -> tuple:
    await db_session.refresh(order)
    places = sorted((str(s.booster_id), s.role, s.status, s.payout_amount) for s in await _slots(db_session, order))
    return order.status, order.assembly_status, order.booster_id, order.required_boosters, order.current_step, places


async def _paid_queue(admin_client, order: Order) -> dict[str, int]:
    """Who has to be paid for this order in Booster Payouts, and how much."""
    queue = (await _ok(admin_client.get("/booster-payments/queue")))["queue"]
    return {
        row["booster_id"]: unpaid["payout_amount"]
        for row in queue for unpaid in row["unpaid_orders"] if unpaid["order_ids"] == [str(order.id)]
    }


async def _pay_everybody(admin_client, as_user, db_session, order: Order, people: list[User]) -> list[int]:  # noqa: F811
    """The admin pays what Booster Payouts asks for, and everybody confirms it. Returns the gold of each payment."""
    due = await _paid_queue(admin_client, order)
    batch = await _ok(admin_client.post("/booster-payments/initiate-bulk", json={"items": [
        {"booster_id": booster_id, "amount": amount, "order_ids": [str(order.id)]} for booster_id, amount in due.items()
    ]}))
    by_id = {str(user.id): user for user in people}
    for record in batch["results"]:
        await _ok(admin_client.post(f"/booster-payments/{record['payment_id']}/mark-sent"))
        await _ok(as_user(by_id[record["booster_id"]]).post(
            "/booster-payments/confirm", json={"payment_code": record["payment_code"]},
        ))
    return list(await db_session.scalars(select(Transaction.gold_amount).where(
        Transaction.order_id == order.id, Transaction.type == TransactionType.PAYOUT,
    )))


def _for_the_boosters(order: Order) -> int:
    return order.booster_pay_base * get_settings().booster_earnings_rate_bp // 10000


# ------------------------------------------------------------------- another leader


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("playing", [False, True], ids=["before the start", "after the start"])
@pytest.mark.parametrize("who, plays, status, free", [
    ("a member", "healer", "assembling", {"tank": 1}),  # they keep their role, and the one of the old leader is free
    ("somebody else", "tank", "ready", {}),  # they take the place that the old leader leaves
])
async def test_an_admin_gives_the_team_to_another_leader(
    who, plays, status, free, playing, side, team, lead, db_session, admin_user, booster_user, bot_client, person,  # noqa: F811
):
    order, healer, mdps = await team(playing)
    new = healer if who == "a member" else await person("Newcomer")

    await _ok(lead(side, order, new))

    await db_session.refresh(order)
    places = await _places_of(db_session, order)
    assert (order.booster_id, order.status, order.current_step) == (new.id, OrderStatus.CONFIRMED, None)
    assert (places[new.id].role, places[new.id].status, places[new.id].plays) == (BoosterRole.LEAD, ACTIVE, plays)
    assert places[booster_user.id].status == REASSIGNED
    assert places[mdps.id].status == ACCEPTED  # nobody else loses their place
    assert {place.payout_amount for place in places.values()} == {None}
    group = await _ok(bot_client.get(f"/bot/orders/{order.order_number}/group"))
    assert (group["assembly_status"], group["free_roles"]) == (status, free)
    if status == "assembling":  # and they have a whole hour to complete it
        assert timedelta(minutes=59) < order.assembly_timeout_at - _now() <= timedelta(minutes=60)
    log = await db_session.scalar(select(AuditLog).where(
        AuditLog.resource_id == str(order.id), AuditLog.action == "order_reassigned",
    ))
    assert log.user_id == admin_user.id
    assert (log.details["old_leader"], log.details["new_leader"]) == ("TestBooster", new.discord_username)


@pytest.mark.parametrize("side", SIDES)
async def test_whoever_was_invited_leads_with_that_role(side, build, invited, lead, db_session, person):  # noqa: F811
    order, guest = await build(roles=THREE, boosters=3), await person("Guest")
    slot = await invited(order, guest, "healer")

    await _ok(lead(side, order, guest))

    place = await _place(db_session, order, guest)
    assert (place.id, place.role, place.status, place.plays) == (slot.id, BoosterRole.LEAD, ACTIVE, "healer")


@pytest.mark.parametrize("side", SIDES)
async def test_a_new_leader_plays_a_role_that_is_free(side, team, lead, db_session, person):  # noqa: F811
    order, *_ = await team(playing=True)
    before, new = await _state(db_session, order), await person("Newcomer")

    refused = await lead(side, order, new, "healer")

    assert _refusal(refused) == (409, "No place is left for a Healer. Free roles: Tank")
    assert await _state(db_session, order) == before
    await _ok(lead(side, order, new, "tank"))


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("who, reason", [
    ("the leader", "They already lead this team"),
    ("the customer", "The customer cannot boost their own order"),
    ("the advertiser", "The advertiser of this order cannot boost it"),
    ("suspended", "This booster is unavailable"),
    ("not a booster", NOT_A_BOOSTER),
])
async def test_who_cannot_lead_a_team(
    who, reason, side, team, lead, db_session, booster_user, customer_user, advertiser_user, person,  # noqa: F811
):
    order, *_ = await team(advertiser_id=advertiser_user.id)
    for user in (customer_user, advertiser_user):
        account = await db_session.get(User, user.id)
        account.roles = [*account.roles, "booster"]
    await db_session.commit()
    new = {"the leader": booster_user, "the customer": customer_user, "the advertiser": advertiser_user}.get(who) or await (
        person("Banned", is_banned=True) if who == "suspended" else person("Buyer", "customer", role=UserRole.CUSTOMER)
    )
    before = await _state(db_session, order)

    assert _refusal(await lead(side, order, new)) == (409, reason)

    assert await _state(db_session, order) == before


NO_ADMIN = (
    "Only an admin with permission to manage orders can do this. The role is given in the Discord server, and the permission in "
    "Users, on the website"
)


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("who, reason", [
    ("the leader", NO_ADMIN), ("a member", NO_ADMIN),
    ("an admin without that permission", "Your admin account has no permission to manage orders. The owner of the website can give it to you in Users"),
])
async def test_only_an_admin_of_the_orders_changes_the_leader(
    who, reason, side, team, lead, db_session, booster_user, person,  # noqa: F811
):
    order, healer, _ = await team(playing=False)
    by = {"the leader": booster_user, "a member": healer}.get(who) \
        or await person("Admin", "admin", "booster", admin_permissions=["MANAGE_CATALOG"])
    before = await _state(db_session, order)

    assert _refusal(await lead(side, order, healer, by=by)) == (403, reason)

    assert await _state(db_session, order) == before


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("status", [OrderStatus.PENDING, OrderStatus.COMPLETED, OrderStatus.CANCELLED])
async def test_a_closed_order_keeps_its_leader(status, side, team, lead, db_session, person):  # noqa: F811
    order, *_ = await team()
    order.status = status
    await db_session.commit()

    assert _refusal(await lead(side, order, await person("New"))) == (409, "This team is closed")


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("what", ["another leader", "taken out"])
@pytest.mark.parametrize("status", [OrderStatus.CONFIRMED, OrderStatus.IN_PROGRESS])
async def test_an_order_for_one_booster_has_no_team_to_change(
    status, what, side, build, lead, take_out, discord, db_session, booster_user, person,  # noqa: F811
):
    """Its booster is changed in another way, which looks at what was paid."""
    order = await build(boosters=1)
    order.status = status
    (await _place(db_session, order, booster_user)).status = ACTIVE
    await db_session.commit()
    before, new = await _state(db_session, order), await person("Newcomer")
    discord.clear()

    refused = await (lead(side, order, new) if what == "another leader" else take_out(side, order, booster_user))

    assert _refusal(refused) == (404, "Team order not found")
    assert await _state(db_session, order) == before
    assert discord == [] and await _bell(db_session, new) == []


async def test_a_leader_is_not_told_that_their_own_invitation_ended(
    build, invited, lead, bot_client, db_session, person,  # noqa: F811
):
    """Discord had not said it yet when an admin gave them the team."""
    order, guest = await build(roles=THREE, boosters=3), await person("Guest")
    slot = await invited(order, guest)
    slot.invitation_expires_at = _now() - timedelta(minutes=1)
    await db_session.commit()
    await main.expire_assignments(db_session)

    async def untold():
        group = await _ok(bot_client.get(f"/bot/orders/{order.order_number}/group"))
        return {place["discord_username"] for place in group["boosters"] if place["expiry_untold"]}

    assert await untold() == {"Guest"}
    await _ok(lead("web", order, guest))

    assert await untold() == set()


@pytest.mark.parametrize("left, expected", [(300, 300), (20, 60), (-5, 60)], ids=["more than an hour", "less", "over"])
async def test_another_leader_does_not_lose_the_time_that_an_admin_gave(
    left, expected, build, lead, db_session, person,  # noqa: F811
):
    order = await build(boosters=3)
    await _late(db_session, order, minutes=-left)
    order.timeout_notified_at = order.timeout_told_at = _now()
    await db_session.commit()

    await _ok(lead("web", order, await person("Newcomer")))

    await db_session.refresh(order)
    assert abs(order.assembly_timeout_at - _now() - timedelta(minutes=expected)) < timedelta(seconds=30)
    assert order.timeout_notified_at is None and order.timeout_told_at is None


async def test_a_change_that_is_saved_answers_even_if_the_order_went_on(
    build, lead, admin_client, bot_client, db_session, monkeypatch, person,  # noqa: F811
):
    """Somebody cancels it while the change is told."""
    async def cancelled_meanwhile(db, order, *args, **kwargs):
        order.status, order.assembly_status, order.assembly_timeout_at = OrderStatus.CANCELLED, None, None
        await db.commit()

    monkeypatch.setattr(admin_orders, "announce_team", cancelled_meanwhile)
    monkeypatch.setattr(bot, "announce_team", cancelled_meanwhile)
    late, handed = await build(boosters=3), await build(boosters=3)

    given = await _ok(admin_client.post(f"/admin/orders/{late.id}/assembly/extend-timeout", json={"minutes": 30}))
    assert given["new_timeout_at"]
    assert (await _ok(lead("discord", handed, await person("Newcomer"))))["order_booster_id"]


@pytest.mark.parametrize("side", SIDES)
async def test_a_leader_paid_by_hand_is_not_changed(side, build, lead, db_session, person):  # noqa: F811
    """As with a solo order. Only an old one, without places, takes such a payment before its end."""
    order, new = await build(boosters=3), await person("Newcomer")
    await db_session.execute(delete(OrderBooster).where(OrderBooster.order_id == order.id))
    db_session.add(Transaction(
        order_id=order.id, type=TransactionType.PAYOUT, gold_amount=1000, character_received="Ana", realm_received="Illidan",
    ))
    await db_session.commit()

    assert _refusal(await lead(side, order, new)) == (
        409, "This order already has a payout recorded. Its booster cannot change.",
    )

    assert await _slots(db_session, order) == []


@pytest.mark.parametrize("side", SIDES)
async def test_everybody_is_told_who_leads_the_team_now(
    side, team, lead, pages, pushes, discord, db_session, booster_user, customer_user, admin_user, person,  # noqa: F811
):
    order, healer, mdps = await team(playing=True)
    new, number = await person("Newcomer"), order.order_number
    page = await pages(new)
    discord.clear()
    pushes.clear()

    await _ok(lead(side, order, new))

    chosen = f"An admin chose you to lead the team of order {number}. It is complete: start it in My Orders."
    assert _messages(page, "team_lead") == [{
        "order_id": str(order.id), "order_number": number, "required_boosters": 3, "missing": 0,
    }]
    assert await _bell(db_session, new) == [("You Lead a Team", chosen)]
    out = (OUT, f"You are out of the team of order {number}, so you are not paid for it.")
    assert out in await _bell(db_session, booster_user)
    for mate in (healer, mdps):
        assert ("Team Update", f"Newcomer leads the team of order {number} now.") in await _bell(db_session, mate)
    assert ("Booster Assigned", f"A booster (Newcomer) has been assigned to your order {number}!") \
        in await _bell(db_session, customer_user)
    await _pushed()
    assert (new.id, "You Lead a Team", chosen, "/booster/orders") in pushes
    # The ticket changes hands. In Discord the bot asked for it, and does it without a notice.
    place = await _place(db_session, order, new)
    assert discord == ([] if side == "discord" else [{
        "order_number": number, "action": "lead", "discord_id": new.discord_id, "member_id": str(place.id),
        "by": admin_user.discord_id,
    }])


# ------------------------------------------------------------------- somebody is replaced after the start


@pytest.mark.parametrize("side", SIDES)
async def test_an_admin_takes_somebody_out_of_a_team_that_plays(
    side, team, take_out, db_session, admin_client, admin_user, booster_user, bot_client,  # noqa: F811
):
    order, healer, mdps = await team()

    await _ok(take_out(side, order, healer))

    await db_session.refresh(order)
    places = await _places_of(db_session, order)
    assert places[healer.id].status == REASSIGNED
    assert (places[booster_user.id].status, places[mdps.id].status) == (ACTIVE, ACCEPTED)
    assert {place.payout_amount for place in places.values()} == {None}
    assert (order.status, order.assembly_status, order.current_step, order.started_at) == (
        OrderStatus.CONFIRMED, AssemblyStatus.ASSEMBLING, None, None,
    )
    assert timedelta(minutes=59) < order.assembly_timeout_at - _now() <= timedelta(minutes=60)
    assert (await _ok(bot_client.get(f"/bot/orders/{order.order_number}/group")))["free_roles"] == {"healer": 1}
    history = await _ok(admin_client.get(f"/orders/{order.id}/history"))
    assert (history[-1]["to_value"], history[-1]["reason"]) == (
        "confirmed", f"{healer.discord_username} was taken out of the team",
    )
    log = await db_session.scalar(select(AuditLog).where(
        AuditLog.resource_id == str(order.id), AuditLog.action == "order_team_changed",
    ))
    assert (log.user_id, log.details["taken_out"]) == (admin_user.id, healer.discord_username)


@pytest.mark.parametrize("side", SIDES)
async def test_nobody_else_changes_a_team_that_plays(
    side, team, take_out, as_user, bot_client, db_session, booster_user,  # noqa: F811
):
    order, healer, mdps = await team()
    before = await _state(db_session, order)
    slot = await _place(db_session, order, healer)

    for by in (booster_user, mdps):
        assert _refusal(await take_out(side, order, healer, by=by)) == (403, {
            booster_user: "Once the order has started, only an admin can take somebody out",
            mdps: "Only the team leader or an admin can do this",
        }[by])
    leaves = await (as_user(healer).post(f"/orders/{order.id}/team/{slot.id}/leave") if side == "web"
                    else bot_client.post(f"/bot/assembly/leave/{slot.id}"))

    assert leaves.status_code in (400, 409)
    assert await _state(db_session, order) == before


@pytest.mark.parametrize("side", SIDES)
async def test_the_leader_is_changed_and_not_taken_out(side, team, take_out, db_session, booster_user):  # noqa: F811
    order, *_ = await team()
    before = await _state(db_session, order)

    assert _refusal(await take_out(side, order, booster_user)) == (
        409, "The leader cannot be taken out: an admin has to choose another leader",
    )

    assert await _state(db_session, order) == before


@pytest.mark.parametrize("change", ["a member", "the leader"])
@pytest.mark.parametrize("side", SIDES)
async def test_whoever_is_replaced_is_not_paid_and_the_rest_is(
    side, change, team, take_out, lead, invited, bot_client, admin_client, as_user, db_session, booster_user, person,  # noqa: F811
):
    """The whole way with real payments: what is paid is the share of the order, once for each place."""
    order, healer, mdps = await team(total_gold=100_001)
    share = _for_the_boosters(order) // 3
    assert {p.payout_amount for p in await _slots(db_session, order)} == {share}
    new = await person("Newcomer")
    if change == "a member":
        gone, leader, others = healer, booster_user, [mdps]
        await _ok(take_out(side, order, gone))
        await _ok(bot_client.post(f"/bot/assembly/accept/{(await invited(order, new, 'healer')).id}"))
        others.append(new)
    else:
        gone, leader, others = booster_user, new, [healer, mdps]
        await _ok(lead(side, order, new))
    # Nobody can end it before it starts again.
    assert (await admin_client.post(f"/orders/{order.id}/complete")).status_code == 400

    await _ok(as_user(leader).post(f"/orders/{order.id}/team/start"))
    await db_session.refresh(order)
    assert (order.status, order.current_step) == (OrderStatus.IN_PROGRESS, BoostStep.WAITING)
    done_before = {user.id: user.total_completed for user in (gone, leader, *others)}
    await _ok(admin_client.post(f"/orders/{order.id}/complete"))

    assert await _paid_queue(admin_client, order) == {str(user.id): share for user in (leader, *others)}
    paid = await _pay_everybody(admin_client, as_user, db_session, order, [leader, *others])
    assert paid == [share] * 3 and sum(paid) <= _for_the_boosters(order)
    assert await _paid_queue(admin_client, order) == {}
    for user in (gone, leader, *others):
        account = await db_session.get(User, user.id, populate_existing=True)
        assert account.total_completed - done_before[user.id] == (0 if user is gone else 1)
    assert (await _ok(as_user(gone).get("/orders/my-earnings")))["pending_earnings"] == 0
    mine = await _ok(as_user(gone).get("/orders/", params={"booster_orders": "true"}))
    assert str(order.id) not in [each["id"] for each in mine["orders"]]


@pytest.mark.parametrize("side", SIDES)
async def test_whoever_is_taken_out_and_the_leader_are_told(
    side, team, take_out, pages, discord, db_session, admin_user, booster_user,  # noqa: F811
):
    order, healer, _ = await team()
    number, page = order.order_number, await pages(healer)
    slot = await _place(db_session, order, healer)
    discord.clear()

    await _ok(take_out(side, order, healer))

    message = f"You are out of the team of order {number}, so you are not paid for it."
    assert (OUT, message) in await _bell(db_session, healer)
    notice, = _messages(page, "notification")
    assert (notice["title"], notice["message"], notice["order_id"]) == (OUT, message, str(order.id))
    assert ("Team Update", (
        f"An admin took {healer.discord_username} out of the team of order {number}. 2 of 3 boosters are in the team."
    )) in await _bell(db_session, booster_user)
    assert discord == ([] if side == "discord" else [{
        "order_number": number, "action": "remove", "discord_id": healer.discord_id, "member_id": str(slot.id),
        "by": admin_user.discord_id,
    }])


# ------------------------------------------------------------------- the status is changed by hand


async def _override(admin_client, order: Order, status: str):
    return await _ok(admin_client.post(
        f"/admin/orders/{order.id}/override-status", json={"status": status, "reason": "Somebody is missing"},
    ))


async def test_a_started_order_sent_back_to_confirmed_can_start_again(
    team, admin_client, as_user, db_session, discord, booster_user,  # noqa: F811
):
    order, healer, mdps = await team()
    share = (await _place(db_session, order, healer)).payout_amount
    discord.clear()

    await _override(admin_client, order, "confirmed")

    assert await _state(db_session, order) == (
        OrderStatus.CONFIRMED, AssemblyStatus.READY, booster_user.id, 3, None, sorted([
            (str(booster_user.id), BoosterRole.LEAD, ACTIVE, None), (str(healer.id), BoosterRole.HEALER, ACCEPTED, None),
            (str(mdps.id), BoosterRole.MDPS, ACCEPTED, None),
        ]),
    )
    assert discord == [{"order_number": order.order_number, "action": "back"}]
    assert ("Team Complete", (
        f"Order {order.order_number} is back to building its team. The team is complete: start it in My Orders."
    )) in await _bell(db_session, booster_user)
    await _ok(as_user(booster_user).post(f"/orders/{order.id}/team/start"))
    assert {place.payout_amount for place in await _slots(db_session, order)} == {share}


async def test_a_team_waits_while_its_order_is_pending_and_goes_on_after(
    build, invited, admin_client, as_user, bot_client, db_session, discord, booster_user, person,  # noqa: F811
):
    """Nobody can build it meanwhile, so its time does not run and nobody is left with an invitation."""
    order, mate, guest = await build(roles=THREE, boosters=3), await person("Mate"), await person("Guest")
    await _ok(bot_client.post(f"/bot/assembly/accept/{(await invited(order, mate)).id}"))
    await invited(order, guest, "mdps")
    discord.clear()

    await _override(admin_client, order, "pending")

    await db_session.refresh(order)
    places = await _places_of(db_session, order)
    assert (places[mate.id].status, places[guest.id].status) == (ACCEPTED, REASSIGNED)
    assert order.assembly_timeout_at is None and order.booster_id == booster_user.id
    assert discord == [{"order_number": order.order_number, "action": "back"}]
    await main.expire_assignments(db_session)
    await team_sync.tell_late_teams(db_session)
    assert "Team Not Complete" not in [title for title, _ in await _bell(db_session, booster_user)]

    await _override(admin_client, order, "confirmed")

    await db_session.refresh(order)
    assert order.assembly_status == AssemblyStatus.ASSEMBLING
    assert timedelta(minutes=59) < order.assembly_timeout_at - _now() <= timedelta(minutes=60)
    slot = await invited(order, guest, "mdps")
    await _ok(bot_client.post(f"/bot/assembly/accept/{slot.id}"))
    await _ok(as_user(booster_user).post(f"/orders/{order.id}/team/start"))


WAITS = "Order {} waits for its payment. Its team goes on when it is paid."


def _money(order: Order, **values) -> dict:
    return {
        "type": "payment", "gold_amount": order.total_gold, "character_received": "Bank", "realm_received": "Illidan", "without_code": True,
        "arrived_before": 0, **values,
    }


PAID = {
    "Confirm Payment": lambda order, admin, bot, by: admin.post(f"/admin/orders/{order.id}/confirm-payment", json={"without_code": True, "left": order.total_gold}),
    "Record Payment": lambda order, admin, bot, by: admin.post("/transactions", json=_money(order, order_id=str(order.id))),
    "Discord": lambda order, admin, bot, by: bot.post("/bot/transactions", json=_money(
        order, order_number=order.order_number, confirmed_by_discord_id=by.discord_id,
    )),
    "the status": lambda order, admin, bot, by: admin.patch(f"/orders/{order.id}", json={"status": "confirmed"}),
    "the status in Discord": lambda order, admin, bot, by: bot.patch(
        f"/bot/orders/{order.order_number}", json={"status": "confirmed"},
    ),
}


@pytest.mark.parametrize("paid", PAID)
async def test_a_team_hears_that_its_order_waits_for_a_payment_and_that_it_came(
    paid, build, invited, admin_client, bot_client, db_session, discord, admin_user, booster_user, person,  # noqa: F811
):
    order, mate, guest = await build(roles=THREE, boosters=3), await person("Mate"), await person("Guest")
    order.gold_paid = 0
    await _ok(bot_client.post(f"/bot/assembly/accept/{(await invited(order, mate)).id}"))
    await invited(order, guest, "mdps")
    number = order.order_number

    await _override(admin_client, order, "pending")

    for member in (booster_user, mate):
        assert (await _bell(db_session, member)).count(("Team Update", WAITS.format(number))) == 1
    assert WAITS.format(number) not in [message for _, message in await _bell(db_session, guest)]
    order.payment_submitted_at = _now()  # the customer sends it, and marks it
    await db_session.commit()
    discord.clear()

    await _ok(PAID[paid](order, admin_client, bot_client, admin_user))

    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED and order.assembly_timeout_at
    # Their hour runs from now on.
    assert (await _bell(db_session, booster_user)).count((
        "Team Update", f"Order {number} is back to building its team. 2 of 3 boosters are in the team.",
    )) == 1
    assert discord == [{"order_number": number, "action": "back"}]


@pytest.mark.parametrize("paid", PAID)
async def test_the_first_payment_of_an_order_says_nothing_of_a_team(
    paid, admin_client, bot_client, db_session, discord, admin_user, customer_user, test_service,  # noqa: F811
):
    """Nobody leads it yet: its roll comes next."""
    order = _new_order(customer_user.id, test_service.id, ends_in_seconds=None, required_boosters=3)
    order.status, order.payment_submitted_at = OrderStatus.PENDING, _now()
    db_session.add(order)
    await db_session.commit()

    await _ok(PAID[paid](order, admin_client, bot_client, admin_user))

    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED and discord == []


# ------------------------------------------------------------------- the hour to build the team


LATE = "Team Not Complete"


async def _late(db_session, order: Order, minutes: int = 1) -> None:
    order.assembly_timeout_at = _now() - timedelta(minutes=minutes)
    await db_session.commit()


@pytest.mark.parametrize("mates, choices", [
    ((), "give it more time or change the leader"),
    (("healer",), "give it more time, change the leader or let it start with fewer"),
])
async def test_the_leader_and_the_admins_are_told_once_that_the_time_ran_out(
    mates, choices, team, pages, pushes, db_session, booster_user, admin_user, person,  # noqa: F811
):
    order, *members = await team(playing=False, mates=mates)
    other_admin = await person("Seller", "admin", role=UserRole.ADMIN, admin_permissions=["MANAGE_CATALOG"])
    page = await pages(booster_user)
    await _late(db_session, order)
    pushes.clear()

    for _ in range(3):
        await team_sync.tell_late_teams(db_session)

    message = (
        f"The time to build the team of order {order.order_number} ran out with {1 + len(mates)} of 3 boosters. "
        f"An admin can {choices}."
    )
    for user in (booster_user, admin_user):
        assert [entry for entry in await _bell(db_session, user) if entry[0] == LATE] == [(LATE, message)]
    for user in (other_admin, *members):  # they can do nothing about it
        assert LATE not in [title for title, _ in await _bell(db_session, user)]
    assert [notice["title"] for notice in _messages(page, "notification")] == [LATE]
    await _pushed()
    assert sorted((user_id, url) for user_id, title, _, url in pushes if title == LATE) == sorted([
        (booster_user.id, "/booster/orders"), (admin_user.id, f"/admin/orders/{order.id}"),
    ])


async def test_nobody_is_told_of_a_team_that_does_not_need_it(
    team, build, admin_client, bot_client, db_session, booster_user,  # noqa: F811
):
    in_time, (complete, *_), closed = await build(boosters=3), await team(playing=False), await build(boosters=3)
    for order in (complete, closed):
        await _late(db_session, order)
    closed.status = OrderStatus.CANCELLED  # as the ones that were cancelled before their team was closed
    await db_session.commit()

    await team_sync.tell_late_teams(db_session)
    listed = (await _ok(bot_client.get("/bot/assembly/timed-out")))["timed_out"]

    assert LATE not in [title for title, _ in await _bell(db_session, booster_user)]
    assert not {in_time.order_number, complete.order_number, closed.order_number} & {o["order_number"] for o in listed}


async def test_the_background_pass_tells_them(build, db_session, session_factory, booster_user, monkeypatch):  # noqa: F811
    """The same pass that ends the invitations: with or without the bot."""
    order = await build(boosters=3)
    await _late(db_session, order)

    await main.run_team_times(db_session)

    assert LATE in [title for title, _ in await _bell(db_session, booster_user)]


async def test_discord_is_told_apart_from_the_web(build, bot_client, db_session, booster_user):  # noqa: F811
    """If the bot is off, the web does not hide it from Discord."""
    order = await build(boosters=3)
    await _late(db_session, order)
    await team_sync.tell_late_teams(db_session)

    async def waiting():
        listed = (await _ok(bot_client.get("/bot/assembly/timed-out")))["timed_out"]
        return [item for item in listed if item["order_number"] == order.order_number]

    item, = await waiting()
    assert item["leader_discord_id"] == booster_user.discord_id and item["filled_slots"] == 1
    await _ok(bot_client.post(f"/bot/assembly/timeout-notify/{order.id}"))
    assert await waiting() == []


async def test_time_given_while_discord_tells_it_is_told_when_it_ends(build, admin_client, bot_client, db_session):  # noqa: F811
    """The bot has read the list, and says that it told about a time that is not the one of the order any more."""
    order = await build(boosters=3)
    await _late(db_session, order)

    async def waits():
        listed = (await _ok(bot_client.get("/bot/assembly/timed-out")))["timed_out"]
        return order.order_number in [item["order_number"] for item in listed]

    assert await waits()
    await _ok(admin_client.post(f"/admin/orders/{order.id}/assembly/extend-timeout", json={"minutes": 30}))
    await _ok(bot_client.post(f"/bot/assembly/timeout-notify/{order.id}"))
    assert not await waits()

    await _late(db_session, order)

    assert await waits()


async def test_the_panel_and_discord_read_until_when(team, as_user, bot_client, db_session, booster_user):  # noqa: F811
    order, *_ = await team(playing=False, mates=("healer",))

    async def read() -> tuple:
        return (
            (await _ok(as_user(booster_user).get(f"/orders/{order.id}/team")))["deadline"],
            (await _ok(bot_client.get(f"/bot/orders/{order.order_number}/group")))["assembly_timeout_at"],
        )

    until = order.assembly_timeout_at.isoformat()
    assert await read() == (until, until)
    order.assembly_status = AssemblyStatus.READY  # nobody is missing: no time runs
    await db_session.commit()
    assert await read() == (None, None)


@pytest.mark.parametrize("left, expected", [(40, 70), (-5, 30)], ids=["with time left", "after the end"])
async def test_an_admin_gives_more_time(
    left, expected, build, admin_client, db_session, discord, booster_user,  # noqa: F811
):
    order = await build(boosters=3)
    await _late(db_session, order, minutes=-left)
    await team_sync.tell_late_teams(db_session)
    order.timeout_notified_at = _now()
    await db_session.commit()
    discord.clear()

    await _ok(admin_client.post(f"/admin/orders/{order.id}/assembly/extend-timeout", json={"minutes": 30}))

    await db_session.refresh(order)
    assert abs(order.assembly_timeout_at - _now() - timedelta(minutes=expected)) < timedelta(seconds=30)
    assert discord == [{"order_number": order.order_number, "action": "time"}]
    assert ("Team Update", (
        f"The team of order {order.order_number} has 30 more minutes. 1 of 3 boosters are in the team."
    )) in await _bell(db_session, booster_user)
    # When that time runs out too, everybody is told again.
    assert order.timeout_notified_at is None
    await _late(db_session, order)
    await team_sync.tell_late_teams(db_session)
    titles = [title for title, _ in await _bell(db_session, booster_user)]
    assert titles.count(LATE) == (2 if left < 0 else 1)


async def test_a_team_starts_with_fewer_and_shares_all_the_gold(
    team, invited, as_user, admin_client, bot_client, db_session, discord, booster_user, person,  # noqa: F811
):
    order, healer, mdps = await team(playing=False, roles=FIVE, boosters=5)
    guest = await person("Guest")
    await invited(order, guest, "rdps")
    discord.clear()

    await _ok(admin_client.post(f"/admin/orders/{order.id}/assembly/partial-approve"))

    await db_session.refresh(order)
    assert (order.required_boosters, order.assembly_status, order.role_template_override) == (
        3, AssemblyStatus.READY, THREE,
    )
    assert (await _place(db_session, order, guest)).status == REASSIGNED  # they refused nothing
    assert discord == [{"order_number": order.order_number, "action": "fewer"}]
    assert ("Team Complete", (
        f"The team of order {order.order_number} can start with 3 boosters, and the gold is split among them. "
        "The team is complete: start it in My Orders."
    )) in await _bell(db_session, booster_user)

    await _ok(as_user(booster_user).post(f"/orders/{order.id}/team/start"))
    await _ok(admin_client.post(f"/orders/{order.id}/complete"))
    paid = await _pay_everybody(admin_client, as_user, db_session, order, [booster_user, healer, mdps])
    assert paid == [_for_the_boosters(order) // 3] * 3 and sum(paid) <= _for_the_boosters(order)


async def test_a_team_whose_leader_has_no_role_starts_with_fewer_without_roles(
    team, admin_client, db_session,  # noqa: F811
):
    """A leader from before the roll asked for it. With roles that do not add up, nobody could be replaced."""
    order, *_ = await team(playing=False, roles=FIVE, boosters=5, leads_as=None)

    await _ok(admin_client.post(f"/admin/orders/{order.id}/assembly/partial-approve"))

    await db_session.refresh(order)
    assert (order.required_boosters, order.role_template_override) == (3, None)


async def test_one_booster_is_not_a_team(build, admin_client, db_session):  # noqa: F811
    order = await build(boosters=3)
    before = await _state(db_session, order)

    refused = await admin_client.post(f"/admin/orders/{order.id}/assembly/partial-approve")

    assert _refusal(refused) == (409, "A team starts with two boosters or more")
    assert await _state(db_session, order) == before


@pytest.mark.parametrize("what", ["partial-approve", "extend-timeout"])
async def test_a_closed_order_takes_neither(what, build, admin_client, db_session):  # noqa: F811
    order = await build(boosters=3)
    order.status = OrderStatus.CANCELLED  # from before a cancellation closed the team
    await db_session.commit()

    refused = await admin_client.post(f"/admin/orders/{order.id}/assembly/{what}", json={"minutes": 30})

    assert _refusal(refused) == (400, "This team is not being built now")


async def test_a_complete_team_that_loses_somebody_has_another_hour(team, take_out, db_session):  # noqa: F811
    order, healer, _ = await team(playing=False)
    await _late(db_session, order)
    order.timeout_notified_at = order.timeout_told_at = _now()
    await db_session.commit()

    await _ok(take_out("web", order, healer))

    await db_session.refresh(order)
    assert timedelta(minutes=59) < order.assembly_timeout_at - _now() <= timedelta(minutes=60)
    assert order.timeout_notified_at is None and order.timeout_told_at is None


# ------------------------------------------------------------------- the order is cancelled


async def _cancel_with_the_override(order, admin_client, **_):
    await _override(admin_client, order, "cancelled")


async def _cancel_with_the_button(order, admin_client, **_):
    await _ok(admin_client.patch(f"/orders/{order.id}", json={"status": "cancelled"}))


async def _cancel_in_discord(order, bot_client, **_):
    await _ok(bot_client.patch(f"/bot/orders/{order.order_number}", json={"status": "cancelled"}))


async def _cancel_as_the_customer(order, admin_client, customer, **_):
    await _override(admin_client, order, "pending")
    await _ok(customer.post(f"/orders/{order.id}/cancel"))


async def _cancel_at_the_deadline(order, admin_client, db_session, **_):
    await _override(admin_client, order, "pending")
    order.payment_due_at, order.pay_to_character = _now() - timedelta(minutes=1), "Bankalt"
    await db_session.commit()
    await main.run_payment_deadlines(db_session)


@pytest.mark.parametrize("cancel", [
    _cancel_with_the_override, _cancel_with_the_button, _cancel_in_discord, _cancel_as_the_customer, _cancel_at_the_deadline,
])
async def test_a_cancelled_order_closes_its_team_whoever_cancels_it(
    cancel, build, invited, admin_client, bot_client, as_user, pages, discord, db_session, booster_user,  # noqa: F811
    customer_user, person,  # noqa: F811
):
    order, mate, guest = await build(roles=THREE, boosters=3), await person("Mate"), await person("Guest")
    order.gold_paid = 0
    await _ok(bot_client.post(f"/bot/assembly/accept/{(await invited(order, mate)).id}"))
    slot = await invited(order, guest, "mdps")
    page = await pages(guest)
    discord.clear()

    await cancel(order=order, admin_client=admin_client, bot_client=bot_client, db_session=db_session,
                 customer=as_user(customer_user))

    await db_session.refresh(order)
    assert (order.status, order.assembly_status, order.assembly_timeout_at) == (OrderStatus.CANCELLED, None, None)
    # Nobody waited for them any more: they refused nothing.
    assert (await _place(db_session, order, guest)).status == REASSIGNED
    assert str(slot.id) in [update.get("ended_invitation") for update in _messages(page, "team_update")]
    told = ("Order Cancelled", f"Order {order.order_number} was cancelled, and its team is closed.")
    for member in (booster_user, mate):
        assert (await _bell(db_session, member)).count(told) == 1
    assert told not in await _bell(db_session, guest)
    assert discord[-1] == {"order_number": order.order_number, "action": "cancel"}
    assert (await _ok(as_user(guest).get("/orders/my-performance")))["acceptance_rate"] is None


async def test_the_members_of_a_cancelled_team_that_played_are_told(team, admin_client, db_session):  # noqa: F811
    order, healer, mdps = await team()

    await _override(admin_client, order, "cancelled")

    for member in (healer, mdps):
        assert "Order Cancelled" in [title for title, _ in await _bell(db_session, member)]


# ------------------------------------------------------------------- the customer


@pytest.mark.parametrize("side", SIDES)
async def test_the_customer_is_told_that_the_team_starts(
    side, team, as_user, bot_client, pages, db_session, booster_user, customer_user,  # noqa: F811
):
    order, *_ = await team(playing=False)
    page = await pages(customer_user)

    await _ok(as_user(booster_user).post(f"/orders/{order.id}/team/start") if side == "web" else bot_client.post(
        f"/bot/orders/{order.order_number}/start", json={"lead_discord_id": booster_user.discord_id},
    ))

    told = ("Order In Progress", f"Your order {order.order_number} is now being worked on by your team!")
    assert (await _bell(db_session, customer_user)).count(told) == 1
    assert told[0] in [notice["title"] for notice in _messages(page, "notification")]


async def _its_booster_completes_it(order, _admin, bot):
    """/booster complete. Whoever does the order completes it at its last stage only."""
    db = async_object_session(order)
    await db.execute(update(Order).where(Order.id == order.id).values(current_step=BoostStep.WAITING_COMPLETION))
    await db.commit()
    booster = await db.get(User, order.booster_id)
    return await bot.post(f"/bot/orders/{order.order_number}/complete", json={"discord_id": booster.discord_id})


ENDS = {
    "Complete": lambda order, admin, bot: admin.post(f"/orders/{order.id}/complete"),
    "Override": lambda order, admin, bot: admin.post(
        f"/admin/orders/{order.id}/override-status", json={"status": "completed", "reason": "It is done"},
    ),
    "Review": lambda order, admin, bot: admin.post(
        f"/admin/orders/{order.id}/review-partial-completion", json={"decision": "complete", "reason": "It is done"},
    ),
    "the status": lambda order, admin, bot: admin.patch(f"/orders/{order.id}", json={"status": "completed"}),
    "/admin complete": lambda order, admin, bot: bot.patch(
        f"/bot/orders/{order.order_number}", json={"status": "completed"},
    ),
    "/booster complete": _its_booster_completes_it,
}


@pytest.mark.parametrize("end", ENDS)
@pytest.mark.parametrize("boosters", [1, 3], ids=["solo", "team"])
async def test_an_order_ends_the_same_with_every_button(
    end, boosters, team, admin_client, bot_client, db_session, discord, pages, customer_user, booster_user, test_service,  # noqa: F811
    monkeypatch,
):
    from app.services import notification_service

    asked = []

    async def send_order_complete_notification(**fields):
        asked.append((fields["order_number"], fields["discord_id"], fields["service_name"]))

    monkeypatch.setattr(notification_service, "send_order_complete_notification", send_order_complete_notification)
    if boosters == 1:
        order = _new_order(customer_user.id, test_service.id, ends_in_seconds=None)
        order.status, order.booster_id, order.current_step = OrderStatus.IN_PROGRESS, booster_user.id, BoostStep.PREPARING
        db_session.add(order)
        await db_session.flush()
        db_session.add(OrderBooster(order_id=order.id, booster_id=booster_user.id, role=BoosterRole.LEAD, status=ACTIVE))
        await db_session.commit()
    else:
        order, *_ = await team()
    page = await pages(booster_user)
    discord.clear()

    await _ok(ENDS[end](order, admin_client, bot_client))

    await db_session.refresh(order)
    assert (order.status, order.current_step) == (OrderStatus.COMPLETED, BoostStep.COMPLETED)
    number = order.order_number
    assert (await _bell(db_session, customer_user)).count(
        ("Order Completed", f"Your order {number} has been completed! Thank you for choosing us.")
    ) == 1
    # The message of Discord with the button to rate the order, which also closes the ticket for the customer.
    assert asked == [(number, customer_user.discord_id, "Mythic+ 10 Carry")]
    assert discord == ([] if boosters == 1 else [{"order_number": number, "action": "completed"}])
    assert bool(_messages(page, "team_update")) is (boosters > 1)


async def test_an_order_that_cannot_be_told_is_completed_all_the_same(
    team, admin_client, db_session, monkeypatch,  # noqa: F811
):
    from app.services import notification_service

    async def fail(**fields):
        raise RuntimeError("the bell is broken")

    order, *_ = await team()
    monkeypatch.setattr(notification_service, "create_notification", fail)

    assert (await _ok(admin_client.post(f"/orders/{order.id}/complete")))["status"] == "completed"

    assert {place.status for place in await _slots(db_session, order)} == {OrderBoosterStatus.COMPLETED}


# ------------------------------------------------------------------- the leader hears of every answer


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("what, title, message", [
    ("accept", "Team Update", "{name} accepted the invitation to order {number}. 2 of 3 boosters are in the team."),
    ("decline", "Team Update", "{name} declined the invitation to order {number}. 1 of 3 boosters are in the team."),
    ("leave", "Team Update", "{name} left the team of order {number}. 1 of 3 boosters are in the team."),
    ("expire", "Team Update", "{name} did not answer the invitation to order {number} in time. 1 of 3 boosters are in the team."),
])
async def test_the_leader_is_told_of_every_answer_and_departure(
    what, title, message, side, build, invited, as_user, bot_client, pages, db_session, booster_user, person,  # noqa: F811
):
    order, guest = await build(roles=THREE, boosters=3), await person("Guest")
    slot = await invited(order, guest)
    if what == "leave":
        await _ok(bot_client.post(f"/bot/assembly/accept/{slot.id}"))
    page = await pages(booster_user)

    if what == "expire":
        slot.invitation_expires_at = _now() - timedelta(minutes=1)
        await db_session.commit()
        await main.expire_assignments(db_session)
    elif side == "web":
        await _ok(as_user(guest).post(f"/orders/{order.id}/team/{slot.id}/{what}"))
    else:
        await _ok(bot_client.post(f"/bot/assembly/{what}/{slot.id}"))

    told = message.format(name=guest.discord_username, number=order.order_number)
    notice, = _messages(page, "notification")
    assert (notice["title"], notice["message"]) == (title, told)
    assert (title, told) in await _bell(db_session, booster_user)


async def test_an_invitation_replaced_before_its_end_is_told_is_not_told(
    build, invited, pages, db_session, booster_user, monkeypatch, person,  # noqa: F811
):
    """The end of many is told one after another, and to invite somebody again deletes their place."""
    order = await build(boosters=3)
    places = [await invited(order, await person(name), "mdps") for name in ("One", "Two")]
    for place in places:
        place.invitation_expires_at = _now() - timedelta(minutes=1)
    await db_session.commit()
    real, announced = team_sync.announce_team, []

    async def announce_team(db, order, action, place=None, **kwargs):
        await real(db, order, action, place, **kwargs)
        if not announced:
            announced.append(place.id)
            await db.delete(next(other for other in places if other.id != place.id))
            await db.commit()

    monkeypatch.setattr(team_sync, "announce_team", announce_team)
    page = await pages(booster_user)

    await main.expire_assignments(db_session)

    assert len(announced) == 1
    notice, = _messages(page, "notification")
    assert notice["message"].startswith(("One did not answer", "Two did not answer"))


@pytest.mark.parametrize("side", SIDES)
async def test_the_leader_is_told_that_the_team_is_complete(
    side, team, invited, as_user, bot_client, db_session, booster_user, person,  # noqa: F811
):
    order, _ = await team(playing=False, mates=("healer",))
    last = await person("Last")
    slot = await invited(order, last, "mdps")

    await _ok(as_user(last).post(f"/orders/{order.id}/team/{slot.id}/accept") if side == "web"
              else bot_client.post(f"/bot/assembly/accept/{slot.id}"))

    assert ("Team Complete", (
        f"{last.discord_username} accepted the invitation to order {order.order_number}. "
        "The team is complete: start it in My Orders."
    )) in await _bell(db_session, booster_user)


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("accepted", [True, False], ids=["a member", "an invitation"])
async def test_the_leader_is_not_told_of_what_they_did(
    accepted, side, build, invited, take_out, bot_client, db_session, booster_user, person,  # noqa: F811
):
    order, guest = await build(roles=THREE, boosters=3), await person("Guest")
    slot = await invited(order, guest)
    if accepted:
        await _ok(bot_client.post(f"/bot/assembly/accept/{slot.id}"))
    before = await _bell(db_session, booster_user)

    await _ok(take_out(side, order, guest, by=booster_user))

    assert await _bell(db_session, booster_user) == before
    # Whoever was in the team is told. An invitation only goes away.
    assert (OUT in [title for title, _ in await _bell(db_session, guest)]) is accepted


# ------------------------------------------------------------------- whoever cannot boost any more


NOT_ANY_MORE = {
    "suspended": ({"is_banned": True}, "Their account is suspended"),
    "without the role": ({"roles": ["customer"]}, "They no longer have the Booster role"),
}


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("why", NOT_ANY_MORE)
async def test_a_team_does_not_start_with_whoever_cannot_play(
    why, side, team, take_out, as_user, admin_client, bot_client, db_session, booster_user, caplog,  # noqa: F811
):
    order, healer, mdps = await team(playing=False)
    changes, problem = NOT_ANY_MORE[why]
    for name, value in changes.items():
        setattr(healer, name, value)
    await db_session.commit()

    async def start():
        return await (as_user(booster_user).post(f"/orders/{order.id}/team/start") if side == "web" else bot_client.post(
            f"/bot/orders/{order.order_number}/start", json={"lead_discord_id": booster_user.discord_id},
        ))

    refused = await start()

    assert refused.status_code in (400, 409)
    assert _refusal(refused)[1] == (
        f"The team cannot start with {healer.discord_username}. {problem}: take them out of the team"
    )
    assert healer.discord_username not in caplog.text  # the leader reads who it is, and the log does not keep it
    members = (await _ok(as_user(booster_user).get(f"/orders/{order.id}/team")))["members"]
    assert {m["name"]: m["problem"] for m in members} == {
        "TestBooster": None, healer.discord_username: f"{problem}: take them out of the team", mdps.discord_username: None,
    }
    # The leader takes them out, and the place is free.
    await _ok(take_out(side, order, healer, by=booster_user))
    await db_session.refresh(order)
    assert order.assembly_status == AssemblyStatus.ASSEMBLING


@pytest.mark.parametrize("why", NOT_ANY_MORE)
async def test_a_leader_who_cannot_play_is_changed(
    why, build, invite, bot_client, admin_client, lead, as_user, db_session, person,  # noqa: F811
):
    leader, mate = await person("Leader", "booster", "admin", admin_permissions=[]), await person("Mate")
    order = await build(boosters=2, leader=leader)
    await _ok(invite("discord", order, mate, by=leader))
    await _ok(bot_client.post(f"/bot/assembly/accept/{(await _place(db_session, order, mate)).id}"))
    changes, problem = NOT_ANY_MORE[why]
    for name, value in changes.items():
        setattr(leader, name, ["customer", "admin"] if name == "roles" else value)
    await db_session.commit()

    members = (await _ok(admin_client.get(f"/orders/{order.id}/team")))["members"]
    assert members[0]["problem"] == f"{problem}: an admin has to choose another leader"
    refused = await bot_client.post(f"/bot/orders/{order.order_number}/start", json={"lead_discord_id": leader.discord_id})
    assert refused.status_code in (400, 403)
    new = await person("Newcomer")
    await _ok(lead("web", order, new))

    await _ok(as_user(new).post(f"/orders/{order.id}/team/start"))


async def test_a_team_does_not_settle_for_fewer_with_whoever_cannot_play(team, admin_client, db_session):  # noqa: F811
    order, healer, _ = await team(playing=False, roles=FIVE, boosters=5)
    healer.is_banned = True
    await db_session.commit()

    refused = await admin_client.post(f"/admin/orders/{order.id}/assembly/partial-approve")

    assert _refusal(refused) == (409, (
        f"The team cannot start with {healer.discord_username}. Their account is suspended: take them out of the team"
    ))


# ------------------------------------------------------------------- the panel of an admin


@pytest.mark.parametrize("playing", [False, True])
async def test_the_panel_offers_an_admin_who_can_lead(playing, team, admin_client, as_user, booster_user, person):  # noqa: F811
    order, healer, mdps = await team(playing)
    other = await person("Newcomer")

    page = await _ok(admin_client.get(f"/orders/{order.id}/team", params={"search": "Newcomer"}))
    theirs = await _ok(as_user(booster_user).get(f"/orders/{order.id}/team", params={"search": "Newcomer"}))

    assert page["admin"] and [c["name"] for c in page["candidates"]] == [other.discord_username]
    # A full team invites nobody, and the leader does not choose another one.
    assert not theirs["admin"] and theirs["candidates"] == []


# ------------------------------------------------------------------- the progress of the order


READS = ("tracking", "eta", "screenshots", "history", "progress")


@pytest.mark.parametrize("read", READS)
@pytest.mark.parametrize("who, sees", [
    ("the leader", True), ("a member", True), ("the customer", True), ("an admin", True),
    ("whoever was taken out", False), ("somebody invited", False), ("another booster", False),
])
async def test_who_reads_the_progress_of_an_order(
    who, sees, read, team, invited, take_out, as_user, booster_user, customer_user, admin_user, person,  # noqa: F811
):
    order, healer, mdps = await team(playing=False)
    await _ok(take_out("web", order, healer))
    guest = await person("Guest")
    await invited(order, guest)
    user = {
        "the leader": booster_user, "a member": mdps, "the customer": customer_user, "an admin": admin_user,
        "whoever was taken out": healer, "somebody invited": guest,
    }.get(who) or await person("Other")

    answer = await as_user(user).get(f"/{'customer/' if read == 'progress' else ''}orders/{order.id}/{read}")

    assert answer.status_code == (200 if sees else 403), answer.text


@pytest.mark.parametrize("who, adds", [("the leader", True), ("a member", True), ("whoever was taken out", False)])
async def test_anybody_in_the_team_adds_screenshots_and_notes(
    who, adds, team, take_out, as_user, bot_client, db_session, booster_user, monkeypatch, tmp_path, person,  # noqa: F811
):
    from app.services import screenshots

    monkeypatch.setattr(screenshots, "UPLOAD_DIR", tmp_path)
    order, healer, mdps = await team()
    user = {"the leader": booster_user, "a member": mdps, "whoever was taken out": healer}[who]
    if not adds:
        await _ok(take_out("web", order, healer))

    picture = await as_user(user).post(
        f"/orders/{order.id}/screenshots", files={"file": ("boss.png", VALID_PNG, "image/png")},
    )
    note = await bot_client.post(f"/bot/orders/{order.order_number}/progress", json={
        "booster_discord_id": user.discord_id, "message": "Half way", "progress_percent": 50,
    })

    assert (picture.status_code, note.status_code) == ((200, 200) if adds else (403, 403)), (picture.text, note.text)
    if not adds:
        assert _refusal(picture)[1] == "Only the boosters of this order or an admin can upload screenshots"
    notes = await db_session.scalar(select(func.count(OrderProgress.id)).where(OrderProgress.order_id == order.id))
    assert notes == (1 if adds else 0)


# ------------------------------------------------------------------- two at once, with their own connections


@pytest.fixture
async def apart(session_factory, test_app, customer_user, test_service):
    """A team that plays, saved for real, and a client whose requests have a connection each, as in production."""
    order = _new_order(customer_user.id, test_service.id, ends_in_seconds=None, required_boosters=2)
    order.status, order.assembly_status = OrderStatus.IN_PROGRESS, AssemblyStatus.IN_PROGRESS
    order.current_step, order.started_at = BoostStep.WAITING, _now()
    people = [
        User(discord_id=f"apart_{name}_{order.order_number}", discord_username=name, role=UserRole.BOOSTER,
             roles=["customer", "booster"], is_guild_member=True) for name in ("Lead", "Mate")
    ]
    async with session_factory() as session:
        session.add_all(people)
        await session.flush()
        order.booster_id = order.roll_winner_id = people[0].id
        session.add(order)
        await session.flush()
        for user, role in zip(people, (BoosterRole.LEAD, BoosterRole.HEALER)):
            session.add(OrderBooster(
                order_id=order.id, booster_id=user.id, role=role, status=ACTIVE, payout_amount=32500,
            ))
        await session.commit()
    ids = [user.id for user in people]

    async def own_session():
        async with session_factory() as session:
            yield session

    before = test_app.dependency_overrides[get_db]
    test_app.dependency_overrides[get_db] = own_session
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=test_app), base_url="http://localhost") as web:
            yield order.id, people, web
    finally:
        test_app.dependency_overrides[get_db] = before
        async with session_factory() as session:
            await session.execute(delete(Notification).where(
                Notification.order_id == order.id,
            ))
            await session.execute(delete(AuditLog).where(AuditLog.resource_id == str(order.id)))
            await session.execute(delete(OrderTransitionHistory).where(OrderTransitionHistory.order_id == order.id))
            await session.execute(delete(OrderBooster).where(OrderBooster.order_id == order.id))
            await session.execute(delete(Order).where(Order.id == order.id))
            await session.execute(delete(User).where(User.id.in_(ids)))
            await session.commit()


@pytest.mark.parametrize("change", ["taken out", "another leader"])
async def test_an_order_does_not_end_and_change_its_team_at_once(change, apart, session_factory, admin_user):
    """An admin completes it while another one changes the team. Whoever comes second finds it as the first left it."""
    order_id, (leader, mate), web = apart
    admin = {"Authorization": "Bearer " + make_token(admin_user.discord_id)}
    async with session_factory() as session:
        place = await session.scalar(select(OrderBooster.id).where(
            OrderBooster.order_id == order_id, OrderBooster.booster_id == mate.id,
        ))
    changes = web.post(f"/orders/{order_id}/team/{place}/remove", headers=admin) if change == "taken out" else web.post(
        f"/orders/{order_id}/team/leader", json={"booster_id": str(mate.id)}, headers=admin,
    )

    completed, changed = await asyncio.gather(web.post(f"/orders/{order_id}/complete", headers=admin), changes)

    async with session_factory() as session:
        order = await session.get(Order, order_id)
        places = {p.booster_id: p for p in await session.scalars(
            select(OrderBooster).where(OrderBooster.order_id == order_id)
        )}
    assert sorted((completed.status_code == 200, changed.status_code == 200)) == [False, True]
    if completed.status_code == 200:
        assert order.status == OrderStatus.COMPLETED
        assert {p.status for p in places.values()} == {OrderBoosterStatus.COMPLETED}
        assert sum(p.payout_amount for p in places.values()) <= _for_the_boosters(order)
    else:
        assert order.status == OrderStatus.CONFIRMED
        assert {p.payout_amount for p in places.values()} == {None}


async def test_two_admins_at_once_leave_one_leader(apart, session_factory, admin_user, booster_user):
    """Each of them chooses another one. The second takes the place of the first, and only one can start the order."""
    order_id, (leader, mate), web = apart
    admin = {"Authorization": "Bearer " + make_token(admin_user.discord_id)}

    answers = await asyncio.gather(*(
        web.post(f"/orders/{order_id}/team/leader", json={"booster_id": str(user.id)}, headers=admin)
        for user in (mate, booster_user)
    ))

    assert [answer.status_code for answer in answers] == [200, 200]
    async with session_factory() as session:
        order = await session.get(Order, order_id)
        places = list(await session.scalars(select(OrderBooster).where(OrderBooster.order_id == order_id)))
    lead, = [place for place in places if place.role == BoosterRole.LEAD and place.status != REASSIGNED]
    assert lead.booster_id == order.booster_id in (mate.id, booster_user.id)
    assert sum(place.holds_place for place in places) <= order.required_boosters
    assert {place.payout_amount for place in places} == {None}


# ------------------------------------------------------------------- the migration


MIGRATION = MIGRATIONS / "059_team_recovery.py"


def _statements(name: str) -> list[str]:
    source = MIGRATION.read_text(encoding="utf-8")
    found = re.search(rf'^{name} = """(.+?)"""', source, re.MULTILINE | re.DOTALL)
    return [part for part in found.group(1).split(";") if part.strip()]


async def test_the_migration_frees_the_teams_that_were_stuck(team, build, invited, db_session, booster_user, person):  # noqa: F811
    stuck, healer, _ = await team()
    stuck.status = OrderStatus.CONFIRMED  # as Override Status left it
    cancelled, guest = await build(boosters=3), await person("Guest")
    await invited(cancelled, guest)
    cancelled.status = OrderStatus.CANCELLED
    plays, *_ = await team()
    told = await build(boosters=3)
    told.timeout_notified_at = _now()
    solo = await build(boosters=1)
    solo.status = OrderStatus.CANCELLED
    await db_session.commit()
    kept = [await _state(db_session, order) for order in (plays, solo)]
    await db_session.execute(text("ALTER TABLE orders DROP COLUMN timeout_told_at"))

    for name in ("ADD_COLUMN", "TOLD_BEFORE", "FREE_THE_STUCK", "CLOSE_THE_CANCELLED"):
        for statement in _statements(name):
            await db_session.execute(text(statement))

    status, team_status, _, _, _, places = await _state(db_session, stuck)
    assert (status, team_status) == (OrderStatus.CONFIRMED, AssemblyStatus.READY)
    assert sorted(place[2].value for place in places) == ["accepted", "accepted", "active"]
    assert {place[3] for place in places} == {None}
    await db_session.refresh(cancelled)
    assert (cancelled.assembly_status, cancelled.assembly_timeout_at) == (None, None)
    assert (await _place(db_session, cancelled, guest)).status == REASSIGNED
    assert [await _state(db_session, order) for order in (plays, solo)] == kept
    await db_session.refresh(told)
    assert told.timeout_told_at == told.timeout_notified_at  # the hour of before is not told again


async def test_the_migration_comes_after_the_last_one():
    source = MIGRATION.read_text(encoding="utf-8")
    assert re.search(r'^down_revision = "058_team_invitations"$', source, re.MULTILINE)
    others = [f.read_text(encoding="utf-8") for f in MIGRATION.parent.glob("*.py") if f != MIGRATION]
    assert not any('down_revision = "058_team_invitations"' in other for other in others)
