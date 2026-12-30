"""Alliance and Horde in the run of a raid, in Discord. The rules and the words are of the API (backend/tests/test_raid_faction.py).

Covers:
- A run of only one faction says it in its message, in /raids and before somebody buys a seat or signs up, and nobody is asked for theirs
- A booster says the faction of their character: the one that they linked is chosen already, and who signed up before can add it
- A customer whom the leader may not be able to invite reads how they get in before they confirm, and in My raid
- The leader is said with their faction, in the messages of the boosters and in the channel
- Manage says who may not be invited, and the texts for the addon have the faction of each one
"""
import base64
import json

import pytest

from cogs.characters import CharactersCog
from cogs.order_export import OrderExportCog
from raid_embed import channel_embed, run_embed, run_summary
from tests.fakes import embed_fields, fill
from tests.test_addon_exports import export  # noqa: F401  a fixture
from tests.test_raid_crew import (  # noqa: F401  most of them are fixtures
    ME, asked, button, crew, event, in_channel, leads, menu, press, row, said,
)
from tests.test_raid_runs import api, channel, cog, run  # noqa: F401  fixtures
from tests.test_seats import _labels, _menus, chooses, mine, page, shop  # noqa: F401  some of them are fixtures

HOW = "Its leader plays Alliance and you Horde, so the game may not let them invite you: they put the raid in the Group Finder and you apply to it."
MARK = "Plays Horde and the leader Alliance: they may have to come in by the Group Finder"
LINKED = {"name": "Mago", "realm": "Draenor", "faction": "alliance"}


def _of(faction: str) -> dict:
    """The run of a page for a booster or for a customer."""
    return {**crew()["run"], "faction": faction}


# --------------------------------------------------------------------------------------- a run of only one


@pytest.mark.parametrize("faction, says", [("horde", "Only Horde"), ("alliance", "Only Alliance"), ("both", None)])
async def test_a_run_of_only_one_says_it(faction, says, press, asked, shop):  # noqa: F811
    asked.page, shop.page = crew(run=_of(faction)), page(run={**page()["run"], "faction": faction})
    before_a_seat, before_a_sign_up = said(await press("seat"))[1]["embed"], said(await press("signup"))[1]["embed"]

    for embed in (run_embed(run(faction=faction)), before_a_seat, before_a_sign_up):
        assert embed_fields(embed).get("Faction") == says, embed.title
    assert (f" · {says} · from " if says else " · Plate · from ") in run_summary(run(faction=faction))[1]


async def test_the_api_of_before_does_not_say_it():
    """The bot can start before it."""
    old = run()
    for name in ("faction", "leader_faction", "gets_in"):
        del old[name]

    assert "Faction" not in embed_fields(run_embed(old)) and "Plate · from" in run_summary(old)[1]


async def test_nobody_is_asked_for_their_faction_to_buy_in_it(press, event, shop, fake_api):  # noqa: F811
    shop.page = page(run={**page()["run"], "faction": "alliance"})
    view = said(await press("seat"))[1]["view"]
    assert list(_menus(view)) == ["Type of seat", "An item on top of it, if you want one", "Your class"]
    early = event()
    await button(view, "Next").callback(early)
    assert early.response.send_message.call_args.args[0] == "Choose your type of seat and your class first."

    for what, value in (("Type of seat", "line-VIP"), ("Your class", "paladin")):
        _menus(view)[what]._values = [value]
        await _menus(view)[what].callback(event(value))
    goes_on, sends, confirms = event(), event(), event()
    await button(view, "Next").callback(goes_on)
    form = goes_on.response.send_modal.call_args.args[0]
    fill(form, character="Eva", realm="Draenor")
    await form.on_submit(sends)
    await button(said(sends)[1]["view"], "Order for 1,400,000g").callback(confirms)

    assert fake_api.called("buy_seat")[0][0][2]["faction"] == "alliance"


