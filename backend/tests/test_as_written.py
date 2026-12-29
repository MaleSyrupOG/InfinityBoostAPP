"""What people write is read as they wrote it. It is saved with the codes of HTML (sanitize_string), and React and Discord show
those as they are: "I'd pay" was "I&#x27;d pay".

Covers:
- Applications, their notes, the notes and the name of an order, and reviews: in every page, and in what the bot is told
- What is saved is the same as before, and sending again what was read does not add codes to it
- Every text that sanitize_string goes through is given back like this
- A text that reaches HTML without React, which is an email, is escaped there
"""

from __future__ import annotations

import ast
import html
import inspect
import uuid
from pathlib import Path

import pytest
from sqlalchemy import text

import app as package
from app.models.advertiser_application import AdvertiserApplication
from app.models.booster_application import BoosterApplication
from app.models.customer import Review
from app.models.notification import Notification, NotificationType
from app.models.order import Order, OrderStatus
from app.models.written import WrittenJSON, WrittenString, WrittenText
from app.routers import advertiser_applications, booster_applications
from app.services import email_service
from app.validation import as_written
from tests.test_application_reviews import SENT, WHO, applied, kind  # noqa: F401  fixtures
from tests.test_friend_reward import account, bought, web  # noqa: F401  fixtures
from tests.test_order_price import CHARACTER
from tests.test_team_invitations import _ok
from tests.test_who_hears import _on_their_way, told  # noqa: F401  a fixture

pytestmark = pytest.mark.asyncio(loop_scope="session")

SCRIPT, IMAGE = "<script>alert('x')</script>", '<img src=x onerror="alert(1)">'
WROTE = f"I'd pay & wait: {SCRIPT} {IMAGE}"
SAVED = html.escape(WROTE)


async def _saved(db_session, table: str, column: str, row_id: str):
    """As it is in the database."""
    return await db_session.scalar(text(f"SELECT {column} FROM {table} WHERE id = :id"), {"id": uuid.UUID(row_id)})


# -------------------------------------------------------------------------------------------- the applications


@pytest.fixture
def heard(monkeypatch):
    """What the bot is told of the applications."""
    messages = []

    async def tell_bot(what, body, **_):
        messages.append((what, body))
    for routes in (booster_applications, advertiser_applications):
        monkeypatch.setattr(routes, "tell_bot", tell_bot)
    return messages


async def test_an_application_and_its_notes(kind, web, account, bot_client, admin_client, heard, db_session):  # noqa: F811
    applicant = await account(WHO["discord_username"])
    wrote = {
        **{name: value for name, value in WHO.items() if name != "status"}, "discord_id": applicant.discord_id, **SENT[kind],
        "character_realm": "Mal'Ganis",
        **({"experience_description": WROTE, "raiderio_url": "https://raider.io/characters/eu/malganis/Thrall?a=1&b=2"}
           if kind == "booster" else {"why_join": WROTE, "previous_communities": WROTE, "languages": ["English", "Gaeilge (it's Irish)"]}),
    }
    panel, written = f"/admin/{kind}-applications", "experience_description" if kind == "booster" else "why_join"

    made = await _ok(web(applicant, "POST", f"/{kind}-applications", json=wrote))
    seen = [
        made, await _ok(admin_client.get(f"{panel}/{made['id']}")), *await _ok(admin_client.get(panel)),
        *(await _ok(bot_client.get("/bot/booster-applications")) if kind == "booster" else []),
    ]
    answered = await _ok(admin_client.patch(f"{panel}/{made['id']}/review", json={"approved": False, "admin_notes": WROTE}))

    assert [{name: one[name] for name in wrote} for one in seen] == [wrote] * len(seen)
    assert answered["admin_notes"] == (await _ok(admin_client.get(f"{panel}/{made['id']}")))["admin_notes"] == WROTE
    assert [(what, body["application_id"]) for what, body in heard] == [
        ("new-application" if kind == "booster" else "new-advertiser-application", made["id"]),
        ("application-result" if kind == "booster" else "advertiser-application-result", made["id"]),
    ]
    assert {name: heard[0][1][name] for name in wrote} == wrote and heard[1][1]["admin_notes"] == WROTE
    for column in (written, "admin_notes"):
        assert await _saved(db_session, f"{kind}_applications", column, made["id"]) == SAVED


