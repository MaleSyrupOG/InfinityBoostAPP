"""Who books an order for whom, and how many requests without a price a customer can have.

Covers:
- An advertiser does not book for themselves: on the web, with /book-order nor in a file. They order as a customer
- An admin who books for somebody earns no commission with it, unless they are an advertiser too
- A customer has three custom orders without a price at most, by the web and by Discord together, whoever asks for them
- One that got its price or was cancelled leaves its place, and requests that come at once do not pass the limit
"""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import func, select

from app.models.order import Order, OrderStatus
from app.models.user import User, UserRole
from app.permissions import ALL_PERMISSIONS
from tests.test_discord_balance import apart  # noqa: F401  fixture
from tests.test_friend_reward import account, web  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

NOT_FOR_ONESELF = "You cannot book an order for yourself: order it as a customer"
CHARACTER = {"character_name": "Thrall", "character_realm": "Draenor", "region": "eu", "faction": "horde"}
COLUMNS = "service_name,character_name,character_realm,region,faction,customer_discord_id,total_gold"


def _count(db_session, customer: User):
    return db_session.scalar(select(func.count(Order.id)).where(Order.customer_id == customer.id))


# --------------------------------------------------------------------------------------------- for oneself


@pytest.fixture
def book(web, bot_client, test_service):  # noqa: F811
    """Somebody books an order for the customer with this Discord id, in each of the three ways."""
    async def send(how: str, who: User, customer_id: str):
        if how == "the form":
            return await web(who, "POST", "/advertiser/orders", json={
                **CHARACTER, "customer_discord_id": customer_id, "service_id": str(test_service.id), "total_gold": 100_000,
            })
        if how == "/book-order":
            return await bot_client.post("/bot/orders", json={
                **CHARACTER, "discord_id": customer_id, "discord_username": "Customer", "total_gold": 100_000,
                "service_name": "[ADVERTISER] A key", "advertiser_discord_id": who.discord_id,
                "notes": f"[Booked by advertiser: {who.discord_username}]\nAfter 20:00",
            })
        row = f"{test_service.name},Thrall,Draenor,eu,horde,{customer_id},100000"
        return await web(who, "POST", "/admin/bulk-import/orders", files={"file": ("orders.csv", f"{COLUMNS}\n{row}", "text/csv")})
    return send


@pytest.mark.parametrize("how, roles", [
    ("the form", ["advertiser"]), ("the form", ["admin"]), ("/book-order", ["advertiser"]), ("/book-order", ["admin"]),
    ("a file", ["admin", "advertiser"]),
], ids=str)
async def test_nobody_books_an_order_for_themselves(how, roles, book, account, db_session):  # noqa: F811
    seller = await account(
        "Seller", role=UserRole.ADMIN if "admin" in roles else UserRole.ADVERTISER, roles=["customer", *roles],
        admin_permissions=ALL_PERMISSIONS,
    )

    answer = await book(how, seller, seller.discord_id)

    if how == "a file":
        assert answer.json()["errors"] == [{"row": 2, "error": f"customer_discord_id: {NOT_FOR_ONESELF}"}], answer.text
    else:
        assert (answer.status_code, answer.json()["detail"]) == (400, NOT_FOR_ONESELF)
    assert await _count(db_session, seller) == 0


async def test_somebody_without_an_account_yet_does_not_book_for_themselves_either(bot_client, db_session):
    stranger = "900000000000000771"

    refused = await bot_client.post("/bot/orders", json={
        **CHARACTER, "discord_id": stranger, "discord_username": "New", "service_name": "[ADVERTISER] A key",
        "total_gold": 100_000, "advertiser_discord_id": stranger,
    })

    assert (refused.status_code, refused.json()["detail"]) == (400, NOT_FOR_ONESELF)
    assert await db_session.scalar(select(User.id).where(User.discord_id == stranger)) is None


