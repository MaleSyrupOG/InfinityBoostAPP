"""When an order without a booster is late, and how often the admins are told.

The two background tasks run as they are, against the test database. Only their waits and
the bot are replaced.

Covers:
- An unpaid order is never late, and a paid one counts from its payment, whatever happened since
- An order for a later date is not late before its time
- One alert for each order, type and level in four hours
- An alert that did not reach the bot is sent again, once, while it is true
- An order that fails, a slow bot or a restart in the middle of a round
- The bell, the pop-up and Discord say it with the same words: that it is late, or almost, what it has taken and what it was going to take
- The task and the admin panel say the same
- Every admin who manages the orders hears it on the web, whatever else they are, and no other one
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import event, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app import main
from app.models.audit import AuditAction, AuditLog
from app.models.marketing import Bundle, BundleItem
from app.models.notification import Notification
from app.models.operations import SLABreach
from app.models.order import ActorType, OrderRoll, OrderStatus, OrderTransitionHistory, TransitionType
from app.models.user import UserRole
from app.permissions import ALL_PERMISSIONS
from app.services.assignment_service import decline_assignment
from app.services.operations_service import operations_service
from app.services.roll_service import close_roll
from app.services.state_machine import execute_status_transition
from app.websocket import manager
from tests.test_friend_reward import account  # noqa: F401  a fixture
from tests.test_payment_deadline import _new_order, _now
from tests.test_sla import _ensure_single_global_sla_config
from tests.test_websocket_manager import FakeSocket

pytestmark = pytest.mark.asyncio(loop_scope="session")

CREATED = (None, "pending", 600)
PENDING, CONFIRMED, ROLLING = OrderStatus.PENDING, OrderStatus.CONFIRMED, OrderStatus.ROLLING


def _ago(minutes: float) -> datetime:
    return _now() - timedelta(minutes=minutes)


def _paid(minutes: float) -> tuple:
    return CREATED, ("pending", "confirmed", minutes)


@pytest.fixture(autouse=True)
async def an_hour_to_find_a_booster(db_session):
    """Warning from minute 45, critical from minute 54."""
    await _ensure_single_global_sla_config(db_session, max_assignment_time=60, max_start_time=120)


@pytest.fixture
def make_order(db_session, customer_user, test_service):
    async def build(*history, **values):
        """An order of ten hours ago. `history`: its changes of status as (from, to, minutes ago)."""
        order = _new_order(customer_user.id, test_service.id, **{"created_at": _ago(600), **values})
        db_session.add(order)
        await db_session.flush()
        for from_value, to_value, minutes in history:
            db_session.add(OrderTransitionHistory(
                order_id=order.id, transition_type=TransitionType.STATUS, actor_type=ActorType.SYSTEM,
                from_value=from_value, to_value=to_value, created_at=_ago(minutes),
            ))
        await db_session.commit()
        return order
    return build


async def _assignment(admin_client, order) -> dict | None:
    """What the panel says about the wait of this order for a booster."""
    response = await admin_client.get("/operations/sla/active", params={"limit": 200})
    assert response.status_code == 200, response.text
    return next((
        late for one in response.json()["orders"] if one["order_id"] == str(order.id) for late in one["breaches"] if late["type"] == "assignment"
    ), None)


# ------------------------------------------------------------------ who is late


async def test_an_unpaid_order_is_never_late(admin_client, make_order):
    order = await make_order(CREATED)

    assert await _assignment(admin_client, order) is None


async def test_the_wait_starts_with_the_payment(admin_client, make_order):
    """The route that confirms a payment, on an order that waited ten hours for it."""
    order = await make_order(CREATED, payment_submitted_at=_ago(5))

    response = await admin_client.post(f"/admin/orders/{order.id}/confirm-payment", json={"without_code": True, "left": order.total_gold})

    assert response.status_code == 200, response.text
    assert await _assignment(admin_client, order) is None


@pytest.mark.parametrize("status, history, minutes_over", [
    (CONFIRMED, _paid(90), 30),
    (ROLLING, (*_paid(90), ("confirmed", "rolling", 5)), 30),
    (CONFIRMED, (*_paid(90), ("confirmed", "rolling", 20), ("rolling", "confirmed", 10)), 30),
    (CONFIRMED, (*_paid(90), ("confirmed", "in_progress", 50), ("in_progress", "confirmed", 10)), 30),
    (CONFIRMED, ((None, "confirmed", 90),), 30),
    # Older than the history: nobody knows when it was paid, and it must not be forgotten.
    (CONFIRMED, (), 540),
], ids=["paid", "rolling", "after a roll without a winner", "after losing its booster", "created already paid",
        "without history"])
async def test_a_paid_order_is_late_an_hour_after_its_payment(
    status, history, minutes_over, admin_client, make_order
):
    late = await _assignment(admin_client, await make_order(*history, status=status))

    assert (late["status"], late["minutes_over"]) == ("breached", minutes_over)


async def test_an_order_paid_twice_counts_from_the_last_payment(admin_client, make_order):
    """An admin sent it back to pending: the customer had not paid."""
    order = await make_order(
        *_paid(400), ("confirmed", "pending", 300), ("pending", "confirmed", 48), status=CONFIRMED,
    )

    late = await _assignment(admin_client, order)

    assert late["status"] == "warning" and late["percentage"] == pytest.approx(80, abs=1)


async def test_a_decline_does_not_start_the_wait_again(admin_client, db_session, make_order, booster_user):
    order = await make_order(*_paid(90), status=CONFIRMED)
    await execute_status_transition(db_session, order, ROLLING, ActorType.ADMIN, None)
    db_session.add(OrderRoll(order_id=order.id, booster_id=booster_user.id, roll_value=70))
    await db_session.flush()
    await close_roll(db_session, order, ActorType.SYSTEM, None)
    await db_session.commit()
    assert order.booster_id == booster_user.id
    assert await _assignment(admin_client, order) is None  # somebody has it, and has to answer

    await decline_assignment(db_session, order, booster_user)
    await db_session.commit()

    assert (await _assignment(admin_client, order))["minutes_over"] == 30


@pytest.mark.parametrize("paid, due_in, status, detail", [
    (300, 180, None, None),
    (300, 10, "warning", {"percentage": 83}),
    (300, 3, "critical", {"percentage": 95}),
    (300, -20, "breached", {"minutes_over": 20}),
    # Paid when its time was near or gone: the hour to find a booster still counts.
    (10, -120, None, None),
    (90, -120, "breached", {"minutes_over": 30}),
])
async def test_an_order_for_a_later_date_is_due_at_its_time(
    paid, due_in, status, detail, admin_client, make_order
):
    at = _now() + timedelta(minutes=due_in)
    order = await make_order(*_paid(paid), status=CONFIRMED, scheduled_for=at)

    late = await _assignment(admin_client, order)

    if status is None:
        assert late is None
        return
    assert late["status"] == status
    (field, value), = detail.items()
    assert late[field] == pytest.approx(value, abs=1)
    if paid == 300:
        assert late["expected_by"] == at.isoformat()


# ------------------------------------------------------------ what the admins get


class _Bot:
    """The webhook of the bot and the client that calls it. `alerts` are the ones it showed in Discord."""

    def __init__(self):
        self.alerts: list[tuple] = []
        self.said: list[dict] = []
        self.sold: list[str] = []
        self.seen: set[str] = set()
        self.state = "up"
        self.sessions: list[AsyncSession] = []
        self.locked: list[bool] = []

    def __call__(self, *args, **kwargs):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *error):
        return None

    async def post(self, url, json, **kwargs):
        self.locked.append(any(session.in_transaction() for session in self.sessions))
        if self.state == "off":
            raise ConnectionError("nobody listens")
        # The real one remembers the key before it does anything, and also if it then fails.
        key = json.get("idempotency_key")
        if key in self.seen:
            return SimpleNamespace(status=200)
        if key:
            self.seen.add(key)
        if self.state == "failing":
            return SimpleNamespace(status=500)
        self.alerts.append((json["order_number"], json["breach_type"], json["alert_status"]))
        self.said.append(json)
        self.sold.append(json["service_name"])
        if self.state == "slow":
            raise TimeoutError
        if self.state == "the backend stops":
            raise asyncio.CancelledError
        return SimpleNamespace(status=200)


@pytest.fixture
def bot(monkeypatch):
    bot = _Bot()
    monkeypatch.setattr("aiohttp.ClientSession", bot)
    return bot


@pytest.fixture
async def open_page():
    """The web of an account, open. What it hears is in `sent`."""
    opened = []

    async def connect(user):
        socket = FakeSocket()
        await manager.connect(socket, user.discord_id, roles=user.roles, account_id=user.id)
        opened.append((socket, user.discord_id))
        return socket
    yield connect
    for socket, discord_id in opened:
        manager.disconnect(socket, discord_id)


@pytest.fixture
async def admin_page(open_page, admin_user):
    return await open_page(admin_user)


@pytest.fixture
def run(db_session, bot, monkeypatch):
    """Run a background task for some of its rounds, with its own sessions: what it does not commit is lost."""
    async def run(task, rounds: int = 1) -> None:
        connection = await db_session.connection()

        @asynccontextmanager
        async def session():
            async with AsyncSession(bind=connection, expire_on_commit=False) as own:
                bot.sessions.append(own)
                yield own

        async def wait(_seconds):
            nonlocal rounds
            rounds -= 1
            if rounds < 0:
                raise asyncio.CancelledError

        with monkeypatch.context() as patch:
            patch.setattr("app.database.async_session", session)
            patch.setattr(asyncio, "sleep", wait)
            with pytest.raises(asyncio.CancelledError):
                await task()
    return run


async def _alerts(db_session) -> list[AuditLog]:
    return list(await db_session.scalars(
        select(AuditLog).where(AuditLog.action == AuditAction.SLA_ALERT_SENT).order_by(AuditLog.created_at)
        .execution_options(populate_existing=True)
    ))


async def _last_alert_was(db_session, minutes: float) -> None:
    await db_session.execute(
        update(AuditLog).where(AuditLog.action == AuditAction.SLA_ALERT_SENT).values(created_at=_ago(minutes))
    )


async def _payment_was(db_session, order, minutes: float) -> None:
    await db_session.execute(
        update(OrderTransitionHistory)
        .where(OrderTransitionHistory.order_id == order.id, OrderTransitionHistory.to_value == "confirmed")
        .values(created_at=_ago(minutes))
    )


async def test_the_admins_who_manage_the_orders_hear_it(  # noqa: F811
    run, account, open_page, admin_page, admin_user, db_session, make_order,
):
    """The page that it opens is of whoever has the permission. The main role of an admin can be another one."""
    pages = {"Boss": admin_page}

    async def staff(name: str, permission: str, *also: str, **values):
        person = await account(name, **{
            "role": UserRole.ADMIN, "roles": ["customer", "admin", *also], "admin_permissions": [permission], **values,
        })
        pages[name] = await open_page(person)
        return person
    seller = await staff("Seller", "MANAGE_ORDERS", "advertiser", role=UserRole.ADVERTISER)
    await staff("Clerk", "MANAGE_PAYMENTS")
    await staff("Suspended", *ALL_PERMISSIONS, is_banned=True)
    order = await make_order(*_paid(90), status=CONFIRMED)

    await run(main.sla_monitoring_task)

    told = await db_session.scalars(select(Notification.user_id).where(Notification.order_id == order.id))
    assert sorted(told) == sorted([admin_user.id, seller.id])
    # The one that shows it, and the one for the bell.
    both = ["sla_alert", "notification"]
    assert {name: [message["type"] for message in page.sent] for name, page in pages.items()} == {
        "Boss": both, "Seller": both, "Clerk": [], "Suspended": [],
    }


NOBODY = "Nobody has taken it after {}, and the limit is 1h."


@pytest.mark.parametrize("paid, title, says", [
    (48, "Is Almost Late", NOBODY.format("48 min")), (57, "Is Almost Late", NOBODY.format("57 min")), (60, "Is Late", NOBODY.format("1h")),
    (155, "Is Late", NOBODY.format("2h 35m")),
], ids=["a warning", "critical", "from its limit", "long after it"])
async def test_an_order_without_a_booster_is_late_with_the_same_words_everywhere(paid, title, says, run, bot, admin_page, db_session, make_order):
    """The bell said "SLA Critical: Order #WOW-0001", and Discord something else."""
    order = await make_order(*_paid(paid), status=CONFIRMED)

    await run(main.sla_monitoring_task)

    told = await db_session.scalar(select(Notification).where(Notification.order_id == order.id))
    popup, (sent,) = admin_page.sent[0]["data"], bot.said
    assert {(one["title"], one["message"]) for one in (popup, sent, {"title": told.title, "message": told.message})} == {
        (f"Order {order.order_number} {title}", says)}
    assert sent["for_booster"] is None


@pytest.mark.parametrize("status, since, for_admins, for_booster", [
    (CONFIRMED, {"updated_at": 125}, "TestBooster has not started it after 2h 5m, and the limit is 2h.",
     "You have not started it after 2h 5m, and the limit is 2h."),
    (OrderStatus.IN_PROGRESS, {"started_at": 230}, "It has taken 3h 50m, and it was going to take 3h.", None),
], ids=["it does not start", "it does not end"])
async def test_its_booster_reads_what_they_have_to_do(status, since, for_admins, for_booster, run, bot, make_order, booster_user):
    order = await make_order(*_paid(500), status=status, booster_id=booster_user.id, **{name: _ago(minutes) for name, minutes in since.items()})

    await run(main.sla_monitoring_task)

    sent, = bot.said
    assert (sent["title"], sent["message"], sent["for_booster"]) == (
        f"Order {order.order_number} Is Late", for_admins, for_booster or for_admins)


async def test_an_alert_is_sent_once_in_four_hours(run, bot, admin_page, db_session, make_order):
    order = await make_order(*_paid(90), status=CONFIRMED)
    alert = (order.order_number, "assignment", "breached")

    await run(main.sla_monitoring_task, rounds=3)

    assert bot.alerts == [alert]
    assert [message["type"] for message in admin_page.sent] == ["sla_alert", "notification"]
    assert await db_session.scalar(select(func.count()).where(Notification.order_id == order.id)) == 1

    await _last_alert_was(db_session, 4 * 60 - 1)
    await run(main.sla_monitoring_task)
    assert bot.alerts == [alert]

    await _last_alert_was(db_session, 4 * 60 + 1)
    await run(main.sla_monitoring_task, rounds=2)
    assert bot.alerts == [alert, alert]


async def test_an_alert_says_the_bundle_and_not_its_first_service(
    run, bot, admin_page, db_session, make_order, test_service,
):
    """The bot writes it to the booster too: they have to know what is late. So does the one that is sent again."""
    bundle = Bundle(
        name="Weekly pack", description="Two runs", discount_type="percentage", discount_value=10,
        items=[BundleItem(service_id=test_service.id, quantity=2)],
    )
    db_session.add(bundle)
    await db_session.flush()
    await make_order(*_paid(90), status=CONFIRMED, bundle_id=bundle.id)
    bot.state = "failing"
    await run(main.sla_monitoring_task)
    assert bot.sold == []

    bot.state = "up"
    await run(main.retry_failed_sla_alerts)

    assert bot.sold == ["[BUNDLE] Weekly pack"]
    assert admin_page.sent[0]["data"]["service_name"] == "[BUNDLE] Weekly pack"


async def test_a_worse_level_is_announced_at_once(run, bot, db_session, make_order):
    order = await make_order(*_paid(30), status=CONFIRMED)

    for minutes in (30, 48, 57, 61):
        await _payment_was(db_session, order, minutes)
        await run(main.sla_monitoring_task, rounds=2)

    assert [level for _, _, level in bot.alerts] == ["warning", "critical", "breached"]


async def test_another_type_is_announced_at_once(run, bot, db_session, make_order, booster_user):
    order = await make_order(*_paid(500), status=CONFIRMED)
    await run(main.sla_monitoring_task)

    order.booster_id, order.updated_at = booster_user.id, _ago(200)
    await db_session.commit()
    await run(main.sla_monitoring_task, rounds=2)

    assert [(kind, level) for _, kind, level in bot.alerts] == [("assignment", "breached"), ("start", "breached")]


async def test_an_unpaid_order_sends_nothing(run, bot, admin_page, db_session, make_order):
    order = await make_order(CREATED)

    await run(main.sla_monitoring_task)

    assert bot.alerts == [] and admin_page.sent == []
    assert await db_session.scalar(select(func.count()).where(SLABreach.order_id == order.id)) == 0


async def test_the_task_and_the_panel_agree(run, bot, admin_client, make_order, booster_user):
    soon = _now() + timedelta(minutes=10)
    orders = {
        "unpaid": await make_order(CREATED),
        "just paid": await make_order(*_paid(5), status=CONFIRMED),
        "waiting": await make_order(*_paid(48), status=CONFIRMED),
        "late": await make_order(*_paid(90), status=CONFIRMED),
        "rolling": await make_order(*_paid(57), ("confirmed", "rolling", 1), status=ROLLING),
        "reserved": await make_order(*_paid(300), status=CONFIRMED, scheduled_for=soon),
        "working": await make_order(
            *_paid(400), status=OrderStatus.IN_PROGRESS, booster_id=booster_user.id, started_at=_ago(300),
        ),
    }
    name = {order.order_number: key for key, order in orders.items()}

    await run(main.sla_monitoring_task)

    told = {(name[number], kind, level) for number, kind, level in bot.alerts}
    assert told == {
        ("waiting", "assignment", "warning"),
        ("late", "assignment", "breached"),
        ("rolling", "assignment", "critical"),
        ("reserved", "assignment", "warning"),
        ("working", "completion", "breached"),
    }
    listed = (await admin_client.get("/operations/sla/active?status_filter=warning,critical,breached")).json()
    assert {(name[o["order_number"]], late["type"], late["status"]) for o in listed["orders"] for late in o["breaches"]} == told


async def test_the_payments_of_all_the_orders_take_one_query(run, bot, admin_client, db_engine, make_order):
    for minutes in (48, 57, 90):
        await make_order(*_paid(minutes), status=CONFIRMED)
    await make_order(status=CONFIRMED)
    queries = []

    def record(_connection, _cursor, statement, *_):
        if "order_transition_history" in statement:
            queries.append(statement)

    event.listen(db_engine.sync_engine, "before_cursor_execute", record)
    try:
        await run(main.sla_monitoring_task)
        assert len(bot.alerts) == 4 and len(queries) == 1
        await admin_client.get("/operations/sla/active")
        assert len(queries) == 2
    finally:
        event.remove(db_engine.sync_engine, "before_cursor_execute", record)


async def test_an_order_that_fails_does_not_repeat_or_stop_the_others(run, bot, make_order, monkeypatch):
    orders = [await make_order(*_paid(90), status=CONFIRMED) for _ in range(3)]
    record = operations_service.record_sla_breach

    async def fail_one(db, order_id, *args):
        if order_id == orders[1].id:
            await db.execute(text("SELECT * FROM a_table_that_does_not_exist"))
        return await record(db, order_id, *args)

    monkeypatch.setattr(operations_service, "record_sla_breach", fail_one)

    await run(main.sla_monitoring_task, rounds=2)

    assert sorted(number for number, _, _ in bot.alerts) == sorted([orders[0].order_number, orders[2].order_number])


async def test_a_notice_that_fails_does_not_stop_the_bot(run, bot, db_session, make_order, monkeypatch):
    order = await make_order(*_paid(90), status=CONFIRMED)

    async def fail(db, **_values):
        await db.execute(text("SELECT * FROM a_table_that_does_not_exist"))

    monkeypatch.setattr("app.services.notification_service.create_notification", fail)

    await run(main.sla_monitoring_task)

    assert bot.alerts == [(order.order_number, "assignment", "breached")]
    alert, = await _alerts(db_session)
    assert alert.details["delivery_status"] == "delivered"


async def test_no_order_is_locked_while_the_bot_answers(run, bot, admin_page, monkeypatch, make_order):
    """The rows of an alert lock its order: a roll or a payment would wait for Discord."""
    for _ in range(2):
        await make_order(*_paid(90), status=CONFIRMED)
    send = admin_page.send_json

    async def look_and_send(message):
        bot.locked.append(any(session.in_transaction() for session in bot.sessions))
        await send(message)

    monkeypatch.setattr(admin_page, "send_json", look_and_send)

    await run(main.sla_monitoring_task)

    # Of each order: the message to the pages, the notice to the admin and the bot.
    assert bot.locked == [False] * 6


# ------------------------------------------------------- an alert the bot did not get


async def test_an_alert_the_bot_did_not_get_is_sent_again_once(run, bot, admin_page, db_session, make_order):
    order = await make_order(*_paid(90), status=CONFIRMED)
    bot.state = "off"
    await run(main.sla_monitoring_task, rounds=2)
    await run(main.retry_failed_sla_alerts)

    alert, = await _alerts(db_session)
    assert alert.details["delivery_status"] == "pending_retry" and bot.alerts == []

    bot.state = "up"
    await _payment_was(db_session, order, 150)
    await run(main.retry_failed_sla_alerts, rounds=2)
    await run(main.sla_monitoring_task)

    assert bot.alerts == [(order.order_number, "assignment", "breached")]
    assert [said["message"] for said in bot.said] == ["Nobody has taken it after 2h 30m, and the limit is 1h."]  # what is true now, not when it was saved
    alert, = await _alerts(db_session)
    assert alert.details["delivery_status"] == "delivered"
    assert [message["type"] for message in admin_page.sent] == ["sla_alert", "notification"]


@pytest.mark.parametrize("state", ["off", "failing"])
async def test_it_is_sent_again_for_as_long_as_the_monitor_is_silent(state, run, bot, db_session, make_order):
    order = await make_order(*_paid(90), status=CONFIRMED)
    bot.state = state
    await run(main.sla_monitoring_task)
    await run(main.retry_failed_sla_alerts, rounds=30)

    await _last_alert_was(db_session, 4 * 60 - 1)
    bot.state = "up"
    await run(main.retry_failed_sla_alerts, rounds=2)

    assert bot.alerts == [(order.order_number, "assignment", "breached")]


async def test_an_older_alert_is_left_to_the_monitor(run, bot, db_session, make_order):
    await make_order(*_paid(90), status=CONFIRMED)
    bot.state = "off"
    await run(main.sla_monitoring_task)

    await _last_alert_was(db_session, 4 * 60 + 1)
    bot.state = "up"
    await run(main.retry_failed_sla_alerts)
    assert bot.alerts == []

    await run(main.sla_monitoring_task)
    await run(main.retry_failed_sla_alerts)
    assert len(bot.alerts) == 1


@pytest.mark.parametrize("state", ["slow", "the backend stops"])
async def test_an_alert_without_an_answer_is_not_shown_twice(
    state, run, bot, admin_page, db_session, make_order
):
    """Discord can take longer than the backend waits, and a restart can come first."""
    order = await make_order(*_paid(90), status=CONFIRMED)
    bot.state = state
    await run(main.sla_monitoring_task)

    bot.state = "up"
    await run(main.sla_monitoring_task)
    await run(main.retry_failed_sla_alerts)

    assert bot.alerts == [(order.order_number, "assignment", "breached")]
    assert [message["type"] for message in admin_page.sent] == ["sla_alert", "notification"]
    alert, = await _alerts(db_session)
    assert alert.details["delivery_status"] == "delivered"


@pytest.mark.parametrize("change", ["assigned", "cancelled", "not paid after all"])
async def test_an_alert_waits_while_it_is_not_true(change, run, bot, db_session, make_order, booster_user):
    order = await make_order(*_paid(90), status=CONFIRMED)
    bot.state = "off"
    await run(main.sla_monitoring_task)

    if change == "assigned":
        order.booster_id = booster_user.id
    else:
        order.status = OrderStatus.CANCELLED if change == "cancelled" else PENDING
    await db_session.commit()
    bot.state = "up"
    await run(main.retry_failed_sla_alerts)
    assert bot.alerts == []

    # The monitor told it already: if nobody has the order again, only this alert can say it.
    order.booster_id, order.status = None, CONFIRMED
    await db_session.commit()
    await run(main.sla_monitoring_task)
    assert bot.alerts == []
    await run(main.retry_failed_sla_alerts, rounds=2)
    assert bot.alerts == [(order.order_number, "assignment", "breached")]


async def test_only_the_level_of_now_is_sent_after_an_outage(run, bot, db_session, make_order):
    order = await make_order(*_paid(48), status=CONFIRMED)
    bot.state = "off"
    for minutes in (48, 57, 61):
        await _payment_was(db_session, order, minutes)
        await run(main.sla_monitoring_task)
    assert [alert.details["alert_status"] for alert in await _alerts(db_session)] == ["warning", "critical", "breached"]

    bot.state = "up"
    await run(main.retry_failed_sla_alerts, rounds=2)

    assert bot.alerts == [(order.order_number, "assignment", "breached")]


async def test_copies_of_the_same_alert_are_sent_as_one(run, bot, db_session, make_order):
    """Every check used to leave one, and nothing sent them again: four hours of them can be waiting."""
    order = await make_order(*_paid(90), status=CONFIRMED)
    for minutes in (15, 10, 5):
        db_session.add(AuditLog(
            action=AuditAction.SLA_ALERT_SENT, resource_type="order", resource_id=str(order.id),
            resource_name=order.order_number, created_at=_ago(minutes),
            details={"breach_type": "assignment", "alert_status": "breached", "delivery_status": "pending_retry"},
        ))
    await db_session.commit()

    await run(main.retry_failed_sla_alerts, rounds=2)

    assert bot.alerts == [(order.order_number, "assignment", "breached")]
    assert [alert.details["delivery_status"] for alert in await _alerts(db_session)] == [
        "abandoned", "abandoned", "delivered",
    ]
