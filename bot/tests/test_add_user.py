"""The Add User button of a support ticket finds whoever is in the server, and its form says what to write.

The list of members of the bot can be without somebody after a restart: Discord knows if they are there. It can take longer than
the three seconds that it waits for an answer, so the form answers first.
"""
from types import SimpleNamespace

import discord
import pytest

from cogs.tickets import AddUserModal
from tests.fakes import FakeChannel, FakeMember, fill

SOMEBODY = 900000000000000555


@pytest.fixture
def add(fake_guild, monkeypatch):
    """Write this in the form. What the ticket reads, what only the staff member reads, and who has access to it now."""
    ticket = fake_guild.add_channel(FakeChannel(90, "ticket-leo"))
    fake_guild.add_member(FakeMember(SOMEBODY, "Ana"))

    async def write(text: str, *, is_in_the_list: bool = True) -> tuple[list[str], list[str], list[int]]:
        only_theirs, answered = [], []
        look_for = fake_guild.fetch_member

        async def fetch_member(member_id):
            assert answered == ["later"], "Discord is asked before it has an answer"
            return await look_for(member_id)

        async def defer(*, ephemeral):
            assert ephemeral and not answered
            answered.append("later")

        async def send_message(content, *, ephemeral):
            assert ephemeral and not answered
            answered.append("now")
            only_theirs.append(content)

        async def followup(content, *, ephemeral):
            assert ephemeral and answered == ["later"]
            only_theirs.append(content)
        monkeypatch.setattr(fake_guild, "fetch_member", fetch_member)
        if not is_in_the_list:
            monkeypatch.setattr(fake_guild, "get_member", lambda member_id: None)
        form = AddUserModal(ticket)
        fill(form, user_id=text)
        await form.on_submit(SimpleNamespace(
            guild=fake_guild, response=SimpleNamespace(send_message=send_message, defer=defer), followup=SimpleNamespace(send=followup),
        ))
        return [message.content for message in ticket.sent], only_theirs, [who.id for who, _ in ticket.permissions]
    write.ticket = ticket
    return write


def _error(status: int) -> discord.HTTPException:
    kind = {403: discord.Forbidden, 404: discord.NotFound}.get(status, discord.HTTPException)
    return kind(SimpleNamespace(status=status, reason="No"), "no")


@pytest.mark.parametrize("is_in_the_list", [True, False], ids=["in the list", "after a restart"])
@pytest.mark.parametrize("text", [str(SOMEBODY), f"<@{SOMEBODY}>", f"<@!{SOMEBODY}>", f" {SOMEBODY} "])
async def test_an_id_or_a_mention_adds_them(text, is_in_the_list, add):
    assert await add(text, is_in_the_list=is_in_the_list) == (
        [f"Added <@{SOMEBODY}> to this ticket."], ["They can read this ticket and write in it now."], [SOMEBODY],
    )


async def test_whoever_is_not_in_the_server_is_not_added(add):
    assert await add("900000000000000556") == ([], ["User not found in this server."], [])


@pytest.mark.parametrize("status, says", [
    (400, "User not found in this server."), (500, "Discord does not answer. Please try again later."),
    (503, "Discord does not answer. Please try again later."),
], ids=["a number that is too big for an ID", "after all its tries", "unavailable"])
async def test_when_discord_does_not_answer_they_are_not_said_to_be_missing(status, says, add, fake_guild, monkeypatch):
    async def out(member_id):
        raise _error(status)
    monkeypatch.setattr(fake_guild, "fetch_member", out)

    assert await add("99999999999999999999") == ([], [says], [])


async def test_without_the_permission_nobody_is_said_to_be_added(add, monkeypatch):
    """The form has answered that it is at it: without a last word, it would say so for a quarter of an hour."""
    async def refused(*args, **kwargs):
        raise _error(403)
    monkeypatch.setattr(add.ticket, "set_permissions", refused)

    assert await add(str(SOMEBODY)) == ([], ["I don't have permission to add somebody to this ticket."], [])


@pytest.mark.parametrize("text", ["@ana", "ana", "<@ana>", "", "-5", "1" * 30])
async def test_a_name_is_answered_with_what_to_write(text, add):
    assert await add(text) == ([], ["Write the ID of the user, or a mention like `<@123456789012345678>`. A name does not work."], [])


def test_the_form_promises_only_what_works():
    field = AddUserModal.user_id.to_component_dict()  # what Discord gets

    assert field["label"] == "User ID or mention" and "username" not in field["placeholder"]
    assert field["placeholder"].startswith("123456789012345678 ") and field["placeholder"].endswith(" <@123456789012345678>")
    assert len(field["placeholder"]) <= 100  # Discord takes no more
