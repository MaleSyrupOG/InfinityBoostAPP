"""A partner has as many orders waiting for their payment as Partners says, and no more: each one has a ticket in Discord.

Covers:
- The one that is too many is refused with how many wait, how many it can have and when it can go on. Nothing is left of it
- One that is paid, goes on or is cancelled leaves its place. One of 0g has a ticket too, so it counts
- Each partner has its own number, 20 if nobody wrote another one, and requests that come at once do not pass it
- An order that is asked for again with the same id is the same one: one order, one ticket and one place
- The owner reads and changes the number in Partners, and who changed what is in the Audit Log. Who revokes one is there too
"""

from __future__ import annotations

import asyncio
import hashlib
import uuid

import httpx
import pytest
from sqlalchemy import delete, func, select, text, update

from app.main import app
from app.models.audit import AuditAction, AuditLog
from app.models.order import Order, OrderStatus
from app.models.partner import ApiPartner
from app.routers import partner as routes
from tests.conftest import make_token
from tests.test_discord_balance import apart  # noqa: F401  a fixture
from tests.test_order_price import CHARACTER
from tests.test_partner_limit import SCOPES, ask, partner  # noqa: F401  fixtures
from tests.test_payment_deadline import _migration_sql

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.fixture
def tickets(monkeypatch) -> list[str]:
    """The payment tickets that the bot is asked for."""
    asked = []

    async def opened(_db, order, _service_name):
        asked.append(order.order_number)
    monkeypatch.setattr(routes, "open_payment_ticket", opened)
    return asked


@pytest.fixture
def order(ask, customer_user, test_service, tickets):  # noqa: F811
    """One more order of this partner."""
    async def send(key: str = "Guild", **changes):
        return await ask(key, "/partner/orders", "POST", json={
            **CHARACTER, "service_id": str(test_service.id), "customer_discord_id": customer_user.discord_id, **changes,
        })
    return send


async def _at_most(db_session, partner: ApiPartner, number: int) -> None:  # noqa: F811
    partner.max_unpaid_orders = number
    await db_session.commit()


def _count(db, partner: ApiPartner):  # noqa: F811
    return db.scalar(select(func.count(Order.id)).where(Order.partner_id == partner.id))


def _too_many(answer, waiting: int, most: int) -> None:
    assert (answer.status_code, answer.json()["detail"]) == (409, (
        f"You already have {waiting} order{'' if waiting == 1 else 's'} waiting for payment, and you can have {most} at once. "
        "You can make another one when one of them is paid or cancelled"
    ))


# ------------------------------------------------------------------------------------------------- the limit


async def test_the_order_that_is_too_many_is_refused(partner, order, tickets, db_session, test_service):  # noqa: F811
    guild = await partner("Guild", 60)
    await _at_most(db_session, guild, 2)

    made = [await order() for _ in range(2)]
    refused = await order()

    assert [one.status_code for one in made] == [201, 201], made[-1].text
    _too_many(refused, 2, 2)
    assert await _count(db_session, guild) == 2 and tickets == [one.json()["order_number"] for one in made]
    assert await db_session.scalar(select(func.count(AuditLog.id)).where(
        AuditLog.action == AuditAction.ORDER_CREATED, AuditLog.user_name == "Guild",
    )) == 2


@pytest.mark.parametrize("change", [
    {"status": OrderStatus.CONFIRMED, "gold_paid": 50_000}, {"status": OrderStatus.CANCELLED}, {"status": OrderStatus.IN_PROGRESS},
    {"gold_paid": 50_000},
], ids=["confirmed", "cancelled", "in progress", "paid, and still to be confirmed"])
async def test_one_that_does_not_wait_any_more_leaves_its_place(change, partner, order, db_session):  # noqa: F811
    guild = await partner("Guild", 60)
    await _at_most(db_session, guild, 1)
    first = await db_session.get(Order, uuid.UUID((await order()).json()["id"]))
    _too_many(await order(), 1, 1)

    for field, value in change.items():
        setattr(first, field, value)
    await db_session.commit()

    assert (await order()).status_code == 201
    _too_many(await order(), 1, 1)


@pytest.mark.parametrize("still", [{"total_gold": 0}, {"gold_paid": 10_000}], ids=["of 0g", "a part is paid"])
async def test_what_still_has_its_payment_ticket_keeps_its_place(still, partner, order, db_session):  # noqa: F811
    guild = await partner("Guild", 60)
    await _at_most(db_session, guild, 1)
    first = await db_session.get(Order, uuid.UUID((await order()).json()["id"]))
    for field, value in still.items():
        setattr(first, field, value)
    await db_session.commit()

    _too_many(await order(), 1, 1)


