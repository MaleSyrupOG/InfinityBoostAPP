"""No order is made for a suspended account, whoever asks for it and wherever.

The session of the web turns away whoever is suspended. Nothing does it for them in Discord, nor for an order that
somebody else books: each route has to look.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from sqlalchemy import func, select, update

import app
from app.models.order import Order, OrderStatus
from app.models.user import User
from tests.test_bulk_import import GOOD, _file, _import
from tests.test_new_order_notice import _calls
from tests.test_order_price import CHARACTER
from tests.test_payment_deadline import (  # noqa: F401  `clients` is a fixture
    _again_from_web, _bundle_from_web, _custom_from_web, _from_advertiser, _from_discord, _from_favorite, _from_partner,
    _from_web, clients,
)

THEIR_OWN = (403, "Your account has been suspended")
OF_THE_CUSTOMER = (400, "The account of this customer is suspended")
BOOKED = {"service_name": "[ADVERTISER] A raid", "total_gold": 70000}


async def _custom_from_discord(clients, db_session, user, service):  # noqa: F811
    return await _from_discord(clients, db_session, user, service, service_id=None, service_name="[CUSTOM] A raid", total_gold=0)


async def _booked_in_discord(clients, db_session, user, service, **values):  # noqa: F811
    advertiser = await db_session.scalar(select(User.discord_id).where(User.discord_username == "TestAdvertiser"))
    return await _from_discord(clients, db_session, user, service, **{"advertiser_discord_id": advertiser, **values})


async def _booked_text_in_discord(clients, db_session, user, service):  # noqa: F811
    return await _booked_in_discord(clients, db_session, user, service, service_id=None, **BOOKED)


async def _from_admin(clients, db_session, user, service):  # noqa: F811
    return await clients.admin.post("/admin/orders", json={
        **CHARACTER, "customer_discord_id": user.discord_id, "service_id": str(service.id), "total_gold": 70000,
    })


async def _suspend(db_session, user) -> None:
    await db_session.execute(update(User).where(User.id == user.id).values(is_banned=True))
    db_session.expire_all()


async def _orders(db_session) -> int:
    # _again_from_web saves the finished order that it repeats.
    return await db_session.scalar(select(func.count()).where(Order.status != OrderStatus.COMPLETED))


WAYS = {
    _from_web: THEIR_OWN, _again_from_web: THEIR_OWN, _bundle_from_web: THEIR_OWN, _custom_from_web: THEIR_OWN,
    _from_favorite: THEIR_OWN, _from_discord: THEIR_OWN, _custom_from_discord: THEIR_OWN,
    _booked_in_discord: OF_THE_CUSTOMER, _booked_text_in_discord: OF_THE_CUSTOMER, _from_advertiser: OF_THE_CUSTOMER,
    _from_admin: OF_THE_CUSTOMER, _from_partner: OF_THE_CUSTOMER,
}


@pytest.mark.parametrize("create, refusal", WAYS.items(), ids=lambda value: getattr(value, "__name__", ""))
async def test_a_suspended_customer_gets_no_order(
    create, refusal, clients, db_session, customer_user, test_service,  # noqa: F811
):
    await _suspend(db_session, customer_user)
    before = await _orders(db_session)

    refused = await create(clients, db_session, customer_user, test_service)

    assert (refused.status_code, refused.json().get("detail")) == refusal
    assert await _orders(db_session) == before


@pytest.mark.parametrize("create", WAYS, ids=lambda create: create.__name__)
async def test_anybody_else_gets_it(create, clients, db_session, customer_user, test_service):  # noqa: F811
    """The same requests: it is the suspension that stops them, and nothing else."""
    before = await _orders(db_session)

    made = await create(clients, db_session, customer_user, test_service)

    assert made.status_code in (200, 201), made.text
    assert await _orders(db_session) == before + 1


async def test_a_file_leaves_out_the_row_of_a_suspended_customer(admin_client, db_session, customer_user):
    await _suspend(db_session, customer_user)
    before = await _orders(db_session)

    answer = await _import(admin_client, _file({**GOOD, "customer_discord_id": customer_user.discord_id}, GOOD))

    assert (answer["successful"], answer["errors"]) == (1, [
        {"row": 2, "error": "customer_discord_id: The account of this customer is suspended"},
    ])
    assert await _orders(db_session) == before + 1


@pytest.mark.parametrize("book", [_booked_in_discord, _booked_text_in_discord])
async def test_a_suspended_advertiser_books_nothing_in_discord(
    book, clients, db_session, customer_user, advertiser_user, test_service,  # noqa: F811
):
    """On the web their session is refused before."""
    await _suspend(db_session, advertiser_user)
    before = await _orders(db_session)

    refused = await book(clients, db_session, customer_user, test_service)

    assert (refused.status_code, refused.json()["detail"]) == THEIR_OWN
    assert await _orders(db_session) == before


def test_a_new_route_cannot_forget_it():
    """Whatever creates an order asks for a session, which refuses them, or looks at the account of the customer."""
    from_their_session = {"create_order", "reorder_from_favorite"}
    looks = {"refuse_suspended", "find_or_create_customer"}
    root = Path(app.__file__).parent
    creators = {
        node.name: bool(looks & _calls(node))
        for path in root.rglob("*.py") for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and "Order" in _calls(node)
    }

    assert from_their_session <= creators.keys()
    assert all(looked for name, looked in creators.items() if name not in from_their_session), creators
