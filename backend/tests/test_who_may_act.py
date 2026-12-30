"""An admin acts on what is of others with the permission of the page where the panel shows it, on the web as in Discord.

Covers:
- Every route that needs a session asks for a permission, asks for it when it is not theirs, or is of whoever uses it: a new
  one has to say which
- The role of admin alone neither changes nor reads an order, a team, a shift or a dispute of others, and the refusal says what
  is missing and who gives it
- An admin who is also the booster, the leader or the customer keeps what that is, with its rules and written as that
- The list of the orders has the ones of everybody only for who manages them
- Everything in Partners is for who connects the platform to other services, and the Audit Log for who reads it

What the commands of Discord ask for is in test_discord_admins.py.
"""

from __future__ import annotations

import ast
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.routing import APIRoute
from sqlalchemy import select

import app as package
from app import permissions
from app.main import app
from app.models.operations import BoosterShift, Dispute, DisputeCategory
from app.models.order import BoosterRole, BoostStep, OrderBooster, OrderBoosterStatus, OrderStatus, OrderTransitionHistory
from app.models.user import User, UserRole
from app.services.auth import get_current_user
from tests.test_disputes import VALID_PNG
from tests.test_friend_reward import account, bought, web  # noqa: F401  fixtures
from tests.test_roll_expiry import _now

pytestmark = pytest.mark.asyncio(loop_scope="session")

ORDERS, PAYMENTS = permissions.MANAGE_ORDERS, permissions.MANAGE_PAYMENTS
APP = Path(package.__file__).resolve().parent


def _why(permission: str) -> str:
    what = "manage partners" if permission == permissions.MANAGE_SYSTEM else permission.replace("_", " ").lower()
    return f"Your admin account has no permission to {what}. The owner of the website can give it to you in Users"


# ------------------------------------------------------------------------------------------ the three kinds

