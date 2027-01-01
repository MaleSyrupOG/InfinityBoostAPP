"""A command of Discord that is for admins asks for the permission of its button on the web, and leaves their name.

Covers:
- Every route that the bot can call is of an admin, and asks for their permission, or is in the list of the others
- The role of Discord is not enough, and the refusal says what is missing and who gives it
- What the bot does by itself needs no admin: the ticket of an order, and starting one that has its booster
- Completing, cancelling, assigning, pricing and recording a payment write who did it, as from the web
- A cancelled order keeps its notes, and Discord reads why in its history
- Only somebody who is a booster already can be named, and nobody becomes one that way
"""

from __future__ import annotations

import ast
import uuid
from pathlib import Path

import pytest
from fastapi.routing import APIRoute
from sqlalchemy import select

import app as app_package
from app import permissions
from app.main import app
from app.models.audit import AuditLog
from app.models.order import (
    BoosterRole, Order, OrderBooster, OrderBoosterStatus, OrderStatus, OrderTransitionHistory,
)
from app.models.transaction import Transaction
from app.models.user import User, UserRole
from app.services.addon_codes import ARRIVED
from tests.conftest import channel_id
from tests.test_addon_codes import made as coded
from tests.test_application_reviews import asks
from tests.test_friend_reward import account, bought, web  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

ORDERS, PAYMENTS = permissions.MANAGE_ORDERS, permissions.MANAGE_PAYMENTS
RECRUITMENT, USERS, CATALOG = permissions.MANAGE_RECRUITMENT, permissions.MANAGE_USERS, permissions.MANAGE_CATALOG
WHY = "The raid is closed this week"
NOTES = "Custom Request: a heroic raid\n\nI play in the evenings"