@pytest.mark.parametrize("how", ["the form", "/book-order"])
@pytest.mark.parametrize("roles, earns", [
    (["admin"], False), (["admin", "advertiser"], True), (["advertiser"], True),
], ids=["an admin", "an admin who is an advertiser", "an advertiser"])
async def test_an_admin_earns_nothing_with_the_orders_that_they_book(
    how, roles, earns, book, account, customer_user, db_session,  # noqa: F811
):
    seller = await account(
        "Seller", role=UserRole.ADMIN if "admin" in roles else UserRole.ADVERTISER, roles=["customer", *roles],
        admin_permissions=ALL_PERMISSIONS,
    )

    made = await book(how, seller, customer_user.discord_id)

    assert made.status_code == 200, made.text
    order = await db_session.scalar(select(Order).where(Order.order_number == made.json()["order_number"]))
    assert (order.advertiser_id, order.advertiser_commission_rate_bp) == ((seller.id, 1500) if earns else (None, None))
    assert order.by_advertiser is earns
    assert ("[Booked by an admin]" in order.notes) is (not earns)
    if how == "/book-order":
        assert (made.json()["advertiser_cut"], made.json()["commission_rate_display"]) == ((15_000, "15.00%") if earns else (0, None))


async def test_an_admin_without_the_permission_of_the_orders_books_nothing(book, account, customer_user, db_session):  # noqa: F811
    clerk = await account("Clerk", role=UserRole.ADMIN, roles=["customer", "admin"], admin_permissions=["MANAGE_CATALOG"])

    for how in ("the form", "/book-order"):
        refused = await book(how, clerk, customer_user.discord_id)
        assert (refused.status_code, refused.json()["detail"]) == (403, (
            "Your admin account has no permission to manage orders. The owner of the website can give it to you in Users"
        )), how


@pytest.mark.parametrize("roles, says", [
    (None, "Your Discord account has no profile on the website. Sign in there once, and the owner of the website can give you permission to "
           "manage orders in Users"),
    (["customer"], "Only an admin with permission to manage orders can do this. The role is given in the Discord server, and the "
                   "permission in Users, on the website"),
], ids=["without an account", "their account is of a customer"])
async def test_an_admin_of_discord_alone_does_not_become_an_advertiser(  # noqa: F811
    roles, says, account, bot_client, customer_user, db_session,  # noqa: F811
):
    """/book-order lets the admins of the server in, and it made an advertiser with a commission out of them."""
    boss = (await account("Boss", roles=roles)).discord_id if roles else "900000000000000773"
    asked = {
        **CHARACTER, "discord_id": customer_user.discord_id, "discord_username": "Customer", "total_gold": 100_000,
        "service_name": "[ADVERTISER] A key", "advertiser_discord_id": boss,
    }
    before = await _count(db_session, customer_user)

    refused = await bot_client.post("/bot/orders", json={**asked, "is_advertiser": False})

    assert (refused.status_code, refused.json()["detail"]) == (403, says)
    assert await _count(db_session, customer_user) == before
    assert await db_session.scalar(select(User.roles).where(User.discord_id == boss)) == roles
    # With the role of the advertisers they are one, and their account is made with their first order.
    booked = await bot_client.post("/bot/orders", json={**asked, "is_advertiser": True})
    assert (booked.status_code, booked.json()["advertiser_cut"]) == (200, 15_000), booked.text


async def test_an_advertiser_of_the_website_is_one_without_the_role_of_discord(bot_client, account, customer_user):  # noqa: F811
    seller = await account("Seller", role=UserRole.ADVERTISER, roles=["customer", "advertiser"])

    booked = await bot_client.post("/bot/orders", json={
        **CHARACTER, "discord_id": customer_user.discord_id, "discord_username": "Customer", "total_gold": 100_000,
        "service_name": "[ADVERTISER] A key", "advertiser_discord_id": seller.discord_id, "is_advertiser": False,
    })

    assert (booked.status_code, booked.json()["advertiser_cut"]) == (200, 15_000), booked.text