async def test_whoever_is_approved_has_their_name(bot_client, admin_client, db_session, kind, heard):  # noqa: F811
    """Their account was made with the codes too, for who applied in Discord without having one."""
    made = await _ok(bot_client.post(f"/bot/{kind}-applications", json={
        **{name: value for name, value in WHO.items() if name != "status"}, **SENT[kind], "discord_id": "900000000000100091",
        "discord_username": "o'neill & co",
    }))

    await _ok(admin_client.patch(f"/admin/{kind}-applications/{made['id']}/review", json={"approved": True}))

    assert await db_session.scalar(text("SELECT discord_username FROM users WHERE discord_id = '900000000000100091'")) == "o'neill & co"
    assert [body["discord_username"] for _, body in heard] == ["o'neill & co"]


# ------------------------------------------------------------------------------------------------- the orders


async def test_the_notes_of_an_order(customer_client, admin_client, bot_client, db_session, test_service, told):  # noqa: F811
    order = await _ok(customer_client.post("/orders/", json={**CHARACTER, "service_id": str(test_service.id), "notes": WROTE}))
    path, number = f"/orders/{order['id']}", order["order_number"]

    read = [
        order, await _ok(customer_client.get(path)), await _ok(admin_client.get(path)),
        await _ok(customer_client.get(f"/orders/lookup/{number}")), await _ok(bot_client.get(f"/bot/orders/{number}")),
        *(await _ok(customer_client.get("/orders/", params={"my_orders": True})))["orders"],
    ]

    assert {one["notes"] for one in read if one["order_number"] == number} == {WROTE} and len(read) >= 6
    assert await _saved(db_session, "orders", "notes", order["id"]) == SAVED
    changed = await _ok(admin_client.patch(path, json={"notes": f"{read[1]['notes']}!"}))  # what was read, and one letter more
    assert changed["notes"] == f"{WROTE}!" and await _saved(db_session, "orders", "notes", order["id"]) == f"{SAVED}!"


async def test_ordering_again_what_was_read_saves_the_same(customer_client, db_session, test_service, told):  # noqa: F811
    """The order window sends the notes of the order that it repeats. Each time they got more codes."""
    asked, saved = {**CHARACTER, "service_id": str(test_service.id), "notes": WROTE}, []
    for _ in range(2):
        order = await _ok(customer_client.post("/orders/", json=asked))
        asked["notes"] = order["notes"]
        saved.append(await _saved(db_session, "orders", "notes", order["id"]))

    assert saved == [SAVED, SAVED]


async def test_the_name_of_a_custom_order(customer_client, admin_client, bot_client, told):  # noqa: F811
    """It is the first line of its notes, and every page and message calls the order that."""
    order = await _ok(customer_client.post("/orders/", json={**CHARACTER, "notes": "Custom Request: I'd do <b>all</b> & more\n\nSoon"}))

    names = {
        (await _ok(customer_client.get(f"/orders/{order['id']}")))["service_name"],
        (await _ok(bot_client.get(f"/bot/orders/{order['order_number']}")))["service_name"],
        next(one["service_name"] for one in (await _ok(admin_client.get("/orders/")))["orders"] if one["id"] == order["id"]),
    }

    assert names == {"[Custom] I'd do <b>all</b> & more"}