# Somebody else uses these too, for what is theirs. For what is not, an admin needs this permission. {order} and the others are
# the things of `things`, and none of them is of the admin.
SHIFT = {"start_time": "2027-01-01T10:00:00", "end_time": "2027-01-01T12:00:00"}
PICTURE = {"file": ("p.png", VALID_PNG, "image/png")}
ASKS = {
    ("GET", "/orders/{order_id}"): (ORDERS, {}),
    ("GET", "/orders/lookup/{order_number}"): (ORDERS, {}),
    ("GET", "/orders/{order_id}/boosters"): (ORDERS, {}),
    ("GET", "/orders/{order_id}/history"): (ORDERS, {}),
    ("POST", "/orders/{order_id}/complete"): (ORDERS, {}),
    ("GET", "/orders/{order_id}/tracking"): (ORDERS, {}),
    ("PATCH", "/orders/{order_id}/tracking"): (ORDERS, {"json": {"step": "preparing"}}),
    ("GET", "/orders/{order_id}/eta"): (ORDERS, {}),
    ("GET", "/customer/orders/{order_id}/progress"): (ORDERS, {}),
    ("GET", "/orders/{order_id}/screenshots"): (ORDERS, {}),
    ("POST", "/orders/{order_id}/screenshots"): (ORDERS, {"files": PICTURE}),
    ("DELETE", "/orders/{order_id}/screenshots/{screenshot_id}"): (ORDERS, {}),
    ("GET", "/orders/{team_id}/team"): (ORDERS, {}),
    ("POST", "/orders/{team_id}/team/invite"): (ORDERS, {"json": {"booster_id": "{guest}", "role": "healer"}}),
    ("POST", "/orders/{team_id}/team/{member_id}/remove"): (ORDERS, {}),
    ("POST", "/orders/{team_id}/team/leader"): (ORDERS, {"json": {"booster_id": "{guest}"}}),
    ("GET", "/transactions/order/{order_number}"): (PAYMENTS, {}),
    ("POST", "/operations/shifts"): (ORDERS, {"json": SHIFT, "params": {"booster_id": "{guest}"}}),
    ("PATCH", "/operations/shifts/{shift_id}"): (ORDERS, {"json": {"max_orders": 2}}),
    ("DELETE", "/operations/shifts/{shift_id}"): (ORDERS, {}),
    ("GET", "/operations/disputes/{dispute_id}"): (ORDERS, {}),
    ("POST", "/operations/disputes"): (ORDERS, {"json": {
        "order_id": "{order}", "category": "timing", "subject": "Late", "description": "It never started",
    }}),
    ("POST", "/operations/disputes/{dispute_id}/messages"): (ORDERS, {"json": {"message": "We look at it"}}),
    ("POST", "/operations/disputes/{dispute_id}/evidence"): (ORDERS, {"files": PICTURE}),
    ("POST", "/advertiser/orders"): (ORDERS, {"json": {
        "customer_discord_id": "900000000000100001", "character_name": "Thrall", "character_realm": "Draenor", "region": "eu",
        "faction": "horde", "total_gold": 5,
    }}),
}
# The same rule, with an answer of its own: the test of each one is under this.
IN_THEIR_WAY = {
    "GET /orders": "with the permission, the orders of everybody. Without it, theirs",
    "GET /orders/": "with the permission, the orders of everybody. Without it, theirs",
    # test_raid_boosters.py: test_nobody_else_answers
    **dict.fromkeys((
        "POST /booster/raids/{number}/boosters/{booster_id}/accept", "POST /booster/raids/{number}/boosters/{booster_id}/decline",
        "PUT /booster/raids/{number}/boosters/{booster_id}/spec",
        "POST /booster/raids/{number}/start", "PUT /booster/raids/{number}/report",  # test_raid_night.py: test_who_starts_and_reports_it
    ), "the leader of the run, and the admins of the orders"),
    # test_raid_boosters.py: test_only_an_admin_of_the_orders_changes_the_run
    **{f"POST /booster/raids/{{number}}/{what}": "the admins of the orders" for what in ("leader", "seats", "move", "cancel")},
    # test_raid_night.py: test_an_admin_reads_what_goes_back_and_what_each_one_earns, test_who_leads_it_does_not_close_it
    **{f"POST /booster/raids/{{number}}/{what}": "the admins of the orders" for what in ("closing", "close")},
}
OF_WHOEVER_ASKS = {
    "their account": (
        "GET /auth/me", "PATCH /auth/me", "PUT /booster/specialties", "PATCH /admin/me/walkthrough", "POST /admin/me/walkthrough/reset",
    ),
    "what every booster sees before they take an order": (
        "GET /orders/queue", "GET /orders/recommended", "GET /orders/rolling/active", "GET /orders/{order_id}/rolls",
    ),
    "their own work: an admin can play too": (
        "GET /orders/assigned", "GET /orders/my-earnings", "GET /orders/my-performance", "GET /orders/my-performance/trends",
        "GET /orders/my-performance/percentiles", "POST /orders/{order_id}/roll", "POST /orders/{order_id}/accept-assignment",
        "POST /orders/{order_id}/decline-assignment", "GET /operations/shifts/my",
        "GET /booster/raids", "GET /booster/raids/{number}/crew", "PUT /booster/raids/{number}/signup", "POST /booster/raids/{number}/withdraw",
        "POST /booster/raids/{number}/wrong",
    ),
    "only the leader of the team": ("POST /orders/{order_id}/team/start",),
    "only the customer of the order": (
        "POST /orders", "POST /orders/", "POST /orders/{order_id}/submit-payment", "POST /orders/{order_id}/cancel",
        "POST /orders/{order_id}/refund/confirm", "POST /customer/reviews", "PUT /customer/reviews/{review_id}",
        "GET /customer/orders/{order_id}/has-review", "GET /customer/orders/{order_id}/review",
        *(f"{method} /raids/{{number}}/{what}" for method, what in (
            ("GET", "seat"), ("POST", "seat"), ("POST", "seat/price"), ("POST", "seat/cancel"), ("POST", "seat/absent"),
            ("POST", "seat/wrong"),
        )),
    ),
    "theirs as a customer": (
        "GET /customer/stats", "GET /customer/tier", "GET /customer/tier/history", "GET /customer/discount-preview",
        "GET /customer/loyalty-balance", "GET /customer/milestones", "GET /customer/characters", "POST /customer/characters",
        "PATCH /customer/characters/{character_id}", "DELETE /customer/characters/{character_id}", "GET /customer/referral",
        "POST /customer/referral/apply", "GET /customer/referral/check", "GET /customer/favorites", "POST /customer/favorites",
        "DELETE /customer/favorites/{favorite_id}", "POST /customer/favorites/{favorite_id}/reorder",
        "GET /marketing/affiliate/me", "GET /marketing/affiliate/balance", "POST /marketing/affiliate/enroll",
        "POST /marketing/affiliate/custom-code", "POST /marketing/affiliate/track-referral",
        "POST /marketing/events/rewards/{reward_id}/claim", "GET /operations/disputes/my",
    ),
    "only the advertiser of the order": ("POST /orders/{order_id}/handed-over", "GET /addon/hand-overs"),
    "each mail of the code of the addon, by the rules of its button": ("POST /addon/sent",),
    "their notices": (
        "GET /notifications", "GET /notifications/unread-count", "POST /notifications/{notification_id}/read",
        "POST /notifications/read-all", "DELETE /notifications/{notification_id}", "POST /push/subscribe",
        "DELETE /push/unsubscribe", "GET /push/subscriptions", "PATCH /push/subscriptions/{subscription_id}",
        "DELETE /push/subscriptions/{subscription_id}",
    ),
    "their application": (
        "GET /booster-applications/check/{discord_id}", "GET /advertiser-applications/check/{discord_id}",
        "POST /booster-applications", "POST /advertiser-applications",
    ),
    "the gold that they get": (
        "GET /booster-payments/my-payments", "GET /booster-payments/my-history", "POST /booster-payments/{payment_id}/flag-amount",
        "POST /booster-payments/confirm", "GET /advertiser-payments/my-payments", "POST /advertiser-payments/confirm",
        "GET /advertiser/orders", "GET /advertiser/commission-pipeline", "GET /advertiser/earnings", "GET /advertiser/tier",
        "GET /advertiser/tier/history",
    ),
}


