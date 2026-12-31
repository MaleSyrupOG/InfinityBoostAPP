"""The code that unlocks the addon: /verify-character gives it for a token of /ib verify, and /admin-link sends it in private to whoever an admin
links. That the addon takes both is in backend/tests/test_addon_and_bot.py, with its real files.
"""
import re
from types import SimpleNamespace

import aiohttp
import discord
import pytest

from addon_codes import code_of
from cogs.characters import CharactersCog
from tests.fakes import FakeMember, FakeReply, embed_fields, forbidden

VERIFY, ADMIN_LINK = CharactersCog.verify_character, CharactersCog.admin_link
WHERE = (SimpleNamespace(value="US"), SimpleNamespace(value="Alliance"))


@pytest.fixture
def use(fake_bot):
    """Use a command. Tells what it said and what it asked the API, which answers with the character that it was asked for."""
    async def run(command, *args, taken_from=(), payouts_taken_from=(), paid_with=None, no_answer=None):
        said, asked = [], []

        def post(url, json=None):
            asked.append((url.partition("?")[0], json))
            if no_answer:
                raise no_answer
            return FakeReply(200, {
                **json, "region": json["region"].lower(), "faction": json["faction"].lower(), "taken_from": taken_from,
                "payouts_taken_from": payouts_taken_from, "payout_name": paid_with or json["character_name"], "payout_realm": json["character_realm"],
            })

        async def defer(**kwargs):
            return None

        async def send(content=None, **kwargs):
            assert kwargs["ephemeral"]
            said.append({"content": content, **kwargs})

        fake_bot.api_client = SimpleNamespace(session=SimpleNamespace(post=post))
        await command.callback(CharactersCog(fake_bot), SimpleNamespace(
            user=FakeMember(1, "Boss", role_ids=(40,)), response=SimpleNamespace(defer=defer), followup=SimpleNamespace(send=send),
        ), *args)
        return said, asked
    return run


def _code(text: str) -> str:
    """The one of /ib unlock, without when it was made."""
    return re.search(r"IBOK-([0-9a-f]+)-\d+", text)[1]


@pytest.mark.parametrize("token, name, realm", [
    ("IBV-Thrall-Draenor-EU-Horde-68c7bd6219", "Thrall", "Draenor"),
    ("IBV-Thrall-Draenor-EU-Horde-a1b2c3", "Thrall", "Draenor"),  # an addon from before 1.0.1
    ("IBV-Zânkor-Azjol-Nerub-US-Alliance-68c7bd6219", "Zânkor", "Azjol-Nerub"),
    ("IBV-Бориска-Ревущий фьорд-EU-Horde-68c7bd6219", "Бориска", "Ревущий фьорд"),
])
async def test_the_token_says_who_it_is_and_has_its_code(token, name, realm, use):
    said, asked = await use(VERIFY, f" {token} ")

    (_, sent), = asked
    *_, region, faction, code = token.split("-")
    assert sent == {"discord_id": "1", "character_name": name, "character_realm": realm, "region": region, "faction": faction}
    assert _code(embed_fields(said[0]["embed"])["Unlock Your Addon"]) == code


@pytest.mark.parametrize("token", ["IBV-Thrall-EU-Horde-68c7bd6219", "IBV-Thrall-Draenor-EU-Horde-xyz", "IBOK-68c7bd6219-1798600000", "Thrall"])
async def test_what_is_no_token(token, use):
    said, asked = await use(VERIFY, token)

    assert asked == [] and said[0]["content"].startswith("This is not what `/ib verify` gives in the game.")


async def test_an_admin_gives_the_code_of_that_character(use):
    """The same one that the token of its /ib verify has, and not one that the addon never heard of."""
    somebody = FakeMember(5, "Somebody")

    _, asked = await use(ADMIN_LINK, somebody, " Zânkor ", "Azjol-Nerub", *WHERE)

    assert asked == [("/bot/characters/admin-link", {
        "discord_id": "5", "character_name": "Zânkor", "character_realm": "Azjol-Nerub", "region": "US", "faction": "Alliance"})]
    message, = somebody.dms
    fields = embed_fields(message["embed"])
    assert _code(fields["Unlock Your Addon"]) == code_of("Zânkor", "Azjol-Nerub")
    # Whoever has not updated the addon reads another way. With a letter that is wrong there is none: they are verified as somebody else
    assert "`/ib verify`" in fields["Unlock Your Addon"] and "`/verify-character` in the server" in fields["Unlock Your Addon"]
    assert "its name was written wrong: ask the admin to link you again" in fields["Unlock Your Addon"]


async def test_whoever_loses_it_is_told(use, fake_bot):
    """It was theirs, or linked to them, and an admin gave it to somebody else."""
    before = fake_bot.users[7] = FakeMember(7, "Before")

    said, _ = await use(ADMIN_LINK, FakeMember(5, "Somebody"), "Zânkor", "Azjol-Nerub", *WHERE, taken_from=["7"])

    told, = before.dms
    assert told["embed"].title == "Character Linked to Another Account"
    assert told["embed"].description == (
        "An admin has linked **Zânkor-Azjol-Nerub** to another account, so you have no character now. Use `/link-character` in the server "
        "to link another one: your invites and your payouts go to it. If it is yours, tell us with `/ticket` in the server.")
    assert embed_fields(said[0]["embed"])["Taken From"] == "<@7>" and len(said) == 1


