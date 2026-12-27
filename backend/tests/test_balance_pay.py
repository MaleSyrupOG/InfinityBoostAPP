"""Boosters are paid on the whole price, also when the customer pays with gold the platform owes them.

The balance (affiliate or milestone) only changes what the customer still has to send.
"""
import asyncio
import uuid

import httpx
import pytest
from sqlalchemy import delete, select

from app.database import get_db
from app.models.audit import AuditAction, AuditLog
from app.models.marketing import Affiliate
from app.models.notification import Notification
from app.models.order import (
    AssemblyStatus, BoosterRole, Faction, Order, OrderBooster, OrderBoosterStatus, OrderStatus, OrderTransitionHistory, Region,
)
from app.models.service import Service
from app.models.transaction import Transaction
from app.models.user import User, UserRole
from app.routers.admin.payments import get_booster_earnings
from app.routers.orders import crud, team
from app.services import notification_service
from app.utils.code_generation import generate_payment_code
from app.websocket import manager
from tests.conftest import make_token

pytestmark = pytest.mark.asyncio(loop_scope="session")

PRICE = 50000  # the service of the fixtures
FORM = {"character_name": "Balancechar", "character_realm": "Silvermoon", "faction": "horde", "region": "eu"}
BALANCES = {
    "none": (0, 0),
    "part affiliate": (20000, 0),
    "part milestones": (0, 20000),
    "both, everything": (20000, 90000),
    "everything": (90000, 0),
}


@pytest.fixture
def ticket_calls(monkeypatch):
    """The payment tickets that the checkout asks the bot for."""
    calls = []

    async def created(*args):
        calls.append(args)

    monkeypatch.setattr(crud, "notify_bot_order_created", created)
    return calls


@pytest.fixture
def team_calls(monkeypatch):
    calls = []

    async def told(*args, **kwargs):
        calls.append(kwargs)

    monkeypatch.setattr(team, "notify_team", told)
    return calls


@pytest.fixture
def offers(monkeypatch):
    """The offers that the web shows to whoever wins the roll of a solo order."""
    sent = []

    async def personal(message, user_id):
        if message["type"] == "booster_assigned":
            sent.append(message["data"])
        return set()

    monkeypatch.setattr(manager, "send_personal", personal)
    return sent


async def _wallet(db_session, customer, affiliate=0, milestones=0):
    user = await db_session.get(User, customer.id)
    user.loyalty_balance = milestones
    account = Affiliate(
        id=uuid.uuid4(), user_id=user.id, referral_code=f"PAY{uuid.uuid4().hex[:6].upper()}",
        available_balance=affiliate, is_active=True,
    )
    db_session.add(account)
    await db_session.commit()
    return user, account


async def _buy(customer_client, service, expected=200, **form):
    response = await customer_client.post("/orders/", json={
        **FORM, **({"service_id": str(service.id)} if service else {}),
        "use_affiliate_balance": True, "use_loyalty_balance": True, **form,
    })
    assert response.status_code == expected, response.text
    return response.json()


async def _ok(call):
    response = await call
    assert response.status_code == 200, response.text
    return response.json()


async def _pay(customer_client, admin_client, order):
    """What is left to pay, if there is anything, is sent and verified."""
    if order["total_gold"]:
        await _ok(customer_client.post(f"/orders/{order['id']}/submit-payment"))
        await _ok(admin_client.post(f"/admin/orders/{order['id']}/confirm-payment"))


async def _shown_before_the_roll(booster_client, bot_client, order):
    queue = await _ok(booster_client.get("/orders/queue"))
    queue = queue if isinstance(queue, list) else queue["orders"]
    listing = await _ok(bot_client.get("/bot/orders", params={"status": "confirmed"}))
    return {
        "web queue": next(o["payout_gold"] for o in queue if o["id"] == order["id"]),
        "bot order": (await _ok(bot_client.get(f"/bot/orders/{order['order_number']}")))["booster_earnings"],
        "bot list": next(o["booster_earnings"] for o in listing["orders"] if o["id"] == order["id"]),
    }