# --------------------------------------------------------------------------------- requests without a price


@pytest.fixture
def ask(web, bot_client):  # noqa: F811
    """A custom order without a price. "somebody else" books it for the customer in Discord."""
    async def send(how: str, customer: User, by: User | None = None):
        if how == "web":
            return await web(customer, "POST", "/orders/", json={**CHARACTER, "notes": "A raid"})
        return await bot_client.post("/bot/orders", json={
            **CHARACTER, "discord_id": customer.discord_id, "discord_username": customer.discord_username,
            "service_name": "[CUSTOM] A raid", "total_gold": 0, **({"advertiser_discord_id": by.discord_id} if by else {}),
        })
    return send


@pytest.mark.parametrize("last", ["web", "discord", "somebody else"])
async def test_the_fourth_request_without_a_price_is_refused(last, ask, account, advertiser_user, db_session):  # noqa: F811
    customer = await account("Asker")
    answers = [await ask("web", customer), await ask("discord", customer), await ask("discord", customer, advertiser_user)]
    assert [one.status_code for one in answers] == [200] * 3, answers[-1].text
    numbers = [one.json()["order_number"] for one in answers]

    refused = await ask("web" if last == "web" else "discord", customer, advertiser_user if last == "somebody else" else None)

    waiting = f"{numbers[0]}, {numbers[1]} and {numbers[2]}"
    assert (refused.status_code, refused.json()["detail"]) == (409, (
        f"This customer already has 3 custom orders that wait for a price: {waiting}. They can have another one when one of "
        "them gets its price or is cancelled" if last == "somebody else" else
        f"You already have 3 custom orders that wait for a price: {waiting}. You can ask for another one when one of them "
        "gets its price, or if you cancel it"
    ))
    assert await _count(db_session, customer) == 3


@pytest.mark.parametrize("change", [{"total_gold": 70_000}, {"status": "cancelled"}], ids=str)
async def test_one_that_got_its_price_or_was_cancelled_leaves_its_place(change, ask, account, bot_client):  # noqa: F811
    customer = await account("Asker")
    first, *_ = [(await ask("web", customer)).json()["order_number"] for _ in range(3)]
    assert (await ask("web", customer)).status_code == 409

    assert (await bot_client.patch(f"/bot/orders/{first}", json=change)).status_code == 200

    assert (await ask("web", customer)).status_code == 200
    assert (await ask("discord", customer)).status_code == 409


async def test_the_limit_is_only_for_requests_without_a_price(ask, web, account, test_service):  # noqa: F811
    """Neither for the services of the catalogue nor for another customer."""
    customer = await account("Asker")
    for _ in range(3):
        await ask("web", customer)

    bought = await web(customer, "POST", "/orders/", json={**CHARACTER, "service_id": str(test_service.id)})

    assert bought.status_code == 200, bought.text
    assert (await ask("web", await account("Another"))).status_code == 200


async def test_requests_that_come_at_once_do_not_pass_the_limit(apart):  # noqa: F811
    def on_the_web():
        return apart.customer.post("/orders/", json={**CHARACTER, "notes": "A raid"})

    def in_discord():
        return apart.bot.post("/bot/orders", json={
            **CHARACTER, "discord_id": apart.user.discord_id, "discord_username": "TwoSides", "service_name": "[CUSTOM] A raid",
            "total_gold": 0,
        })

    answers = await asyncio.gather(*(send() for send in (on_the_web, in_discord) * 3))

    assert sorted(answer.status_code for answer in answers) == [200] * 3 + [409] * 3, [one.text for one in answers]
    waiting = await apart.db.scalar(select(func.count(Order.id)).where(
        Order.customer_id == apart.user.id, Order.status == OrderStatus.PENDING,
    ))
    assert waiting == 3