# The permission that each one asks for, and what the bot sends. {} is where the Discord id of the admin goes. Nothing of
# it exists: whoever has no permission is refused before they can know it.
GONE = str(uuid.uuid4())
ASKS = {
    ("PATCH", "/bot/orders/{order_number}"): (ORDERS, {"json": {"status": "cancelled"}}),
    ("GET", "/bot/orders"): (ORDERS, {}),
    ("GET", "/bot/stats/orders"): (ORDERS, {}),
    ("GET", "/bot/stats/boosters"): (ORDERS, {}),
    ("POST", "/bot/orders/{order_number}/leader"): (ORDERS, {
        "json": {"booster_discord_id": "1", "changed_by_discord_id": "{}"},
    }),
    ("POST", "/bot/transactions"): (PAYMENTS, {"json": {
        "order_number": "WOW-NONE", "gold_amount": 5, "character_received": "Bank", "realm_received": "Draenor",
        "confirmed_by_discord_id": "{}",
    }}),
    ("GET", "/bot/transactions/{order_number}"): (PAYMENTS, {}),
    ("GET", "/bot/orders/{order_number}/gold"): (PAYMENTS, {}),
    ("POST", "/bot/orders/{order_number}/refund/send"): (PAYMENTS, {"json": {"amount": 5}}),
    ("GET", "/booster-payments/bot/to-send"): (PAYMENTS, {"params": {"orders": "WOW-NONE"}}),
    ("POST", "/booster-payments/bot/open"): (PAYMENTS, {"json": {"items": [], "open_already": []}}),
    ("GET", "/bot/applications"): (RECRUITMENT, {}),
    ("PATCH", "/bot/booster-applications/{app_id}/review"): (RECRUITMENT, {"json": {"approved": True}}),
    ("PATCH", "/bot/advertiser-applications/{app_id}/review"): (RECRUITMENT, {"json": {"approved": True}}),
    ("POST", "/bot/characters/admin-link"): (USERS, {"json": {
        "discord_id": "900000000000000660", "character_name": "Thrall", "character_realm": "Draenor", "region": "EU", "faction": "Horde",
    }}),
    ("DELETE", "/bot/characters/{discord_id}"): (USERS, {}),
    ("POST", "/bot/addon/arrived"): (PAYMENTS, {"json": {"code": coded(ARRIVED, {"character": "Bank-Draenor", "mails": [
        {"sender": "Ana-Draenor", "code": "PAY-NOBODY22", "copper": 50_000, "at": 1_798_600_000}]})}}),
    ("POST", "/bot/addon/arrived/write"): (PAYMENTS, {"json": {"character": "Bank-Draenor", "mails": [
        {"sender": "Ana-Draenor", "code": "PAY-NOBODY22", "copper": 50_000, "at": 1_798_600_000, "arrived_before": 0}]}}),
    ("GET", "/bot/permission"): (CATALOG, {"params": {"permission": CATALOG}}),
}
# Of a customer, a booster or an advertiser, who can only do what is theirs, or of the bot itself.
OF_OTHERS = {
    "GET /bot/raids", "PUT /bot/raids/{number}/message", "PUT /bot/raids/{number}/channel", "POST /bot/raids/{number}/no-channel",
    "GET /bot/notices", "POST /bot/notices/{notification_id}/said",
    # What is theirs in a run. Its leader answers the boosters too, and for an admin test_raid_boosters.py asks for the permission
    *(f"{method} /bot/raids/{{number}}/{what}" for method, what in (
        ("GET", "crew"), ("PUT", "signup"), ("POST", "withdraw"), ("POST", "leader"), ("POST", "boosters/{booster_id}/accept"),
        ("POST", "boosters/{booster_id}/decline"), ("PUT", "boosters/{booster_id}/spec"),
        ("GET", "seat"), ("POST", "seat"), ("POST", "seat/price"), ("POST", "seat/cancel"), ("POST", "seat/absent"),
        ("POST", "seat/wrong"), ("POST", "start"), ("PUT", "report"), ("POST", "wrong"), ("POST", "closing"), ("POST", "close"),
        ("POST", "seats"), ("POST", "move"), ("POST", "cancel"),  # for an admin, with the same permission
    )),
    "GET /bot/services", "GET /bot/quote", "POST /bot/orders", "POST /bot/orders/{order_number}/no-ticket",
    "POST /bot/orders/{order_number}/refund/confirm", "POST /bot/orders/{order_number}/submit-payment",
    "GET /bot/users/{discord_id}/profile", "POST /bot/users/{discord_id}/referral",
    "POST /bot/users/{discord_id}/referral/apply",
    "POST /bot/applications", "GET /bot/applications/of/{discord_id}",
    "PATCH /bot/booster-applications/{app_id}/message", "PATCH /bot/advertiser-applications/{app_id}/message",
    "GET /bot/booster-applications/waiting", "GET /bot/advertiser-applications/waiting",
    "GET /bot/advertiser/orders/{discord_id}", "GET /bot/advertiser/earnings/{discord_id}",
    "POST /booster-payments/bot/confirm", "POST /booster-payments/bot/flag", "GET /booster-payments/bot/pending/{discord_id}",
    "GET /bot/boosters/{discord_id}", "GET /bot/boosters/{discord_id}/orders",
    "GET /bot/boosters/{discord_id}/specialties", "PUT /bot/boosters/{discord_id}/specialties",
    "POST /bot/boosters/{discord_id}/toggle-availability", "PUT /bot/boosters/{discord_id}/availability",
    "PATCH /bot/orders/{order_number}/tracking", "POST /bot/orders/{order_number}/progress",
    "POST /bot/orders/{order_number}/progress/picture", "GET /bot/orders/{order_number}/progress",
    "POST /bot/characters/link", "POST /bot/characters/verify", "GET /bot/characters/{discord_id}",
    "POST /bot/characters/payment-alt",
    "GET /bot/orders/{order_number}", "GET /bot/orders/{order_number}/payment", "POST /bot/tickets/ended", "POST /bot/tickets/closed",
    "GET /bot/orders/{order_number}/hand-over", "POST /bot/orders/{order_number}/handed-over",
    # Each mail of a code of the addon is looked at on its own: test_gold_by_mail
    "GET /bot/addon/hand-overs", "POST /bot/addon/sent",
    # Whoever is in the order, or an admin of the orders: test_same_actions
    "GET /bot/orders/{order_number}/export", "POST /bot/orders/{order_number}/complete",
    "GET /bot/screenshots", "POST /bot/screenshots/{screenshot_id}/message", "DELETE /bot/screenshots/{screenshot_id}/message",
    "POST /bot/orders/{order_number}/start-roll", "POST /bot/orders/{order_number}/roll",
    "GET /bot/orders/{order_number}/rolls", "POST /bot/orders/{order_number}/end-roll",
    "POST /bot/orders/{order_number}/assignment/accept", "POST /bot/orders/{order_number}/assignment/decline",
    "POST /bot/orders/{order_id}/mark-cancellation-dm-sent",
    # A team is built by its leader or by an admin of the orders: test_team_invitations and test_team_recovery
    "POST /bot/orders/{order_number}/invite", "POST /bot/orders/{order_number}/remove", "POST /bot/orders/{order_number}/start",
    "GET /bot/orders/{order_number}/group", "GET /bot/assembly/teams", "GET /bot/assembly/timed-out",
    "POST /bot/assembly/accept/{order_booster_id}", "POST /bot/assembly/decline/{order_booster_id}",
    "POST /bot/assembly/leave/{order_booster_id}", "POST /bot/assembly/delivery/{order_booster_id}",
    "POST /bot/assembly/expiry-told/{order_booster_id}", "POST /bot/assembly/timeout-notify/{order_id}",
}