def _dependencies(route: APIRoute) -> list:
    waiting, found = [route.dependant], []
    while waiting:
        dependant = waiting.pop()
        found.append(dependant.call)
        waiting += dependant.dependencies
    return found


def _asks_first(route: APIRoute) -> bool:
    """With require_permission: before anything of the route is read."""
    return any(getattr(call, "__qualname__", "").startswith("require_permission.") for call in _dependencies(route))


def test_every_route_with_a_session_says_who_can_use_it():
    """A new one goes in one of the lists, or asks for its permission in its dependencies."""
    routes = {
        f"{method} {route.path}" for route in app.routes if isinstance(route, APIRoute) and not _asks_first(route)
        and get_current_user in _dependencies(route) for method in route.methods
    }
    asks = {f"{method} {path.replace('{team_id}', '{order_id}')}" for method, path in ASKS} - {
        "POST /orders/{order_id}/team/{member_id}/remove",
    } | {"POST /orders/{order_id}/team/{member_id}/{action}"}  # the other actions are of whoever was invited
    of_whoever_asks = {route for routes in OF_WHOEVER_ASKS.values() for route in routes}
    assert not of_whoever_asks & (asks | set(IN_THEIR_WAY))
    assert routes == asks | of_whoever_asks | set(IN_THEIR_WAY)


# Where the role alone says something, and what. Anywhere else it would be a door without its permission.
ONLY_THE_ROLE = {
    "services/auth.py": {"refuse_unless_booster", "get_admin_user", "get_advertiser_or_admin"},  # who enters a part of the web
    "permissions.py": {"has_permission", "why_not", "refuse_unless_can"},
    "services/assignment_service.py": {"why_unfit"},  # an admin can be named as the booster
    "services/raid_runs.py": {"why_not_play"},  # or as the leader of a run
    "services/order_service.py": {"who_earns"},  # an admin who books earns nothing
    "routers/admin/users.py": {"update_user", "update_admin_permissions", "ban_user", "_refuse_to_delete"},  # who it is done to
    "routers/advertiser_payments.py": {"_start_payout"}, "routers/booster_payments.py": {  # who gets it, or their own pages
        "_prepare_payment", "get_my_payments", "get_my_history",
    },
    "services/booster_payouts.py": {"_whom_it_pays"},  # and who gets one that is paid by hand
    "routers/bot.py": {  # their own availability and orders, and /admin complete for what is not theirs
        "complete_bot_order", "toggle_booster_availability", "set_booster_availability", "get_booster_info", "get_booster_orders",
        "bot_roll_on_order",
    },
    # An admin can have shifts of their own, and is told that they cannot open a dispute: for anybody else the order is not there
    "routers/operations.py": {"create_shift", "create_dispute"},
    "main.py": {"health_check"},  # it reads nothing of anybody
}


