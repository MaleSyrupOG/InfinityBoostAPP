"""/booster specialties: a menu with what a booster says that they boost, which is the one of Settings on the web.

Covers:
- The list and the words are the ones of the web
- What they have now is chosen already, and what they choose is saved at once, also none of it
- Whoever was never asked reads so, and has a button to say none of it
- What was not saved is not shown as saved
- The two questions to the API: where they go and what they carry
"""
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock

import aiohttp
import pytest

from cogs.applications import SPECIALTIES
from cogs.tickets import BoosterCog
from shared_api import SharedAPIClient
from tests.fakes import FakeReply, embed_fields
from tests.test_looks import CATEGORIES

NOT_READ = "The server does not answer. Try again, or use the website."
NOT_SAVED = "What you boost was not saved. The server does not answer. Try again, or use the website."


def _event(member):
    return SimpleNamespace(
        user=member, guild=None, data={}, response=AsyncMock(), followup=AsyncMock(), edit_original_response=AsyncMock(), delete_original_response=AsyncMock(),
    )


def _chosen(view) -> list[str]:
    return [option.value for option in view.children[0].options if option.default]


@pytest.fixture
def ask(booster_cog, booster_member):
    """Use the command. What it shows."""
    async def use():
        event = _event(booster_member)
        await BoosterCog.say_specialties.callback(booster_cog, event)
        event.response.defer.assert_awaited_once_with(ephemeral=True)
        assert event.followup.send.call_args.kwargs["ephemeral"]
        return event.followup.send.call_args
    return use


@pytest.fixture
def choose(ask, booster_member):
    """Close the menu with these ones chosen. What it shows then, and what was said apart."""
    async def pick(*values: str):
        view, event = (await ask()).kwargs["view"], _event(booster_member)
        event.data = {"values": list(values)}
        await view.children[0].callback(event)
        event.response.defer.assert_awaited_once_with()  # the first answer: Discord waits three seconds for it
        return event.edit_original_response.call_args.kwargs, [call.args[0] for call in event.followup.send.call_args_list]
    return pick


def test_the_list_and_the_words_are_the_ones_of_the_web():
    from specialties import ABOUT, NONE

    kinds = re.findall(r"^  (\w+): '", re.search(r"^export const CATEGORY_DISPLAY.*?^\}", CATEGORIES, re.S | re.M)[0], re.M)
    assert list(SPECIALTIES) == [one.lower() for one in kinds]
    for name, text in (("ABOUT_SPECIALTIES", ABOUT), ("NO_SPECIALTIES", NONE)):
        assert re.search(rf"^export const {name} = '(.+)'$", CATEGORIES, re.M)[1] == text, name


@pytest.mark.parametrize("has, reads", [
    (["mythic_plus", "raid"], "Mythic+, Raids"), ([], "You do not say it"), (["achievement"], "Achievements"),
])
async def test_the_menu_has_what_they_said_already_chosen(has, reads, ask, fake_api):
    fake_api.responses["get_specialties"] = {"specialties": has}

    shown = (await ask()).kwargs

    menu, = shown["view"].children
    assert fake_api.calls == [("get_specialties", (111,), {})]
    assert [(option.value, option.label) for option in menu.options] == [(value, name) for value, (name, _) in SPECIALTIES.items()]
    assert (menu.min_values, menu.max_values, _chosen(shown["view"])) == (0, 5, has)
    assert embed_fields(shown["embed"]) == {"You Boost": reads}


@pytest.fixture
def never_asked(ask, fake_api):
    """What the command shows to whoever has never said it."""
    async def use():
        fake_api.responses |= {"get_specialties": {"specialties": None}, "say_specialties": lambda who, chosen: {"specialties": chosen}}
        return (await ask()).kwargs
    return use