def _takes_the_key_of_the_bot(route: APIRoute) -> bool:
    waiting = [route.dependant]
    while waiting:
        dependant = waiting.pop()
        if "verify_bot_key" in getattr(dependant.call, "__name__", ""):
            return True
        waiting += dependant.dependencies
    return "/bot/" in route.path


def test_every_route_of_the_bot_is_in_one_of_the_two_lists():
    """A new command of an admin goes in the first one, with its permission: the next test asks for it."""
    routes = {
        f"{method} {route.path}" for route in app.routes if isinstance(route, APIRoute) and _takes_the_key_of_the_bot(route)
        for method in route.methods
    }
    of_the_admins = {" ".join(route) for route in ASKS}
    assert not of_the_admins & OF_OTHERS
    assert routes == of_the_admins | OF_OTHERS


def test_there_is_one_check_of_the_key_of_the_bot():
    """A copy that nobody uses, or that does not take the key of before while it is changed, is found by whoever needs one."""
    from app.routers.bot import verify_bot_key

    checks = {
        (dependency.call.__module__, dependency.call.__name__) for route in app.routes if isinstance(route, APIRoute) and _takes_the_key_of_the_bot(route)
        for dependency in route.dependant.dependencies if "verify_bot_key" in getattr(dependency.call, "__name__", "")
    }
    written = [
        function.name for path in Path(app_package.__file__).parent.rglob("*.py") for function in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)) and "verify_bot_key" in function.name
    ]

    assert checks == {(verify_bot_key.__module__, "verify_bot_key")} and written == ["verify_bot_key"]


@pytest.fixture
def staff(account):  # noqa: F811
    async def add(*granted: str, roles=("customer", "admin"), **values) -> User:
        return await account("Boss", role=UserRole.ADMIN, roles=list(roles), admin_permissions=list(granted), **values)
    return add


def _what(permission: str) -> str:
    return permission.replace("_", " ").lower()


REFUSED = {
    "nobody": "Your Discord account has no profile on the website. Sign in there once, and the owner of the website can give you "
              "permission to {} in Users",
    "not an admin": "Only an admin with permission to {} can do this. The role is given in the Discord server, and the permission in Users, on the website",
    "another permission": "Your admin account has no permission to {}. The owner of the website can give it to you in Users",
    "suspended": "Your account has been suspended",
}