@pytest.mark.parametrize("what", ["a service", "a custom order", "an admin", "an advertiser", "a favourite"])
async def test_the_same_order_asked_twice_is_still_one(
    what, customer_client, admin_client, advertiser_client, customer_user, test_service, db_session, told, monkeypatch,  # noqa: F811
):
    """What is asked comes with codes, and what is compared with it does not."""
    from app.models.customer_experience import OrderFavorite

    async def in_the_server(discord_id):
        return None
    monkeypatch.setattr("app.routers.advertiser.refuse_outside_the_server", in_the_server)
    asked = {**CHARACTER, "notes": WROTE, "order_id": str(uuid.uuid4())}
    booked = {**asked, "service_id": str(test_service.id), "customer_discord_id": customer_user.discord_id, "total_gold": 5000}
    favourite = OrderFavorite(user_id=customer_user.id, service_id=test_service.id, name="Mine", **CHARACTER)
    db_session.add(favourite)
    await db_session.commit()

    async def send(**changes):
        if what == "a favourite":
            return await customer_client.post(
                f"/customer/favorites/{favourite.id}/reorder", params={"notes": WROTE, "order_id": asked["order_id"], **changes},
            )
        who, path, body = {
            "a service": (customer_client, "/orders/", {**asked, "service_id": str(test_service.id)}),
            "a custom order": (customer_client, "/orders/", asked), "an admin": (admin_client, "/admin/orders", booked),
            "an advertiser": (advertiser_client, "/advertiser/orders", {**booked, "service_id": None, "service_name": "It's & more"}),
        }[what]
        return await who.post(path, json={**body, **changes})

    first, again, other = await send(), await send(), await send(notes=f"{WROTE}!")

    assert (first.status_code, again.status_code, other.status_code) == (200, 200, 409), again.text
    assert first.json()["order_number"] == again.json()["order_number"]


LINK = "https://raider.io/characters?class=3&region=eu&copy=1&lt=2#x27;"


@pytest.mark.parametrize("wrote", [WROTE, LINK, "&amp; is how HTML writes &", "&&amp;lt;", "", "a & b &", "&#39; &nbsp; &copy;"])
async def test_only_the_codes_that_were_added_are_taken_off(wrote):
    assert as_written(html.escape(wrote)) == wrote
    assert as_written([html.escape(wrote), {"notes": html.escape(wrote)}, None, 5]) == [wrote, {"notes": wrote}, None, 5]


async def test_a_link_that_was_saved_as_it_came(bot_client, customer_client, told):  # noqa: F811
    """The bot, the advertisers and the partners send the notes without codes, and "&region" is not one: it became "(R)ion"."""
    order = await _ok(bot_client.post("/bot/orders", json={
        **CHARACTER, "discord_id": "900000000000100001", "discord_username": "TestCustomer", "total_gold": 0,
        "service_name": f"[CUSTOM] {LINK}",
    }))

    for client, path in ((bot_client, "/bot/orders/"), (customer_client, "/orders/lookup/")):
        assert (await _ok(client.get(path + order["order_number"])))["notes"] == f"Custom Request: {LINK}"


# -------------------------------------------------------------------------------------------------- the bell


async def test_a_notice_that_was_saved_with_codes(customer_client, customer_user, db_session):
    """The ones of before have the name of a custom order with them. The others have none, and are read as they are."""
    db_session.add_all([
        Notification(user_id=customer_user.id, type=NotificationType.PRICE_SET, title="Price Set", message=message)
        for message in (f"Your order WOW-1 ({SAVED}) costs 5g", f"Your order WOW-2 ({LINK}) costs 5g")
    ])
    await db_session.commit()

    read = (await _ok(customer_client.get("/notifications")))["notifications"]

    assert {one["message"] for one in read} == {f"Your order WOW-1 ({WROTE}) costs 5g", f"Your order WOW-2 ({LINK}) costs 5g"}


# ------------------------------------------------------------------------------------------------ the reviews


async def test_a_review(client, customer_client, admin_client, customer_user, booster_user, bought, db_session, told):  # noqa: F811
    order = await bought(customer_user, status=OrderStatus.COMPLETED)

    made = await _ok(customer_client.post("/customer/reviews", json={"order_id": str(order.id), "rating": 4, "comment": WROTE}))
    seen = [
        made, await _ok(customer_client.get(f"/customer/orders/{order.id}/review")),
        *await _ok(client.get("/customer/reviews")), *(await _ok(admin_client.get("/admin/reviews")))["reviews"],
        *(await _ok(client.get(f"/customer/boosters/{booster_user.id}/reviews")))["reviews"],
    ]
    changed = await _ok(customer_client.put(f"/customer/reviews/{made['id']}", json={"comment": f"{WROTE}!"}))

    mine = [one["comment"] for one in seen if one["id"] == made["id"]]
    assert mine == [WROTE] * 5
    assert changed["comment"] == f"{WROTE}!"
    assert [body["comment"] for body in told.of("new-review")] == [WROTE]
    assert await _saved(db_session, "reviews", "comment", made["id"]) == f"{SAVED}!"