async def _in_my_orders(booster_client, order):
    listing = await _ok(booster_client.get("/orders/", params={"booster_orders": True}))
    return next(o["my_payout"] for o in listing["orders"] if o["id"] == order["id"])


async def _shown_in_the_roll(booster_client, order, opened):
    active = await _ok(booster_client.get("/orders/rolling/active"))
    return {
        "bot start-roll": opened["booster_earnings"],
        "web rolling": next(o["my_payout"] for o in active if o["id"] == order["id"]),
    }


@pytest.mark.parametrize("affiliate, milestones", BALANCES.values(), ids=BALANCES)
async def test_a_solo_booster_earns_the_same_whatever_the_balance(
    affiliate, milestones, customer_client, admin_client, admin_user, booster_client, bot_client,
    booster_user, customer_user, db_session, test_service, ticket_calls, offers,
):
    await _wallet(db_session, customer_user, affiliate, milestones)
    order = await _buy(customer_client, test_service)
    used = min(PRICE, affiliate + milestones)
    assert order["total_gold"] == PRICE - used
    await _pay(customer_client, admin_client, order)
    path, bot = f"/orders/{order['id']}", f"/bot/orders/{order['order_number']}"

    shown = await _shown_before_the_roll(booster_client, bot_client, order)
    opened = await _ok(bot_client.post(bot + "/start-roll", json={"roll_duration_minutes": 5}))
    shown |= await _shown_in_the_roll(booster_client, order, opened)
    await _ok(booster_client.post(path + "/roll", json={"role": "tank"}))
    await _ok(bot_client.post(bot + "/end-roll"))
    shown["web offer"] = offers[0]["payout_amount"]
    shown["web my orders, offered"] = await _in_my_orders(booster_client, order)
    assigned = await _ok(booster_client.get("/orders/assigned"))
    shown["web assigned"] = next(o["payout_amount"] for o in assigned if o["id"] == order["id"])
    mine = await _ok(bot_client.get(f"/bot/boosters/{booster_user.discord_id}/orders"))
    shown["bot my orders"] = next(
        o["booster_earnings"] for o in mine["orders"] if o["order_number"] == order["order_number"]
    )
    await _ok(booster_client.post(path + "/accept-assignment"))
    shown["web in progress"] = (await _ok(booster_client.get(path)))["my_payout"]
    report = await get_booster_earnings(admin=admin_user, db=db_session)
    shown["admin pays"] = next(
        e["booster_earnings"] for e in report["orders"] if e["order_number"] == order["order_number"]
    )
    await _ok(bot_client.patch(bot, json={"status": "completed"}))
    shown["settled"] = await db_session.scalar(
        select(OrderBooster.payout_amount).where(OrderBooster.order_id == uuid.UUID(order["id"]))
    )
    earnings = await _ok(booster_client.get("/orders/my-earnings"))
    shown["web earnings"] = next(
        e["gold_amount"] for e in earnings["recent_entries"] if e["order_number"] == order["order_number"]
    )
    shown["bot finished"] = (await _ok(bot_client.get(bot)))["booster_earnings"]

    assert shown == dict.fromkeys(shown, 32500)
    # The gold the panels call received is what the customer sent, not the balance.
    saved = await db_session.get(Order, uuid.UUID(order["id"]), populate_existing=True)
    received = (await db_session.scalars(
        select(Transaction.gold_amount).where(Transaction.order_id == saved.id)
    )).all()
    assert saved.gold_paid == sum(received) == PRICE - used