@pytest.mark.parametrize("who", [*REFUSED, "the permission", "all of them"])
@pytest.mark.parametrize("route", ASKS, ids=" ".join)
async def test_it_asks_for_the_permission_of_its_button_on_the_web(route, who, client, staff, db_session):
    """Whoever is refused learns nothing of what they asked for, not even that it does not exist."""
    from app.config import get_settings

    (method, path), (permission, sent) = route, ASKS[route]
    others = [one for one in permissions.ALL_PERMISSIONS if one != permission]
    discord_id = "900000000000000661" if who == "nobody" else (await {
        "not an admin": lambda: staff(permission, roles=("customer", "booster")),
        "another permission": lambda: staff(*others),
        "suspended": lambda: staff(*permissions.ALL_PERMISSIONS, is_banned=True),
        "the permission": lambda: staff(permission),
        "all of them": lambda: staff(*permissions.ALL_PERMISSIONS),
    }[who]()).discord_id
    body = {key: discord_id if value == "{}" else value for key, value in sent.get("json", {}).items()}
    for name, value in {"order_number": "WOW-NONE", "app_id": GONE, "discord_id": "900000000000000662"}.items():
        path = path.replace(f"{{{name}}}", value)

    answer = await client.request(
        method, path, headers={"X-Bot-Key": get_settings().bot_api_key}, json=body or None,
        params={**sent.get("params", {}), **({} if discord_id in body.values() else {"admin_discord_id": discord_id})},
    )

    if who in REFUSED:
        assert (answer.status_code, answer.json()["detail"]) == (403, REFUSED[who].format(_what(permission)))
    else:
        assert answer.status_code in (200, 404), answer.text


@pytest.mark.parametrize("route", ASKS, ids=" ".join)
async def test_the_key_of_the_bot_comes_first(route, client, admin_user):
    """Knowing the Discord id of an admin opens nothing."""
    (method, path), (_, sent) = route, ASKS[route]
    for name, value in {"order_number": "WOW-NONE", "app_id": GONE, "discord_id": "900000000000000662"}.items():
        path = path.replace(f"{{{name}}}", value)
    body = {key: admin_user.discord_id if value == "{}" else value for key, value in sent.get("json", {}).items()}

    answer = await client.request(
        method, path, headers={"X-Bot-Key": "another"}, json=body or None,
        params={**sent.get("params", {}), "admin_discord_id": admin_user.discord_id},
    )

    assert answer.status_code == 401, answer.text


@pytest.mark.parametrize("change, permission", [
    ({"status": "cancelled"}, ORDERS), ({"booster_discord_id": "1"}, ORDERS), ({"status": "rolling"}, ORDERS),
    ({"total_gold": 5}, PAYMENTS),
], ids=str)
async def test_the_web_asks_for_another_permission_for_the_gold(change, permission, client, staff, bot_client):
    """The price is in Record Payment, and the rest in the page of the order."""
    allowed, other = await staff(permission), await staff(*{ORDERS, PAYMENTS} - {permission})

    async def ask(who: User, sent: dict) -> int:
        return (await bot_client.patch("/bot/orders/WOW-NONE", params={"admin_discord_id": who.discord_id}, json=sent)).status_code

    assert (await ask(allowed, change), await ask(other, change)) == (404, 403)
    both = {"status": "confirmed", "total_gold": 5}
    assert [await ask(who, both) for who in (allowed, other, await staff(ORDERS, PAYMENTS))] == [403, 403, 404]


# ------------------------------------------------------------------------------- what the bot does by itself


@pytest.fixture
def alone(client):
    """The bot, when no admin has typed anything."""
    from app.config import get_settings

    async def patch(order: Order, **change):
        return await client.patch(
            f"/bot/orders/{order.order_number}", headers={"X-Bot-Key": get_settings().bot_api_key}, json=change,
        )
    return patch


