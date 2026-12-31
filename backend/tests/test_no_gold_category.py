"""Gold is no kind of service: nobody sells it here, so no list has it and the API takes it as any other name that does not exist.

Covers:
- No route takes it, nor any other name that is not of a kind of service: a service, a game, a sale, a rule of the time limits, and what is asked for
- The shop, the example of the import and the database do not have it
- The migration takes it out of the games. If a service has it, it stops and says which one and which orders have it too, and changes nothing.
  Going back puts it again

The tier Gold and the gold of the orders are other things.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.models.game import Game
from app.models.service import ServiceCategory
from tests.test_payment_deadline import _migration_sql, _now
from tests.test_roll_expiry import _new_order
from tests.test_team_invitations import _ok

pytestmark = pytest.mark.asyncio(loop_scope="session")

MIGRATION = "092_no_gold_category"
KINDS = ["MYTHIC_PLUS", "RAID", "PVP", "LEVELING", "ACHIEVEMENT"]
LABELS = "SELECT array_agg(enumlabel ORDER BY enumsortorder) FROM pg_enum JOIN pg_type ON pg_type.oid = enumtypid WHERE typname = 'servicecategory'"


@pytest.mark.parametrize("name", ["GOLD", "gold", "ELIXIRS"])
async def test_no_route_takes_a_kind_that_does_not_exist(name, client, admin_client, bot_client, test_service, db_session):
    game = Game(name="Retail", slug=f"retail-{uuid.uuid4().hex[:6]}", categories=KINDS)
    db_session.add(game)
    await db_session.commit()
    service = {"name": "Some of it", "category": name, "description": "-", "price_eu": 100}
    sale = {"name": "A week", "discount_type": "percentage", "discount_value": 10, "applies_to": "category", "category": name,
            "starts_at": _now().isoformat(), "ends_at": (_now() + timedelta(days=1)).isoformat()}

    for asked in (
        client.get("/services", params={"category": name}), admin_client.get("/services/all", params={"category": name}),
        admin_client.get("/services/export/json", params={"category": name}), bot_client.get("/bot/services", params={"category": name}),
        admin_client.post("/services", json=service), admin_client.put(f"/services/{test_service.id}", json={"category": name}),
        admin_client.post("/games", json={"name": "Other", "slug": "other", "categories": [*KINDS, name]}),
        admin_client.put(f"/games/{game.id}", json={"categories": [name]}), admin_client.post("/marketing/flash-sales", json=sale),
        admin_client.post("/operations/sla/config", json={"category": name}),
    ):
        answer = await asked
        assert answer.status_code == 422, (str(answer.request.url), answer.text)
    await db_session.refresh(game)
    assert game.categories == KINDS


async def test_no_list_has_it(client, admin_client, db_session):
    assert [one["slug"] for one in await _ok(client.get("/services/categories"))] == KINDS
    assert (await _ok(admin_client.get("/services/import/template")))["_documentation"]["categories"] == KINDS
    assert await db_session.scalar(text(LABELS)) == [one.value for one in ServiceCategory] == [*KINDS, "GIFT_CARD"]


async def _run(db_session, name: str) -> None:
    for statement in _migration_sql(MIGRATION, name):
        await db_session.execute(text(statement))


async def test_the_migration_takes_it_out_and_going_back_puts_it_again(db_session, test_service):
    wow, bare, other = (Game(name=slug, slug=slug, categories=some) for slug, some in (
        ("wow-words", [*KINDS]), ("wow-bare", None), ("another", ["PVP"])))
    db_session.add_all([wow, bare, other])
    await db_session.flush()

    async def of_the_games() -> dict:
        return dict((await db_session.execute(select(Game.slug, Game.categories).where(Game.slug.in_(["wow-words", "wow-bare", "another"])))).all())

    await _run(db_session, "DOWNGRADE")
    assert await db_session.scalar(text(LABELS)) == ["MYTHIC_PLUS", "RAID", "PVP", "LEVELING", "GOLD", "ACHIEVEMENT", "GIFT_CARD"]
    assert await of_the_games() == {"wow-words": [*KINDS, "GOLD"], "wow-bare": None, "another": ["PVP"]}  # the ones that had it: 044

    await _run(db_session, "UPGRADE")
    assert await db_session.scalar(text(LABELS)) == [*KINDS, "GIFT_CARD"]
    assert await of_the_games() == {"wow-words": KINDS, "wow-bare": None, "another": ["PVP"]}
    assert await db_session.scalar(text("SELECT category::text FROM services WHERE id = :one"), {"one": test_service.id}) == "MYTHIC_PLUS"


@pytest.mark.parametrize("ordered", [False, True], ids=["a service", "and its orders"])
async def test_the_migration_stops_if_something_has_it(ordered, db_session, test_service, customer_user):
    order = _new_order(customer_user.id, test_service.id, ends_in_seconds=None)
    if ordered:
        db_session.add(order)
    await db_session.flush()
    await _run(db_session, "DOWNGRADE")
    await db_session.execute(text("UPDATE services SET category = 'GOLD', name = 'A pile of it' WHERE id = :one"), {"one": test_service.id})

    with pytest.raises(DBAPIError) as stopped:
        async with db_session.begin_nested():
            await _run(db_session, "UPGRADE")

    says = str(stopped.value)
    assert "A pile of it" in says and (order.order_number in says) is ordered
    assert await db_session.scalar(text("SELECT category::text FROM services WHERE id = :one"), {"one": test_service.id}) == "GOLD"
    assert "GOLD" in await db_session.scalar(text(LABELS))


async def test_it_comes_after_the_other_one():
    assert _migration_sql(MIGRATION, "down_revision") == "091_affiliate_debt"
