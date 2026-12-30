"""/order-export, /roster-export and /whisper-export: whoever asks gets their text, however many orders it has, with the names as they are.

Discord refuses a whole message with more than 1,024 characters in a field, or 2,000 of text. What the addon does with the text is in
backend/tests/test_addon_and_bot.py.
"""
import base64
import json
from types import SimpleNamespace

import pytest

from cogs.order_export import OrderExportCog
from tests.fakes import FakeMember, FakeReply, embed_fields

ORDER, ROSTER, WHISPER = OrderExportCog.order_export, OrderExportCog.roster_export, OrderExportCog.whisper_export
ALL = pytest.mark.parametrize("command", [ORDER, ROSTER, WHISPER], ids=lambda command: command.name)
FILES = {ORDER: "ib_order.txt", ROSTER: "ib_roster.txt", WHISPER: "ib_whisper.txt"}
PEOPLE = {ORDER: "all_invite_targets", ROSTER: "players", WHISPER: "targets"}


@pytest.fixture
def export(fake_bot):
    """Run the command for these orders. Each one has a buyer and a booster of its own."""
    async def run(command, orders: str, known: int, linked=True, buyer="Buyer", booster="Booster"):
        def get(url, params=None):
            what, _, number = url.removeprefix("/bot/").partition("/")
            n = int("".join(filter(str.isdigit, number)) or 0)
            if what == "characters":
                character = {"character_name": f"{booster}{n}", "character_realm": "Twisting Nether"}
                return FakeReply(200, character) if linked else FakeReply(404, {})
            if not 0 < n <= known:
                return FakeReply(404, {"detail": "Order not found"})
            assert number.endswith("/export") and params == {"discord_id": "1"}
            return FakeReply(200, {
                "character_name": f"{buyer}{n}", "character_realm": "Argent Dawn", "service_name": "Mythic+ 10",
                "boosters": [{"discord_id": str(n), "discord_username": f"somebody-with-a-long-name-{n}"}],
            })

        said = []

        async def defer(**kwargs):
            return None

        async def send(content=None, **kwargs):
            assert kwargs["ephemeral"]
            said.append({"content": content, **kwargs})

        fake_bot.api_client = SimpleNamespace(session=SimpleNamespace(get=get))
        await command.callback(OrderExportCog(fake_bot), SimpleNamespace(
            user=FakeMember(1, "Boss", role_ids=(40,)),
            response=SimpleNamespace(defer=defer), followup=SimpleNamespace(send=send),
        ), orders)
        message, = said
        fields = embed_fields(message["embed"]) if "embed" in message else {}
        assert all(len(value) <= 1024 for value in fields.values()), {name: len(value) for name, value in fields.items()}
        assert len(message["content"] or "") <= 2000
        return message, fields
    return run


def _numbers(count: int) -> str:
    return ",".join(f"WOW-{n:04}" for n in range(1, count + 1))


@ALL
@pytest.mark.parametrize("orders", [1, 2, 4, 6, 40])
async def test_the_text_is_in_the_message_or_in_a_file(command, orders, export):
    message, fields = await export(command, _numbers(orders), known=orders)

    if "file" in message:
        assert message["file"].filename == FILES[command]
        assert fields["String"] == "String too long for message — see attached file."
        text = message["file"].fp.read().decode()
    else:
        text = fields["String"].removeprefix("```\n").removesuffix("\n```")
    prefix, _, encoded = text.partition("]")
    assert prefix.startswith("[IB")
    people = json.loads(base64.b64decode(encoded))[PEOPLE[command]]
    assert len(people) == orders * (2 if command is ORDER else 1)  # nobody is lost on the way


@ALL
async def test_a_short_one_is_still_in_the_message(command, export):
    message, fields = await export(command, _numbers(1), known=1)

    assert "file" not in message and fields["String"].startswith("```\n[IB")


@ALL
async def test_the_names_go_as_they_are(command, export):
    """The addon does not read the codes of JSON for a letter: Zânkor arrived as Zu00e2nkor, and the game knew nobody with that name."""
    _, fields = await export(command, _numbers(1), known=1, buyer="Zânkor", booster="Бориска")

    text = base64.b64decode(fields["String"].partition("]")[2].removesuffix("\n```")).decode()
    assert [name in text for name in ("Zânkor1", "Бориска1")] == [command is not ROSTER, command is not WHISPER] and "\\u" not in text