@pytest.mark.parametrize("faction, written", [("alliance", "Mago"), ("horde", None)])
async def test_nor_to_sign_up_for_it(faction, written, press, event, asked, fake_api):  # noqa: F811
    """The form comes with the character that they linked if it can go in the run."""
    asked.page = crew(run=_of(faction), my_character=LINKED)
    view = said(await press("signup"))[1]["view"]
    assert len(_menus(view)) == 1
    chosen, sends = event("mage"), event()
    await menu(view).callback(chosen)

    form = chosen.response.send_modal.call_args.args[0]
    assert form.character.default == written
    fill(form, character="Mago", realm="Draenor", spec="fire", killed="no", note="")
    asked.page = crew(me=ME)
    await form.on_submit(sends)

    assert fake_api.called("sign_up_for_run")[0][0][2]["faction"] == faction


@pytest.mark.parametrize("me, linked, character", [
    ({**ME, "status": "accepted", "faction": None}, None, "Mago"),  # they signed up before anybody asked for it
    (None, {**LINKED, "faction": None}, "Mago"),  # an admin linked them
], ids=["signed up before", "linked by an admin"])
async def test_but_nobody_says_for_them_the_one_of_a_character_that_is_written(me, linked, character, press, event, asked, fake_api):  # noqa: F811
    """The form comes with a character, and nobody knows its faction: it is not the one of the run because the run is of one. The API refuses the other."""
    asked.page = crew(run=_of("horde"), me=me, my_character=linked)
    view = said(await press("signup"))[1]["view"]
    assert _chosen(view) is None
    first, second, sends = event("mage"), event("alliance"), event()
    await menu(view).callback(first)
    first.response.send_modal.assert_not_awaited()
    await _menus(view)["Your faction"].callback(second)

    form = second.response.send_modal.call_args.args[0]
    assert form.character.default == character
    fill(form, character="Mago", realm="Draenor", spec="fire", killed="no", note="")
    fake_api.responses["sign_up_for_run"] = lambda *_: {"error": "This run is only for the Horde"}
    await form.on_submit(sends)

    assert fake_api.called("sign_up_for_run")[0][0][2]["faction"] == "alliance" and "only for the Horde" in str(said(sends))


@pytest.mark.parametrize("linked, character", [(None, None), ({**LINKED, "name": "Hordeña", "faction": "horde"}, "Hordeña"), (LINKED, None)])
async def test_a_character_of_the_other_one_is_not_written_in_the_form(linked, character, press, event, asked):  # noqa: F811
    """They signed up with it and withdrew, and then the run was only for the other faction."""
    asked.page = crew(run=_of("horde"), me={**ME, "status": "withdrawn", "faction": "alliance"}, my_character=linked)
    chosen = event("mage")
    await menu(said(await press("signup"))[1]["view"]).callback(chosen)

    form = chosen.response.send_modal.call_args.args[0]
    assert (form.character.default, form.realm.default, form.faction) == (character, character and "Draenor", "horde")


# ------------------------------------------------------------------------------------- what a booster says


def _chosen(view) -> str | None:
    return next((option.value for option in _menus(view)["Your faction"].options if option.default), None)


@pytest.mark.parametrize("me, linked, chosen", [
    (None, LINKED, "alliance"), (None, None, None), ({**ME, "faction": "horde"}, LINKED, "horde"),
    ({**ME, "faction": None}, LINKED, "alliance"),  # they signed up with the character that they linked
    ({**ME, "faction": None, "character_name": "Other"}, LINKED, None),
    ({**ME, "faction": None, "character_name": None, "character_realm": None}, LINKED, "alliance"),
    (None, {**LINKED, "faction": None}, None),
])
async def test_the_faction_comes_chosen_if_it_is_known(me, linked, chosen, press, asked):  # noqa: F811
    asked.page = crew(me=me, my_character=linked)

    assert _chosen(said(await press("signup"))[1]["view"]) == chosen