@pytest.mark.parametrize("affiliate, milestones", BALANCES.values(), ids=BALANCES)
async def test_a_team_earns_the_same_whatever_the_balance(
    affiliate, milestones, customer_client, admin_client, booster_client, booster2_client, bot_client,
    booster_user, booster2_user, customer_user, db_session, test_service, ticket_calls, team_calls,
):
    await _wallet(db_session, customer_user, affiliate, milestones)
    service = await db_session.get(Service, test_service.id)
    service.default_boosters_required = 2
    await db_session.commit()
    order = await _buy(customer_client, service)
    await _pay(customer_client, admin_client, order)
    path, bot = f"/orders/{order['id']}", f"/bot/orders/{order['order_number']}"

    shown = await _shown_before_the_roll(booster_client, bot_client, order)
    opened = await _ok(bot_client.post(bot + "/start-roll", json={"roll_duration_minutes": 5}))
    shown |= await _shown_in_the_roll(booster_client, order, opened)
    clients = {booster_user.discord_id: booster_client, booster2_user.discord_id: booster2_client}
    for client in clients.values():
        await _ok(client.post(path + "/roll", json={"role": "tank"}))
    winner = (await _ok(bot_client.post(bot + "/end-roll")))["winner"]["discord_id"]
    lead = clients[winner]
    mate_user = booster2_user if winner == booster_user.discord_id else booster_user
    mate = clients[mate_user.discord_id]
    invited = await _ok(lead.post(path + "/team/invite", json={"booster_id": str(mate_user.id), "role": "healer"}))
    db_session.expunge_all()  # a real request has its own session, and reads the slots again
    shown["invitation in Discord"] = next(call["payout"] for call in team_calls if "payout" in call)
    assigned = await _ok(mate.get("/orders/assigned"))
    shown["web invitation"] = next(o["payout_amount"] for o in assigned if o["id"] == order["id"])
    await _ok(mate.post(f"{path}/team/{invited['id']}/accept"))
    db_session.expunge_all()
    shown["web my orders, waiting"] = await _in_my_orders(mate, order)
    await _ok(lead.post(path + "/team/start"))
    for name, client in (("lead", lead), ("mate", mate)):
        shown[f"web in progress, {name}"] = (await _ok(client.get(path)))["my_payout"]
    await _ok(bot_client.patch(bot, json={"status": "completed"}))
    paid = (await db_session.scalars(
        select(OrderBooster.payout_amount).where(OrderBooster.order_id == uuid.UUID(order["id"]))
    )).all()
    assert shown == dict.fromkeys(shown, 16250)
    assert paid == [16250, 16250]


@pytest.mark.parametrize("left, used", [(PRICE, 0), (30000, 20000), (0, PRICE)], ids=["none", "part", "everything"])
async def test_an_invitation_from_discord_says_the_same_pay(
    left, used, bot_client, booster_user, booster2_user, customer_user, db_session, test_service,
):
    order = _order(customer_user, left, service_id=test_service.id, affiliate_balance_used=used, required_boosters=2)
    order.status, order.assembly_status = OrderStatus.CONFIRMED, AssemblyStatus.ASSEMBLING
    order.booster_id = booster_user.id
    db_session.add(order)
    await db_session.flush()
    db_session.add(_slot(order, booster_user, OrderBoosterStatus.ACCEPTED))
    await db_session.commit()

    sent = await _ok(bot_client.post(
        f"/bot/orders/{order.order_number}/invite", json={"booster_discord_ids": [booster2_user.discord_id]},
    ))
    invited, = sent["invited"]
    # The message of the invitation says the price with these.
    context = sent["order_context"]
    assert (context["total_gold"], context["needs_price"], context["paid_with_balance"]) == (left, False, not left)
    accepted = await _ok(bot_client.post(f"/bot/assembly/accept/{invited['order_booster_id']}"))
    assert invited["payout_per_booster"] == accepted["payout_per_booster"] == 16250


def _slot(order, booster, status, **fields):
    return OrderBooster(order_id=order.id, booster_id=booster.id, role=BoosterRole.LEAD, status=status, **fields)


