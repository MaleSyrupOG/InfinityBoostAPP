"""The web and Discord let somebody do the same, and leave the same behind.

Covers:
- An order made in Discord has its game, its beginning in the history and its entry in the audit log, and a name without marks
- The history says who made each order: its customer, an advertiser, an admin or a partner. The one of a partner gets its ticket
- A booster completes an order from Discord by the rules of the web
- The addon exports an order for who is in it, and for the admins of the orders
- An admin cancels on the web with a reason, or without it, and everybody reads it on both sides
- The admin role is given and taken in Discord only, and the panel hears what Discord did not change
- Whether somebody applied is between them and the staff
- Gift cards are not a category any more, the ones of before are off, and a booster's last orders are the ones that their total
  counts
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select, text

from app.models.audit import AuditAction, AuditLog
from app.models.booster_application import BoosterApplication, BoosterApplicationStatus
from app.models.order import (
    ActorType, BoosterRole, BoostStep, Order, OrderBooster, OrderBoosterStatus, OrderStatus, OrderTransitionHistory,
    TransitionType,
)
from app.models.partner import ApiPartner
from app.models.service import Service, ServiceCategory
from app.models.user import User, UserRole
from app.permissions import ALL_PERMISSIONS
from app.routers.admin import users as admin_users
from app.services import auth
from tests.test_order_price import CHARACTER, _order
from tests.test_payment_deadline import _migration_sql
from tests.test_roll_expiry import _now, _rolling_order
from tests.test_team_invitations import _ok, _refusal, as_user, person, pushes  # noqa: F401  fixtures
from tests.test_who_hears import told  # noqa: F401  a fixture

pytestmark = pytest.mark.asyncio(loop_scope="session")

CUSTOMER = "900000000000000771"


async def _saved(db_session, number: str) -> Order:
    return await db_session.scalar(
        select(Order).where(Order.order_number == number).execution_options(populate_existing=True)
    )


# ------------------------------------------------------------------------------------ an order made in Discord


@pytest.fixture
def from_discord(bot_client, monkeypatch):
    async def in_the_server(discord_id):
        return None
    monkeypatch.setattr("app.routers.bot.refuse_outside_the_server", in_the_server)

    async def make(**changes) -> str:
        return (await _ok(bot_client.post("/bot/orders", json={
            "discord_id": CUSTOMER, "discord_username": "Newcomer", "service_name": "Mythic+ 10 Carry", "character_name": "Thrall",
            "character_realm": "Draenor", "region": "eu", "faction": "horde", "total_gold": 50000, **changes,
        })))["order_number"]
    return make


@pytest.mark.parametrize("who, sent", [
    ("customer", {}), ("customer", {"service_name": "[CUSTOM] A raid", "total_gold": 0}),
    ("advertiser", {"service_name": "[ADVERTISER] A raid", "total_gold": 70000}),
    ("admin", {"service_name": "[ADVERTISER] A raid", "total_gold": 70000, "is_advertiser": False}),
])
async def test_an_order_made_in_discord_has_its_beginning(
    who, sent, from_discord, db_session, test_service, advertiser_user, admin_user,
):
    booker = {"advertiser": advertiser_user, "admin": admin_user}.get(who)
    if booker:
        sent = {**sent, "advertiser_discord_id": booker.discord_id}

    order = await _saved(db_session, await from_discord(**sent))

    catalogue = not sent
    assert order.game_id == (test_service.game_id if catalogue else None)
    customer = await db_session.scalar(select(User).where(User.discord_id == CUSTOMER))
    first = (await db_session.scalars(
        select(OrderTransitionHistory).where(OrderTransitionHistory.order_id == order.id)
    )).one()
    assert (first.from_value, first.to_value, first.actor_type) == (None, "pending", ActorType(who))
    author = booker or customer
    assert first.actor_id == author.id  # as on the web: whoever made it

    entry = (await db_session.scalars(select(AuditLog).where(
        AuditLog.action == AuditAction.ORDER_CREATED, AuditLog.resource_id == order.order_number,
    ))).one()
    assert (entry.user_id, entry.user_name) == (author.id, author.discord_username)
    assert (entry.details["source"], entry.details["total_gold"], entry.details["region"]) == ("discord", order.total_gold, "eu")


@pytest.mark.parametrize("who", ["advertiser", "admin"])
async def test_whoever_books_leaves_the_same_on_the_web(
    who, advertiser_client, admin_client, db_session, advertiser_user, admin_user, monkeypatch,
):
    client, booker = {"advertiser": (advertiser_client, advertiser_user), "admin": (admin_client, admin_user)}[who]
    async def in_the_server(discord_id):
        return None
    monkeypatch.setattr("app.routers.advertiser.refuse_outside_the_server", in_the_server)

    made = await _ok(client.post("/advertiser/orders", json={
        **CHARACTER, "service_name": "A raid", "customer_discord_id": CUSTOMER, "total_gold": 70000,
    }))

    order = await _saved(db_session, made["order_number"])
    first = (await db_session.scalars(
        select(OrderTransitionHistory).where(OrderTransitionHistory.order_id == order.id)
    )).one()
    assert (first.from_value, first.to_value, first.actor_type, first.actor_id) == (None, "pending", ActorType(who), booker.id)
    entry = (await db_session.scalars(select(AuditLog).where(
        AuditLog.action == AuditAction.ORDER_CREATED, AuditLog.resource_id == order.order_number,
    ))).one()
    assert (entry.user_id, entry.details["source"], entry.details["total_gold"]) == (booker.id, "web", 70000)


async def test_the_order_of_a_partner_begins_like_the_others(client, db_session, customer_user, test_service, told):  # noqa: F811
    """It had no beginning in its history, and nobody opened the ticket where its customer pays."""
    db_session.add(ApiPartner(
        name="Guild", api_key_hash=hashlib.sha256(b"partner-key").hexdigest(), permissions=["orders:create"],
    ))
    await db_session.commit()

    made = await client.post("/partner/orders", headers={"X-Partner-Key": "partner-key"}, json={
        "service_id": str(test_service.id), "customer_discord_id": customer_user.discord_id, "character_name": "Thrall",
        "character_realm": "Draenor", "faction": "horde", "region": "eu",
    })

    assert made.status_code == 201, made.text
    order = await _saved(db_session, made.json()["order_number"])
    first = (await db_session.scalars(
        select(OrderTransitionHistory).where(OrderTransitionHistory.order_id == order.id)
    )).one()
    # The partner has no account: the entry of the staff has its name.
    assert (first.from_value, first.to_value, first.actor_type, first.actor_id) == (None, "pending", ActorType.PARTNER, None)
    entry = (await db_session.scalars(select(AuditLog).where(
        AuditLog.action == AuditAction.ORDER_CREATED, AuditLog.resource_id == order.order_number,
    ))).one()
    assert (entry.user_id, entry.user_name, entry.details["source"], entry.details["total_gold"]) == (
        None, "Guild", "partner", order.total_gold,
    )
    asked, = told.of("order-created")
    assert (asked["order_number"], asked["customer_discord_id"], asked["service_name"], asked["total_gold"]) == (
        order.order_number, customer_user.discord_id, test_service.name, order.total_gold,
    )
    assert told.early == []


@pytest.mark.parametrize("who, before, now", [
    ("customer", ActorType.CUSTOMER, ActorType.CUSTOMER), ("advertiser", ActorType.CUSTOMER, ActorType.ADVERTISER),
    ("an admin", ActorType.CUSTOMER, ActorType.ADMIN), ("whoever imported it", ActorType.ADMIN, ActorType.ADMIN),
])
async def test_the_history_of_before_says_who_made_the_order(
    who, before, now, db_session, customer_user, advertiser_user, admin_user, test_service,
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=None)
    author = {"customer": customer_user, "advertiser": advertiser_user}.get(who, admin_user)
    order.advertiser_id = advertiser_user.id if who == "advertiser" else None
    first = OrderTransitionHistory(
        order_id=order.id, transition_type=TransitionType.STATUS, from_value=None, to_value="pending", actor_type=before, actor_id=author.id,
    )
    # The customer cancelled it themselves, whoever made it.
    last = OrderTransitionHistory(
        order_id=order.id, transition_type=TransitionType.STATUS, from_value="pending", to_value="cancelled", actor_type=ActorType.CUSTOMER,
        actor_id=customer_user.id,
    )
    db_session.add_all([first, last])
    await db_session.commit()

    await db_session.execute(text(_migration_sql("067_first_step_gift_cards", "WHO_MADE_IT")))

    await db_session.refresh(first)
    await db_session.refresh(last)
    assert (first.actor_type, last.actor_type) == (now, ActorType.CUSTOMER)


async def test_the_orders_of_a_partner_of_before_get_their_beginning(db_session, customer_user, test_service):
    """Only the ones that have none, with the time when each one was made. Doing it twice changes nothing."""
    partner = ApiPartner(name="Guild", api_key_hash=uuid.uuid4().hex, permissions=["orders:create"])
    db_session.add(partner)
    await db_session.flush()

    async def made(days_ago: int, *steps, **values) -> Order:
        order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=None)
        order.created_at = _now() - timedelta(days=days_ago)
        for name, value in values.items():
            setattr(order, name, value)
        db_session.add_all(OrderTransitionHistory(
            order_id=order.id, transition_type=TransitionType.STATUS, from_value=before, to_value=after, actor_type=actor,
        ) for before, after, actor in steps)
        await db_session.commit()
        return order

    paid = ("pending", "confirmed", ActorType.ADMIN)
    never_moved = await made(9, partner_id=partner.id)
    old = await made(8, paid, partner_id=partner.id)
    new = await made(1, (None, "pending", ActorType.PARTNER), paid, partner_id=partner.id)
    of_a_customer = await made(7, paid)

    async def beginnings(order: Order) -> list[tuple]:
        rows = await db_session.scalars(select(OrderTransitionHistory).where(
            OrderTransitionHistory.order_id == order.id, OrderTransitionHistory.from_value.is_(None),
        ))
        return [(row.to_value, row.transition_type, row.actor_type, row.actor_id, row.is_override, row.reason) for row in rows]

    for _ in range(2):
        await db_session.execute(text(_migration_sql("069_first_step_of_partners", "BEGIN_THEM")))

        first = ("pending", TransitionType.STATUS, ActorType.PARTNER, None, False, None)
        assert [await beginnings(order) for order in (never_moved, old, new, of_a_customer)] == [[first], [first], [first], []]
        for order in (never_moved, old):
            assert await db_session.scalar(select(func.min(OrderTransitionHistory.created_at)).where(
                OrderTransitionHistory.order_id == order.id,
            )) == order.created_at


@pytest.mark.parametrize("mark", ["[ADVERTISER] ", "[CUSTOM] ", "[CUSTOM] [ADVERTISER] "])
async def test_the_name_of_an_order_has_no_mark_of_the_bot(mark, from_discord, db_session, advertiser_user):
    order = await _saved(db_session, await from_discord(
        service_name=f"{mark}A raid", total_gold=70000, advertiser_discord_id=advertiser_user.discord_id,
    ))

    assert (order.custom_name, order.notes) == ("[Custom] A raid", "Custom Request: A raid")


async def test_an_order_of_before_loses_the_mark_too(db_session, customer_user):
    order = await _rolling_order(db_session, customer_user.id, None, ends_in_seconds=None)
    order.notes = "Custom Request: [ADVERTISER] A raid\n\nBooked"

    assert order.custom_name == "[Custom] A raid"


@pytest.mark.parametrize("way", ["an admin", "an advertiser"])
async def test_every_order_of_the_catalogue_has_its_game(
    way, admin_client, advertiser_client, db_session, test_service, monkeypatch,
):
    async def in_the_server(discord_id):
        return None
    monkeypatch.setattr("app.routers.advertiser.refuse_outside_the_server", in_the_server)
    client, path = (admin_client, "/admin/orders") if way == "an admin" else (advertiser_client, "/advertiser/orders")

    made = await _ok(client.post(path, json={
        **CHARACTER, "service_id": str(test_service.id), "customer_discord_id": CUSTOMER, "total_gold": 50000,
    }))

    assert (await _saved(db_session, made["order_number"])).game_id == test_service.game_id


# ------------------------------------------------------------------------------- a booster completes it in Discord


@pytest.fixture
def playing(db_session, customer_user, test_service):
    """An order at some stage, and whoever does it."""
    async def make(booster: User, step: BoostStep = BoostStep.WAITING_COMPLETION, **changes) -> Order:
        order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=None)
        order.status, order.booster_id, order.current_step, order.started_at = OrderStatus.IN_PROGRESS, booster.id, step, _now()
        for name, value in changes.items():
            setattr(order, name, value)
        db_session.add(OrderBooster(
            order_id=order.id, booster_id=booster.id, role=BoosterRole.LEAD, status=OrderBoosterStatus.ACTIVE,
        ))
        await db_session.commit()
        return order
    return make


@pytest.fixture
def complete(bot_client, as_user):  # noqa: F811
    async def do(side: str, order: Order, who: User):
        if side == "web":
            return await as_user(who).post(f"/orders/{order.id}/complete")
        return await bot_client.post(f"/bot/orders/{order.order_number}/complete", json={"discord_id": who.discord_id})
    return do


async def test_a_booster_completes_the_order_the_same_from_both_sides(complete, playing, db_session, booster_user):
    left = []
    for side in ("web", "discord"):
        order = await playing(booster_user)
        assert (await complete(side, order, booster_user)).status_code == 200
        await db_session.refresh(order)
        history = (await db_session.scalars(
            select(OrderTransitionHistory).where(OrderTransitionHistory.order_id == order.id)
            .order_by(OrderTransitionHistory.created_at)
        )).all()
        place = (await db_session.scalars(
            select(OrderBooster).where(OrderBooster.order_id == order.id).execution_options(populate_existing=True)
        )).one()
        left.append((
            order.status, order.current_step, order.version, place.status, place.payout_amount,
            [(change.from_value, change.to_value, change.actor_type, change.actor_id, change.reason) for change in history],
        ))

    assert left[0] == left[1]
    assert left[0][:2] == (OrderStatus.COMPLETED, BoostStep.COMPLETED)
    assert {who for *_, who, _ in left[0][5]} == {booster_user.id}


@pytest.mark.parametrize("side", ["web", "discord"])
@pytest.mark.parametrize("why, status", [("too early", 400), ("it is not theirs", 403), ("it has ended", 400), ("suspended", 403)])
async def test_it_is_refused_the_same_on_both_sides(why, status, side, complete, playing, db_session, person):  # noqa: F811
    booster = await person("Doer", is_banned=why == "suspended")
    order = await playing(
        await person("Other") if why == "it is not theirs" else booster,
        BoostStep.WRAPPING_UP if why == "too early" else BoostStep.WAITING_COMPLETION,
        **({"status": OrderStatus.CANCELLED} if why == "it has ended" else {}),
    )
    before = order.status

    answer = await complete(side, order, booster)

    assert answer.status_code == status, answer.text
    if side == "discord" and why == "too early":  # whoever types it reads what is missing
        assert "Waiting for Completion" in answer.json()["detail"]
    await db_session.refresh(order)
    assert order.status == before


@pytest.mark.parametrize("permissions", [["MANAGE_PAYMENTS"], ["MANAGE_ORDERS"]])
async def test_an_admin_completes_the_order_of_somebody_else_with_the_command_of_the_admins(
    permissions, complete, playing, person, booster_user, db_session,  # noqa: F811
):
    """/admin complete asks for Manage Orders. The command of the boosters is for the orders that one does."""
    admin = await person("Boss", "admin", role=UserRole.ADMIN, admin_permissions=permissions)
    order = await playing(booster_user)

    answer = await complete("discord", order, admin)

    assert answer.status_code == 403 and "/admin complete" in answer.json()["detail"], answer.text
    await db_session.refresh(order)
    assert order.status == OrderStatus.IN_PROGRESS


@pytest.mark.parametrize("missing", ["order", "account"])
async def test_what_does_not_exist_is_not_completed(missing, bot_client, playing, booster_user):
    order = await playing(booster_user)
    number = "WOW-NONE" if missing == "order" else order.order_number
    who = "900000000000000999" if missing == "account" else booster_user.discord_id

    answer = await bot_client.post(f"/bot/orders/{number}/complete", json={"discord_id": who})

    assert answer.status_code == (404 if missing == "order" else 403)


# -------------------------------------------------------------------------------------- the exports of the addon


@pytest.fixture
def export(bot_client):
    async def ask(order: Order, discord_id: str):
        return await bot_client.get(f"/bot/orders/{order.order_number}/export", params={"discord_id": discord_id})
    return ask


async def test_who_is_in_an_order_exports_it(export, playing, person, db_session, booster_user, advertiser_user, admin_user):  # noqa: F811
    mate = await person("Mate")
    order = await playing(booster_user, advertiser_id=advertiser_user.id, required_boosters=2)
    db_session.add(OrderBooster(order_id=order.id, booster_id=mate.id, role=BoosterRole.TANK, status=OrderBoosterStatus.ACCEPTED))
    await db_session.commit()
    boss = await person("Boss", "admin", role=UserRole.ADMIN, admin_permissions=["MANAGE_ORDERS"])

    for who in (booster_user, mate, advertiser_user, admin_user, boss):
        read = await _ok(export(order, who.discord_id))
        assert (read["order_number"], read["service_name"], read["region"]) == (order.order_number, "Mythic+ 10 Carry", "eu")
        assert (read["character_name"], read["character_realm"]) == ("ExpiryTest", "Silvermoon")
        assert {one["discord_id"]: one["role"] for one in read["boosters"]} == {booster_user.discord_id: "lead", mate.discord_id: "tank"}


async def test_nobody_else_exports_it(export, playing, person, db_session, booster_user, customer_user):  # noqa: F811
    """A member of the staff could type any number. For them it does not exist, and nothing says that it does."""
    former, asked = await person("Former"), await person("Asked")
    order = await playing(booster_user)
    db_session.add_all([
        OrderBooster(order_id=order.id, booster_id=former.id, role=BoosterRole.LEAD, status=OrderBoosterStatus.REASSIGNED),
        OrderBooster(order_id=order.id, booster_id=asked.id, role=BoosterRole.TANK, status=OrderBoosterStatus.INVITED),
    ])
    await db_session.commit()
    strangers = [
        former, asked, await person("Another"), await person("Seller", "advertiser", role=UserRole.ADVERTISER),
        await person("Limited", "admin", role=UserRole.ADMIN, admin_permissions=["MANAGE_USERS"]),
        await person("Suspended", "admin", role=UserRole.ADMIN, admin_permissions=ALL_PERMISSIONS, is_banned=True), customer_user,
    ]

    answers = [await export(order, who.discord_id) for who in strangers] + [await export(order, "900000000000000999")]

    assert {(answer.status_code, answer.json()["detail"]) for answer in answers} == {(404, "Order not found")}


# ---------------------------------------------------------------------------------- cancelling with a reason


@pytest.mark.parametrize("wrote, kept", [("The raid is closed", "The raid is closed"), ("   ", None), (None, None)])
async def test_an_admin_cancels_on_the_web_and_everybody_reads_why(
    wrote, kept, admin_client, customer_client, bot_client, db_session, customer_user, admin_user, test_service,
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=None)
    order.notes = "I play in the evenings"
    await db_session.commit()

    await _ok(admin_client.patch(f"/orders/{order.id}", json={"status": "cancelled", "reason": wrote}))

    for client in (customer_client, admin_client):
        assert (await _ok(client.get(f"/orders/{order.id}/history")))[-1]["reason"] == kept
    listed = next(
        one for one in (await _ok(bot_client.get("/bot/orders", params={"status": "cancelled"})))["orders"]
        if one["order_number"] == order.order_number
    )
    assert listed["cancel_reason"] == kept
    entry = (await db_session.scalars(select(AuditLog).where(
        AuditLog.action == AuditAction.ORDER_CANCELLED, AuditLog.resource_id == str(order.id),
    ))).one()
    assert (entry.user_id, entry.details) == (admin_user.id, {"source": "web", "reason": kept})
    await db_session.refresh(order)
    assert order.notes == "I play in the evenings"


async def test_a_reason_that_does_not_fit_cancels_nothing(admin_client, db_session, customer_user, test_service):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=None)

    answer = await admin_client.patch(f"/orders/{order.id}", json={"status": "cancelled", "reason": "a" * 501})

    assert answer.status_code == 422
    await db_session.refresh(order)
    assert order.status == OrderStatus.ROLLING


# ------------------------------------------------------------------------------------------------ the admin role


@pytest.fixture
def discord_says(monkeypatch):
    """What the bot answers to a change of roles. None: it does not answer."""
    asked, answer = [], {"now": {"success": True}}

    async def tell(what, body):
        asked.append((what, body))
        return answer["now"]
    monkeypatch.setattr(admin_users, "tell_bot", tell)
    monkeypatch.setattr(admin_users, "has_bot", lambda: answer["now"] != "no bot")
    answer["asked"] = asked
    return answer


@pytest.mark.parametrize("before, sent", [
    (["customer", "admin"], {"roles": ["customer"]}), (["customer", "admin"], {"role": "booster"}),
    (["customer"], {"roles": ["customer", "admin"]}), (["customer"], {"role": "admin"}),
])
async def test_the_panel_does_not_change_who_is_an_admin(before, sent, admin_client, db_session, person, discord_says):  # noqa: F811
    """Discord says it, and undid it some minutes later: nobody was told."""
    who = await person("Somebody", roles=before, role=UserRole(before[-1]))

    refused = await admin_client.patch(f"/admin/users/{who.id}", json={**sent, "battle_tag": "New#1234"})

    assert _refusal(refused) == (400, "The admin role is given and taken away in the Discord server. The website follows it")
    await db_session.refresh(who)
    assert (who.roles, who.battle_tag, discord_says["asked"]) == (before, None, [])


@pytest.mark.parametrize("answer, in_discord", [
    ({"success": True}, True), ({"success": False, "failed": ["advertiser"]}, False), (None, False), ("no bot", None),
])
async def test_the_other_roles_change_and_the_panel_knows_if_discord_did_it(
    answer, in_discord, admin_client, db_session, person, discord_says,  # noqa: F811
):
    who = await person("Somebody", "booster", "admin", role=UserRole.ADMIN)
    discord_says["now"] = answer

    changed = await _ok(admin_client.patch(f"/admin/users/{who.id}", json={"roles": ["customer", "admin", "advertiser"]}))

    assert sorted(changed["roles"]) == ["admin", "advertiser", "customer"] and changed["roles_in_discord"] is in_discord
    if answer != "no bot":
        assert discord_says["asked"] == [("role-change", {
            "discord_id": who.discord_id, "old_roles": ["customer", "booster", "admin"],
            "new_roles": ["customer", "admin", "advertiser"],
        })]


async def test_a_slow_bot_holds_no_connection_while_the_roles_change(admin_client, db_session, person, monkeypatch):  # noqa: F811
    who = await person("Somebody", "booster", role=UserRole.BOOSTER)
    held = []

    async def slow(what, body):
        held.append(db_session.in_transaction())
        return {"success": True}
    monkeypatch.setattr("app.routers.admin.users.has_bot", lambda: True)
    monkeypatch.setattr("app.routers.admin.users.tell_bot", slow)

    await _ok(admin_client.patch(f"/admin/users/{who.id}", json={"roles": ["customer", "advertiser"]}))

    assert held == [False]


async def test_a_change_without_roles_asks_nothing_of_discord(admin_client, person, discord_says):  # noqa: F811
    who = await person("Somebody", "admin", role=UserRole.ADMIN)

    changed = await _ok(admin_client.patch(f"/admin/users/{who.id}", json={
        "battle_tag": "New#1234", "roles": ["admin", "customer"],
    }))

    assert (changed["battle_tag"], changed["roles_in_discord"], discord_says["asked"]) == ("New#1234", None, [])


# ----------------------------------------------------------------------------------- who applied to be a booster


@pytest.fixture
async def applied(db_session, person):  # noqa: F811
    who = await person("Applicant", "customer", role=UserRole.CUSTOMER)
    db_session.add(BoosterApplication(
        discord_id=who.discord_id, discord_username="Applicant", character_name="Thrall", character_realm="Draenor", region="EU",
        specialties=["raid"], experience_description="Two seasons", hours_per_week=5, status=BoosterApplicationStatus.REJECTED,
    ))
    await db_session.commit()
    return who


async def test_only_they_and_the_bot_know_if_somebody_applied(applied, client, as_user, bot_client, person):  # noqa: F811
    mine = await _ok(as_user(applied).get("/applications/mine"))
    asked_by_the_bot = await _ok(bot_client.get(f"/bot/applications/of/{applied.discord_id}"))

    assert {kind: one["state"] for kind, one in mine.items()} == {"booster": "refused", "advertiser": "open"} and asked_by_the_bot == mine
    assert (await client.get("/applications/mine")).status_code == 401
    of_another = await _ok(as_user(await person("Curious", "customer")).get("/applications/mine"))
    assert {one["state"] for one in of_another.values()} == {"open"}
    assert (await client.get(f"/bot/applications/of/{applied.discord_id}")).status_code in (401, 422)  # without the key of the bot


# --------------------------------------------------------------------------------------------- the catalogue


async def test_gift_cards_are_not_sold(client, admin_client, db_session, test_service):
    assert "GIFT_CARD" not in [one["slug"] for one in await _ok(client.get("/services/categories"))]
    template = await _ok(admin_client.get("/services/import/template"))
    assert "GIFT_CARD" not in template["_documentation"]["categories"]

    new = {"name": "A card", "category": "GIFT_CARD", "description": "For a friend", "price_eu": 100, "price_us": 100,
           "price_kr": 0, "price_tw": 0}
    for sent in (
        admin_client.post("/services", json=new), admin_client.put(f"/services/{test_service.id}", json={"category": "GIFT_CARD"}),
    ):
        answer = await sent
        assert answer.status_code == 422 and "gift cards" in str(answer.json()["detail"]).lower(), answer.text


async def test_a_gift_card_of_before_can_still_be_read(client, db_session):
    """The value stays in the database: whoever bought one still sees their order."""
    old = Service(name="An old card", category=ServiceCategory.GIFT_CARD, description="-", price_eu=1, price_us=1, is_active=False)
    db_session.add(old)
    await db_session.commit()

    assert (await _ok(client.get(f"/services/{old.id}")))["category"] == "GIFT_CARD"


async def test_a_gift_card_that_is_off_stays_off(admin_client, db_session):
    """It was sold, so it is not deleted. Everything else of it can still be changed."""
    old = Service(name="An old card", category=ServiceCategory.GIFT_CARD, description="-", price_eu=1, price_us=1, is_active=False)
    db_session.add(old)
    await db_session.commit()
    why = "Gift cards are not sold any more, so this service stays off"

    assert _refusal(await admin_client.put(f"/services/{old.id}", json={"is_active": True})) == (409, why)
    assert (await _ok(admin_client.put(f"/services/{old.id}", json={"name": "A very old card"})))["is_active"] is False
    # In another category it is another thing.
    assert (await _ok(admin_client.put(f"/services/{old.id}", json={"category": "ACHIEVEMENT", "is_active": True})))["is_active"] is True


async def test_the_gift_cards_that_were_on_sale_are_turned_off(db_session, test_service):
    """Nothing took them off the catalogue when they stopped being sold."""
    old = Service(name="A card on sale", category=ServiceCategory.GIFT_CARD, description="-", price_eu=1, price_us=1, is_active=True)
    db_session.add(old)
    await db_session.commit()

    await db_session.execute(text(_migration_sql("067_first_step_gift_cards", "TURN_OFF_GIFT_CARDS")))

    await db_session.refresh(old)
    assert old.is_active is False
    assert await db_session.scalar(select(Service.is_active).where(Service.id == test_service.id)) is True


# ------------------------------------------------------------------------------- the last orders of a booster


async def test_the_last_orders_of_a_booster_are_the_ones_that_count(playing, as_user, person, db_session):  # noqa: F811
    """A place of before could say completed in an order that was not."""
    booster = await person("Veteran")
    done, not_done = await playing(booster), await playing(booster)
    for order in (done, not_done):
        order.status = OrderStatus.COMPLETED if order is done else OrderStatus.CANCELLED
        place = await db_session.scalar(select(OrderBooster).where(OrderBooster.order_id == order.id))
        place.status, place.completed_at = OrderBoosterStatus.COMPLETED, _now()
    await db_session.commit()

    read = await _ok(as_user(booster).get("/orders/my-completed"))

    assert [one["order_number"] for one in read["jobs"]] == [done.order_number]