async def test_the_bot_keeps_the_ticket_and_starts_an_order_that_has_its_booster(
    alone, bought, customer_user, db_session,  # noqa: F811
):
    order = await bought(customer_user, status=OrderStatus.CONFIRMED)
    ticket = channel_id()

    assert (await alone(order, status="in_progress", discord_channel_id=ticket)).status_code == 200
    assert (await alone(order, discord_channel_id=None, deleted_channel_id=ticket)).status_code == 200

    await db_session.refresh(order)
    assert (order.status, order.discord_channel_id) == (OrderStatus.IN_PROGRESS, None)
    started = await db_session.scalar(select(OrderTransitionHistory).where(
        OrderTransitionHistory.order_id == order.id, OrderTransitionHistory.to_value == "in_progress",
    ))
    assert (started.actor_type.value, started.actor_id) == ("system", None)


@pytest.mark.parametrize("change", [
    {"status": "cancelled"}, {"status": "completed"}, {"status": "confirmed"}, {"status": "rolling"}, {"total_gold": 5},
    {"reason": WHY}, {"status": "in_progress", "booster_discord_id": "900000000000100002"},
    {"discord_channel_id": "5", "status": "cancelled"},
], ids=str)
async def test_everything_else_needs_somebody(change, alone, bought, customer_user, db_session):  # noqa: F811
    order = await bought(customer_user)

    refused = await alone(order, **change)

    assert refused.status_code == 403, refused.text
    await db_session.refresh(order)
    assert (order.status, order.total_gold, order.discord_channel_id) == (OrderStatus.IN_PROGRESS, 200_000, None)


# --------------------------------------------------------------------------------------- who did it, written


async def _history(db_session, order: Order, kind: str = "status") -> list[tuple]:
    rows = await db_session.scalars(select(OrderTransitionHistory).where(
        OrderTransitionHistory.order_id == order.id,
    ).order_by(OrderTransitionHistory.created_at))
    return [
        (row.from_value, row.to_value, row.actor_type.value, row.actor_id) for row in rows if row.transition_type.value == kind
    ]


async def _audit(db_session, order: Order, action: str) -> list[AuditLog]:
    return list(await db_session.scalars(select(AuditLog).where(
        AuditLog.action == action, AuditLog.resource_name.startswith(order.order_number),
    )))


async def test_completing_it_leaves_the_same_as_on_the_web(
    bot_client, admin_client, admin_user, bought, customer_user, db_session,  # noqa: F811
):
    here, there = await bought(customer_user), await bought(customer_user)

    assert (await bot_client.patch(f"/bot/orders/{here.order_number}", json={"status": "completed"})).status_code == 200
    assert (await admin_client.post(f"/orders/{there.id}/complete")).status_code == 200

    for order in (here, there):
        await db_session.refresh(order)
    assert (here.current_step, here.version) == (there.current_step, there.version) and here.current_step.value == "completed"
    for kind in ("status", "step"):
        assert await _history(db_session, here, kind) == await _history(db_session, there, kind) != []
    assert await _history(db_session, here) == [("in_progress", "completed", "admin", admin_user.id)]
    written, = await _audit(db_session, here, "order_completed")
    assert (written.user_name, written.user_id, written.details["source"]) == ("TestAdmin", admin_user.id, "discord")


async def test_cancelling_it_keeps_the_notes_and_says_who_and_why(
    bot_client, admin_user, bought, customer_user, db_session,  # noqa: F811
):
    order = await bought(customer_user, notes=NOTES)

    cancelled = await bot_client.patch(f"/bot/orders/{order.order_number}", json={"status": "cancelled", "reason": f" {WHY} "})

    assert cancelled.status_code == 200, cancelled.text
    await db_session.refresh(order)
    assert (order.status, order.notes) == (OrderStatus.CANCELLED, NOTES)
    assert await _history(db_session, order) == [("in_progress", "cancelled", "admin", admin_user.id)]
    written, = await _audit(db_session, order, "order_cancelled")
    assert (written.user_name, written.details["reason"]) == ("TestAdmin", WHY)


