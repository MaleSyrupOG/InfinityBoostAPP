"""Who can read what in an order: every route that returns one, for everybody who has something to do with it."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
import pytest_asyncio

from app.models.order import (
    BoosterRole, Faction, Order, OrderBooster, OrderBoosterStatus, OrderStatus, PaymentStatus, Region,
)
from app.models.transaction import Transaction, TransactionType
from app.models.user import User, UserRole
from tests.conftest import make_token

CODE = "PAY-SECRET01"
CUSTOMER_DATA = {"customer-private@example.test", "Customer#1111"}
LEAD_DATA = {"lead-private@example.test", "Lead#2222", "lead-ban-reason"}
INVITED_DATA = {"invited-private@example.test", "Invited#3333"}
LEAD_PAY, INVITED_PAY = "31111", "32222"
EVERYTHING = {CODE, LEAD_PAY, INVITED_PAY} | CUSTOMER_DATA | LEAD_DATA | INVITED_DATA
# An admin reads the accounts of the members of a team in the users page, not in the order.
ADMIN_VIEW = EVERYTHING - INVITED_DATA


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
        admin=_user("admin", UserRole.ADMIN, admin_permissions=["*"]),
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
    assert {secret for secret in EVERYTHING if secret in answer.text} == private


@pytest.mark.parametrize("who", ["lead", "invited"])
async def test_the_team_panel_has_names_only(client, order, who):
    answer = await _ask(client, order, who, "GET", "/orders/{id}/team")

    assert [member["name"] for member in answer.json()["members"]] == ["lead-name", "invited-name"]
    assert not {secret for secret in EVERYTHING if secret in answer.text}


@pytest.mark.parametrize("path", ["", "/boosters"])
async def test_the_bot_gets_nothing_private(bot_client, order, path):
    answer = await bot_client.get(f"/bot/orders/{order.number}{path}")

    assert answer.status_code == 200 and order.people.lead.discord_id in answer.text
    assert not {secret for secret in EVERYTHING if secret in answer.text}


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
    assert {secret for secret in EVERYTHING if secret in answer.text} == private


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
    assert not {secret for secret in EVERYTHING if secret in answer.text}
