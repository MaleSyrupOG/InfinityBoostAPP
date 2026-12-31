"""What an order takes is checked when it is created, by every route, and never when it is read.

Covers:
- The real names of the game, and the ones that it cannot have, in every route that creates an order
- What was saved before a rule existed can still be read by everybody
- An account is only created from something that can be a Discord ID
- What an advertiser cannot book, with a reason that can be read
- Nobody can write that a service is a bundle
"""

from __future__ import annotations

import hashlib
import uuid

import pytest
from sqlalchemy import func, select

from app.models.order import CUSTOM_REQUEST, Order, OrderStatus
from app.models.partner import ApiPartner
from app.models.service import Service, ServiceCategory
from app.models.transaction import PaymentMethod, Transaction, TransactionType
from app.models.user import User
from tests.test_new_order_notice import ROUTES
from tests.test_payment_deadline import (  # noqa: F401  `clients` is a fixture
    CHARACTER, _from_favorite, _new_order, clients,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")

every_route = pytest.mark.parametrize("create", ROUTES, ids=lambda create: create.__name__)
NOBODY = "900000000000000556"  # a Discord ID that no account has


def _reason(response) -> str:
    """What whoever sent it reads: a text, or one reason for each wrong field."""
    detail = response.json()["detail"]
    return detail if isinstance(detail, str) else ". ".join(error["msg"] for error in detail)


async def _count(db_session, model, *where) -> int:
    return await db_session.scalar(select(func.count()).select_from(model).where(*where))


# ------------------------------------------------------------------------------------- the names


@every_route
@pytest.mark.parametrize("name, realm, saved", [
    ("Élan", "Aggra (Português)", ("Élan", "Aggra (Português)")),
    ("Ølaf", "Pozzo dell'Eternità", ("Ølaf", "Pozzo dell'Eternità")),
    ("ÞÓR", "Azjol-Nerub", ("ÞÓR", "Azjol-Nerub")),
    ("Жанна", "Гордунни", ("Жанна", "Гордунни")),
    ("전사님", "아즈샤라", ("전사님", "아즈샤라")),
    ("E\u0301lan", "  Area   52 ", ("Élan", "Area 52")),  # an accent of its own, as some keyboards write it
], ids=["french", "danish", "icelandic", "russian", "korean", "two characters for one letter"])
async def test_every_route_takes_a_real_name(
    name, realm, saved, create, clients, db_session, customer_user, test_service, monkeypatch  # noqa: F811
):
    monkeypatch.setitem(CHARACTER, "character_name", name)
    monkeypatch.setitem(CHARACTER, "character_realm", realm)

    response = await create(clients, db_session, customer_user, test_service)

    assert response.status_code in (200, 201), response.text
    number = response.json()["order_number"]
    order = await db_session.scalar(select(Order).where(Order.order_number == number))
    assert (order.character_name, order.character_realm) == saved
    listed = (await clients.admin.get("/orders/")).json()["orders"]
    assert number in [row["order_number"] for row in listed]


@pytest.mark.parametrize("create, field, value", [
    pytest.param(create, field, value, id=f"{create.__name__}-{field}-{ascii(value)[:20]}")
    for create in ROUTES for field in ("character_name", "character_realm")
    for value in ("", " ", "x", "Thr@ll", "<b>Thrall</b>", "Thrall\u200b", "[Thrall](x)", "x" * 51)
    # The column of a favourite does not take a longer name, so there is none to order again.
    if not (create is _from_favorite and field == "character_name" and len(value) > 50)
])
async def test_no_route_takes_a_name_that_the_game_cannot_have(
    value, field, create, clients, db_session, customer_user, test_service, monkeypatch  # noqa: F811
):
    monkeypatch.setitem(CHARACTER, field, value)

    refused = await create(clients, db_session, customer_user, test_service)

    assert refused.status_code in (400, 422), refused.text
    what = "character name" if field == "character_name" else "realm"
    assert f"The {what} must have 2 to 50 letters" in _reason(refused)
    # _again_from_web saves the finished order that it repeats, with a good name.
    assert not await _count(db_session, Order, getattr(Order, field) == value)


@pytest.mark.parametrize("name", ["-Thrall", "'Thrall"])
async def test_a_character_begins_with_a_letter(name, clients, test_service):  # noqa: F811
    refused = await clients.customer.post("/orders/", json={**CHARACTER, "service_id": str(test_service.id), "character_name": name})

    assert (refused.status_code, _reason(refused)) == (422, "Value error, The character name must begin with a letter")


async def test_a_class_is_checked_like_a_name(clients, db_session, test_service):  # noqa: F811
    body = {**CHARACTER, "service_id": str(test_service.id), "total_gold": 70000}
    for send, path in ((clients.customer, "/orders/"), (clients.advertiser, "/advertiser/orders"), (clients.admin, "/admin/orders")):
        async def order(value):
            return await send.post(path, json={**body, "customer_discord_id": NOBODY, "character_class": value})

        assert (await order("Mage<script>")).status_code == 422
        assert (await order("x" * 51)).status_code == 422  # its column does not take it
        for value in (None, "", "Death Knight"):
            assert (await order(value)).status_code == 200


async def test_a_saved_character_has_the_same_names(clients):  # noqa: F811
    """The order window saves the character that was just ordered."""
    saved = await clients.customer.post("/customer/characters", json={
        "name": "Élan", "realm": "Aggra (Português)", "region": "eu", "faction": "horde",
    })
    assert saved.status_code == 200, saved.text
    path = f"/customer/characters/{saved.json()['id']}"

    assert (await clients.customer.patch(path, json={"name": "Ølaf"})).json()["name"] == "Ølaf"
    refused = await clients.customer.patch(path, json={"realm": "Thr@ll"})
    assert (refused.status_code, "The realm must have" in _reason(refused)) == (422, True)


# ----------------------------------------------------------------------- what is saved can be read


@pytest.fixture
async def old_order(db_session, customer_user, booster_user, advertiser_user):
    """Saved before any of these rules, with a service that was too."""
    service = Service(
        id=uuid.uuid4(), name="Old key", category=ServiceCategory.MYTHIC_PLUS, description="d" * 5001,
        price_eu=1_000_000_000, price_us=-5, estimated_minutes=0, sort_order=10_000, invitation_timeout_minutes=5000,
        is_active=True,
    )
    order = _new_order(
        customer_user.id, service.id, character_name="Thr@ll <3", character_realm="?", character_class="<mage>",
        notes="Tom & Jerry's \"key\"" + "x" * 2000, selected_options={"why": "x" * 11_000},
        booster_id=booster_user.id, advertiser_id=advertiser_user.id, status=OrderStatus.IN_PROGRESS,
    )
    db_session.add(service)
    await db_session.flush()
    db_session.add(order)
    await db_session.commit()
    return order


async def test_everybody_in_an_older_order_can_read_it(
    old_order, clients, booster_client, db_session,  # noqa: F811
):
    saved = {name: getattr(old_order, name) for name in (
        "character_name", "character_realm", "character_class", "notes", "selected_options",
    )}

    for who in (clients.admin, clients.customer, booster_client, clients.advertiser):
        listed = await who.get("/orders/")
        assert listed.status_code == 200, listed.text
        assert str(old_order.id) in [row["id"] for row in listed.json()["orders"]]
        for path in (f"/orders/{old_order.id}", f"/orders/lookup/{old_order.order_number}"):
            answer = await who.get(path)
            assert answer.status_code == 200, answer.text
            assert {name: answer.json()[name] for name in saved} == saved  # as it was written: the page escapes it

    page = await clients.customer.get(f"/services/{old_order.service_id}")
    assert (page.status_code, page.json()["price_eu"]) == (200, 1_000_000_000)


async def test_an_older_round_does_not_hide_the_others(old_order, booster_client, db_session):
    old_order.status, old_order.booster_id = OrderStatus.ROLLING, None
    await db_session.commit()

    rolling = await booster_client.get("/orders/rolling/active")

    assert rolling.status_code == 200, rolling.text
    assert str(old_order.id) in [row["id"] for row in rolling.json()]


async def test_an_older_payment_does_not_break_the_list(old_order, admin_client, db_session):
    db_session.add(Transaction(
        order_id=old_order.id, type=TransactionType.PAYMENT, gold_amount=0, character_received="Bank",
        realm_received="Silvermoon", payment_method=PaymentMethod.TRADE, notes="n" * 2001,
    ))
    await db_session.commit()

    listed = await admin_client.get("/transactions")

    assert listed.status_code == 200, listed.text
    assert old_order.order_number in [row["order_number"] for row in listed.json()["transactions"]]


# ---------------------------------------------------------------- whose order it is: a Discord ID


async def _by_the_admin(clients, service, who):  # noqa: F811
    return await clients.admin.post("/admin/orders", json={
        **CHARACTER, "customer_discord_id": who, "service_id": str(service.id), "total_gold": 70000,
    })


async def _by_an_advertiser(clients, service, who):  # noqa: F811
    return await clients.advertiser.post("/advertiser/orders", json={
        **CHARACTER, "customer_discord_id": who, "service_id": str(service.id), "total_gold": 70000,
    })


async def _by_an_advertiser_in_discord(clients, service, who):  # noqa: F811
    """They type it in the form of the bot."""
    return await clients.bot.post("/bot/orders", json={
        **CHARACTER, "discord_id": who, "discord_username": "Customer", "service_name": "[ADVERTISER] A raid",
        "total_gold": 70000, "advertiser_discord_id": "900000000000000999",
    })


async def _by_a_partner(clients, service, who):  # noqa: F811
    return await clients.bot.post("/partner/orders", headers={"X-Partner-Key": "id-partner"}, json={
        **CHARACTER, "customer_discord_id": who, "service_id": str(service.id),
    })


for_somebody = pytest.mark.parametrize("order_for", [
    _by_the_admin, _by_an_advertiser, _by_an_advertiser_in_discord, _by_a_partner,
], ids=lambda send: send.__name__)


@pytest.fixture
async def partner(db_session):
    db_session.add(ApiPartner(
        name="Ids", api_key_hash=hashlib.sha256(b"id-partner").hexdigest(), permissions=["orders:create"],
    ))
    await db_session.commit()


@for_somebody
@pytest.mark.parametrize("who", [
    "", " ", "TestCustomer", "@somebody", "<@900000000000000556>", "12345", "9" * 21, "90000000000000055x",
    "٩٠٠٠٠٠٠٠٠٠٠٠٠٠٠٥٥٦",
], ids=ascii)
async def test_no_account_is_created_from_something_else(who, order_for, partner, clients, db_session, test_service):  # noqa: F811
    before = await _count(db_session, User), await _count(db_session, Order)

    refused = await order_for(clients, test_service, who)

    assert refused.status_code == 422, refused.text
    assert "A Discord ID has 17 to 20 digits" in _reason(refused)
    assert (await _count(db_session, User), await _count(db_session, Order)) == before


@pytest.mark.parametrize("who", ["", "TestAdvertiser", "12345"], ids=ascii)
async def test_nor_the_account_of_an_advertiser_in_discord(who, clients, db_session):  # noqa: F811
    before = await _count(db_session, User), await _count(db_session, Order)

    refused = await clients.bot.post("/bot/orders", json={
        **CHARACTER, "discord_id": NOBODY, "discord_username": "Customer", "service_name": "[ADVERTISER] A raid",
        "total_gold": 70000, "advertiser_discord_id": who,
    })

    assert (refused.status_code, "A Discord ID has 17 to 20 digits" in _reason(refused)) == (422, True)
    assert (await _count(db_session, User), await _count(db_session, Order)) == before


@for_somebody
async def test_the_order_is_for_whoever_has_that_id(order_for, partner, clients, db_session, customer_user, test_service):  # noqa: F811
    sent = await order_for(clients, test_service, f" {customer_user.discord_id} ")

    assert sent.status_code in (200, 201), sent.text
    order = await db_session.scalar(select(Order).where(Order.order_number == sent.json()["order_number"]))
    assert order.customer_id == customer_user.id


# --------------------------------------------------------------- what an advertiser cannot book


@pytest.fixture
def book(clients, db_session):  # noqa: F811
    async def send(**values):
        before = await _count(db_session, Order), await _count(db_session, User)
        answer = await clients.advertiser.post(
            "/advertiser/orders", json={**CHARACTER, "customer_discord_id": NOBODY, "total_gold": 70000, **values},
        )
        if answer.status_code != 200:  # not even the account of the customer
            assert (await _count(db_session, Order), await _count(db_session, User)) == before
        return answer
    return send


async def test_an_advertiser_reads_why_a_service_cannot_be_booked(book, db_session, test_service):
    retired = Service(
        id=uuid.uuid4(), name="Retired", category=ServiceCategory.RAID, description="A run", price_eu=1, price_us=1,
        is_active=False,
    )
    db_session.add(retired)
    await db_session.commit()

    missing = await book(service_id=str(uuid.uuid4()))
    assert (missing.status_code, _reason(missing)) == (404, "Service not found")
    inactive = await book(service_id=str(retired.id))
    assert (inactive.status_code, _reason(inactive)) == (400, "Service is not available")
    both = await book(service_id=str(test_service.id), bundle_id=str(uuid.uuid4()))
    assert (both.status_code, _reason(both)) == (400, "Choose a service or a bundle, not both")

    assert (await book(service_id=str(test_service.id))).status_code == 200


# ------------------------------------------------------------- a service that says it is a bundle

BUNDLE_NOTES = "[BUNDLE ORDER: Weekly pack]\n\nIncluded services:\n- 1x Heroic raid"


def _notes_routes(service) -> dict:
    """Each way to create an order with notes: who sends it, where, and the rest of what it takes."""
    bought = {"service_id": str(service.id)}
    booked = {**bought, "customer_discord_id": NOBODY, "total_gold": 70000}
    in_discord = {"discord_id": NOBODY, "discord_username": "Customer"}
    return {
        "the web": ("customer", "/orders/", bought),
        "a custom order": ("customer", "/orders/", {}),
        "an admin": ("admin", "/admin/orders", booked),
        "an advertiser": ("advertiser", "/advertiser/orders", booked),
        "a partner": ("bot", "/partner/orders", bought),
        "Discord": ("bot", "/bot/orders", {
            **in_discord, **bought, "service_name": service.name, "total_gold": service.price_eu,
        }),
        "a custom order in Discord": ("bot", "/bot/orders", {
            **in_discord, "service_name": "[CUSTOM] A raid", "total_gold": 0,
        }),
    }


@pytest.mark.parametrize("notes", [
    BUNDLE_NOTES, f"Hi!\n{BUNDLE_NOTES}", "[bundle order: Weekly pack]", "[ Bundle ] Weekly pack",
    "[BUN\u200bDLE ORDER: Weekly pack]", "[__BUNDLE__] Weekly pack", "[B\u00dcNDLE] Weekly pack",
], ids=["as the order says it", "after something else", "in lower case", "with spaces", "with an invisible character",
        "with underscores", "with an accent"])
@pytest.mark.parametrize("route", [
    "the web", "a custom order", "an admin", "an advertiser", "a partner", "Discord", "a custom order in Discord",
])
async def test_the_notes_cannot_say_that_it_is_a_bundle(
    route, notes, partner, clients, db_session, customer_user, test_service  # noqa: F811
):
    who, path, body = _notes_routes(test_service)[route]
    if route == "a partner":
        body = {**body, "customer_discord_id": customer_user.discord_id}

    async def order(notes):
        return await getattr(clients, who).post(
            path, headers={"X-Partner-Key": "id-partner"}, json={**CHARACTER, **body, "notes": notes},
        )

    before = await _count(db_session, Order)
    refused = await order(notes)

    assert refused.status_code == 422, refused.text
    assert "The notes cannot say that this is a bundle" in _reason(refused)
    assert await _count(db_session, Order) == before
    taken = await order("I bought a bundle last week [the weekly one]")
    assert taken.status_code in (200, 201), taken.text


async def test_the_name_of_whoever_books_is_not_the_mark(clients, db_session):  # noqa: F811
    """The form of Discord writes it in brackets, in the notes of the order."""
    booked = await clients.bot.post("/bot/orders", json={
        **CHARACTER, "discord_id": NOBODY, "discord_username": "Customer", "service_name": "[ADVERTISER] A bundle of keys",
        "total_gold": 500, "advertiser_discord_id": "900000000000000999", "notes": "[Booked by advertiser: bundle_king]\n",
    })

    assert booked.status_code == 200, booked.text


async def test_nor_the_notes_of_a_favourite(clients, db_session, customer_user, test_service):  # noqa: F811
    created = await _from_favorite(clients, db_session, customer_user, test_service)
    assert created.status_code == 200
    favorite, = (await clients.customer.get("/customer/favorites")).json()

    async def again(notes):
        return await clients.customer.post(f"/customer/favorites/{favorite['id']}/reorder", params={"notes": notes})

    assert (await again(BUNDLE_NOTES)).status_code == 422
    assert (await again("After 20:00")).status_code == 200


@pytest.mark.parametrize("missing", ["region", "faction"])
async def test_neither_the_region_nor_the_faction_is_taken_for_granted(missing, clients, db_session):  # noqa: F811
    """Who receives the gold, and who can invite the customer in the game, depend on them."""
    without = {key: value for key, value in CHARACTER.items() if key != missing}
    before = await _count(db_session, Order), await _count(db_session, User)
    for client, path, whose in ((clients.advertiser, "/advertiser/orders", {"customer_discord_id": NOBODY}), (clients.bot, "/bot/orders", {
        "discord_id": NOBODY, "discord_username": "Customer", "service_name": "[ADVERTISER] A raid", "advertiser_discord_id": "900000000000000999",
    })):
        refused = await client.post(path, json={**without, **whose, "total_gold": 70000})
        assert (refused.status_code, [error["loc"][-1] for error in refused.json()["detail"]]) == (422, [missing]), path
    assert (await _count(db_session, Order), await _count(db_session, User)) == before


@pytest.mark.parametrize("name", ["[BUNDLE] Weekly pack", " [bundle order: Weekly pack]"])
async def test_nor_the_name_that_somebody_writes(name, clients, book, db_session):  # noqa: F811
    refused = await book(service_name=name)
    assert (refused.status_code, "cannot say that this is a bundle" in _reason(refused)) == (422, True)

    for kind, gold in (("[CUSTOM]", 0), ("[ADVERTISER]", 500)):
        before = await _count(db_session, Order)
        refused = await clients.bot.post("/bot/orders", json={
            **CHARACTER, "discord_id": NOBODY, "discord_username": "Customer", "service_name": f"{kind} {name}",
            "total_gold": gold, "advertiser_discord_id": "900000000000000999" if gold else None,
        })
        assert (refused.status_code, "cannot say that this is a bundle" in _reason(refused)) == (422, True)
        assert await _count(db_session, Order) == before

    booked = await book(service_name="A bundle of keys")
    order = await db_session.scalar(select(Order).where(Order.order_number == booked.json()["order_number"]))
    assert order.notes.startswith(f"{CUSTOM_REQUEST}A bundle of keys\n")


@pytest.mark.parametrize("kind, gold", [("[CUSTOM]", 0), ("[ADVERTISER]", 500)])
async def test_only_the_start_of_a_request_from_discord_is_taken_off(kind, gold, clients, db_session):
    """Taken off in the middle too, what is left could be the mark of a bundle, after the check."""
    asked = "[BUN[CUSTOM] DLE ORDER: Weekly pack]"
    booked = await clients.bot.post("/bot/orders", json={
        **CHARACTER, "discord_id": NOBODY, "discord_username": "Customer", "service_name": f"{kind} {asked}",
        "total_gold": gold, "advertiser_discord_id": "900000000000000999" if gold else None,
    })
    assert booked.status_code in (200, 201), booked.text
    order = await db_session.scalar(select(Order).where(Order.order_number == booked.json()["order_number"]))
    assert asked in order.notes and "[BUNDLE" not in order.notes
