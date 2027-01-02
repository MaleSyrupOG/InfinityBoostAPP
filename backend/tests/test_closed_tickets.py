"""A support ticket that is closed goes from Discord, and one line of the Audit Log stays: who closed it, whose it was and where its transcript is.

One that nobody closed, because nobody wrote in it, says so. Only somebody with an account is named: when it is deleted, its name goes from the
line too, and of anybody else nobody could take it out. So it is with one that is closed after its account was deleted. A ticket is one line,
however many times the bot asks for it.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.models.audit import AuditLog
from app.models.user import User, UserRole
from tests.test_team_invitations import _ok

pytestmark = pytest.mark.asyncio(loop_scope="session")

WHERE = "https://discord.com/channels/1/60/123"
CLOSED = "/bot/tickets/closed"
NOBODY = "900000000000777000"  # somebody in Discord who has never signed in


async def _lines(admin_client, name: str) -> list[tuple]:
    read = (await _ok(admin_client.get("/admin/audit-logs", params={"action": "ticket_closed", "search": name})))["logs"]
    return [
        (one["user_name"], one["user_role"], one["action_name"], one["resource_type_name"], one["resource_name"], one["details"]) for one in read
    ]


async def test_who_closed_it_whose_it_was_and_where_it_is(bot_client, admin_client, admin_user, customer_user):
    ticket = {"channel_id": "71", "opened_by": customer_user.discord_id, "closed_by": admin_user.discord_id, "transcript": WHERE}
    assert await _ok(bot_client.post(CLOSED, json=ticket)) == {"success": True}

    (line,) = await _lines(admin_client, customer_user.discord_username)
    assert line == (admin_user.discord_username, "admin", "Ticket Closed", "Ticket", customer_user.discord_username, {"transcript": WHERE})


@pytest.mark.parametrize("closed_by, who", [(NOBODY, "Somebody without an account"), ("900000000000777009", "An admin without an account")])
async def test_of_whoever_has_no_account_it_has_no_name(closed_by, who, bot_client, admin_client, db_session):
    """Nobody else than who opened it and the admins can close it. Who they are is in its transcript, which an admin can delete."""
    ticket = {"channel_id": "71", "opened_by": NOBODY, "closed_by": closed_by, "transcript": None}
    await _ok(bot_client.post(CLOSED, json=ticket))

    assert await _lines(admin_client, "Somebody without") == [
        (who, None, "Ticket Closed", "Ticket", "Somebody without an account", {"transcript": "This server keeps none"}),
    ]
    line = await db_session.scalar(select(AuditLog).where(AuditLog.action == "ticket_closed"))
    assert (line.user_id, line.resource_id) == (None, None)


async def test_one_that_closed_by_itself_says_why(bot_client, admin_client):
    """And whose it was, if the bot could tell."""
    ticket = {"channel_id": "71", "opened_by": None, "closed_by": None, "transcript": WHERE, "why": "Nobody wrote in it for 48 hours"}
    await _ok(bot_client.post(CLOSED, json=ticket))

    assert await _lines(admin_client, "Not known") == [
        ("System", None, "Ticket Closed", "Ticket", "Not known", {"reason": "Nobody wrote in it for 48 hours", "transcript": WHERE}),
    ]


async def test_a_ticket_that_comes_twice_is_one_line(bot_client, admin_client):
    """The bot asks again when the answer did not arrive, and it cannot know if the line is there."""
    ticket = {"channel_id": "71", "opened_by": NOBODY, "closed_by": None, "transcript": WHERE}
    for channel in ("71", "71", "72"):
        assert await _ok(bot_client.post(CLOSED, json={**ticket, "channel_id": channel})) == {"success": True}

    assert len(await _lines(admin_client, "Somebody without")) == 2


async def test_only_the_bot_writes_it(admin_client, client):
    ticket = {"channel_id": "71", "opened_by": None, "closed_by": None, "transcript": None}

    assert [(await one.post(CLOSED, json=ticket)).status_code for one in (admin_client, client)] == [401, 401]


async def test_the_name_of_a_deleted_account_is_not_in_the_line(bot_client, admin_client, db_session):
    """Neither of whoever opened it nor of whoever closed it."""
    leaves, closes = [
        User(id=uuid.uuid4(), discord_id=f"9{uuid.uuid4().int % 10**17:017d}", discord_username=name, role=UserRole.CUSTOMER, roles=["customer"])
        for name in ("Wilhelmina", "Bartholomew")
    ]
    db_session.add_all([leaves, closes])
    await db_session.commit()
    await _ok(bot_client.post(CLOSED, json={
        "channel_id": "71", "opened_by": leaves.discord_id, "closed_by": closes.discord_id, "transcript": WHERE,
    }))
    assert len(await _lines(admin_client, "Wilhelmina")) == 1

    for who in (leaves, closes):
        await _ok(admin_client.delete(f"/admin/users/{who.id}"))

    assert await _lines(admin_client, "Wilhelmina") == await _lines(admin_client, "Bartholomew") == []
    (line,) = [one for one in await _lines(admin_client, "Deleted user") if one[5] == {"transcript": WHERE}]
    assert (line[0], line[4]) == ("Deleted user", "Deleted user")


async def test_a_ticket_that_outlives_its_account_does_not_bring_them_back(bot_client, admin_client, db_session):
    """They ask in it to be deleted, which takes them out of the server too, and it is closed after that."""
    leaves = User(id=uuid.uuid4(), discord_id="900000000000777001", discord_username="Wilhelmina", role=UserRole.CUSTOMER, roles=["customer"])
    db_session.add(leaves)
    await db_session.commit()
    await _ok(admin_client.delete(f"/admin/users/{leaves.id}"))

    await _ok(bot_client.post(CLOSED, json={
        "channel_id": "71", "opened_by": "900000000000777001", "closed_by": None, "transcript": WHERE,
    }))

    line = await db_session.scalar(select(AuditLog).where(AuditLog.action == "ticket_closed"))
    assert (line.resource_name, line.resource_id, line.details) == ("Somebody without an account", None, {"transcript": WHERE})
