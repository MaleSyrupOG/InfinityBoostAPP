"""Who can read what in an order: every route that returns one, for everybody who has something to do with it."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
import pytest_asyncio

from app.models.audit import AuditAction, AuditLog
from app.models.order import (
    ActorType, BoosterRole, BoostStep, Faction, Order, OrderBooster, OrderBoosterStatus, OrderStatus, OrderTransitionHistory,
    PaymentStatus, Region, TransitionType,
)
from app.models.transaction import Transaction, TransactionType
from app.models.user import User, UserRole
from app.permissions import ALL_PERMISSIONS
from tests.conftest import make_token
from tests.test_team_invitations import _messages, pages  # noqa: F401  a fixture

CODE = "PAY-SECRET01"
CUSTOMER_DATA = {"customer-private@example.test", "Customer#1111"}
LEAD_DATA = {"lead-private@example.test", "Lead#2222", "lead-ban-reason"}
INVITED_DATA = {"invited-private@example.test", "Invited#3333"}
LEAD_PAY, INVITED_PAY = "31111", "32222"
EVERYTHING = {CODE, LEAD_PAY, INVITED_PAY} | CUSTOMER_DATA | LEAD_DATA | INVITED_DATA
# An admin reads the accounts of the members of a team in the users page, not in the order.
ADMIN_VIEW = EVERYTHING - INVITED_DATA


def _read(text: str) -> set[str]:
    """What of it is in an answer. An amount is a whole number there: the letters and numbers of an id can have the same ones in them."""
    return {secret for secret in EVERYTHING if re.search(rf"(?<!\w){re.escape(secret)}(?!\w)", text)}


def _user(name: str, role: UserRole, **private) -> User:
    return User(
        id=uuid.uuid4(), discord_id=f"privacy_{name}_{uuid.uuid4().hex[:8]}", discord_username=f"{name}-name",
        discord_avatar=f"{name}-avatar", role=role, roles=["customer", role.value], **private,
    )


@pytest_asyncio.fixture(loop_scope="session")
async def order(db_session, test_service):
    """A team order with a leader, somebody only invited and the advertiser who booked it."""
    people = SimpleNamespace(
        customer=_user("customer", UserRole.CUSTOMER, email="customer-private@example.test", battle_tag="Customer#1111"),
        lead=_user("lead", UserRole.BOOSTER, email="lead-private@example.test", battle_tag="Lead#2222",
                   ban_reason="lead-ban-reason"),
        invited=_user("invited", UserRole.BOOSTER, email="invited-private@example.test", battle_tag="Invited#3333"),
        advertiser=_user("advertiser", UserRole.ADVERTISER),
        admin=_user("admin", UserRole.ADMIN, admin_permissions=ALL_PERMISSIONS),
    )
    db_session.add_all(vars(people).values())
    await db_session.flush()
    row = Order(
        id=uuid.uuid4(), order_number=f"WOW-P{uuid.uuid4().hex[:6].upper()}", customer_id=people.customer.id,
        service_id=test_service.id, booster_id=people.lead.id, advertiser_id=people.advertiser.id,
        status=OrderStatus.CONFIRMED, total_gold=100000, character_name="Privatechar", character_realm="Silvermoon",
        faction=Faction.HORDE, region=Region.EU, verification_code=CODE, required_boosters=2,
    )
    db_session.add(row)
    await db_session.flush()
    lead_place = OrderBooster(order_id=row.id, booster_id=people.lead.id, role=BoosterRole.LEAD,
                              status=OrderBoosterStatus.ACCEPTED, payout_amount=int(LEAD_PAY),
                              payment_status=PaymentStatus.PAID)
    db_session.add_all([
        lead_place,
        OrderBooster(order_id=row.id, booster_id=people.invited.id, role=BoosterRole.TANK,
                     status=OrderBoosterStatus.INVITED, payout_amount=int(INVITED_PAY)),
        *(Transaction(order_id=row.id, type=kind, gold_amount=int(gold), character_received="Bank", realm_received="N/A")
          for kind, gold in [(TransactionType.PAYMENT, 100000), (TransactionType.PAYOUT, LEAD_PAY),
                             (TransactionType.PAYOUT, INVITED_PAY)]),
    ])
    await db_session.commit()
    return SimpleNamespace(row=row, id=str(row.id), number=row.order_number, people=people, lead_place=lead_place)


async def _ask(client, order, who: str, method: str, path: str):
    headers = {"Authorization": f"Bearer {make_token(getattr(order.people, who).discord_id)}"}
    return await client.request(
        method, path.format(id=order.id, number=order.number), headers=headers
    )


DETAIL = ("GET", "/orders/{id}")
LOOKUP = ("GET", "/orders/lookup/{number}")
TEAM = ("GET", "/orders/{id}/boosters")
LISTED = ("GET", "/orders/")
MONEY = ("GET", "/transactions/order/{number}")
CODE_ONLY, NOTHING = {CODE}, set()


@pytest.mark.parametrize("route, who, private", [
    (DETAIL, "admin", ADMIN_VIEW),
    (DETAIL, "customer", CODE_ONLY | CUSTOMER_DATA),
    (DETAIL, "lead", {LEAD_PAY}),
    (DETAIL, "invited", {INVITED_PAY}),
    (DETAIL, "advertiser", NOTHING),
    (LOOKUP, "admin", CODE_ONLY),
    (LOOKUP, "customer", CODE_ONLY),
    (LOOKUP, "lead", NOTHING),
    (LOOKUP, "invited", NOTHING),
    (LOOKUP, "advertiser", NOTHING),
    (TEAM, "admin", {LEAD_PAY, INVITED_PAY}),
    (TEAM, "customer", NOTHING),
    (TEAM, "lead", {LEAD_PAY}),
    (TEAM, "invited", {INVITED_PAY}),
    (LISTED, "customer", NOTHING),
    (LISTED, "lead", NOTHING),
    (LISTED, "advertiser", NOTHING),
    (MONEY, "admin", {LEAD_PAY, INVITED_PAY}),
    (MONEY, "customer", NOTHING),
    (MONEY, "lead", NOTHING),  # their own payout is in the order and in their earnings
    (MONEY, "invited", NOTHING),
    (MONEY, "advertiser", NOTHING),
])
async def test_each_person_reads_only_their_own_private_data(client, order, route, who, private):
    answer = await _ask(client, order, who, *route)

    assert answer.status_code == 200, answer.text
    assert order.id in answer.text
    assert _read(answer.text) == private


@pytest.mark.parametrize("who", ["lead", "invited"])
async def test_the_team_panel_has_names_only(client, order, who):
    answer = await _ask(client, order, who, "GET", "/orders/{id}/team")

    assert [member["name"] for member in answer.json()["members"]] == ["lead-name", "invited-name"]
    assert not _read(answer.text)


@pytest.mark.parametrize("path", ["", "/export"])
async def test_the_bot_gets_nothing_private(bot_client, order, path):
    answer = await bot_client.get(f"/bot/orders/{order.number}{path}", params={"discord_id": order.people.lead.discord_id})

    assert answer.status_code == 200 and order.people.lead.discord_id in answer.text
    assert not _read(answer.text)


@pytest.mark.parametrize("who, told", [
    ("admin", {"lead": "paid", "invited": "unpaid"}),
    ("customer", {}),
    ("lead", {"lead": "paid"}),
    ("invited", {"invited": "unpaid"}),
])
async def test_who_has_been_paid_is_between_them_and_the_admins(client, order, who, told):
    places = (await _ask(client, order, who, *TEAM)).json()["boosters"]

    names = {str(order.people.lead.id): "lead", str(order.people.invited.id): "invited"}
    assert {names[place["booster_id"]] for place in places} == {"lead", "invited"}
    assert {names[place["booster_id"]]: place["payment_status"] for place in places if "payment_status" in place} == told


async def test_what_the_customer_paid_is_still_listed(client, order):
    paid = (await _ask(client, order, "customer", *MONEY)).json()

    assert [(entry["type"], entry["gold_amount"]) for entry in paid] == [("payment", 100000)]


# ----------------------------------------------------------------- the discounts, the refunds and the refused payments

MONEY_OF_THE_CUSTOMER = {
    "affiliate_balance_used": 1111, "loyalty_discount_percentage": 7, "loyalty_tier_at_creation": "gold",
    "loyalty_discount_gold": 2222, "loyalty_discount_display": "7% Gold tier discount (-2,222g)",
    "payment_rejection_reason": "It never arrived",
}


@pytest_asyncio.fixture(loop_scope="session")
async def discounted(db_session, order):
    """The same order, cancelled: it had discounts, a payment that nobody found and a refund on its way."""
    for name, value in MONEY_OF_THE_CUSTOMER.items():
        if name != "loyalty_discount_display":
            setattr(order.row, name, value)
    order.row.status, order.row.gold_paid = OrderStatus.CANCELLED, 100000
    db_session.add(Transaction(
        order_id=order.row.id, type=TransactionType.REFUND, gold_amount=5555, character_received="Privatechar", realm_received="N/A",
    ))
    await db_session.commit()
    return order


def _of_this_order(answer, order) -> dict:
    body = answer.json()
    return next(one for one in body["orders"] if one["id"] == order.id) if "orders" in body else body


@pytest.mark.parametrize("route", [DETAIL, LOOKUP, LISTED], ids=["detail", "lookup", "list"])
@pytest.mark.parametrize("who", ["customer", "admin", "lead", "advertiser"])
async def test_only_the_customer_and_the_admins_read_the_discounts_and_the_refund(client, discounted, route, who):
    """The others need the total of the order, and what they are paid."""
    read = _of_this_order(await _ask(client, discounted, who, *route), discounted)

    theirs = who in ("customer", "admin")
    assert {name: read.get(name) or None for name in MONEY_OF_THE_CUSTOMER} == (
        MONEY_OF_THE_CUSTOMER if theirs else dict.fromkeys(MONEY_OF_THE_CUSTOMER)
    )
    assert (read.get("refund") or {}).get("status") == ("pending" if theirs else None)
    assert (read["total_gold"], read["status"]) == (100000, "cancelled")


@pytest.mark.parametrize("who", ["lead", "invited", "advertiser"])
async def test_their_answers_do_not_even_name_them(client, discounted, who):
    answer = await _ask(client, discounted, who, *DETAIL)

    assert not {*MONEY_OF_THE_CUSTOMER, "refund"} & answer.json().keys()


@pytest.mark.parametrize("who, kinds", [("customer", {"payment", "refund"}), ("lead", {"payment"}), ("advertiser", {"payment"})])
async def test_the_ledger_of_an_order_shows_the_refund_to_its_customer(client, discounted, who, kinds):
    assert {entry["type"] for entry in (await _ask(client, discounted, who, *MONEY)).json()} == kinds


async def test_an_open_page_hears_that_the_order_changed_and_not_that_it_was_a_refund(client, discounted, pages):  # noqa: F811
    opened = {who: await pages(getattr(discounted.people, who)) for who in ("customer", "admin", "lead", "advertiser")}
    token = make_token(discounted.people.admin.discord_id)

    sent = await client.post(
        f"/orders/{discounted.id}/refund/send", json={"amount": 100000}, headers={"Authorization": f"Bearer {token}"},
    )

    assert sent.status_code == 200, sent.text
    for page in opened.values():
        assert _messages(page, "order_update") == [{"order_id": discounted.id, "order_number": discounted.number, "status": "cancelled"}]


@pytest.mark.parametrize("path, status", [("/orders/{id}/accept-assignment", OrderStatus.CONFIRMED), ("/orders/{id}/complete", OrderStatus.IN_PROGRESS)])
async def test_what_a_booster_does_answers_without_them_too(client, db_session, discounted, path, status):
    discounted.row.status, discounted.row.required_boosters = status, 1
    discounted.row.current_step = BoostStep.WAITING_COMPLETION if status == OrderStatus.IN_PROGRESS else None
    discounted.lead_place.status = OrderBoosterStatus.ACTIVE
    await db_session.commit()

    answer = await _ask(client, discounted, "lead", "POST", path)

    assert answer.status_code == 200, answer.text
    assert not {*MONEY_OF_THE_CUSTOMER, "refund"} & answer.json().keys()


@pytest.mark.parametrize("who, status, path, private", [
    ("customer", OrderStatus.PENDING, "/orders/{id}/submit-payment", NOTHING),
    ("customer", OrderStatus.PENDING, "/orders/{id}/cancel", NOTHING),
    ("lead", OrderStatus.CONFIRMED, "/orders/{id}/accept-assignment", NOTHING),
    ("lead", OrderStatus.CONFIRMED, "/orders/{id}/decline-assignment", NOTHING),
])
async def test_the_answer_to_an_action_has_no_private_data_either(client, db_session, order, who, status, path, private):
    order.row.status = status
    if who == "lead":  # only an individual order is accepted here
        order.row.required_boosters = 1
        order.lead_place.status = OrderBoosterStatus.INVITED
    await db_session.commit()

    answer = await _ask(client, order, who, "POST", path)

    assert answer.status_code == 200, answer.text
    assert _read(answer.text) == private


@pytest.mark.parametrize("who", ["customer", "lead", "invited", "advertiser"])
async def test_the_names_and_avatars_are_still_there(client, order, who):
    body = (await _ask(client, order, who, *DETAIL)).json()

    assert (body["customer"]["discord_username"], body["customer"]["discord_avatar"]) == ("customer-name", "customer-avatar")
    assert (body["booster"]["discord_username"], body["booster"]["discord_avatar"]) == ("lead-name", "lead-avatar")
    # Nothing else of another person, whatever is added to an account later.
    others = [body["booster"]] if who == "customer" else [body["booster"], body["customer"]]
    assert all(set(person) == {"id", "discord_username", "discord_avatar"} for person in others)
    assert [(place["booster_discord_username"], place["booster_discord_avatar"], place["role"], place["status"])
            for place in sorted(body["order_boosters"], key=lambda place: place["role"])] == [
        ("lead-name", "lead-avatar", "lead", "accepted"), ("invited-name", "invited-avatar", "tank", "invited"),
    ]


async def test_a_new_order_answers_with_its_code(client, order, test_service):
    """The confirmation of the order window shows it."""
    headers = {"Authorization": f"Bearer {make_token(order.people.customer.discord_id)}"}
    answer = await client.post("/orders/", headers=headers, json={
        "service_id": str(test_service.id), "character_name": "Privatechar", "character_realm": "Silvermoon",
        "faction": "horde", "region": "eu",
    })

    assert answer.status_code == 200, answer.text
    assert answer.json()["verification_code"].startswith("PAY-")
    assert not _read(answer.text)


# ------------------------------------------------------------------------------ what happened to an order

WHO_LEFT = "invited-name was taken out of the team: he shouts at the customer"
WHY = "The raid is closed this week"
HISTORY = ("GET", "/orders/{id}/history")


@pytest_asyncio.fixture(loop_scope="session")
async def history(db_session, order):
    """A team that lost somebody halfway, and an order that the admins cancelled in the end."""
    people = order.people
    steps = [
        (TransitionType.STATUS, None, "pending", ActorType.CUSTOMER, people.customer, None),
        (TransitionType.STEP, None, "waiting", ActorType.BOOSTER, people.lead, None),
        (TransitionType.STATUS, "in_progress", "confirmed", ActorType.ADMIN, people.admin, WHO_LEFT),
        (TransitionType.STATUS, "confirmed", "cancelled", ActorType.ADMIN, people.admin, WHY),
    ]
    db_session.add_all([
        OrderTransitionHistory(
            order_id=order.row.id, transition_type=kind, from_value=before, to_value=after, actor_type=actor,
            actor_id=who.id, reason=reason, is_override=actor == ActorType.ADMIN,
            created_at=datetime(2026, 12, 1) + timedelta(hours=hour),
        ) for hour, (kind, before, after, actor, who, reason) in enumerate(steps)
    ])
    await db_session.commit()


async def test_an_admin_reads_who_changed_an_order_and_what_they_wrote(client, order, history):
    changes = (await _ask(client, order, "admin", *HISTORY)).json()

    assert [change["actor_display_name"] for change in changes] == ["customer-name", "lead-name", "admin-name", "admin-name"]
    assert [change["reason"] for change in changes] == [None, None, WHO_LEFT, WHY]
    assert changes[2]["actor_id"] == str(order.people.admin.id) and changes[2]["is_override"] is True


@pytest.mark.parametrize("who", ["customer", "lead", "advertiser"])
async def test_everybody_else_reads_what_happened_and_why_it_ended(client, order, history, who):
    """What an admin writes about a change is for the admins: it names who left a team, and why."""
    answer = await _ask(client, order, who, *HISTORY)
    of_the_admin = (await _ask(client, order, "admin", *HISTORY)).json()

    everybody = ("id", "order_id", "transition_type", "from_value", "to_value", "actor_type", "created_at")
    changes = answer.json()
    assert [[change[field] for field in everybody] for change in changes] == [
        [change[field] for field in everybody] for change in of_the_admin
    ]
    assert [change["reason"] for change in changes] == [None, None, None, WHY]
    assert set(changes[0]) == {*everybody, "reason"}
    assert not {name for name in ("admin-name", "lead-name", "invited-name", str(order.people.admin.id)) if name in answer.text}


@pytest.mark.parametrize("wrote, admin, customer", [
    (WHY, WHY, WHY), ("  ", "Bot order update", None), (None, "Bot order update", None),
])
async def test_an_order_cancelled_in_discord_says_why_if_somebody_wrote_it(client, bot_client, order, wrote, admin, customer):
    """What the bot writes by itself only says that the change came from Discord: a customer would read it as why their
    order was cancelled."""
    cancelled = await bot_client.patch(f"/bot/orders/{order.number}", json={"status": "cancelled", "reason": wrote})
    assert cancelled.status_code == 200, cancelled.text

    reasons = {
        who: (await _ask(client, order, who, *HISTORY)).json()[-1]["reason"] for who in ("admin", "customer")
    }

    assert reasons == {"admin": admin, "customer": customer}


async def test_a_dispute_does_not_say_why_the_booster_was_changed(client, db_session, order):
    """An admin writes that for the admins too, and the dispute keeps a copy."""
    db_session.add(AuditLog(
        action=AuditAction.ORDER_REASSIGNED, resource_id=order.id, details={"reason": WHO_LEFT, "old_booster_name": "lead-name"},
    ))
    await db_session.commit()
    headers = {"Authorization": f"Bearer {make_token(order.people.customer.discord_id)}"}
    opened = await client.post("/operations/disputes", headers=headers, json={
        "order_id": order.id, "category": "behavior", "subject": "It is late", "description": "Nobody has started yet",
    })
    assert opened.status_code == 200, opened.text

    read = {
        who: (await _ask(client, order, who, "GET", f"/operations/disputes/{opened.json()['id']}")).json()["context"]
        for who in ("admin", "customer", "lead")
    }

    (whole,) = read["admin"]["reassignment_history"]
    assert whole["reason"] == WHO_LEFT
    for who in ("customer", "lead"):
        assert read[who]["reassignment_history"] == [{"created_at": whole["created_at"]}]
        assert WHO_LEFT not in str(read[who])
