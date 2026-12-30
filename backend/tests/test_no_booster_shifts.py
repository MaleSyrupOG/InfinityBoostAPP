"""The shifts of the boosters are gone: there was no page to make one, and nothing read them.

Covers:
- No route is about them
- The migration takes their two tables only if they are empty, and going back makes them again as they were
"""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.test_payment_deadline import _migration_sql

pytestmark = pytest.mark.asyncio(loop_scope="session")

MIGRATION = "085_no_booster_shifts"
TABLES = "SELECT to_regclass('booster_shifts'), to_regclass('shift_templates')"
SHIFT = """INSERT INTO booster_shifts (id, booster_id, start_time, end_time, status, specialties, created_at, updated_at)
    VALUES (gen_random_uuid(), :who, now(), now(), 'AVAILABLE', '[]', now(), now())"""
TEMPLATE = """INSERT INTO shift_templates (id, booster_id, name, days_of_week, start_hour, end_hour, specialties, created_at)
    VALUES (gen_random_uuid(), :who, 'Evenings', '[]', 18, 23, '[]', now())"""


async def test_no_route_is_about_them(test_app):
    assert [path for path in test_app.openapi()["paths"] if "shift" in path] == []


@pytest.mark.parametrize("fill", [SHIFT, TEMPLATE], ids=["a shift", "a template"])
async def test_the_tables_go_away_only_if_they_are_empty(fill, db_session, booster_user):
    refuses, *drops = _migration_sql(MIGRATION, "UPGRADE")
    assert (await db_session.execute(text(TABLES))).one() == (None, None)  # the models of today do not make them

    for statement in _migration_sql(MIGRATION, "DOWNGRADE"):
        await db_session.execute(text(statement))
    await db_session.execute(text(fill), {"who": booster_user.id})
    with pytest.raises(DBAPIError, match="Somebody wrote shifts here"):
        async with db_session.begin_nested():
            await db_session.execute(text(refuses))

    for table in ("booster_shifts", "shift_templates"):
        await db_session.execute(text(f"DELETE FROM {table}"))
    for statement in (refuses, *drops):
        await db_session.execute(text(statement))
    assert (await db_session.execute(text(TABLES))).one() == (None, None)
    assert await db_session.scalar(text("SELECT count(*) FROM pg_type WHERE typname = 'shiftstatus'")) == 0


async def test_it_comes_after_the_other_one():
    assert _migration_sql(MIGRATION, "down_revision") == "084_raid_faction"