async def test_whoever_was_never_asked_has_a_button_to_say_none(never_asked, booster_member, fake_api):
    """Discord sends nothing when a menu is closed as it was: with the menu alone, they would have to choose one and take it off."""
    shown, event = await never_asked(), _event(booster_member)
    view = shown["view"]
    assert embed_fields(shown["embed"]) == {"You Boost": "You have not said it yet"} and _chosen(view) == []
    assert [one.label for one in view.children[1:]] == ["I would rather not say it"]

    fake_api.responses["say_specialties"] = None
    await view.children[1].callback(event)
    event.response.defer.assert_awaited_once_with()
    assert event.followup.send.call_args.args == (NOT_SAVED,)
    assert embed_fields(event.edit_original_response.call_args.kwargs["embed"]) == {"You Boost": "You have not said it yet"}
    assert len(view.children) == 2  # to try again

    fake_api.responses["say_specialties"] = lambda who, chosen: {"specialties": chosen}
    await view.children[1].callback(event)
    assert fake_api.called("say_specialties") == [((111, []), {})] * 2
    assert embed_fields(event.edit_original_response.call_args.kwargs["embed"]) == {"You Boost": "You do not say it"}
    assert len(view.children) == 1 and _chosen(view) == []


async def test_the_button_goes_once_they_choose(never_asked, booster_member):
    view, event = (await never_asked())["view"], _event(booster_member)
    event.data = {"values": ["raid"]}

    await view.children[0].callback(event)

    assert len(view.children) == 1 and _chosen(view) == ["raid"]


@pytest.mark.parametrize("values, sent, reads", [
    (("raid", "mythic_plus"), ["mythic_plus", "raid"], "Mythic+, Raids"), ((), [], "You do not say it"),
], ids=["two of them", "none"])
async def test_what_they_choose_is_saved_at_once(values, sent, reads, choose, fake_api):
    fake_api.responses |= {"get_specialties": {"specialties": ["pvp"]}, "say_specialties": lambda who, chosen: {"specialties": chosen}}

    shown, apart = await choose(*values)

    assert fake_api.called("say_specialties") == [((111, sent), {})] and apart == []
    assert embed_fields(shown["embed"]) == {"You Boost": reads} and _chosen(shown["view"]) == sent


@pytest.mark.parametrize("answer, reads", [(None, NOT_SAVED), ({"error": "Your account has been suspended"}, "Your account has been suspended")])
async def test_what_was_not_saved_is_not_shown(answer, reads, choose, fake_api):
    fake_api.responses |= {"get_specialties": {"specialties": ["pvp"]}, "say_specialties": answer}

    shown, apart = await choose("raid")

    assert apart == [reads]
    assert embed_fields(shown["embed"]) == {"You Boost": "PvP"} and _chosen(shown["view"]) == ["pvp"]


@pytest.mark.parametrize("answer, reads", [(None, NOT_READ), ({"error": "Booster or admin access required"}, "Booster or admin access required")])
async def test_without_an_answer_there_is_no_menu(answer, reads, ask, fake_api):
    """An empty one would be taken for what they have said."""
    fake_api.responses["get_specialties"] = answer

    shown = await ask()

    assert shown.args == (reads,) and "view" not in shown.kwargs


async def test_what_the_api_is_asked():
    asked = []

    def answers(verb, reply):
        def ask(url, **sent):
            asked.append((verb, url, sent.get("json")))
            if isinstance(reply, Exception):
                raise reply
            return reply
        return ask

    def client(**verbs) -> SharedAPIClient:
        return SharedAPIClient(SimpleNamespace(api_client=SimpleNamespace(session=SimpleNamespace(**verbs))))

    said = {"specialties": ["raid"]}
    api = client(get=answers("get", FakeReply(200, said)), put=answers("put", FakeReply(200, said)))
    assert (await api.get_specialties(111), await api.say_specialties(111, ["raid"])) == (said, said)
    assert asked == [("get", "/bot/boosters/111/specialties", None), ("put", "/bot/boosters/111/specialties", said)]

    api = client(
        get=answers("get", aiohttp.ClientConnectionError()), put=answers("put", FakeReply(403, {"detail": "Booster or admin access required"})),
    )
    assert await api.get_specialties(111) is None
    assert await api.say_specialties(111, []) == {"error": "Booster or admin access required"}