async def test_a_share_that_nobody_locked_is_settled_on_the_whole_price(
    bot_client, admin_user, customer_user, booster_user, db_session,
):
    """An order started by hand has no locked share: the settlement gives it."""
    order = _order(customer_user, 30000, affiliate_balance_used=20000)
    order.status, order.booster_id = OrderStatus.IN_PROGRESS, booster_user.id
    db_session.add(order)
    await db_session.flush()
    db_session.add(_slot(order, booster_user, OrderBoosterStatus.ACTIVE))
    await db_session.commit()

    report = await get_booster_earnings(admin=admin_user, db=db_session)
    row = next(e for e in report["orders"] if e["order_number"] == order.order_number)
    assert (row["booster_earnings"], row["gold_paid"]) == (32500, 30000)
    assert (await _ok(bot_client.get(f"/bot/orders/{order.order_number}")))["booster_earnings"] == 32500
    await _ok(bot_client.patch(f"/bot/orders/{order.order_number}", json={"status": "completed"}))
    assert await db_session.scalar(
        select(OrderBooster.payout_amount).where(OrderBooster.order_id == order.id)
    ) == 32500


async def test_the_admin_report_of_an_order_without_places_uses_the_whole_price(
    admin_user, customer_user, booster_user, db_session,
):
    """Orders from before the places have only the booster in the order itself."""
    order = _order(customer_user, 30000, affiliate_balance_used=20000)
    order.status, order.booster_id = OrderStatus.IN_PROGRESS, booster_user.id
    db_session.add(order)
    await db_session.commit()
    report = await get_booster_earnings(admin=admin_user, db=db_session)
    row = next(e for e in report["orders"] if e["order_number"] == order.order_number)
    assert row["booster_earnings"] == 32500


async def test_whoever_declined_has_no_pay_in_the_order(
    admin_client, admin_user, booster_user, customer_user, db_session,
):
    """An admin still opens the order afterwards: they are not in it any more."""
    order = _order(customer_user, 30000, affiliate_balance_used=20000)
    order.status, order.booster_id = OrderStatus.CONFIRMED, booster_user.id
    db_session.add(order)
    await db_session.flush()
    db_session.add(_slot(order, admin_user, OrderBoosterStatus.DECLINED))
    await db_session.commit()
    assert (await _ok(admin_client.get(f"/orders/{order.id}")))["my_payout"] is None


@pytest.mark.parametrize("status", [OrderStatus.IN_PROGRESS, OrderStatus.COMPLETED])
async def test_a_locked_share_does_not_change(
    status, bot_client, booster_client, customer_user, booster_user, db_session,
):
    order = _order(customer_user, 30000, affiliate_balance_used=20000)
    order.status, order.booster_id = status, booster_user.id
    db_session.add(order)
    await db_session.flush()
    slot = OrderBoosterStatus.ACTIVE if status == OrderStatus.IN_PROGRESS else OrderBoosterStatus.COMPLETED
    db_session.add(_slot(order, booster_user, slot, payout_amount=19500))
    await db_session.commit()

    listing = await _ok(bot_client.get("/bot/orders", params={"status": status.value}))
    assert next(o["booster_earnings"] for o in listing["orders"] if o["id"] == str(order.id)) == 19500
    assert (await _ok(bot_client.get(f"/bot/orders/{order.order_number}")))["booster_earnings"] == 19500
    assert (await _ok(booster_client.get(f"/orders/{order.id}")))["my_payout"] == 19500


async def test_a_finished_order_without_a_stored_share_keeps_its_old_figure(
    bot_client, booster_client, customer_user, booster_user, db_session,
):
    order = _order(customer_user, 30000, affiliate_balance_used=20000)
    order.status, order.booster_id = OrderStatus.COMPLETED, booster_user.id
    db_session.add(order)
    await db_session.flush()
    db_session.add(_slot(order, booster_user, OrderBoosterStatus.COMPLETED))
    await db_session.commit()

    earnings = await _ok(booster_client.get("/orders/my-earnings"))
    entry = next(e for e in earnings["recent_entries"] if e["order_number"] == order.order_number)
    assert entry["gold_amount"] == earnings["pending_earnings"] == 19500
    assert (await _ok(bot_client.get(f"/bot/orders/{order.order_number}")))["booster_earnings"] == 19500


