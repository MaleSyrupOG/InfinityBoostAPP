"""The seasonal events are gone: no page could make one, and nobody ever got what they promised.

Covers:
- No route is about them
- The migration takes their four tables only if they are empty, and going back makes them again as they were
"""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.test_payment_deadline import _migration_sql

pytestmark = pytest.mark.asyncio(loop_scope="session")

MIGRATION = "089_no_seasonal_events"
NAMES = ("event_reward_claims", "event_rewards", "event_special_services", "seasonal_events")
TABLES = f"SELECT {', '.join(f'to_regclass({name!r})' for name in NAMES)}"
FILL = {
    "seasonal_events": """INSERT INTO seasonal_events (id, name, description, theme, starts_at, ends_at, is_active, created_at)
        VALUES (gen_random_uuid(), 'Winter', 'Snow', 'winter', now(), now(), true, now())""",
    "event_special_services": """INSERT INTO event_special_services (id, event_id, service_id, sort_order)
        SELECT gen_random_uuid(), seasonal_events.id, :service, 0 FROM seasonal_events""",
    "event_rewards": """INSERT INTO event_rewards (id, event_id, name, description, trigger_type, reward_type, reward_value, times_claimed, sort_order)
        SELECT gen_random_uuid(), id, 'A mount', 'One', 'login', 'badge', 1, 0, 0 FROM seasonal_events""",
    "event_reward_claims": """INSERT INTO event_reward_claims (id, event_reward_id, user_id, claimed_at)
        SELECT gen_random_uuid(), id, :who, now() FROM event_rewards""",
}


@pytest.mark.parametrize("method, path", [
    ("GET", "/marketing/events"), ("POST", "/marketing/events"), ("GET", "/marketing/events/no-id"), ("POST", "/marketing/events/no-id/rewards"),
    ("POST", "/marketing/events/rewards/no-id/claim"),
])
async def test_their_routes_are_not_found(method, path, admin_client, test_app):
    assert (await admin_client.request(method, path)).status_code == 404
    assert [route for route in test_app.openapi()["paths"] if "event" in route] == []


@pytest.mark.parametrize("filled", [["seasonal_events"], list(FILL)], ids=["an event", "and all that it had"])
async def test_the_tables_go_away_only_if_they_are_empty(filled, db_session, booster_user, test_service):
    refuses, *drops = _migration_sql(MIGRATION, "UPGRADE")
    assert (await db_session.execute(text(TABLES))).one() == (None,) * 4  # the models of today do not make them

    for statement in _migration_sql(MIGRATION, "DOWNGRADE"):
        await db_session.execute(text(statement))
    for table in filled:
        values = {name: value for name, value in {"who": booster_user.id, "service": test_service.id}.items() if f":{name}" in FILL[table]}
        await db_session.execute(text(FILL[table]), values)
    with pytest.raises(DBAPIError, match="Somebody wrote seasonal events here"):
        async with db_session.begin_nested():
            await db_session.execute(text(refuses))

    await db_session.execute(text("DELETE FROM seasonal_events"))  # and what is theirs goes with them
    for statement in (refuses, *drops):
        await db_session.execute(text(statement))
    assert (await db_session.execute(text(TABLES))).one() == (None,) * 4


async def test_it_comes_after_the_other_one():
    assert _migration_sql(MIGRATION, "down_revision") == "088_gold_of_64_bits"
    assert _migration_sql("090_hidden_reviews", "down_revision") == MIGRATION
