"""The page of an order says what was bought and who does it, and My Orders and /my-status say the same.

- What was bought is Order.sold_as, as in the list
- Who does it is whoever said yes: not the winner of a roll who has not answered, nor somebody only invited to a team
- A cancelled order says nothing of who was going to do it
- What the page gets after paying or cancelling has its name too
And the home page: only reviews that somebody wrote, and nothing of who bought what.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.models.audit import AuditLog
from app.models.customer import Review
from app.models.order import (
    AssemblyStatus, BoosterRole, Faction, Order, OrderBooster, OrderBoosterStatus as Place, OrderStatus, Region,
)
from app.models.user import User, UserRole
from tests.test_bundle_orders import _bought, on_sale  # noqa: F401  a fixture
from tests.test_order_price import _order
from tests.test_price_guards import clients  # noqa: F401  a fixture
from tests.test_who_hears import told  # noqa: F401  a fixture

NOW = datetime(2026, 12, 30, 12)


@pytest.fixture
async def make(db_session, customer_user, test_service):
    """An order of the customer. `team` is who has a place in it and how: the first one leads."""
    async def build(*team: tuple[str, Place], booster: str | None = None, service=test_service, **changes) -> Order:
        names = [*(name for name, _ in team), *([booster] if booster else [])]
        people = {name: User(
            id=uuid.uuid4(), discord_id=f"page_{uuid.uuid4().hex[:12]}", discord_username=name, discord_avatar=f"{name}.png",
            role=UserRole.BOOSTER, roles=["customer", "booster"],
        ) for name in names}
        db_session.add_all(people.values())
        order = Order(**{
            "id": uuid.uuid4(), "order_number": f"WOW-G{uuid.uuid4().hex[:6].upper()}", "customer_id": customer_user.id,
            "service_id": service.id if service else None, "booster_id": people[names[0]].id if names else None,
            "status": OrderStatus.CONFIRMED, "total_gold": 1000, "gold_paid": 1000, "character_name": "Pagechar",
            "character_realm": "Silvermoon", "faction": Faction.HORDE, "region": Region.EU,
            "verification_code": f"PAY-{uuid.uuid4().hex[:8]}", "required_boosters": max(1, len(team)), **changes,
        })
        db_session.add(order)
        await db_session.flush()
        # The last one said yes first: the leader is the first one because they lead
        db_session.add_all(OrderBooster(
            order_id=order.id, booster_id=people[name].id, role=BoosterRole.TANK if number else BoosterRole.LEAD, status=status,
            accepted_at=NOW - timedelta(minutes=number),
        ) for number, (name, status) in enumerate(team))
        await db_session.commit()
        return order
    return build


@pytest.fixture
def read(customer_client, bot_client):
    """What each place says of who does an order: its page, /my-status with its number and without it, and My Orders."""
    async def ask(order: Order) -> tuple[list, list, list, str | None]:
        async def get(client, path, **params):
            answer = await client.get(path, params=params)
            assert answer.status_code == 200, answer.text
            return answer.json()

        def this(orders):
            return next(one for one in orders["orders"] if one["order_number"] == order.order_number)

        number, customer = order.order_number, (await get(bot_client, f"/bot/orders/{order.order_number}"))["customer_discord_id"]
        entry = this(await get(customer_client, "/orders/", my_orders=True, page_size=100))
        name = entry["booster_discord_username"]
        assert entry["booster_discord_avatar"] == (f"{name}.png" if name else None)  # nor the picture of who is not named
        return (
            (await get(customer_client, f"/orders/lookup/{number}"))["booster_names"],
            (await get(bot_client, f"/bot/orders/{number}"))["booster_names"],
            this(await get(bot_client, "/bot/orders", customer_discord_id=customer))["booster_names"],
            name,
        )
    return ask


@pytest.mark.parametrize("team, status, names", [
    ([], OrderStatus.PENDING, []),
    ([("Áña", Place.INVITED)], OrderStatus.CONFIRMED, []),  # won the roll, and can still say no
    ([("Áña", Place.ACTIVE)], OrderStatus.CONFIRMED, ["Áña"]),
    ([("Áña", Place.ACTIVE)], OrderStatus.IN_PROGRESS, ["Áña"]),
    ([("Áña", Place.COMPLETED)], OrderStatus.COMPLETED, ["Áña"]),
    ([("Áña", Place.ACTIVE)], OrderStatus.CANCELLED, []),
    ([("Lead", Place.ACCEPTED), ("Bea", Place.ACCEPTED), ("Cid", Place.ACCEPTED)], OrderStatus.CONFIRMED, ["Lead", "Cid", "Bea"]),
    ([("Lead", Place.ACCEPTED), ("Bea", Place.INVITED), ("Cid", Place.DECLINED)], OrderStatus.CONFIRMED, ["Lead"]),
    ([("Lead", Place.ACTIVE), ("Bea", Place.REASSIGNED), ("Cid", Place.ACTIVE)], OrderStatus.IN_PROGRESS, ["Lead", "Cid"]),
    ([("Lead", Place.COMPLETED), ("Bea", Place.COMPLETED)], OrderStatus.COMPLETED, ["Lead", "Bea"]),
    ([("Lead", Place.ACCEPTED), ("Bea", Place.ACCEPTED)], OrderStatus.CANCELLED, []),
], ids=[
    "nobody yet", "a winner who has not answered", "a booster", "who plays", "who did it", "cancelled", "a team, the leader first",
    "a team with somebody invited", "a team that lost somebody", "the team that did it", "a cancelled team",
])
async def test_who_does_an_order_is_whoever_said_yes(make, read, team, status, names):
    order = await make(*team, status=status, assembly_status=AssemblyStatus.ASSEMBLING if len(team) > 1 else None)

    page, my_status, latest, my_orders = await read(order)

    assert (page, my_status, latest) == (names, names, names)
    assert my_orders == (names[0] if names else None)


async def test_a_booster_who_was_named_without_a_place_does_it_too(make, read):
    """Discord used to name one without giving them a place, and those orders are still read."""
    assert await read(await make(booster="Dana", status=OrderStatus.IN_PROGRESS)) == (["Dana"], ["Dana"], ["Dana"], "Dana")
    assert await read(await make(booster="Dana", status=OrderStatus.CANCELLED)) == ([], [], [], None)


@pytest.mark.parametrize("place", [Place.REASSIGNED, Place.ACTIVE, Place.COMPLETED])
async def test_an_order_of_one_booster_names_only_who_has_it_now(make, read, db_session, place):
    """Discord used to give it to another one without closing the place of whoever had it."""
    order = await make(("Former", place), booster="Dana", required_boosters=1)
    order.booster_id = await db_session.scalar(select(User.id).where(User.discord_username == "Dana"))
    await db_session.commit()

    assert await read(order) == (["Dana"], ["Dana"], ["Dana"], "Dana")


async def _ok(request):
    answer = await request
    assert answer.status_code == 200, answer.text
    return answer.json()


async def test_the_page_of_an_order_names_what_was_bought_as_the_list_does(  # noqa: F811
    clients, bot_client, db_session, make, on_sale, test_service, customer_user,
):
    customer = clients["customer"]
    bundle = await _bought(customer, db_session, await on_sale())
    service = (await _order(customer, test_service)).json()["order_number"]
    asked = await make(service=None, notes="Custom Request: A heroic raid", status=OrderStatus.PENDING, gold_paid=0)
    unnamed = await make(service=None, notes="Something else", status=OrderStatus.PENDING, gold_paid=0)
    listed = {row["order_number"]: row["service_name"] for row in (await _ok(customer.get(
        "/orders/", params={"my_orders": True, "page_size": 100},
    )))["orders"]}
    in_discord = {row["order_number"]: row["service_name"] for row in (await _ok(bot_client.get(
        "/bot/orders", params={"customer_discord_id": customer_user.discord_id},
    )))["orders"]}

    for number, name in {
        bundle.order_number: "[BUNDLE] Weekly pack", service: test_service.name, asked.order_number: "[Custom] A heroic raid",
        unnamed.order_number: "Custom Order",  # a request that was written on the web, where nobody asks for a name
    }.items():
        page = await _ok(customer.get(f"/orders/lookup/{number}"))
        assert page["service_name"] == listed[number] == name
        assert (await _ok(bot_client.get(f"/bot/orders/{number}")))["service_name"] == in_discord[number] == name


@pytest.mark.parametrize("asked, name", [
    ("A heroic raid with two evenings, all the bosses and the loot of a tank", "[Custom] A heroic raid with two evenings, all the bosses an"),
    (None, "Custom Order"),
], ids=["what they wrote", "nothing written"])
async def test_what_an_advertiser_books_has_that_name_in_its_ticket_and_in_the_audit_log(  # noqa: F811
    asked, name, advertiser_client, bot_client, told, db_session,
):
    made = await _ok(advertiser_client.post("/advertiser/orders", json={
        "customer_discord_id": "900000000000000555", "service_name": asked, "total_gold": 70_000, "character_name": "Thrall",
        "character_realm": "Draenor", "region": "eu", "faction": "horde",
    }))

    ticket, = told.of("order-created")
    written = await db_session.scalar(select(AuditLog.resource_name).where(AuditLog.resource_id == made["order_number"]))
    seen = await _ok(bot_client.get(f"/bot/orders/{made['order_number']}"))
    assert ticket["service_name"] == seen["service_name"] == name and written == f"{made['order_number']} - {name}"


async def test_an_order_made_to_measure_has_one_name_for_everybody(
    make, admin_client, advertiser_client, booster_client, bot_client, advertiser_user, booster_user, customer_client, db_session,
):
    """It was "[Custom]" for an advertiser, "[Unknown]" for a booster in Discord and "Unknown" for the admins who pay it."""
    order = await make(
        service=None, notes="Something else", advertiser_id=advertiser_user.id, booster_id=booster_user.id, status=OrderStatus.COMPLETED,
        completed_at=NOW, advertiser_commission_rate_bp=1500,
    )
    place = OrderBooster(
        order_id=order.id, booster_id=booster_user.id, role=BoosterRole.LEAD, status=Place.COMPLETED, payout_amount=650, accepted_at=NOW, completed_at=NOW,
    )
    db_session.add_all([place, Review(
        id=uuid.uuid4(), order_id=order.id, customer_id=order.customer_id, booster_id=booster_user.id, rating=5, comment="Good", is_public=True,
    )])
    await db_session.commit()

    def names(answer) -> set:
        """What this order is called, however deep the answer has it."""
        if isinstance(answer, list):
            return set().union(*map(names, answer))
        if not isinstance(answer, dict):
            return set()
        inside = set().union(*map(names, answer.values()))
        is_this = order.order_number in (answer.get("order_number"), answer.get("number")) or answer.get("order_id") == str(order.id)
        return inside | ({answer["service_name"]} if is_this and "service_name" in answer else set())

    seen = {
        path: names(await _ok(who.get(path))) for who, path in [
            (admin_client, f"/orders/{order.id}"), (admin_client, "/orders/?page_size=100"), (admin_client, "/admin/booster-earnings"),
            (admin_client, "/admin/advertiser-earnings"), (admin_client, "/admin/reviews"), (advertiser_client, "/advertiser/orders"),
            (advertiser_client, "/advertiser/commission-pipeline"), (booster_client, "/orders/my-completed"),
            (customer_client, f"/customer/orders/{order.id}/review"), (bot_client, f"/bot/orders/{order.order_number}"),
            (bot_client, f"/bot/boosters/{booster_user.discord_id}/orders"), (bot_client, f"/bot/advertiser/orders/{advertiser_user.discord_id}"),
        ]
    }

    assert seen == dict.fromkeys(seen, {"Custom Order"})


@pytest.mark.parametrize("what", ["submit-payment", "cancel"])
async def test_what_the_page_gets_after_that_has_its_name_too(customer_client, test_service, what):
    order = (await _order(customer_client, test_service)).json()

    answer = await _ok(customer_client.post(f"/orders/{order['id']}/{what}"))

    assert answer["service_name"] == test_service.name


# ------------------------------------------------------------------------------------------------ the home page


async def test_the_home_page_gets_only_the_reviews_that_say_something(client, make, db_session, customer_user):
    texts = ["Fast and kind", None, "", "   ", "Áll góod"]
    for minutes, text in enumerate(texts):
        order = await make(("Áña", Place.COMPLETED), status=OrderStatus.COMPLETED)
        db_session.add(Review(
            id=uuid.uuid4(), order_id=order.id, customer_id=customer_user.id, booster_id=order.booster_id, rating=5, comment=text,
            is_public=text != "Fast and kind", created_at=datetime(2099, 1, 1, 12, minutes),
        ))
    await db_session.commit()

    said = await _ok(client.get("/customer/reviews", params={"with_text": True, "limit": 1}))
    everything = await _ok(client.get("/customer/reviews", params={"limit": 4}))

    assert [review["comment"] for review in said] == ["Áll góod"]
    assert [review["comment"] for review in everything] == ["Áll góod", "   ", "", None]  # the hidden one is not public
    more = await _ok(client.get("/customer/reviews", params={"with_text": True}))
    assert "Fast and kind" not in [review["comment"] for review in more] and all(review["comment"].strip() for review in more)


async def test_nobody_reads_who_bought_what(client, test_app):
    """The home page said that somebody had "just bought" orders of weeks before."""
    assert "/orders/recent-purchases" not in {route.path for route in test_app.routes}
    assert (await client.get("/orders/recent-purchases")).status_code in (401, 403, 422)