# ----------------------------------------------------------- an order the balance pays


def _order(customer, total, **fields):
    return Order(
        id=uuid.uuid4(), order_number="WOW-" + uuid.uuid4().hex[:8].upper(), customer_id=customer.id,
        status=OrderStatus.PENDING, total_gold=total, gold_paid=total, character_name="Balancechar",
        character_realm="Silvermoon", faction=Faction.HORDE, region=Region.EU,
        verification_code=generate_payment_code(), **fields,
    )


async def test_an_order_the_balance_pays_is_confirmed_when_it_is_created(
    customer_client, customer_user, db_session, test_service, ticket_calls, monkeypatch,
):
    messages = []

    async def message(**fields):
        messages.append((fields["discord_id"], fields["title"], fields["order_number"], fields["status"]))

    # The checkout gives it to a background task: the customer does not wait for Discord.
    monkeypatch.setattr(crud, "send_discord_notification", message)
    user, account = await _wallet(db_session, customer_user, affiliate=60000)
    order = await _buy(customer_client, test_service)

    assert (order["status"], order["total_gold"], order["gold_paid"]) == ("confirmed", 0, 0)
    assert (order["needs_price"], order["paid_with_balance"]) == (False, True)
    assert ticket_calls == []
    assert messages == [(user.discord_id, "Payment Confirmed", order["order_number"], "confirmed")]
    await db_session.refresh(account)
    assert account.available_balance == 10000
    order_id = uuid.UUID(order["id"])
    steps = (await db_session.execute(
        select(OrderTransitionHistory.from_value, OrderTransitionHistory.to_value, OrderTransitionHistory.reason)
        .where(OrderTransitionHistory.order_id == order_id).order_by(OrderTransitionHistory.created_at)
    )).all()
    assert [tuple(step) for step in steps] == [
        (None, "pending", None), ("pending", "confirmed", "Paid in full with balance"),
    ]
    told = (await db_session.scalars(
        select(Notification.title).where(Notification.user_id == user.id, Notification.order_id == order_id)
    )).all()
    assert told == ["Payment Confirmed"]
    audit = await db_session.scalar(select(AuditLog.details).where(
        AuditLog.resource_id == order["order_number"], AuditLog.action == AuditAction.PAYMENT_CONFIRMED,
    ))
    assert (audit["gold_amount"], audit["balance_used"]) == (0, 50000)


async def test_a_notice_that_fails_does_not_fail_the_checkout(
    customer_client, customer_user, db_session, test_service, ticket_calls, monkeypatch,
):
    """The order exists and the balance is spent: with an error the customer would buy it again."""
    async def broken(**fields):
        raise RuntimeError("no notifications today")

    await _wallet(db_session, customer_user, affiliate=60000)
    monkeypatch.setattr(notification_service, "create_notification", broken)
    order = await _buy(customer_client, test_service)
    assert (order["status"], order["paid_with_balance"]) == ("confirmed", True)


async def test_a_service_that_costs_nothing_is_not_paid_with_balance(
    customer_client, admin_client, bot_client, customer_user, db_session, test_service, ticket_calls,
):
    """A sale can take the whole price off. No balance paid it, so the staff still has to look at it."""
    await _wallet(db_session, customer_user, affiliate=60000)
    service = await db_session.get(Service, test_service.id)
    service.price_eu = 0
    await db_session.commit()
    order = await _buy(customer_client, service)
    in_discord = await _ok(bot_client.get(f"/bot/orders/{order['order_number']}"))
    listing = await _ok(bot_client.get("/bot/orders", params={"status": "pending"}))
    listed = next(o for o in listing["orders"] if o["id"] == order["id"])
    for said in (order, in_discord, listed, await _ok(admin_client.get(f"/orders/{order['id']}"))):
        assert (said["status"], said["total_gold"]) == ("pending", 0)
        assert (said["needs_price"], said["paid_with_balance"]) == (False, False)
    assert len(ticket_calls) == 1
    assert (await admin_client.post(f"/admin/orders/{order['id']}/confirm-payment")).status_code == 400