@pytest.mark.parametrize("status", ["cancelled", "completed"])
async def test_an_order_that_has_ended_already_is_not_ended_again(status, bot_client, bought, customer_user, db_session):  # noqa: F811
    """The deadline or another admin can come first: it said that it was done, and the reason was written nowhere."""
    order = await bought(customer_user, status=OrderStatus(status))

    refused = await bot_client.patch(f"/bot/orders/{order.order_number}", json={"status": status, "reason": WHY})

    assert (refused.status_code, refused.json()["detail"]) == (409, f"This order is already {status}")
    assert await _history(db_session, order) == []


@pytest.mark.parametrize("where", ["discord", "web"])
@pytest.mark.parametrize("reason", [WHY, None])
async def test_the_bot_tells_everybody_why_wherever_it_was_cancelled(
    reason, where, bot_client, admin_client, bought, customer_user,  # noqa: F811
):
    order = await bought(customer_user, notes=NOTES, discord_channel_id=channel_id(number=7))
    if where == "discord":
        answer = await bot_client.patch(f"/bot/orders/{order.order_number}", json={
            "status": "cancelled", **({"reason": reason} if reason else {}),
        })
    elif reason:
        answer = await admin_client.post(f"/admin/orders/{order.id}/override-status", json={"status": "cancelled", "reason": reason})
    else:
        answer = await admin_client.patch(f"/orders/{order.id}", json={"status": "cancelled"})
    assert answer.status_code == 200, answer.text

    listed = (await bot_client.get("/bot/orders", params={"status": "cancelled"})).json()["orders"]
    tickets = (await bot_client.post("/bot/tickets/ended", json={"tickets": [
        {"channel_id": order.discord_channel_id, "order_number": order.order_number},
    ]})).json()["tickets"]

    assert next(one for one in listed if one["order_number"] == order.order_number)["cancel_reason"] == reason
    assert [one["cancel_reason"] for one in tickets] == [reason]


async def test_assigning_it_writes_who_did_it(bot_client, admin_user, bought, customer_user, booster2_user, db_session):  # noqa: F811
    order = await bought(customer_user, status=OrderStatus.CONFIRMED, booster_id=None, started_at=None)

    async def name(discord_id: str) -> None:
        answer = await bot_client.patch(f"/bot/orders/{order.order_number}", json={
            "booster_discord_id": discord_id, "status": "in_progress",
        })
        assert answer.status_code == 200, answer.text

    await name(booster2_user.discord_id)
    assert await _history(db_session, order) == [("confirmed", "in_progress", "admin", admin_user.id)]
    written, = await _audit(db_session, order, "order_assigned")
    assert (written.user_name, written.details["booster_name"]) == ("TestAdmin", "TestBooster2")

    await name(booster2_user.discord_id)  # they have it already: nothing changes
    assert len(await _audit(db_session, order, "order_assigned")) == 1
    await name("900000000000100002")
    changed, = await _audit(db_session, order, "order_reassigned")
    assert (changed.user_name, changed.details["old_booster_name"], changed.details["new_booster_name"]) == (
        "TestAdmin", "TestBooster2", "TestBooster",
    )