async def test_the_form_opens_with_the_class_and_the_faction_whichever_is_first(press, event, asked, fake_api):  # noqa: F811
    asked.page = crew()
    view = said(await press("signup"))[1]["view"]
    first, second, sends = event("mage"), event("horde"), event()

    await menu(view).callback(first)
    first.response.send_modal.assert_not_awaited()
    assert first.response.send_message.call_args.args == ("Choose your faction too, and the form opens.",)
    assert first.response.send_message.call_args.kwargs == {"ephemeral": True}
    await _menus(view)["Your faction"].callback(second)

    form = second.response.send_modal.call_args.args[0]
    assert form.title == "RUN-12 as Mage"
    fill(form, character="Mago", realm="Draenor", spec="fire", killed="no", note="")
    asked.page = crew(me=ME)
    await form.on_submit(sends)
    assert fake_api.called("sign_up_for_run")[0][0][2]["faction"] == "horde"


async def test_the_faction_first(press, event, asked):  # noqa: F811
    asked.page = crew()
    view = said(await press("signup"))[1]["view"]
    first, second = event("alliance"), event("mage")

    await _menus(view)["Your faction"].callback(first)
    first.response.defer.assert_awaited_once_with()
    await menu(view).callback(second)

    assert second.response.send_modal.await_count == 1


async def test_another_faction_is_of_another_character(press, event, asked):  # noqa: F811
    asked.page = crew(my_character=LINKED)
    view = said(await press("signup"))[1]["view"]
    await _menus(view)["Your faction"].callback(event("horde"))
    chosen = event("mage")
    await menu(view).callback(chosen)

    form = chosen.response.send_modal.call_args.args[0]
    assert (form.character.default, form.realm.default) == (None, None)


async def test_who_signed_up_before_adds_their_faction(press, event, asked):  # noqa: F811
    """The API lets them write it, also with a spot. It says it when it does not."""
    asked.page = crew(me={**ME, "status": "accepted", "faction": None})
    sent = said(await press("mine"))[1]

    assert _labels(sent["view"]) == ["Add your faction", "I can't come"]
    assert embed_fields(sent["embed"])["You Play"] == "Fire Mage · Mago-Draenor\nSay the faction of your character: the game may not let Alliance and Horde invite each other."
    click = event()
    await button(sent["view"], "Add your faction").callback(click)
    assert "Your faction" in _menus(click.response.edit_message.call_args.kwargs["view"])

    asked.page = crew(me={**ME, "status": "accepted", "faction": None}, cannot_sign_up="No")
    assert _labels(said(await press("mine"))[1]["view"]) == ["I can't come"]


# -------------------------------------------------------------------------------------- who leads, and how they get in


@pytest.mark.parametrize("faction, says", [("alliance", "Ana · Alliance"), (None, "Ana")])
async def test_the_leader_is_said_with_their_faction(faction, says, press, asked):  # noqa: F811
    asked.page = crew(run={**crew()["run"], "leader_faction": faction}, me=ME, can_manage=True, waiting=0, table=[], customers=[])

    for what in ("signup", "mine", "manage"):
        assert embed_fields(said(await press(what))[1]["embed"])["Leader"] == says, what


async def test_nobody_leads_it_yet(press, asked):  # noqa: F811
    asked.page = crew(leader=None)

    assert embed_fields(said(await press("signup"))[1]["embed"])["Leader"] == "Nobody yet"


@pytest.mark.parametrize("faction, says", [("alliance", "Alliance"), (None, None)])
async def test_the_channel_says_the_faction_of_the_leader(faction, says):
    embed = channel_embed(run(channel=in_channel(("Ana", 111)), leader_faction=faction))

    assert embed_fields(embed).get("Faction of the Leader") == says


@pytest.mark.parametrize("gets_in, says", [({"horde": HOW}, HOW), ({"alliance": HOW}, None), ({}, None)])
async def test_a_customer_reads_how_they_get_in_before_they_confirm(gets_in, says, shop, chooses):  # noqa: F811
    """They have chosen Horde."""
    shop.page = page(run={**page()["run"], "gets_in": gets_in})

    _, sent = said(await chooses())

    assert embed_fields(sent["embed"]).get("How You Get In") == says and len(sent["embed"]) <= 6000