async def test_every_screen_knows_that_the_balance_paid(
    customer_client, booster_client, bot_client, customer_user, db_session, test_service, ticket_calls,
):
    await _wallet(db_session, customer_user, affiliate=60000)
    order = await _buy(customer_client, test_service)
    bot = f"/bot/orders/{order['order_number']}"
    queue = await _ok(booster_client.get("/orders/queue"))
    listing = (await _ok(bot_client.get("/bot/orders", params={"status": "confirmed"})))["orders"]
    said = [*(queue if isinstance(queue, list) else queue["orders"]), *listing, await _ok(bot_client.get(bot))]
    await _ok(bot_client.post(bot + "/start-roll", json={"roll_duration_minutes": 5}))
    said += await _ok(booster_client.get("/orders/rolling/active"))
    await _ok(booster_client.post(f"/orders/{order['id']}/roll", json={"role": "tank"}))
    await _ok(bot_client.post(bot + "/end-roll"))
    said += await _ok(booster_client.get("/orders/assigned"))
    assert [o["paid_with_balance"] for o in said if o["order_number"] == order["order_number"]] == [True] * 5


async def test_part_of_the_price_still_waits_for_its_payment(
    customer_client, customer_user, db_session, test_service, ticket_calls,
):
    await _wallet(db_session, customer_user, affiliate=PRICE - 1)
    order = await _buy(customer_client, test_service)
    assert (order["status"], order["total_gold"]) == ("pending", 1)
    assert [call[3] for call in ticket_calls] == [1]


async def test_a_custom_order_without_a_price_is_not_confirmed(
    customer_client, admin_client, customer_user, db_session, ticket_calls,
):
    _, account = await _wallet(db_session, customer_user, affiliate=60000, milestones=60000)
    order = await _buy(customer_client, None, notes="Custom Request: a mount")
    assert (order["status"], order["needs_price"]) == ("pending", True)
    assert len(ticket_calls) == 1
    refused = await admin_client.post(f"/admin/orders/{order['id']}/confirm-payment")
    assert refused.status_code == 400
    await db_session.refresh(account)
    assert account.available_balance == 60000


@pytest.mark.parametrize("used", ["affiliate_balance_used", "loyalty_balance_used"])
async def test_an_order_stuck_before_this_rule_can_be_confirmed(
    used, admin_client, customer_user, db_session, test_service,
):
    order = _order(customer_user, 0, service_id=test_service.id, **{used: PRICE})
    db_session.add(order)
    await db_session.commit()
    confirmed = await _ok(admin_client.post(f"/admin/orders/{order.id}/confirm-payment"))
    assert (confirmed["status"], confirmed["gold_paid"]) == ("confirmed", 0)
    assert (await db_session.scalars(select(Transaction.id).where(Transaction.order_id == order.id))).all() == []


async def test_an_order_with_something_to_pay_still_needs_the_claim_of_the_customer(
    admin_client, customer_user, db_session, test_service,
):
    order = _order(customer_user, 10000, service_id=test_service.id, affiliate_balance_used=40000)
    order.gold_paid = 0
    db_session.add(order)
    await db_session.commit()
    refused = await admin_client.post(f"/admin/orders/{order.id}/confirm-payment")
    assert refused.status_code == 400