def _with_the_role(path: Path) -> set[str]:
    return {
        function.name for function in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)) for call in ast.walk(function)
        if isinstance(call, ast.Call) and getattr(call.func, "id", "") == "has_role"
        and [getattr(argument, "value", None) for argument in call.args[1:]] == ["admin"]
    }


def test_the_role_of_admin_alone_opens_nothing_else():
    found = {str(path.relative_to(APP)).replace("\\", "/"): _with_the_role(path) for path in APP.rglob("*.py")}
    assert {path: functions for path, functions in found.items() if functions} == ONLY_THE_ROLE


# ------------------------------------------------------------------------------------- what is not theirs


@pytest.fixture
def staff(account):  # noqa: F811
    async def add(*granted: str, also: tuple = (), **values) -> User:
        return await account(
            "Boss", role=UserRole.ADMIN, roles=["customer", "admin", *also], admin_permissions=list(granted), **values,
        )
    return add


@pytest.fixture
async def things(account, bought, customer_user, booster_user, web, db_session):  # noqa: F811
    """An order that plays, a team that is being built, a shift, a picture and a dispute, of other people."""
    order = await bought(customer_user, current_step=BoostStep.WAITING)
    disputed = await bought(customer_user)
    team = await bought(customer_user, required_boosters=3, status=OrderStatus.CONFIRMED, assembly_status="ASSEMBLING")
    guest, mate = [await account(name, role=UserRole.BOOSTER, roles=["customer", "booster"]) for name in ("Guest", "Mate")]
    member = OrderBooster(order_id=team.id, booster_id=mate.id, role=BoosterRole.MDPS, status=OrderBoosterStatus.ACCEPTED)
    shift = BoosterShift(booster_id=booster_user.id, start_time=_now(), end_time=_now() + timedelta(hours=2), max_orders=3)
    dispute = Dispute(
        order_id=disputed.id, customer_id=customer_user.id, category=DisputeCategory.TIMING, subject="Late", description="Never started",
    )
    db_session.add_all([
        OrderBooster(order_id=order.id, booster_id=booster_user.id, role=BoosterRole.LEAD, status=OrderBoosterStatus.ACTIVE),
        OrderBooster(order_id=team.id, booster_id=booster_user.id, role=BoosterRole.LEAD, status=OrderBoosterStatus.ACTIVE),
        member, shift, dispute,
    ])
    await db_session.commit()
    picture = await web(booster_user, "POST", f"/orders/{order.id}/screenshots", files=PICTURE)
    assert picture.status_code == 200, picture.text
    return {
        "order_id": order.id, "order": order.id, "order_number": order.order_number, "team_id": team.id, "member_id": member.id,
        "guest": guest.id, "shift_id": shift.id, "dispute_id": dispute.id, "screenshot_id": picture.json()["id"],
    }


def _filled(value, things: dict):
    if isinstance(value, dict):
        return {name: _filled(inside, things) for name, inside in value.items()}
    return value.format(**things) if isinstance(value, str) else value


@pytest.mark.parametrize("has_it", [False, True], ids=["another permission", "the permission"])
@pytest.mark.parametrize("route", ASKS, ids=" ".join)
async def test_what_is_of_others_asks_for_the_permission_of_its_page(route, has_it, web, staff, things, db_session):  # noqa: F811
    (method, path), (permission, sent) = route, ASKS[route]
    others = [one for one in permissions.ALL_PERMISSIONS if one != permission]
    boss = await staff(*([permission] if has_it else others))

    answer = await web(boss, method, _filled(path, things), **{**_filled(
        {name: value for name, value in sent.items() if name != "files"}, things,
    ), **({"files": sent["files"]} if "files" in sent else {})})

    if has_it:
        assert answer.status_code == 200, answer.text
    else:
        assert (answer.status_code, answer.json()["detail"]) == (403, _why(permission))


