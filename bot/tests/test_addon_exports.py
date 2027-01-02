"""/order-export, /roster-export and /whisper-export: whoever asks gets their text, however many orders it has. All of them take the run of a
raid too, with everybody who goes in it.

Discord refuses a whole message with more than 1,024 characters in a field, or 2,000 of text. What the addon does with the texts is in
backend/tests/test_addon_and_bot.py and test_addon_raid.py.
"""
import base64
import json
from types import SimpleNamespace

import pytest

from addon_codes import addon_code
from cogs.order_export import OrderExportCog
from tests.fakes import FakeMember, FakeReply, embed_fields

ORDER, ROSTER, WHISPER = OrderExportCog.order_export, OrderExportCog.roster_export, OrderExportCog.whisper_export
ALL = pytest.mark.parametrize("command", [ORDER, ROSTER, WHISPER], ids=lambda command: command.name)
FILES = {ORDER: "ib_order.txt", ROSTER: "ib_roster.txt", WHISPER: "ib_whisper.txt"}
PEOPLE = {ORDER: "all_invite_targets", ROSTER: "players", WHISPER: "targets"}


@pytest.fixture
def export(fake_bot):
    """Run the command for these orders. Each one has a buyer and a booster of its own, or all of them the booster `who`. `plays`: the faction of
    who boosts, None if nobody said it. `in_us`: the orders that are not in EU, where the characters are. `alone`: the ones without a booster. `team`:
    how many boosters each order has."""
    async def run(
        command, orders: str, known: int, linked=True, buyer="Buyer", booster="Booster", plays="horde", odd=(), who=None, in_us=(), alone=(), team=1,
    ):
        run.asked = []

        def get(url, params=None):
            run.asked.append(url)
            what, _, number = url.removeprefix("/bot/").partition("/")
            n = int("".join(filter(str.isdigit, number)) or 0)
            if what == "characters":
                character = {"character_name": f"{booster}{n}", "character_realm": "Twisting Nether", "faction": "horde", "known_faction": plays,
                             "in_the_game": n not in odd, "region": "eu"}
                return FakeReply(200, character) if linked else FakeReply(404, {})
            if not 0 < n <= known:
                return FakeReply(404, {"detail": "Order not found"})
            assert number.endswith("/export") and params == {"discord_id": "1"}
            return FakeReply(200, {
                "character_name": f"{buyer}{n}", "character_realm": "Argent Dawn", "faction": "alliance", "service_name": "Mythic+ 10",
                "region": "us" if n in in_us else "eu",
                "boosters": [] if n in alone else [
                    {"discord_id": str(who or n + 100 * k), "discord_username": f"somebody-with-a-long-name-{who or n + 100 * k}"} for k in range(team)
                ],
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


def _wrong(count: int) -> str:
    """What is not a number of anything, as long as fits."""
    return ",".join(f"{n:02}" + "9" * 98 for n in range(count))


@ALL
async def test_the_same_one_is_asked_for_once(command, export, fake_api):
    """However many times somebody types it: each one is several requests, and the page of a run is a long one."""
    message, fields = await export(command, ",".join(["WOW-0001", "wow-0001 "] * 300), known=1)
    assert len([one for one in export.asked if "/orders/" in one]) == 1 and fields["Orders"] == "WOW-0001"

    await export(command, ",".join(["RUN-12", "run-12", "RUN-012"] * 300), known=0)
    assert [args[0] for args, _ in fake_api.called("get_run_crew")] == [12]


@ALL
@pytest.mark.parametrize("last", ["WOW-0051", "RUN-12"])
async def test_more_than_fifty_are_not_asked_for(command, last, export, fake_api):
    """And who asks reads how many can be. Fifty are, and one that is there twice does not count twice."""
    message, _ = await export(command, f"{_numbers(50)},{last}", known=51)

    assert message["content"] == "50 orders or runs at most, and these are 51. Export the others apart."
    assert export.asked == [] and fake_api.calls == []

    _, fields = await export(command, f"{_numbers(50)},WOW-0001", known=50)
    assert fields["Orders"].startswith("WOW-0001, WOW-0002") and len({one for one in export.asked if "/orders/" in one}) == 50


@ALL
@pytest.mark.parametrize("typed", ["", " , ,"])
async def test_nothing_is_nothing(command, typed, export):
    message, _ = await export(command, typed, known=1)

    assert message["content"] == "Provide at least one order number." and export.asked == []


@ALL
@pytest.mark.parametrize("orders", [1, 2, 4, 6, 40])
async def test_the_text_is_in_the_message_or_in_a_file(command, orders, export):
    message, fields = await export(command, _numbers(orders), known=orders)

    if "file" in message:
        assert message["file"].filename == FILES[command]
        assert fields["Code"] == "It is too long for a message: it is in the file."
        text = message["file"].fp.read().decode()
    else:
        text = fields["Code"].removeprefix("```\n").removesuffix("\n```")
    prefix, _, encoded = text.partition("]")
    assert prefix.startswith("[IB")
    people = json.loads(base64.b64decode(encoded))[PEOPLE[command]]
    assert len(people) == orders * (2 if command is ORDER else 1)  # nobody is lost on the way
    if command is ORDER:  # the buyers first: a party has place for all of them
        assert [one["name"] for one in people] == [f"{who}{n}" for who in ("Buyer", "Booster") for n in range(1, orders + 1)]


@ALL
async def test_a_short_one_is_still_in_the_message(command, export):
    message, fields = await export(command, _numbers(1), known=1)

    assert "file" not in message and fields["Code"].startswith("```\n[IB")


@ALL
async def test_the_names_go_as_they_are(command, export):
    """The addon does not read the codes of JSON for a letter: Zânkor arrived as Zu00e2nkor, and the game knew nobody with that name."""
    _, fields = await export(command, _numbers(1), known=1, buyer="Zânkor", booster="Бориска")

    text = base64.b64decode(fields["Code"].partition("]")[2].removesuffix("\n```")).decode()
    assert [name in text for name in ("Zânkor1", "Бориска1")] == [command is not ROSTER, command is not WHISPER] and "\\u" not in text


@ALL
@pytest.mark.parametrize("known", [1, 0], ids=["one is right", "none is"])
async def test_the_numbers_that_do_not_exist_fit_too(command, known, export):
    """They come as they were typed, and Discord lets somebody type 6,000 characters."""
    message, fields = await export(command, f"{_numbers(5)},{_wrong(45)}", known=known)

    said = fields["Not Found"] if known else message["content"]
    assert f"WOW-{known + 1:04}, WOW-{known + 2:04}" in said and " more" in said


async def test_a_few_numbers_that_do_not_exist_are_all_said(export):
    _, fields = await export(ORDER, "WOW-0001,WOW-0002,NOPE", known=1)

    assert fields["Not Found"] == "WOW-0002, NOPE"


@ALL
@pytest.mark.parametrize("typed", ["WOW-0001-2", "WOW 0001", "WOW-", "ANA", "RUN-0001X"])
async def test_only_the_number_of_an_order_is_asked_for(command, typed, export):
    """What somebody typed is not a part of the address of the API."""
    message, _ = await export(command, typed, known=1)

    assert export.asked == []
    assert message["content"].endswith(f"ound: {typed}")
    _, fields = await export(command, f" wow-0001 ,{typed}", known=1)
    assert fields["Not Found"] == typed and export.asked[0] == "/bot/orders/WOW-0001/export"


@pytest.mark.parametrize("command", [ORDER, ROSTER], ids=lambda command: command.name)
async def test_only_what_was_found_goes_in_the_text(command, export):
    message, fields = await export(command, "WOW-0001,NOPE,WOW-0009", known=1)

    assert _said(message, fields)["order_numbers" if command is ORDER else "orders"] == ["WOW-0001"]


@pytest.mark.parametrize("command, others", [(ORDER, ["Buyer1", "Buyer2", "Booster1"]), (ROSTER, ["Booster1"])], ids=["order", "roster"])
async def test_a_name_that_the_game_cannot_have_is_left_out(command, others, export):
    """Linked before anybody looked at it. The others are invited."""
    message, fields = await export(command, _numbers(2), known=2, odd={2})

    assert [one["name"] for one in _said(message, fields)[PEOPLE[command]]] == others
    why = "The game has no character called Booster2-Twisting Nether, of somebody-with-a-long-name-2. An admin changes it with /admin-link"
    assert fields["Not Exported"] == why
    if command is ROSTER:
        message, _ = await export(command, "WOW-0002", known=2, odd={2})
        assert message["content"] == f"There is nobody to invite. {why}."


@pytest.mark.parametrize("command, others", [(ORDER, ["Buyer1", "Buyer2"]), (ROSTER, None)], ids=["order", "roster"])
async def test_who_has_no_character_where_the_order_is_is_left_out(command, others, export):
    """In another region their name is of somebody else, who would get the invite."""
    message, fields = await export(command, _numbers(2), known=2, in_us={1, 2}, who=3)

    why = (
        "Booster3-Twisting Nether, of somebody-with-a-long-name-3, is in EU and the order in US: invite the one that they play there by hand, or an "
        "admin corrects it with /admin-link"
    )
    if others:
        assert [one["name"] for one in _said(message, fields)[PEOPLE[command]]] == others and fields["Not Exported"] == why
    else:
        assert message["content"] == f"There is nobody to invite. {why}."


@ALL
async def test_a_text_is_for_one_region(command, export, fake_api):
    """Whoever pastes it plays in one of them, and there the names of the other are of somebody else."""
    fake_api.responses["get_run_crew"] = _page(region="us")

    message, fields = await export(command, "WOW-0001,WOW-0002,RUN-12", known=2, in_us={2})

    assert fields["Not Exported"] == "WOW-0002 is in US and WOW-0001 in EU: export it apart, RUN-12 is in US and WOW-0001 in EU: export it apart"
    people = {one["name"].partition("-")[0] for one in _said(message, fields)[PEOPLE[command]]}
    assert people == {ORDER: {"Buyer1", "Booster1"}, ROSTER: {"Booster1"}, WHISPER: {"Buyer1"}}[command]
    steps = "1. Copy this code.\n2. Type `/ib {}` in the game, in {}.\n3. Paste it there and press Import."
    typed = {ORDER: "order", ROSTER: "roster", WHISPER: "import"}[command]
    assert fields["What to Do"] == steps.format(typed, "EU")
    if command is not WHISPER:
        assert _said(message, fields)["order_numbers" if command is ORDER else "orders"] == ["WOW-0001"]

    _, fields = await export(command, "RUN-12,WOW-0002,WOW-0001", known=2, in_us={2})
    assert "WOW-0001 is in EU and RUN-12 in US: export it apart" in fields["Not Exported"] and "WOW-0002 is in" not in fields["Not Exported"]
    assert fields["What to Do"] == steps.format(typed, "US")


@ALL
async def test_a_run_that_gives_nobody_does_not_choose_the_region(command, export, fake_api):
    """Nobody of it is in the text, so the order that comes after it is not left out for its sake."""
    fake_api.responses["get_run_crew"] = _page(crew=GOES if command is WHISPER else [], customers=[], region="us")

    message, fields = await export(command, "RUN-12,WOW-0001", known=1)

    assert "Not Exported" not in fields and " in the game, in EU." in fields["What to Do"]
    assert [one["name"].partition("-")[0] for one in _said(message, fields)[PEOPLE[command]]] == {
        ORDER: ["Booster1", "Buyer1"], ROSTER: ["Booster1"], WHISPER: ["Buyer1"]}[command]


async def test_nor_does_an_order_that_nobody_boosts_yet(export):
    message, fields = await export(ROSTER, "WOW-0001,WOW-0002", known=2, in_us={1}, alone={1})

    assert "Not Exported" not in fields and [one["name"] for one in _said(message, fields)["players"]] == ["Booster2"]


@pytest.mark.parametrize("command", [ORDER, ROSTER], ids=lambda command: command.name)
async def test_each_reason_is_said_once(command, export, fake_api):
    """The same booster in several orders, and a run that somebody wrote twice."""
    fake_api.responses["get_run_crew"] = _page(status="completed")

    message, fields = await export(command, f"RUN-12,RUN-12,{_numbers(8)}", known=8, odd={3}, who=3)

    said = fields["Not Exported"] if command is ORDER else message["content"]
    assert said.removeprefix("There is nobody to invite. ").removesuffix(".") == (
        "RUN-12 is over, The game has no character called Booster3-Twisting Nether, of somebody-with-a-long-name-3. An admin changes it with /admin-link")


async def test_everything_that_is_wrong_at_once_fits(export, fake_api):
    """Names that the game cannot have, a run where nobody has a character, and many numbers that do not exist. Discord does not take a longer answer."""
    fake_api.responses["get_run_crew"] = _page([{**GOES[2], "name": f"nobody-with-a-name-that-is-long-{n:04}"} for n in range(40)], [])

    message, _ = await export(ROSTER, f"RUN-12,{_numbers(21)},{_wrong(28)}", known=20, odd=range(21), booster="Boosterwithalongernamex")

    said = message["content"]
    assert said.startswith("There is nobody to invite. The game has no character called") and said.count(" more") == 3 and "WOW-0021" in said


async def test_the_boosters_without_a_character_fit(export):
    """Two teams of forty, and none of them has linked their character."""
    message, _ = await export(ROSTER, _numbers(2), known=2, linked=False, team=40)

    said = message["content"]
    assert "somebody-with-a-long-name-1, " in said and " more" in said
    assert said.endswith("Each one links theirs with `/link-character`.")


# -------------------------------------------------------------------------------------- the run of a raid


GOES = [{"name": "Ana", "character_name": "Cruzada", "character_realm": "Draenor", "role": "tank"},
        {"name": "Bea", "character_name": "Mago", "character_realm": "Twisting Nether", "role": "rdps"},
        {"name": "Cruz", "character_name": None, "character_realm": None, "role": "healer"}]
CUSTOMERS = [{"character_name": "Eva", "character_realm": "Argent Dawn"}, {"character_name": "Leo", "character_realm": "Draenor"}]
STARTS = "Hi! The Venomous Abyss Heroic is about to start. Please accept the group invite!"
CREW = [{"name": "Cruzada", "realm": "Draenor", "role": "tank"}, {"name": "Mago", "realm": "Twisting Nether", "role": "rdps"}]


def _page(crew=GOES, customers=CUSTOMERS, status="scheduled", region="eu") -> dict:
    """GET /bot/raids/12/crew, of what these commands read."""
    return {
        "run": {"name": "RUN-12", "status": status, "region": region, "service": {"name": "The Venomous Abyss Heroic"}},
        "crew": crew, "customers": customers,
    }


def _said(message: dict, fields: dict) -> dict:
    """What the addon reads: it does not know how JSON writes a letter with an accent as six others."""
    text = message["file"].fp.read().decode() if "file" in message else fields["Code"].removeprefix("```\n").removesuffix("\n```")
    raw = base64.b64decode(text.partition("]")[2]).decode()
    assert "\\u" not in raw, raw
    return json.loads(raw)


@pytest.mark.parametrize("kind", ["IBRoster", "IBDiscord"])
def test_a_letter_with_an_accent_goes_as_it_is(kind):
    assert _said({}, {"Code": f"```\n{addon_code(kind, {'name': 'Áccéntúatíon', 'raid': 'Mythic+ 10 · Local'})}\n```"}) == {
        "name": "Áccéntúatíon", "raid": "Mythic+ 10 · Local"}


async def test_the_roster_of_a_run_is_everybody_who_goes(export, fake_api):
    """With the character that each one signed up with, and not the one that they linked. The customers too: whoever leads invites them."""
    fake_api.responses["get_run_crew"] = _page()

    message, fields = await export(ROSTER, "run-12", known=0)

    assert fake_api.called("get_run_crew") == [((12, 1), {})]
    payload = _said(message, fields)
    assert payload["orders"] == ["RUN-12"] and payload["players"] == [
        *CREW, {"name": "Eva", "realm": "Argent Dawn", "role": "customer"}, {"name": "Leo", "realm": "Draenor", "role": "customer"},
    ]
    assert fields["Players"] == "4" and fields["Without a Character"] == "Cruz"  # it does not stop the others


async def test_the_order_of_a_run_invites_everybody_and_writes_to_each_customer(export, fake_api):
    """The boosters first: they are there already, and the party can be a raid as soon as one of them accepts."""
    fake_api.responses["get_run_crew"] = _page()

    message, fields = await export(ORDER, "run-12", known=0)

    payload = _said(message, fields)
    assert payload["order_numbers"] == ["RUN-12"] and [one["name"] for one in payload["all_invite_targets"]] == ["Cruzada", "Mago", "Eva", "Leo"]
    assert payload["targets"] == [
        {"name": "Eva-Argent Dawn", "realm": "Argent Dawn", "message": STARTS}, {"name": "Leo-Draenor", "realm": "Draenor", "message": STARTS}]
    assert (payload["buyer"], payload["boosters"]) == ({"name": "Eva", "realm": "Argent Dawn"}, CREW)  # what an addon of before reads
    assert (fields["Customers"], fields["Boosters"], fields["Without a Character"]) == ("2", "2", "Cruz")


async def test_the_whispers_of_a_run_are_for_its_customers(export, fake_api):
    fake_api.responses["get_run_crew"] = _page()

    message, fields = await export(WHISPER, "RUN-12", known=0)

    assert [(one["name"], one["message"]) for one in _said(message, fields)["targets"]] == [("Eva-Argent Dawn", STARTS), ("Leo-Draenor", STARTS)]
    assert fields["Customers"] == "2"


async def test_a_run_that_nobody_has_bought_yet(export, fake_api):
    fake_api.responses["get_run_crew"] = _page(customers=[])

    message, fields = await export(ORDER, "RUN-12", known=0)
    payload = _said(message, fields)
    assert (payload["buyer"], payload["targets"], len(payload["all_invite_targets"])) == (None, [], 2)
    message, _ = await export(WHISPER, "RUN-12", known=0)
    assert message["content"] == "There is no customer to whisper to. RUN-12 has no customers yet."


@pytest.mark.parametrize("command", [ORDER, ROSTER], ids=lambda command: command.name)
async def test_a_run_with_nobody_but_a_leader_without_a_character(command, export, fake_api):
    """An admin named them, and they have not written it. The run is there, and the answer says what is missing."""
    fake_api.responses["get_run_crew"] = _page(GOES[2:], [])

    message, _ = await export(command, "RUN-12,NOPE", known=0)

    assert message["content"].startswith("There is nobody to invite. Without a character: Cruz. They write it with **My raid**, **Add your character**")
    assert message["content"].endswith("found: NOPE")


@ALL
@pytest.mark.parametrize("status, says", [
    ("in_progress", None), ("reported", "RUN-12 is over"), ("completed", "RUN-12 is over"), ("cancelled", "RUN-12 is cancelled"),
])
async def test_nobody_is_called_to_a_run_that_is_over(command, status, says, export, fake_api):
    """Somebody writes the number of the week before: its customers do not read that it is about to start."""
    fake_api.responses["get_run_crew"] = _page(status=status)

    message, _ = await export(command, "RUN-12", known=0)
    _, fields = await export(command, "RUN-12,WOW-0001", known=1)

    assert ("embed" in message) is (says is None) and fields.get("Not Exported") == says
    if says:
        assert message["content"] == f"{'There is no customer to whisper to' if command is WHISPER else 'There is nobody to invite'}. {says}."


@pytest.mark.parametrize("command, people", [(ORDER, 28), (ROSTER, 28), (WHISPER, 8)], ids=["order", "roster", "whisper"])
async def test_twenty_boosters_and_eight_customers_go_in_a_file(command, people, export, fake_api):
    """With names of twelve letters with accents. Each character goes once, however many times it comes."""
    crew = [{**GOES[0], "name": f"Booster{n}", "character_name": f"Áccéntúatí{chr(97 + n)}n"} for n in range(20)]
    customers = [{"character_name": f"Ñandúcórr{chr(97 + n)}é", "character_realm": "Argent Dawn"} for n in range(8)]
    fake_api.responses["get_run_crew"] = _page(crew, customers + customers[:2])

    message, fields = await export(command, "RUN-12", known=0)

    assert message["file"].filename == FILES[command]
    named = [one["name"].partition("-")[0] for one in _said(message, fields)[PEOPLE[command]]]
    assert len(named) == len(set(named)) == people and "Ñandúcórraé" in named


@ALL
@pytest.mark.parametrize("answer", [_page(None, None), {"error": "This run does not exist"}, None], ids=["not in it", "no run", "no answer"])
async def test_a_run_is_exported_for_who_goes(command, answer, export, fake_api):
    fake_api.responses["get_run_crew"] = answer

    message, _ = await export(command, "RUN-12", known=0)

    assert message["content"] == {
        ORDER: "No orders found. Not found: RUN-12", ROSTER: "No players to export. Orders not found: RUN-12",
        WHISPER: "There is no customer to whisper to. Orders not found: RUN-12",
    }[command]


@pytest.mark.parametrize("command, people", [(ORDER, 5), (ROSTER, 4), (WHISPER, 3)], ids=["order", "roster", "whisper"])
async def test_a_run_and_an_order_at_once(command, people, export, fake_api):
    fake_api.responses["get_run_crew"] = _page(GOES[:1])

    message, fields = await export(command, "RUN-12,WOW-0001", known=1)

    assert len(_said(message, fields)[PEOPLE[command]]) == people and fields["Orders"] == "RUN-12, WOW-0001"
    if command is ORDER:  # each one reads what they bought
        said = {one["name"]: one["message"] for one in _said(*(await export(command, "RUN-12,WOW-0001", known=1)))["targets"]}
        assert said["Eva-Argent Dawn"] == STARTS and said["Buyer1-Argent Dawn"].startswith("Hi! Your Mythic+ 10 boost is ready.")