async def test_whoever_is_paid_with_it_is_told_too(use, fake_bot):
    """They keep the one that they linked."""
    linked, paid = fake_bot.users[7], fake_bot.users[8] = FakeMember(7, "Before"), FakeMember(8, "Paid")

    said, _ = await use(ADMIN_LINK, FakeMember(5, "Somebody"), "Zânkor", "Azjol-Nerub", *WHERE, taken_from=["7"], payouts_taken_from=["8"])

    told, = paid.dms
    assert told["embed"].title == "Character Linked to Another Account"
    assert told["embed"].description == (
        "An admin has linked **Zânkor-Azjol-Nerub** to another account, so your payouts do not go to it now: they go to the character that you "
        "linked. Use `/set-payout-alt` in the server to choose another one. If it is yours, tell us with `/ticket` in the server.")
    assert "you have no character now" in linked.dms[0]["embed"].description
    assert embed_fields(said[0]["embed"])["Taken From"] == "<@7>, <@8>" and len(said) == 1


async def test_the_admin_reads_that_whoever_is_paid_with_it_does_not_know(use):
    said, _ = await use(ADMIN_LINK, FakeMember(5, "Somebody"), "Zânkor", "Azjol-Nerub", *WHERE, payouts_taken_from=["8"])

    assert said[-1]["content"] == "I could not write to <@8>, whose payouts went to **Zânkor-Azjol-Nerub** and go to the character that they linked now. Tell them."


@pytest.mark.parametrize("paid_with", ["Zânkor", "Goldbank"])
async def test_they_read_where_their_payouts_go(paid_with, use):
    """With a character of another region, the one that they had chosen for them does not count any more."""
    somebody = FakeMember(5, "Somebody")
    await use(ADMIN_LINK, somebody, "Zânkor", "Azjol-Nerub", *WHERE, paid_with=paid_with)
    said, _ = await use(VERIFY, "IBV-Zânkor-Azjol-Nerub-US-Alliance-68c7bd6219", paid_with=paid_with)

    for embed in (somebody.dms[0]["embed"], said[0]["embed"]):
        assert embed_fields(embed)["Payouts Go To"] == f"**{paid_with}-Azjol-Nerub**"


@pytest.mark.parametrize("closed", [True, False], ids=["closed", "gone"])
async def test_the_admin_reads_that_whoever_loses_it_does_not_know(closed, use, fake_bot):
    if closed:
        fake_bot.users[7] = FakeMember(7, "Before", dm_error=forbidden())

    said, _ = await use(ADMIN_LINK, FakeMember(5, "Somebody"), "Zânkor", "Azjol-Nerub", *WHERE, taken_from=["7"])

    assert said[-1]["content"] == "I could not write to <@7>, who had **Zânkor-Azjol-Nerub** and has no character now. Tell them."


BROKEN = discord.DiscordServerError(SimpleNamespace(status=500, reason="Internal Server Error"), "Try again")


@pytest.mark.parametrize("fails", [BROKEN, aiohttp.ServerDisconnectedError(), TimeoutError()], ids=["an error", "a cut connection", "no answer"])
async def test_a_message_that_does_not_arrive_does_not_stop_the_others(fails, use, fake_bot):
    """The character is linked already: whoever has it now and whoever lost it are told apart, and the admin reads what is left to say."""
    before = fake_bot.users[7] = FakeMember(7, "Before")
    fake_bot.users[8] = FakeMember(8, "Another", dm_error=fails)

    said, _ = await use(ADMIN_LINK, FakeMember(5, "Somebody", dm_error=fails), "Zânkor", "Azjol-Nerub", *WHERE, taken_from=["8", "7"])

    assert len(before.dms) == 1
    assert [one["content"] for one in said[1:]] == [
        f"<@5> could not get their unlock code in private. Send it to them: `{re.search(r'IBOK-[0-9a-f]+-[0-9]+', said[1]['content'])[0]}`",
        "I could not write to <@8>, who had **Zânkor-Azjol-Nerub** and has no character now. Tell them."]


@pytest.mark.parametrize("no_answer", [TimeoutError(), aiohttp.ServerDisconnectedError()], ids=["late", "cut"])
async def test_without_an_answer_it_can_be_linked_already(no_answer, use):
    said, _ = await use(ADMIN_LINK, FakeMember(5, "Somebody"), "Zânkor", "Azjol-Nerub", *WHERE, no_answer=no_answer)

    assert [one["content"] for one in said] == [
        "The server does not answer, so the character may be linked already. Use the command again to get its code. If somebody else had it, "
        "the Audit Log of the website says who: tell them that it is not theirs now."]


async def test_nobody_loses_one_that_was_free(use):
    said, _ = await use(ADMIN_LINK, FakeMember(5, "Somebody"), "Zânkor", "Azjol-Nerub", *WHERE)

    assert "Taken From" not in embed_fields(said[0]["embed"]) and len(said) == 1


async def test_with_closed_messages_the_admin_reads_it(use):
    said, _ = await use(ADMIN_LINK, FakeMember(5, "Somebody", dm_error=forbidden()), "Thrall", "Draenor", *WHERE)

    assert _code(said[-1]["content"]) == code_of("Thrall", "Draenor")


@pytest.mark.parametrize("command", [CharactersCog.link_character, ADMIN_LINK], ids=["link", "by an admin"])
def test_whoever_links_a_character_says_its_region_and_its_faction(command):
    """An admin could leave them out: they were EU and Horde then, and /my-character showed them as if somebody had said it."""
    asks = {one.name: one for one in command.parameters}

    for name, choices in (("region", ["EU", "US", "KR", "TW"]), ("faction", ["Horde", "Alliance"])):
        assert asks[name].required and [one.value for one in asks[name].choices] == choices
        assert "default" not in str(asks[name].description)