@pytest.mark.parametrize("more, says", [
    ({"gets_in": HOW}, f"Ana. {HOW}"), ({}, "Ana. Cruzada-Draenor invites you in the game"), ({"leader_character": None}, "Ana"),
    ({"leader": None, "leader_character": None}, "Nobody yet"), ({"leader": None, "leader_character": None, "gets_in": "It has no leader yet. If"}, "It has no leader yet. If"),
    ({"run_status": "completed", "bosses_killed": 8, "bosses_total": 8, "returned": 0}, "Ana"),  # nobody invites them any more
])
async def test_my_raid_says_who_invites_them_or_how_they_get_in(more, says, shop, press):  # noqa: F811
    shop.page = page(seat=mine(**more))

    assert embed_fields(said(await press("mine"))[1]["embed"])["Leader"] == says


# ------------------------------------------------------------------------------------------ manage


CUSTOMER = {
    "character_name": "Thrall", "character_realm": "Draenor", "character_class": "shaman", "armor": "mail", "seat": "VIP", "item": None,
    "faction": "horde", "other_faction": MARK,
}
TABLE = [
    row("Bea", "b-2", "applied", other_faction=MARK), row("Ana", "b-1", is_leader=True, faction="alliance"),
    row("Cruz", "b-3", other_faction=MARK, character_name="Salvadora"), row("Dana", "b-4", "declined", other_faction=MARK),
]


async def test_manage_says_who_may_not_be_invited(press, asked, event):  # noqa: F811
    """Whoever goes, once with the reason. Who waits says what they play, and each one says it in their own page."""
    asked.page = leads(table=TABLE, crew=[], customers=[CUSTOMER, {**CUSTOMER, "character_name": "Eva", "other_faction": None}])

    sent = said(await press("manage"))[1]

    fields = embed_fields(sent["embed"])
    assert fields["May Not Be Invited"] == f"{MARK}\nCruz · Salvadora-Draenor\nThrall-Draenor"
    assert fields["Waiting (1)"] == "Bea · Protection Paladin · plays Horde"
    chosen = event("b-3")
    await menu(sent["view"]).callback(chosen)
    assert embed_fields(chosen.response.edit_message.call_args.kwargs["embed"])["Look at This"] == MARK


async def test_nobody_else_is_marked(press, asked):  # noqa: F811
    asked.page = leads(table=[row("Ana", "b-1", is_leader=True), row("Bea", "b-2", "applied")], customers=[{**CUSTOMER, "other_faction": None}])

    fields = embed_fields(said(await press("manage"))[1]["embed"])

    assert "May Not Be Invited" not in fields and "plays" not in fields["Waiting (1)"]


async def test_forty_of_them_fit_in_discord(press, asked):  # noqa: F811
    long = {"character_name": "É" * 50, "character_realm": "Ñ" * 50, "other_faction": MARK}
    table = [row("x" * 32, f"b-{n}", "applied" if n % 2 else "accepted", problem="Their account is suspended", **long) for n in range(40)]
    seats = [{
        "order_number": f"WOW-{n}", "customer": "x" * 32, "seat": "V" * 100, "is_reserved": False, "to_give_back": 0, "no_seat_left": None,
        "total_gold": 1, "is_sent": True, "gold_paid": 0,
    } for n in range(40)]
    asked.page = leads(table=table, customers=[{**CUSTOMER, **long}] * 20, seats=seats)

    embed = said(await press("manage"))[1]["embed"]

    assert len(embed) <= 6000 and all(len(field.value) <= 1024 for field in embed.fields)
    assert embed_fields(embed)["May Not Be Invited"].endswith("on the website")


# ------------------------------------------------------------------------------------- the texts for the addon


GOES = [
    {"name": "Ana", "character_name": "Cruzada", "character_realm": "Draenor", "role": "tank", "faction": "alliance"},
    {"name": "Bea", "character_name": "Mago", "character_realm": "Draenor", "role": "rdps", "faction": None},
]
CUSTOMERS = [
    {"character_name": "Eva", "character_realm": "Draenor", "faction": "horde"}, {"character_name": "Leo", "character_realm": "Draenor", "faction": "alliance"},
]
INVITED = "Hi! The Raid is about to start. Please accept the group invite!"
APPLIES = "Hi! The Raid is about to start. If you get no invite, apply to us in the Group Finder!"