async def test_each_partner_has_its_own_number(partner, order, customer_client, db_session, test_service):  # noqa: F811
    one, other = await partner("Guild", 60), await partner("Another guild", 60)
    await _at_most(db_session, one, 1)
    await _at_most(db_session, other, 2)
    assert (await customer_client.post("/orders/", json={**CHARACTER, "service_id": str(test_service.id)})).status_code == 200

    answers = [(await order(key)).status_code for key in ("Guild", "Guild", "Another guild", "Another guild", "Another guild")]

    assert answers == [201, 409, 201, 201, 409]  # neither the one of its customer nor the ones of the other partner count


async def test_it_can_have_twenty_if_nobody_says_another_number(partner, order, db_session):  # noqa: F811
    guild = await partner("Guild", 60)

    answers = [(await order()).status_code for _ in range(21)]

    assert (guild.max_unpaid_orders, answers) == (20, [201] * 20 + [409])


async def test_the_partners_of_before_get_twenty_too(db_session):
    """As the migration leaves the table: whoever was there gets a number, and so does a row that does not say it."""
    async with db_session.begin_nested() as changes:
        await db_session.execute(text("ALTER TABLE api_partners DROP COLUMN max_unpaid_orders"))
        await db_session.execute(text(
            "INSERT INTO api_partners (id, name, api_key_hash, permissions, rate_limit_per_minute, is_active, created_at) "
            "VALUES (gen_random_uuid(), 'Before', 'before', '[]', 60, true, now())"
        ))
        await db_session.execute(text(_migration_sql("070_unpaid_orders_of_partners", "ADD_IT")))
        assert await db_session.scalar(text("SELECT max_unpaid_orders FROM api_partners WHERE name = 'Before'")) == 20
        await changes.rollback()


@pytest.fixture
async def shared(apart, test_service, tickets):  # noqa: F811
    """A partner and a customer that several real connections see, as in production."""
    guild = ApiPartner(
        name="At once", api_key_hash=hashlib.sha256(b"At once").hexdigest(), permissions=SCOPES, max_unpaid_orders=2,
    )
    async with apart.session() as session:
        session.add(guild)
        await session.commit()

    async def send(**changes):
        return await apart.bot.post("/partner/orders", headers={"X-Partner-Key": "At once"}, json={
            **CHARACTER, "service_id": str(test_service.id), "customer_discord_id": apart.user.discord_id, **changes,
        })
    yield guild, send, apart.session
    async with apart.session() as session:
        orders = select(Order.order_number).where(Order.partner_id == guild.id)
        await session.execute(delete(AuditLog).where(AuditLog.resource_id.in_(orders)))
        await session.execute(delete(ApiPartner).where(ApiPartner.id == guild.id))
        await session.commit()


async def test_orders_that_come_at_once_do_not_pass_the_limit(shared, tickets):
    guild, send, session_factory = shared

    answers = await asyncio.gather(*(send() for _ in range(6)))

    assert sorted(one.status_code for one in answers) == [201] * 2 + [409] * 4, [one.text for one in answers]
    async with session_factory() as session:
        assert await _count(session, guild) == len(tickets) == 2


async def test_the_limit_waits_for_the_other_order_by_itself(shared):
    """The row of the partner is locked for the count, and not because the time of its last request is written before."""
    guild, _, session_factory = shared
    async with session_factory() as first, session_factory() as second:
        await routes.refuse_more_orders(first, guild)
        waiting = asyncio.create_task(routes.refuse_more_orders(second, guild))
        done, _ = await asyncio.wait({waiting}, timeout=0.5)
        assert not done
        await first.commit()
        await asyncio.wait_for(waiting, timeout=10)


# ------------------------------------------------------------------------------------------- the same one, twice


async def test_an_order_asked_twice_is_one_order_and_takes_one_place(partner, order, tickets, db_session):  # noqa: F811
    """Its answer was lost. With the limit reached, the second time says what the first one said."""
    guild = await partner("Guild", 60)
    await _at_most(db_session, guild, 1)
    asked = {"order_id": str(uuid.uuid4()), "notes": "It's for tonight"}

    first, again = await order(**asked), await order(**asked)

    assert (first.status_code, again.status_code) == (201, 201), again.text
    assert first.json() == again.json() and first.json()["id"] == asked["order_id"]
    assert await _count(db_session, guild) == 1 and tickets == [first.json()["order_number"]]
    _too_many(await order(order_id=str(uuid.uuid4())), 1, 1)