@ALL
@pytest.mark.parametrize("known", [1, 0], ids=["one is right", "none is"])
async def test_the_numbers_that_do_not_exist_fit_too(command, known, export):
    """They come as they were typed, and Discord lets somebody type 6,000 characters."""
    message, fields = await export(command, f"{_numbers(400)},{'9' * 2000}", known=known)

    said = fields["Not Found"] if known else message["content"]
    assert f"WOW-{known + 1:04}, WOW-{known + 2:04}" in said and " more" in said


async def test_a_few_numbers_that_do_not_exist_are_all_said(export):
    _, fields = await export(ORDER, "WOW-0001,WOW-0002,NOPE", known=1)

    assert fields["Not Found"] == "WOW-0002, NOPE"


async def test_the_boosters_without_a_character_fit(export):
    """Two teams of forty, and none of them has linked their character."""
    message, _ = await export(ROSTER, _numbers(80), known=80, linked=False)

    said = message["content"]
    assert "somebody-with-a-long-name-1, " in said and " more" in said
    assert said.endswith("They need to run `/link-character` first.")


# -------------------------------------------------------------------------------------- the run of a raid


GOES = [{"name": "Ana", "character_name": "Cruzada", "character_realm": "Draenor", "role": "tank"},
        {"name": "Bea", "character_name": "Mago", "character_realm": "Twisting Nether", "role": "rdps"},
        {"name": "Cruz", "character_name": None, "character_realm": None, "role": "healer"}]
CUSTOMERS = [{"character_name": "Eva", "character_realm": "Argent Dawn"}, {"character_name": "Leo", "character_realm": "Draenor"}]


async def test_the_roster_of_a_run_is_everybody_who_goes(export, fake_api):
    """With the character that each one signed up with, and not the one that they linked. The customers too: whoever leads invites them."""
    fake_api.responses["get_run_crew"] = lambda number, _: {"run": {"name": f"RUN-{number}"}, "crew": GOES, "customers": CUSTOMERS}

    message, fields = await export(ROSTER, "run-12", known=0)

    assert fake_api.called("get_run_crew") == [((12, 1), {})]
    payload = json.loads(base64.b64decode(fields["String"].removeprefix("```\n[IBRoster:1]").removesuffix("\n```")))
    assert payload["orders"] == ["RUN-12"] and payload["players"] == [
        {"name": "Cruzada", "realm": "Draenor", "role": "tank"}, {"name": "Mago", "realm": "Twisting Nether", "role": "rdps"},
        {"name": "Eva", "realm": "Argent Dawn", "role": "customer"}, {"name": "Leo", "realm": "Draenor", "role": "customer"},
    ]
    assert fields["Players"] == "4" and fields["Without a Character"] == "Cruz"  # it does not stop the others


async def test_forty_people_of_a_run_go_in_a_file(export, fake_api):
    many = [{**GOES[0], "name": f"Booster{n}", "character_name": f"Áccéntúatíon{n}"} for n in range(30)]
    fake_api.responses["get_run_crew"] = lambda *_: {"run": {"name": "RUN-12"}, "crew": many, "customers": CUSTOMERS * 5}

    message, fields = await export(ROSTER, "RUN-12", known=0)

    assert message["file"].filename == "ib_roster.txt" and fields["Players"] == "32"  # each character once


@pytest.mark.parametrize("answer", [{"run": {"name": "RUN-12"}, "crew": None, "customers": None}, {"error": "This run does not exist"}, None])
async def test_the_roster_of_a_run_is_for_who_goes(answer, export, fake_api):
    fake_api.responses["get_run_crew"] = lambda *_: answer

    message, _ = await export(ROSTER, "RUN-12", known=0)

    assert message["content"] == "No players to export. Orders not found: RUN-12"


async def test_a_run_and_an_order_at_once(export, fake_api):
    fake_api.responses["get_run_crew"] = lambda *_: {"run": {"name": "RUN-12"}, "crew": GOES[:1], "customers": []}

    _, fields = await export(ROSTER, "RUN-12,WOW-0001", known=1)

    assert (fields["Players"], fields["Orders"]) == ("2", "RUN-12, WOW-0001")
