"""The staff hear about every new order in the same way, whichever route creates it.

Covers:
- One message for each way to create an order, with the same fields, after the commit
- No message if the order is not created
- An order is created even if nobody can be told
- A new route that creates an order has to announce it
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from sqlalchemy import event, func, select

import app
from app.models.order import Order, OrderStatus
from app.websocket import manager
from tests.test_payment_deadline import (  # noqa: F401  `clients` is a fixture
    _again_from_web, _bundle_from_web, _custom_from_web, _from_admin, _from_advertiser, _from_discord,
    _from_favorite, _from_partner, _from_web, clients,
)
from tests.test_websocket_manager import FakeSocket

pytestmark = pytest.mark.asyncio(loop_scope="session")

SERVICE = "Mythic+ 10 Carry"
ROUTES = {
    _from_web: SERVICE,
    _again_from_web: SERVICE,
    _bundle_from_web: "[BUNDLE] Deadline bundle",
    _custom_from_web: "[Custom Order]",
    _from_favorite: SERVICE,
    _from_discord: SERVICE,
    _from_advertiser: SERVICE,
    _from_partner: SERVICE,
    _from_admin: SERVICE,
}
every_route = pytest.mark.parametrize("create", ROUTES, ids=lambda create: create.__name__)


@pytest.fixture
async def sockets():
    """The open web pages of an admin, a booster and a customer."""
    people = {role: FakeSocket() for role in ("admin", "booster", "customer")}
    for role, socket in people.items():
        await manager.connect(socket, f"page-{role}", roles=[role])
    yield people
    for role, socket in people.items():
        manager.disconnect(socket, f"page-{role}")


def _is_new(order) -> bool:
    # _again_from_web saves the finished order that it repeats.
    return isinstance(order, Order) and order.status != OrderStatus.COMPLETED


async def _saved(db_session, number: str) -> Order | None:
    return await db_session.scalar(select(Order).where(Order.order_number == number))


@every_route
async def test_every_new_order_is_announced_once(
    create, clients, sockets, db_session, customer_user, test_service  # noqa: F811
):
    response = await create(clients, db_session, customer_user, test_service)

    assert response.status_code in (200, 201), response.text
    order = await _saved(db_session, response.json()["order_number"])
    message = {
        "type": "new_order",
        # Nothing about the customer or the character: every booster gets it.
        "data": {
            "id": str(order.id),
            "order_number": order.order_number,
            "status": order.status.value,
            "total_gold": order.total_gold,
            "service_name": ROUTES[create],
        },
    }
    assert sockets["admin"].sent == [message]
    assert sockets["booster"].sent == [message]
    assert sockets["customer"].sent == []


@every_route
async def test_it_is_announced_after_the_commit(
    create, clients, sockets, db_session, customer_user, test_service, monkeypatch  # noqa: F811
):
    """Each page asks the API for the order when the message arrives: it has to be there."""
    steps = []

    def saved(session, _context):
        if any(_is_new(item) for item in session.new):
            steps.append("saved")

    def committed(_session):
        steps.append("committed")

    async def told(_message):
        steps.append("told")

    monkeypatch.setattr(sockets["admin"], "send_json", told)
    event.listen(db_session.sync_session, "after_flush", saved)
    event.listen(db_session.sync_session, "after_commit", committed)

    await create(clients, db_session, customer_user, test_service)

    assert steps[steps.index("saved"):][:3] == ["saved", "committed", "told"]


@every_route
async def test_an_order_that_is_not_created_is_not_announced(
    create, clients, sockets, db_session, customer_user, test_service  # noqa: F811
):
    def fail(session, _context):
        if any(_is_new(item) for item in session.new):
            raise RuntimeError("the database is gone")

    event.listen(db_session.sync_session, "after_flush", fail)

    with pytest.raises(RuntimeError, match="the database is gone"):
        await create(clients, db_session, customer_user, test_service)

    assert sockets["admin"].sent == []


@every_route
async def test_an_order_survives_a_message_that_fails(
    create, clients, db_session, customer_user, test_service, monkeypatch  # noqa: F811
):
    calls = []

    async def fail(message, *args, **kwargs):
        calls.append(message["type"])
        raise RuntimeError("no connection")

    monkeypatch.setattr(manager, "broadcast", fail)

    response = await create(clients, db_session, customer_user, test_service)

    assert calls == ["new_order"]
    assert response.status_code in (200, 201), response.text
    number = response.json()["order_number"]
    assert await db_session.scalar(select(func.count()).where(Order.order_number == number)) == 1


def _calls(node: ast.AST) -> set[str]:
    return {
        call.func.id for call in ast.walk(node)
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
    }


async def test_a_new_route_cannot_forget_it():
    creators = {}
    root = Path(app.__file__).parent
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and "Order" in _calls(node):
                # With its file: two routes can have the same name.
                creators[path.relative_to(root).as_posix(), node.name] = "announce_new_order" in _calls(node)

    # The import from a file builds orders with fields that Order does not have: every row fails.
    assert creators.pop(("routers/audit.py", "bulk_import_orders")) is False
    assert creators and all(creators.values()), creators