@pytest.mark.parametrize("path", ["/orders", "/orders/"])
async def test_the_list_has_the_orders_of_everybody_only_for_who_manages_them(path, web, staff, bought, things):  # noqa: F811
    manager, clerk = await staff(ORDERS), await staff(PAYMENTS)
    own = await bought(clerk)

    async def listed(who: User) -> list[dict]:
        answer = await web(who, "GET", path, params={"page_size": 100})
        assert answer.status_code == 200, answer.text
        return answer.json()["orders"]

    assert [one["id"] for one in await listed(clerk)] == [str(own.id)]
    everybody = await listed(manager)
    assert {str(things["order_id"]), str(own.id)} <= {one["id"] for one in everybody}
    team = next(one for one in everybody if one["id"] == str(things["team_id"]))
    assert len(team["order_boosters"]) == 2


async def test_a_command_that_moves_an_order_asks_for_it_too(client, bot_client, staff, things):
    clerk, number = await staff(PAYMENTS), things["order_number"]

    moved = await bot_client.patch(f"/bot/orders/{number}/tracking", json={"step": "preparing", "discord_id": clerk.discord_id})

    assert (moved.status_code, moved.json()["detail"]) == (403, _why(ORDERS))
    boss = await staff(ORDERS)
    moved = await bot_client.patch(f"/bot/orders/{number}/tracking", json={"step": "preparing", "discord_id": boss.discord_id})
    assert moved.status_code == 200, moved.text


async def test_a_note_for_the_admins_is_only_for_the_ones_who_can_read_it(web, staff, db_session, bought):  # noqa: F811
    """An admin who bought the order is its customer in the dispute, and reads and writes as one."""
    clerk = await staff(PAYMENTS)
    order = await bought(clerk)
    dispute = Dispute(order_id=order.id, customer_id=clerk.id, category=DisputeCategory.TIMING, subject="Late", description="Never started")
    db_session.add(dispute)
    await db_session.commit()
    path, note = f"/operations/disputes/{dispute.id}", {"message": "They are late again", "is_internal": True}
    assert (await web(await staff(ORDERS), "POST", f"{path}/messages", json=note)).status_code == 200

    refused = await web(clerk, "POST", f"{path}/messages", json=note)
    read = await web(clerk, "GET", path)

    assert (refused.status_code, refused.json()["detail"]) == (403, _why(ORDERS))
    assert (read.status_code, read.json()["messages"], read.json()["team"]) == (200, [], None)
    assert (await web(clerk, "POST", f"{path}/messages", json={"message": "Any news?"})).status_code == 200


# ------------------------------------------------------------------------------------ what connects it to others

NOTHING = str(uuid.uuid4())
OUTSIDE = {
    "/admin/partners": permissions.MANAGE_SYSTEM, "/admin/audit-logs": permissions.VIEW_AUDIT_LOGS,
}
CONNECTS = sorted(
    (method, route.path, permission) for start, permission in OUTSIDE.items() for route in app.routes
    if isinstance(route, APIRoute) and route.path.startswith(start) for method in route.methods
)


def test_the_two_pages_have_all_their_routes():
    """The list, one, making it, changing it and turning it off: none of them is left out."""
    assert [sum(path.startswith(start) for _, path, _ in CONNECTS) for start in OUTSIDE] == [4, 4]


@pytest.mark.parametrize("method, path, permission", CONNECTS, ids=lambda value: value)
async def test_what_connects_the_platform_asks_for_its_own_permission(method, path, permission, web, staff):  # noqa: F811
    path = path.replace("{partner_id}", NOTHING)
    everything_else = await staff(*(one for one in permissions.ALL_PERMISSIONS if one != permission))

    refused = await web(everything_else, method, path)
    allowed = await web(await staff(permission), method, path)

    assert (refused.status_code, refused.json()["detail"]) == (403, _why(permission))
    # Without a body, or of something that is not there: whoever has the permission gets to that
    assert allowed.status_code in (200, 404, 422), allowed.text


# ------------------------------------------------------------------------------------------- what is theirs