async def test_the_price_and_the_gold_write_who_did_it(bot_client, admin_user, bought, customer_user, db_session):  # noqa: F811
    order = await bought(customer_user, 0, gold_paid=0, status=OrderStatus.PENDING, booster_id=None, started_at=None)

    priced = await bot_client.patch(f"/bot/orders/{order.order_number}", json={"total_gold": 90_000})
    paid = await bot_client.post("/bot/transactions", json={
        "order_number": order.order_number, "gold_amount": 90_000, "character_received": "Bank", "realm_received": "Draenor", "without_code": True,
        "arrived_before": 0,
        "confirmed_by_discord_id": admin_user.discord_id,
    })

    assert (priced.status_code, paid.json().get("order_status")) == (200, "confirmed"), paid.text
    assert await _history(db_session, order) == [("pending", "confirmed", "admin", admin_user.id)]
    assert await db_session.scalar(select(Transaction.confirmed_by).where(Transaction.order_id == order.id)) == admin_user.id
    price, = await _audit(db_session, order, "order_price_set")
    gold, = await _audit(db_session, order, "payment_received")
    assert (price.user_name, gold.user_name, gold.details["gold_amount"]) == ("TestAdmin", "TestAdmin", 90_000)


@pytest.mark.parametrize("source, path", [("web", "/transactions"), ("discord", "/bot/transactions")])
@pytest.mark.parametrize("type, action", [
    ("payment", "payment_received"), ("refund", "refund_issued"), ("payout", "payout_made"),
])
async def test_a_movement_by_hand_writes_who_did_it_on_both_sides(
    type, action, source, path, bot_client, admin_client, admin_user, bought, customer_user, db_session,  # noqa: F811
):
    """The web wrote only the change of the price, and not the gold."""
    order = await bought(customer_user, gold_paid=50_000, status=OrderStatus.COMPLETED if type == "payout" else OrderStatus.IN_PROGRESS)

    answer = await (admin_client if source == "web" else bot_client).post(path, json={
        "order_number": order.order_number, "gold_amount": 20_000, "arrived_before": 0 if type == "payout" else 50_000, "type": type, "character_received": "Bank",
        "realm_received": "Draenor", "payment_code": order.verification_code, **({"confirmed_by_discord_id": admin_user.discord_id} if source == "discord" else {}),
    })

    assert answer.status_code == 200, answer.text
    entry, = await db_session.scalars(select(AuditLog).where(AuditLog.resource_name.startswith(order.order_number)))
    moved = await db_session.scalar(select(Transaction.id).where(Transaction.order_id == order.id))
    assert (entry.action, entry.user_id, entry.user_name, entry.user_role) == (action, admin_user.id, "TestAdmin", "admin")
    assert (entry.resource_type, entry.resource_id, entry.resource_name) == (
        "transaction", str(moved), f"{order.order_number} - 20000g",
    )
    assert entry.details == {"source": source, "gold_amount": 20_000}


async def test_a_movement_that_changes_the_price_writes_both(admin_client, bought, customer_user, db_session):  # noqa: F811
    order = await bought(customer_user, gold_paid=0, status=OrderStatus.PENDING, booster_id=None, started_at=None)

    answer = await admin_client.post("/transactions", json={
        "order_id": str(order.id), "gold_amount": 90_000, "total_gold": 90_000, "arrived_before": 0, "character_received": "Bank",
        "realm_received": "Draenor", "without_code": True,
    })

    assert answer.status_code == 200, answer.text
    gold, = await _audit(db_session, order, "payment_received")
    price, = await _audit(db_session, order, "order_price_set")
    assert (gold.details["gold_amount"], price.details["new_total_gold"]) == (90_000, 90_000)


async def test_linking_the_character_of_somebody_writes_who_did_it(bot_client, db_session):
    linked = await bot_client.post("/bot/characters/admin-link", json={
        "discord_id": "900000000000000663", "character_name": "Thrall", "character_realm": "Draenor", "region": "EU", "faction": "Horde",
    })

    assert linked.status_code == 200, linked.text
    assert (await bot_client.delete("/bot/characters/900000000000000663")).status_code == 200
    written = await db_session.scalars(
        select(AuditLog).where(AuditLog.resource_id == "900000000000000663").order_by(AuditLog.created_at)
    )
    assert [(row.action, row.user_name, row.resource_name) for row in written] == [
        ("character_linked", "TestAdmin", "Thrall-Draenor"), ("character_unlinked", "TestAdmin", "Thrall-Draenor"),
    ]


