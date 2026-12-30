"""The webhooks that an admin wrote for other platforms are gone: nothing ever sent them anything.

Covers:
- Their routes are not found, and the permission that opened them is of the partners
- The Audit Log still reads that somebody made one, or took it away
- The migration takes their two tables only if they are empty, and going back makes them again
"""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.models.audit import AuditAction, AuditLog
from app.permissions import MANAGE_SYSTEM, why_not
from tests.test_payment_deadline import _migration_sql
from tests.test_team_invitations import _ok, person  # noqa: F401  a fixture

pytestmark = pytest.mark.asyncio(loop_scope="session")

MIGRATION = "081_no_webhooks"
TABLES = "SELECT to_regclass('webhooks'), to_regclass('webhook_deliveries')"


@pytest.mark.parametrize("method, path", [
    ("GET", "/admin/webhooks"), ("POST", "/admin/webhooks"), ("GET", "/admin/webhooks/event-types"),
])
async def test_their_routes_are_not_found(method, path, admin_client):
    assert (await admin_client.request(method, path)).status_code == 404


async def test_the_permission_is_of_the_partners(admin_user):
    assert why_not(admin_user, MANAGE_SYSTEM) == (
        "Your admin account has no permission to manage partners. The owner of the website can give it to you in Users")


async def test_the_audit_log_still_reads_the_ones_of_before(admin_client, db_session):
    for action in (AuditAction.WEBHOOK_CREATED, AuditAction.WEBHOOK_DELETED):
        db_session.add(AuditLog(action=action, resource_type="webhook", resource_name="Mine", details={}))
    await db_session.commit()

    for name in ("webhook_created", "webhook_deleted"):
        read = await _ok(admin_client.get("/admin/audit-logs", params={"action": name}))
        assert [(one["action"], one["resource_name"]) for one in read["logs"]] == [(name, "Mine")]
        assert name in [one["value"] for one in (await _ok(admin_client.get("/admin/audit-logs/actions")))["actions"]]


@pytest.mark.parametrize("fill", [
    "INSERT INTO webhooks (id, name, url) VALUES (gen_random_uuid(), 'Mine', 'https://example.com')",
    """INSERT INTO webhook_deliveries (id, webhook_id, event_type, payload, status)
       SELECT gen_random_uuid(), id, 'order.created', '{}', 'PENDING' FROM webhooks""",
], ids=["a webhook", "and what was sent"])
async def test_the_tables_go_away_only_if_they_are_empty(fill, db_session):
    refuses, *drops = _migration_sql(MIGRATION, "UPGRADE")
    assert (await db_session.execute(text(TABLES))).one() == (None, None)  # the models of today do not make them

    for statement in _migration_sql(MIGRATION, "DOWNGRADE"):
        await db_session.execute(text(statement))
    if "webhook_deliveries" in fill:
        await db_session.execute(text("INSERT INTO webhooks (id, name, url) VALUES (gen_random_uuid(), 'Mine', 'https://example.com')"))
    await db_session.execute(text(fill))
    with pytest.raises(DBAPIError, match="Somebody wrote webhooks here"):
        async with db_session.begin_nested():
            await db_session.execute(text(refuses))

    await db_session.execute(text("DELETE FROM webhooks"))
    for statement in (refuses, *drops):
        await db_session.execute(text(statement))
    assert (await db_session.execute(text(TABLES))).one() == (None, None)
    assert await db_session.scalar(text("SELECT count(*) FROM pg_type WHERE typname LIKE 'webhook%'")) == 0


async def test_it_comes_after_the_other_one():
    assert _migration_sql(MIGRATION, "down_revision") == "080_who_a_payout_pays"