@pytest.mark.parametrize("affiliate, milestones", [(20000, 0), (20000, 30000)], ids=["part", "everything"])
async def test_cancelling_gives_back_what_the_customer_put_in_and_no_more(
    affiliate, milestones, customer_client, admin_client, bot_client, customer_user, db_session, test_service,
    ticket_calls,
):
    user, account = await _wallet(db_session, customer_user, affiliate, milestones)
    order = await _buy(customer_client, test_service)
    await _pay(customer_client, admin_client, order)
    for _ in range(2):
        await _ok(bot_client.patch(f"/bot/orders/{order['order_number']}", json={"status": "cancelled"}))

    await db_session.refresh(account)
    await db_session.refresh(user)
    assert (account.available_balance, user.loyalty_balance) == (affiliate, milestones)
    refund = (await _ok(bot_client.get(f"/bot/orders/{order['order_number']}")))["refund"]
    in_gold = PRICE - affiliate - milestones
    assert (refund["amount"] if refund else 0) == in_gold


@pytest.mark.parametrize("source", ["affiliate", "loyalty"])
async def test_two_purchases_at_once_do_not_spend_the_same_balance_twice(
    source, session_factory, test_app, test_service, monkeypatch,
):
    """Each request has its own connection, as in production: the shared session of the tests hides this."""
    buyer_id = uuid.uuid4()
    async with session_factory() as session:
        session.add(User(
            id=buyer_id, discord_id=f"balance_{buyer_id.hex[:12]}", discord_username="TwoWindows",
            role=UserRole.CUSTOMER, roles=["customer"], is_guild_member=True,
            loyalty_balance=60000 if source == "loyalty" else 0,
        ))
        await session.flush()
        session.add(Affiliate(
            user_id=buyer_id, referral_code=f"TWO{buyer_id.hex[:6].upper()}", is_active=True,
            available_balance=60000 if source == "affiliate" else 0,
        ))
        await session.commit()

    async def own_session():
        async with session_factory() as session:
            yield session

    async def quiet(*args, **kwargs):
        return None

    # Both have read the balance before either of them spends it.
    both = asyncio.Barrier(2)
    price = crud.charge_order_total

    async def together(*args, **kwargs):
        await asyncio.wait_for(both.wait(), timeout=10)
        return await price(*args, **kwargs)

    monkeypatch.setattr(crud, "charge_order_total", together)
    monkeypatch.setattr(crud, "notify_bot_order_created", quiet)
    test_app.dependency_overrides[get_db] = own_session
    headers = {"Authorization": "Bearer " + make_token(f"balance_{buyer_id.hex[:12]}")}
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=test_app), base_url="http://localhost", headers=headers,
        ) as buyer:
            bought = await asyncio.gather(*(
                buyer.post("/orders/", json={
                    **FORM, "service_id": str(test_service.id), f"use_{source}_balance": True,
                }) for _ in range(2)
            ))
        assert [response.status_code for response in bought] == [200, 200]
        async with session_factory() as session:
            used = (await session.scalars(
                select(getattr(Order, f"{source}_balance_used")).where(Order.customer_id == buyer_id)
            )).all()
            account = Affiliate.available_balance if source == "affiliate" else User.loyalty_balance
            owner = Affiliate.user_id if source == "affiliate" else User.id
            left = await session.scalar(select(account).where(owner == buyer_id))
        assert sorted(used) == [10000, 50000]
        assert left == 0
    finally:
        async with session_factory() as session:
            await session.execute(delete(Notification).where(Notification.user_id == buyer_id))
            # The confirmation of a covered order has no user
            await session.execute(delete(AuditLog).where(
                AuditLog.resource_id.in_(select(Order.order_number).where(Order.customer_id == buyer_id))
            ))
            await session.execute(delete(AuditLog).where(AuditLog.user_id == buyer_id))
            orders = select(Order.id).where(Order.customer_id == buyer_id)
            await session.execute(delete(OrderTransitionHistory).where(OrderTransitionHistory.order_id.in_(orders)))
            await session.execute(delete(Order).where(Order.customer_id == buyer_id))
            await session.execute(delete(Affiliate).where(Affiliate.user_id == buyer_id))
            await session.execute(delete(User).where(User.id == buyer_id))
            await session.commit()