async def test_the_applications_are_the_ones_of_the_panel(bot_client, admin_client):
    """The command asked for a page that wants a session, and always said that there were none."""
    sent = await bot_client.post("/bot/applications", json={**asks("booster"), "discord_id": "900000000000000664", "discord_username": "Applicant"})
    assert sent.status_code == 200, sent.text

    for asked in ({}, {"status": "pending"}, {"status": "approved"}):
        in_discord = await bot_client.get("/bot/applications", params=asked)
        assert in_discord.json()["boosters"]["applications"] == (await admin_client.get("/admin/booster-applications", params=asked)).json()[:10]
    waiting = (await bot_client.get("/bot/applications", params={"status": "pending"})).json()["boosters"]["applications"]
    assert "900000000000000664" in [one["discord_id"] for one in waiting]


# --------------------------------------------------------------------------------------------- who boosts


HOW = (
    "They are not a booster on the website, so they cannot have an order. They can apply (/apply-booster, or Join Team on the "
    "website), or an admin can give them the Booster role in Users"
)


@pytest.fixture
async def named(request, account):  # noqa: F811
    if request.param == "nobody":
        return "900000000000000665", HOW
    values = {"a customer": {}, "suspended": {"roles": ["customer", "booster"], "role": UserRole.BOOSTER, "is_banned": True}}
    who = await account("Named", **values[request.param])
    return who.discord_id, HOW if request.param == "a customer" else "Cannot assign a booster whose account is suspended"


@pytest.mark.parametrize("status", ["pending", "confirmed", "rolling", "in_progress"])
@pytest.mark.parametrize("named", ["nobody", "a customer", "suspended"], indirect=True)
async def test_only_a_booster_can_be_assigned_and_nobody_becomes_one(
    named, status, bot_client, bought, customer_user, db_session,  # noqa: F811
):
    """Any member of the server got the role, and an account if they had none."""
    discord_id, reason = named
    order = await bought(customer_user, status=OrderStatus(status), booster_id=None)
    before = await db_session.scalar(select(User.roles).where(User.discord_id == discord_id))

    refused = await bot_client.patch(f"/bot/orders/{order.order_number}", json={
        "booster_discord_id": discord_id, "status": "in_progress" if status == "confirmed" else status,
    })

    assert (refused.status_code, refused.json()["detail"]) == (400, reason)
    await db_session.refresh(order)
    assert (order.status.value, order.booster_id) == (status, None)
    assert await db_session.scalar(select(User.roles).where(User.discord_id == discord_id)) == before
    assert await db_session.scalar(select(OrderBooster.id).where(OrderBooster.order_id == order.id)) is None


async def test_the_commands_of_a_team_say_the_same(bot_client, bought, customer_user, booster_user, account, db_session):  # noqa: F811
    from app.models.order import AssemblyStatus

    order = await bought(
        customer_user, status=OrderStatus.CONFIRMED, required_boosters=3, assembly_status=AssemblyStatus.ASSEMBLING,
    )
    db_session.add(OrderBooster(
        order_id=order.id, booster_id=booster_user.id, role=BoosterRole.LEAD, status=OrderBoosterStatus.ACTIVE, game_role="tank",
    ))
    await db_session.commit()
    who = await account("Customer")

    invited = await bot_client.post(f"/bot/orders/{order.order_number}/invite", json={
        "booster_discord_ids": [who.discord_id], "invited_by_discord_id": booster_user.discord_id,
    })
    leads = await bot_client.post(f"/bot/orders/{order.order_number}/leader", json={
        "booster_discord_id": who.discord_id, "changed_by_discord_id": "900000000000100003",
    })

    assert [one["error"] for one in invited.json()["errors"]] == [HOW]
    assert (leads.status_code, leads.json()["detail"]) == (409, HOW)
    await db_session.refresh(who)
    assert who.roles == ["customer"]
