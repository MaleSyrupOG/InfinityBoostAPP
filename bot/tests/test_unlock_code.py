"""The code that unlocks the addon: /verify-character gives it for a token of /ib verify, and /admin-link sends it in private to whoever an admin
links. That the addon takes both is in backend/tests/test_addon_and_bot.py, with its real files.
"""
import re
from types import SimpleNamespace

import pytest

from addon_codes import code_of
from cogs.characters import CharactersCog
from tests.fakes import FakeMember, FakeReply, embed_fields, forbidden

VERIFY, ADMIN_LINK = CharactersCog.verify_character, CharactersCog.admin_link
WHERE = (SimpleNamespace(value="US"), SimpleNamespace(value="Alliance"))


@pytest.fixture
def use(fake_bot):
    """Use a command. Tells what it said and what it asked the API, which answers with the character that it was asked for."""
    async def run(command, *args):
        said, asked = [], []

        def post(url, json=None):
            asked.append((url.partition("?")[0], json))
            return FakeReply(200, {**json, "region": json["region"].lower(), "faction": json["faction"].lower()})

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

    assert asked == [] and said[0]["content"].startswith("Invalid token format.")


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