# ---------------------------------------------------------------------------------------------- all of them


# Where each body with a text of sanitize_string is saved.
SAVED_IN = {
    "OrderInput": Order, "OrderUpdate": Order, "ReviewCreate": Review, "ReviewUpdate": Review,
    "BoosterApplicationForm": BoosterApplication, "BoosterApplicationCreate": BoosterApplication,
    "BoosterApplicationReview": BoosterApplication, "AdvertiserApplicationForm": AdvertiserApplication,
    "AdvertiserApplicationCreate": AdvertiserApplication, "AdvertiserApplicationReview": AdvertiserApplication,
}


def _sanitized() -> set[tuple[str, str]]:
    """Each body and field whose rule calls sanitize_string."""
    found = set()
    for path in Path(package.__file__).parent.rglob("*.py"):
        for body in (node for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))) if isinstance(node, ast.ClassDef)):
            for rule in (node for node in body.body if isinstance(node, ast.FunctionDef)):
                if not any(isinstance(node, ast.Name) and node.id == "sanitize_string" for node in ast.walk(rule)):
                    continue
                found |= {
                    (body.name, field.value) for decorator in rule.decorator_list
                    if isinstance(decorator, ast.Call) and getattr(decorator.func, "id", None) == "field_validator"
                    for field in decorator.args
                }
    return found


async def test_every_text_that_is_saved_with_codes_is_read_without_them():
    """A new one needs its column in app/models/written.py: any page or message that reads it is right then."""
    columns = {
        f"{body}.{field}": type(SAVED_IN[body].__table__.columns[field].type) for body, field in _sanitized()
    }

    assert len(columns) > 15 and "OrderInput.notes" in columns
    assert {name: kind for name, kind in columns.items() if kind not in (WrittenText, WrittenString, WrittenJSON)} == {}


# --------------------------------------------------------------------------------------------------- the emails


EMAILS = [send for name, send in inspect.getmembers(email_service, inspect.isfunction) if name.startswith("send_") and name != "send_email"]


@pytest.fixture
def mails(monkeypatch):
    sent = []
    monkeypatch.setattr(email_service, "send_email", lambda *, to_email, html_content, **_: sent.append((to_email, html_content)) or True)
    return sent


@pytest.mark.parametrize("send", EMAILS, ids=lambda send: send.__name__)
async def test_an_email_shows_what_people_write_as_text(send, mails):
    """The name of a custom order is what its customer wrote, and an email is read without React."""
    texts = {
        name: WROTE for name, parameter in inspect.signature(send).parameters.items() if name not in ("to_email", "total_gold")
    }
    numbers = {"total_gold": 5000} if "total_gold" in inspect.signature(send).parameters else {}

    send(to_email="o'neill@example.com", **texts, **numbers)

    (address, content), = mails
    assert address == "o'neill@example.com" and SAVED in content
    assert "<script" not in content and "<img" not in content and "&amp;amp;" not in content


async def test_every_email_is_sent_by_somebody():
    """One that nobody sends says what the app does not do: "awaiting payment" to who has just ordered, for example."""
    sources = [path.read_text(encoding="utf-8") for path in Path(package.__file__).parent.rglob("*.py") if path.name != "email_service.py"]

    assert [send.__name__ for send in EMAILS if not any(f"email_service.{send.__name__}" in source for source in sources)] == []


async def test_the_email_of_a_custom_order(bot_client, admin_client, customer_user, db_session, mails, told):  # noqa: F811
    """From the bot, which sends it without codes, to the email of its price."""
    customer_user.email, customer_user.email_order_updates = "customer@example.com", True
    db_session.add(customer_user)
    await db_session.commit()
    try:
        order = await _ok(bot_client.post("/bot/orders", json={
            **CHARACTER, "discord_id": customer_user.discord_id, "discord_username": "TestCustomer", "total_gold": 0,
            "service_name": f"[CUSTOM] {IMAGE}",
        }))
        await _ok(bot_client.patch(f"/bot/orders/{order['order_number']}", json={"total_gold": 5000}))
        await _on_their_way()
    finally:
        customer_user.email = None

    (_, content), = mails
    assert html.escape(f"[Custom] {IMAGE}") in content and "<img" not in content
