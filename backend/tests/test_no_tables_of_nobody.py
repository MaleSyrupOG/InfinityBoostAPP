"""Three tables that nothing writes are gone: how many orders a service or a booster could take, and the messages of a dispute.

Covers:
- The app does not know them, and a dispute does not answer with messages
- The migration takes each of them only if it is empty. One with rows stays with them, it stops nobody from being deleted, and going back
  makes the others again as they were
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from app.database import Base
from app.models.operations import Dispute, DisputeCategory
from tests.test_friend_reward import account, bought  # noqa: F401  fixtures
from tests.test_payment_deadline import _migration_sql

pytestmark = pytest.mark.asyncio(loop_scope="session")

MIGRATION = "093_no_tables_of_nobody"
NAMES = ("booster_capacities", "dispute_messages", "service_capacities")
FILL = {
    "booster_capacities": "INSERT INTO booster_capacities (id, booster_id, updated_at) VALUES (gen_random_uuid(), :who, now())",
    "dispute_messages": """INSERT INTO dispute_messages (id, dispute_id, author_id, message, created_at)
        VALUES (gen_random_uuid(), :dispute, :who, 'It is late', now())""",
    "service_capacities": "INSERT INTO service_capacities (id, service_id, updated_at) VALUES (gen_random_uuid(), :service, now())",
}


async def _there(db_session) -> set[str]:
    return {name for name in NAMES if await db_session.scalar(text("SELECT to_regclass(:name)"), {"name": name})}


async def _run(db_session, way: str) -> None:
    for statement in _migration_sql(MIGRATION, way):
        await db_session.execute(text(statement))


async def _shape(db_session) -> list[tuple]:
    """Their columns, and what points at something else and what happens then."""
    columns = (await db_session.execute(text(
        "SELECT table_name, column_name, data_type, is_nullable, column_default FROM information_schema.columns WHERE table_name = ANY(:names) "
        "ORDER BY table_name, ordinal_position"), {"names": list(NAMES)})).all()
    rules = (await db_session.execute(text(
        "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid::regclass::text = ANY(:names) "
        "ORDER BY 1, 2"), {"names": list(NAMES)})).all()
    return [*columns, *rules]


def test_the_app_does_not_know_them():
    assert {*NAMES} & Base.metadata.tables.keys() == set()


async def test_a_dispute_has_its_text_and_its_files(bought, admin_client, customer_user, db_session):  # noqa: F811
    order = await bought(customer_user)
    dispute = Dispute(order_id=order.id, customer_id=customer_user.id, category=DisputeCategory.TIMING, subject="Late", description="Never started")
    db_session.add(dispute)
    await db_session.commit()

    page = (await admin_client.get(f"/operations/disputes/{dispute.id}")).json()
    listed = next(one for one in (await admin_client.get("/operations/disputes")).json()["disputes"] if one["id"] == str(dispute.id))

    assert (page["description"], page["evidence"], listed["evidence_count"]) == ("Never started", [], 0)
    assert "messages" not in page and "message_count" not in listed


async def test_the_tables_go_away_if_they_are_empty_and_going_back_makes_them(db_session):
    assert await _there(db_session) == set()  # the models of today do not make them
    await _run(db_session, "DOWNGRADE")
    as_they_were = await _shape(db_session)
    assert await _there(db_session) == {*NAMES}

    await _run(db_session, "UPGRADE")
    assert await _there(db_session) == set()

    await _run(db_session, "DOWNGRADE")
    assert await _shape(db_session) == as_they_were
    await _run(db_session, "UPGRADE")


@pytest.mark.parametrize("filled", [*FILL, "all of them"])
async def test_one_with_rows_stays_with_them(filled, db_session, account, bought, customer_user, test_service):  # noqa: F811
    who = await account("Zug")
    order = await bought(customer_user, booster_id=None, service_id=test_service.id)
    dispute = Dispute(order_id=order.id, customer_id=customer_user.id, category=DisputeCategory.TIMING, subject="Late", description="Never started")
    db_session.add(dispute)
    await db_session.commit()
    await _run(db_session, "DOWNGRADE")
    as_they_were = await _shape(db_session)
    names = {*NAMES} if filled == "all of them" else {filled}
    for name in names:
        values = {"who": who.id, "dispute": dispute.id, "service": test_service.id}
        await db_session.execute(text(FILL[name]), {key: value for key, value in values.items() if f":{key}" in FILL[name]})

    await _run(db_session, "UPGRADE")

    assert await _there(db_session) == names
    async def rows(name: str) -> int:
        return await db_session.scalar(text(f"SELECT count(*) FROM {name}"))
    assert [await rows(name) for name in names] == [1] * len(names)

    # Going back, all of them are as they were, and the rows are there
    await _run(db_session, "DOWNGRADE")
    assert await _shape(db_session) == as_they_were and [await rows(name) for name in names] == [1] * len(names)
    await _run(db_session, "UPGRADE")

    # Nothing reads them, so nothing takes them out before the account that they name: what is theirs goes with it
    await db_session.execute(text("DELETE FROM users WHERE id = :who"), {"who": who.id})
    assert {name for name in names if await rows(name)} == names & {"service_capacities"}
    for name in names:
        await db_session.execute(text(f"DROP TABLE {name}"))


async def test_it_comes_after_the_other_one():
    assert _migration_sql(MIGRATION, "down_revision") == "092_no_gold_category"