async def test_asked_twice_at_once_it_is_one_too(shared, tickets):
    guild, send, session_factory = shared
    asked = {"order_id": str(uuid.uuid4())}

    answers = await asyncio.gather(*(send(**asked) for _ in range(3)))

    assert [one.status_code for one in answers] == [201] * 3, [one.text for one in answers]
    assert {one.json()["id"] for one in answers} == {asked["order_id"]} and len(tickets) == 1
    async with session_factory() as session:
        assert await _count(session, guild) == 1


async def test_asked_again_later_it_says_how_the_order_is_now(partner, order, db_session):  # noqa: F811
    await partner("Guild", 60)
    asked = {"order_id": str(uuid.uuid4())}
    made = await db_session.get(Order, uuid.UUID((await order(**asked)).json()["id"]))
    made.status = OrderStatus.CANCELLED
    await db_session.commit()

    again = await order(**asked)

    assert (again.status_code, again.json()["status"]) == (201, "cancelled")


@pytest.mark.parametrize("change", [
    {"region": "us"}, {"character_name": "Anothername"}, {"character_realm": "Illidan"}, {"faction": "alliance"},
    {"notes": "In the morning"}, {"character_class": "mage"},
], ids=lambda change: next(iter(change)))
async def test_another_order_with_the_same_id_is_refused(change, partner, order, db_session):  # noqa: F811
    guild = await partner("Guild", 60)
    asked = {"order_id": str(uuid.uuid4())}
    number = (await order(**asked)).json()["order_number"]

    refused = await order(**{**asked, **change})

    assert (refused.status_code, refused.json()["detail"]) == (409, (
        f"The order {number} was already made with this id, and it is not the same. To make another one, send another id"
    ))
    assert await _count(db_session, guild) == 1


async def test_the_id_of_an_order_of_somebody_else_is_refused_without_its_number(
    partner, order, customer_client, test_service,  # noqa: F811
):
    await partner("Guild", 60)
    await partner("Another guild", 60)
    asked = {"order_id": str(uuid.uuid4())}
    of_the_web = await customer_client.post("/orders/", json={
        **CHARACTER, "service_id": str(test_service.id), "order_id": str(uuid.uuid4()),
    })
    assert (await order(**asked)).status_code == 201

    for refused in (await order("Another guild", **asked), await order(order_id=of_the_web.json()["id"])):
        assert (refused.status_code, refused.json()["detail"]) == (409, "This id is the one of another order. Send another one")


async def test_the_documentation_says_it():
    route = app.openapi()["paths"]["/partner/orders"]["post"]

    assert "waiting for payment" in route["description"] and "409" in route["description"]
    assert "waiting for payment" in route["responses"]["409"]["description"]
    asked = app.openapi()["components"]["schemas"]["PartnerCreateOrder"]
    assert "order_id" not in asked["required"] and "same id" in asked["properties"]["order_id"]["description"]


# ------------------------------------------------------------------------------------------------- in Partners


async def _changes(db_session, partner_id: str) -> list[tuple]:
    entries = await db_session.scalars(
        select(AuditLog).where(AuditLog.resource_type == "api_partner", AuditLog.resource_id == partner_id).order_by(AuditLog.created_at)
    )
    return [(one.action, one.user_name, one.resource_name, one.details) for one in entries]


async def test_the_owner_writes_the_number_and_the_audit_log_says_it(admin_client, db_session):
    made = await admin_client.post("/admin/partners", json={"name": "Guild", "permissions": SCOPES, "max_unpaid_orders": 5})
    assert (made.status_code, made.json()["max_unpaid_orders"]) == (201, 5), made.text
    path = f"/admin/partners/{made.json()['id']}"

    changed = await admin_client.put(path, json={"max_unpaid_orders": 7, "rate_limit_per_minute": 60, "name": "Guild"})
    same = await admin_client.put(path, json={"max_unpaid_orders": 7})

    assert (changed.status_code, changed.json()["max_unpaid_orders"], same.json()["max_unpaid_orders"]) == (200, 7, 7)
    listed = next(one for one in (await admin_client.get("/admin/partners")).json() if one["name"] == "Guild")
    assert (listed["max_unpaid_orders"], listed["unpaid_orders"]) == (7, 0)
    assert await _changes(db_session, made.json()["id"]) == [
        (AuditAction.ADMIN_SETTING_CHANGED, "TestAdmin", "Guild", {
            "change": "created", "permissions": SCOPES, "rate_limit_per_minute": 60, "max_unpaid_orders": 5,
        }),
        (AuditAction.ADMIN_SETTING_CHANGED, "TestAdmin", "Guild", {"changes": {"max_unpaid_orders": {"before": 5, "after": 7}}}),
    ]
    assert made.json()["api_key"] not in str(await _changes(db_session, made.json()["id"]))