async def test_an_admin_who_is_the_booster_works_as_one(web, staff, bought, customer_user, db_session):  # noqa: F811
    """Each stage at its time and the end at the last one, written as what they are: its booster."""
    boss = await staff(PAYMENTS)
    order = await bought(customer_user, booster_id=boss.id, current_step=BoostStep.WRAPPING_UP)

    early = await web(boss, "POST", f"/orders/{order.id}/complete")
    assert (early.status_code, early.json()["detail"]) == (400, "Move the order to its last stage first: Waiting for Completion")
    moved = await web(boss, "PATCH", f"/orders/{order.id}/tracking", json={"step": "waiting_completion"})
    assert moved.status_code == 200, moved.text
    done = await web(boss, "POST", f"/orders/{order.id}/complete")
    assert (done.status_code, done.json()["status"]) == (200, "completed"), done.text

    rows = await db_session.scalars(select(OrderTransitionHistory).where(OrderTransitionHistory.order_id == order.id))
    assert {(row.actor_type.value, row.actor_id) for row in rows} == {("booster", boss.id)}


async def test_an_admin_of_the_orders_completes_one_at_any_stage(web, staff, things, db_session):  # noqa: F811
    boss = await staff(ORDERS)

    assert (await web(boss, "POST", f"/orders/{things['order_id']}/complete")).status_code == 200

    rows = await db_session.scalars(select(OrderTransitionHistory).where(
        OrderTransitionHistory.order_id == things["order_id"], OrderTransitionHistory.to_value == "completed",
    ))
    assert {(row.actor_type.value, row.actor_id) for row in rows} == {("admin", boss.id)}


@pytest.mark.parametrize("as_what", ["the booster", "the customer", "the advertiser"])
async def test_an_admin_reads_their_own_order_as_what_they_are_in_it(as_what, web, staff, bought, customer_user):  # noqa: F811
    boss = await staff(PAYMENTS)
    order = await bought(boss if as_what == "the customer" else customer_user, **{
        "the booster": {"booster_id": boss.id}, "the customer": {}, "the advertiser": {"advertiser_id": boss.id},
    }[as_what])

    read = await web(boss, "GET", f"/orders/{order.id}")
    looked = await web(boss, "GET", f"/orders/lookup/{order.order_number}")

    assert (read.status_code, looked.status_code) == (200, 200), read.text
    is_theirs = as_what == "the customer"  # the code of the payment is only for whoever pays, and for the admins of the orders
    assert ("verification_code" in read.json(), "verification_code" in looked.json()) == (is_theirs, is_theirs)


async def test_an_admin_keeps_their_own_shifts(web, staff):  # noqa: F811
    boss = await staff(PAYMENTS)

    made = await web(boss, "POST", "/operations/shifts", json=SHIFT)
    assert (made.status_code, made.json()["booster_id"]) == (200, str(boss.id)), made.text
    path = f"/operations/shifts/{made.json()['id']}"

    assert (await web(boss, "PATCH", path, json={"max_orders": 1})).status_code == 200
    assert (await web(boss, "DELETE", path)).status_code == 200


async def test_a_booster_does_not_give_a_shift_to_somebody_else(web, booster_user, booster2_user):  # noqa: F811
    refused = await web(booster_user, "POST", "/operations/shifts", json=SHIFT, params={"booster_id": str(booster2_user.id)})

    assert refused.status_code == 403
    assert refused.json()["detail"].startswith("Only an admin with permission to manage orders can do this")


async def test_an_admin_without_the_permission_is_told_so_by_the_routes_of_the_admins_too(web, staff):  # noqa: F811
    refused = await web(await staff(PAYMENTS), "GET", "/admin/stats")

    assert (refused.status_code, refused.json()["detail"]) == (403, _why(ORDERS))


async def test_somebody_who_is_no_admin_reads_what_they_always_read(web, booster2_user, things):  # noqa: F811
    path = f"/orders/{things['order_id']}"

    assert [(await web(booster2_user, *asked)).json()["detail"] for asked in (
        ("GET", path), ("POST", f"{path}/complete"), ("GET", f"{path}/history"),
    )] == ["Access denied", "Not assigned to this order", "Access denied"]
    moved = await web(booster2_user, "PATCH", f"{path}/tracking", json={"step": "preparing"})
    assert moved.json()["detail"] == "You are not assigned to this order"


async def test_the_id_of_nothing_is_still_nothing(web, staff):  # noqa: F811
    for who in (await staff(ORDERS), await staff(PAYMENTS)):
        assert (await web(who, "GET", f"/orders/{uuid.uuid4()}")).status_code == 404
        assert (await web(who, "POST", f"/orders/{uuid.uuid4()}/complete")).status_code == 404