@pytest.fixture
def text_of(export, fake_api):  # noqa: F811
    async def read(command, orders="RUN-12", known=0, **more) -> dict:
        fake_api.responses["get_run_crew"] = {
            "run": {"name": "RUN-12", "status": "scheduled", "service": {"name": "The Raid"}, "gets_in": {"horde": HOW}}, "crew": GOES, "customers": CUSTOMERS,
        }
        message, fields = await export(command, orders, known=known, **more)
        text = message["file"].fp.read().decode() if "file" in message else fields["String"].removeprefix("```\n").removesuffix("\n```")
        return json.loads(base64.b64decode(text.partition("]")[2]))
    return read


async def test_the_order_of_a_run_has_the_faction_of_each_one(text_of):
    """Who has said none has none: the addon invites them, as it did."""
    said_there = await text_of(OrderExportCog.order_export)

    assert said_there["all_invite_targets"] == [
        {"name": "Cruzada", "realm": "Draenor", "faction": "alliance"}, {"name": "Mago", "realm": "Draenor"},
        {"name": "Eva", "realm": "Draenor", "faction": "horde"}, {"name": "Leo", "realm": "Draenor", "faction": "alliance"},
    ]
    assert [one["message"] for one in said_there["targets"]] == [APPLIES, INVITED]


async def test_the_roster_of_a_run_too(text_of):
    said_there = await text_of(OrderExportCog.roster_export)

    assert [(one["name"], one["role"], one.get("faction", "nothing")) for one in said_there["players"]] == [
        ("Cruzada", "tank", "alliance"), ("Mago", "rdps", "nothing"), ("Eva", "customer", "horde"), ("Leo", "customer", "alliance")]


async def test_the_whispers_do_not_promise_an_invite_to_who_may_not_get_one(text_of):
    assert [one["message"] for one in (await text_of(OrderExportCog.whisper_export))["targets"]] == [APPLIES, INVITED]


@pytest.mark.parametrize("command, key", [(OrderExportCog.order_export, "all_invite_targets"), (OrderExportCog.roster_export, "players")], ids=["order", "roster"])
async def test_an_order_has_them_too(command, key, text_of):
    """The one of the order for who bought it, and the one of the linked character for who boosts it."""
    people = (await text_of(command, "WOW-0001", known=1))[key]

    assert {one["name"]: one["faction"] for one in people} == {
        name: faction for name, faction in (("Buyer1", "alliance"), ("Booster1", "horde")) if command is OrderExportCog.order_export or name == "Booster1"}


@pytest.mark.parametrize("command, key", [(OrderExportCog.order_export, "all_invite_targets"), (OrderExportCog.roster_export, "players")], ids=["order", "roster"])
async def test_the_addon_does_not_get_a_faction_that_nobody_said(command, key, text_of):
    """An admin linked them, and /admin-link writes Horde if nobody chooses. The addon invites them, as it did."""
    people = (await text_of(command, "WOW-0001", known=1, plays=None))[key]

    assert next("faction" in one for one in people if one["name"] == "Booster1") is False


@pytest.mark.parametrize("command", [OrderExportCog.order_export, OrderExportCog.whisper_export], ids=["order", "whisper"])
@pytest.mark.parametrize("plays, ends", [
    ("alliance", "Please accept the group invite!"), ("horde", "If you get no invite, apply to us in the Group Finder!"),
    (None, "If you get no invite, apply to us in the Group Finder!"),  # true whatever they play
])
async def test_who_bought_an_order_is_not_promised_an_invite_either(command, plays, ends, text_of, fake_bot):
    """They play Alliance, and the addon of whoever exports it does not invite them if it plays Horde."""
    fake_bot.cogs["CharactersCog"] = CharactersCog(fake_bot)

    told, = (await text_of(command, "WOW-0001", known=1, plays=plays))["targets"]

    assert told["message"] == f"Hi! Your Mythic+ 10 boost is ready. {ends}"