async def test_who_saves_at_the_same_time_is_in_the_audit_log(shared, admin_user):  # noqa: F811
    """Two admins, with a connection each: what the second one changed is what the first one wrote, not what was there before."""
    guild, _, session_factory = shared
    transport = httpx.ASGITransport(app=app)
    async with session_factory() as first, httpx.AsyncClient(
        transport=transport, base_url="http://localhost", headers={"Authorization": "Bearer " + make_token(admin_user.discord_id)},
    ) as second:
        await first.execute(update(ApiPartner).where(ApiPartner.id == guild.id).values(max_unpaid_orders=9))
        saving = asyncio.create_task(second.put(f"/admin/partners/{guild.id}", json={"max_unpaid_orders": 3}))
        done, _ = await asyncio.wait({saving}, timeout=0.5)
        assert not done
        await first.commit()
        assert (await asyncio.wait_for(saving, timeout=10)).status_code == 200

    async with session_factory() as session:
        entries = await _changes(session, str(guild.id))
        await session.execute(delete(AuditLog).where(AuditLog.resource_id == str(guild.id)))
        await session.commit()
    assert [details["changes"] for *_, details in entries] == [{"max_unpaid_orders": {"before": 9, "after": 3}}]


async def test_who_revokes_a_partner_is_in_the_audit_log_once(admin_client, db_session):
    made = (await admin_client.post("/admin/partners", json={"name": "Guild", "permissions": SCOPES})).json()
    path = f"/admin/partners/{made['id']}"

    async def revoke() -> tuple:
        answer = await admin_client.delete(path)
        listed = next(one for one in (await admin_client.get("/admin/partners")).json() if one["id"] == made["id"])
        return answer.status_code, listed["is_active"], listed["revoked_at"]

    first, again = await revoke(), await revoke()

    assert first[:2] == (200, False) and first[2] and again == first  # nor the time when it was
    assert (await _changes(db_session, made["id"]))[1:] == [
        (AuditAction.ADMIN_SETTING_CHANGED, "TestAdmin", "Guild", {"change": "revoked"}),
    ]


async def test_two_admins_who_revoke_it_at_once_are_one_entry(shared, admin_user):  # noqa: F811
    guild, _, session_factory = shared
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost",
        headers={"Authorization": "Bearer " + make_token(admin_user.discord_id)},
    ) as admin:
        answers = await asyncio.gather(*(admin.delete(f"/admin/partners/{guild.id}") for _ in range(4)))

    async with session_factory() as session:
        entries = await _changes(session, str(guild.id))
        await session.execute(delete(AuditLog).where(AuditLog.resource_id == str(guild.id)))
        await session.commit()
    assert [answer.status_code for answer in answers] == [200] * 4
    assert [details for *_, details in entries] == [{"change": "revoked"}]


async def test_the_list_says_how_many_wait(admin_client, partner, order, db_session):  # noqa: F811
    guild = await partner("Guild", 60)
    waiting = [await db_session.get(Order, uuid.UUID((await order()).json()["id"])) for _ in range(3)]
    waiting[0].status = OrderStatus.CANCELLED
    await db_session.commit()

    listed = next(one for one in (await admin_client.get("/admin/partners")).json() if one["id"] == str(guild.id))

    assert (listed["order_count"], listed["unpaid_orders"], listed["max_unpaid_orders"]) == (3, 2, 20)


async def test_a_lower_number_takes_nothing_away(admin_client, partner, order, db_session):  # noqa: F811
    guild = await partner("Guild", 60)
    for _ in range(3):
        await order()

    saved = await admin_client.put(f"/admin/partners/{guild.id}", json={"max_unpaid_orders": 1})

    assert (saved.status_code, saved.json()["max_unpaid_orders"]) == (200, 1)
    assert (saved.json()["order_count"], saved.json()["unpaid_orders"]) == (3, 3)  # as in the list
    _too_many(await order(), 3, 1)
    assert await _count(db_session, guild) == 3


@pytest.mark.parametrize("number", [0, -1, 501, 2.5, "many"])
async def test_a_number_that_makes_no_sense_is_refused(number, admin_client, partner):  # noqa: F811
    guild = await partner("Guild", 60)

    for answer in (
        await admin_client.post("/admin/partners", json={"name": "New", "max_unpaid_orders": number}),
        await admin_client.put(f"/admin/partners/{guild.id}", json={"max_unpaid_orders": number}),
    ):
        assert answer.status_code == 422, answer.text
    assert guild.max_unpaid_orders == 20
