"""The form to be a booster, an advertiser or both: the one of the web, in a message of Discord.

Covers:
- It asks the same, in the same order and with the same words as the page (frontend/src/utils/applications.ts), and says the same states
- The two commands open the same message, each one with its choice made, and the three choices are there
- Nothing is chosen for who applies, it says what is left, and what they wrote stays when they change the choice, take their time or the API refuses it
- Both are sent together. If one cannot be, it says which, and sends the other only if they say so
- Discord takes every message and every form of it
"""
import re
from pathlib import Path
from types import SimpleNamespace

import discord
import pytest

import apply_form
from apply_form import ASKS, CAN_BE_EMPTY, WORDS, say
from cogs.applications import AdvertiserApplicationsCog, ApplicationsCog
from config import Config
from shared_api import ApplicationsAPIClient, SharedAPIClient
from tests.fakes import FakeChannel, FakeReply, embed_fields, fill

WEB = (Path(__file__).resolve().parents[2] / "frontend" / "src" / "utils" / "applications.ts").read_text(encoding="utf-8")  # checks.yaml puts it there
COMMANDS = {
    "booster": (ApplicationsCog, ApplicationsCog.apply_booster), "advertiser": (AdvertiserApplicationsCog, AdvertiserApplicationsCog.apply_advertiser),
}
OTHER, BOTH = {"booster": "advertiser", "advertiser": "booster"}, ("booster", "advertiser")
KINDS = pytest.mark.parametrize("kind", BOTH)
OPEN, HAS_ROLE = ({"state": state, "applied_at": None, "answered_at": None} for state in ("open", "has_role"))
WAITS = {"state": "waiting", "applied_at": "2026-12-20T10:00:00", "answered_at": None}
REFUSED = {"state": "refused", "applied_at": "2026-12-10T10:00:00", "answered_at": "2026-12-21T10:00:00"}
SENT_ON, ANSWERED_ON = "<t:1797760800:D>", "<t:1797847200:D>"
RATES = [{"tier": name.lower(), "name": name, "rate_display": rate, "how_to_reach": "x"} for name, rate in (("Bronze", "15%"), ("Diamond", "32%"))]
RIO = "https://raider.io/characters/eu/malganis/Thrall"
IDS = {kind: f"00000000-0000-0000-0000-0000000000a{number}" for number, kind in enumerate(BOTH)}
ABOUT = {
    "character_name": "Thráll", "character_realm": "Mal'Ganis", "region": "EU", "experience_description": "Ten years of keys and raids", "hours_per_week": 12,
}
PARTS = {
    "booster": {"specialties": ["mythic_plus", "raid"], "raiderio_url": RIO, "warcraftlogs_url": None},
    "advertiser": {"languages": ["English", "Gaeilge"], "previous_communities": "Dawn", "why_join": "I know a lot of people who buy"},
}
WRITTEN = {
    "about": {**ABOUT, "region": ["EU"], "hours_per_week": " 12 "}, "booster": {**PARTS["booster"], "warcraftlogs_url": ""},
    "advertiser": {**PARTS["advertiser"], "languages": "English,  Gaeilge ,"},
}


def _on_the_web(name: str) -> dict[str, str]:
    table = re.search(rf"^export const {name} = \{{$(.+?)^\}}", WEB, re.S | re.M)[1]
    return {key: re.sub(r"\\(.)", r"\1", text) for key, _, text in re.findall(r"^  (\w+): (['\"])(.*)\2,$", table, re.M)}


def test_the_words_are_the_ones_of_the_page():
    web = _on_the_web("WORDS")

    assert WORDS == web and len(web) > 70


def test_the_questions_are_the_ones_of_the_page_in_their_order():
    web = {part: re.findall(r"'(\w+)'", names) for part, names in re.findall(r"^  (\w+): \[(.+)\],$", WEB, re.M)}

    assert {part: list(names) for part, names in ASKS.items()} == web and list(web) == ["about", *BOTH]
    assert re.findall(r"'(\w+)'", re.search(r"^export const CAN_BE_EMPTY.+? = \[(.+)\]$", WEB, re.M)[1]) == list(CAN_BE_EMPTY)
    numbers = {name: int(number) for name, number in re.findall(r"^export const (\w+) = (\d+)$", WEB, re.M)}
    assert numbers == {name: getattr(apply_form, name) for name in ("SHORTEST", "LONGEST", "LONGEST_COMMUNITIES")}


def test_nobody_is_told_to_find_customers_out_of_the_game():
    bot = Path(__file__).resolve().parents[1]
    found = [
        (path.name, line.strip()) for path in (*bot.glob("*.py"), *(bot / "cogs").glob("*.py")) for line in path.read_text(encoding="utf-8").splitlines()
        if re.search(r"[Tt]rade [Cc]hat|\bforums?\b|gold/week|premium customers", line)
    ]
    assert found == []


# ----------------------------------------------------------------------------------------------- the message


@pytest.fixture
def api(fake_bot, monkeypatch):
    """The API: how the applications of this person are, and what it takes. `api.answer` is what it says to one that is sent."""
    said = SimpleNamespace(states={"booster": OPEN, "advertiser": OPEN}, sent=[], answer=None, asked=0, fails=False, config={"booster_earnings_rate": 0.57, "advertiser_rates": RATES})

    def get(url, **kwargs):
        if url == "/config":
            return FakeReply(200, said.config)
        assert url == "/bot/applications/of/222"
        said.asked += 1
        return FakeReply(500, {}) if said.fails else FakeReply(200, said.states)

    def post(url, json, **kwargs):
        assert url == "/bot/applications"
        said.sent.append(json)
        if said.answer:
            return FakeReply(*said.answer)
        kinds = [kind for kind in BOTH if json[kind]]
        said.states = {**said.states, **{kind: WAITS for kind in kinds}}
        both_ask = {name: json[name] for name in (*ASKS["about"], "discord_id", "discord_username")}
        return FakeReply(200, {kind: {"application_id": IDS[kind], "created_at": WAITS["applied_at"], **both_ask, **json[kind]} for kind in kinds})

    def patch(url, **kwargs):
        return FakeReply(200, {"success": True})

    fake_bot.api_client = SimpleNamespace(session=SimpleNamespace(get=get, post=post, patch=patch))
    fake_bot.applications_api = ApplicationsAPIClient(fake_bot)
    fake_bot.shared_api = SharedAPIClient(fake_bot)
    fake_bot.cogs |= {"ApplicationsCog": ApplicationsCog(fake_bot)}
    return said


@pytest.fixture
def staff(fake_guild, monkeypatch):
    channels = {}
    for kind, channel_id in (("booster", 60), ("advertiser", 61)):
        channels[kind] = fake_guild.add_channel(FakeChannel(channel_id, f"{kind}s"))
        monkeypatch.setattr(Config, f"{kind.upper()}_APPLICATIONS_CHANNEL_ID", channel_id)
    return channels


class Page:
    """The message of the command, as whoever used it sees it, and what they do with it."""

    def __init__(self, bot) -> None:
        self.bot, self.embed, self.view, self.said, self.form = bot, None, None, [], None

    def event(self):
        async def show(**message):
            self.embed, self.view = message["embed"], message.get("view")

        async def send(content=None, *, ephemeral, **message):
            assert ephemeral
            if message:
                await show(**message)
            else:
                self.said.append(content)

        async def send_modal(form):
            self.form = form

        async def defer(**kwargs):
            return None
        return SimpleNamespace(
            user=SimpleNamespace(id=222, name="Customer", display_avatar=SimpleNamespace(url="https://cdn.test/avatar.png")), client=self.bot,
            guild=self.bot.guild, response=SimpleNamespace(defer=defer, send_modal=send_modal, edit_message=show),
            followup=SimpleNamespace(send=send), edit_original_response=show,
        )

    def buttons(self) -> dict[str, discord.ui.Button]:
        return {button.label: button for button in self.view.children} if self.view else {}

    async def press(self, label: str) -> None:
        button = self.buttons()[label]
        assert not button.disabled, label
        await button.callback(self.event())

    async def write(self, part: str, **values) -> None:
        await self.press(WORDS[f"{part}_part"])
        form, self.form = self.form, None
        fill(form, **{**WRITTEN[part], **values})
        await form.on_submit(self.event())

    def shown(self) -> dict[str, str]:
        return embed_fields(self.embed)

    def is_chosen(self) -> list[str]:
        return [name for name in ("Booster", "Advertiser", "Both") if self.buttons()[name].style is discord.ButtonStyle.primary]


@pytest.fixture
def run(fake_bot, api):
    async def use(kind: str = "booster") -> Page:
        page, (cog, command) = Page(fake_bot), COMMANDS[kind]
        await command.callback(cog(fake_bot), page.event())
        return page
    return use


def _body(*kinds: str) -> dict:
    return {**ABOUT, "discord_id": "222", "discord_username": "Customer", **{kind: PARTS[kind] if kind in kinds else None for kind in BOTH}}


@KINDS
async def test_each_command_opens_the_same_message_with_its_choice(kind, run):
    page = await run(kind)

    assert page.embed.title == WORDS["title"] and WORDS["question"] in page.embed.description
    assert all(f"**{WORDS[one]}**: {WORDS[f'{one}_does']}" in page.embed.description for one in (*BOTH, "both"))
    assert page.is_chosen() == [WORDS[kind]]
    assert list(page.buttons()) == ["Booster", "Advertiser", "Both", WORDS["about_part"], WORDS[f"{kind}_part"], WORDS["send"]]
    earns = {
        "booster": say("booster_earns", rate="57%"),
        "advertiser": f"{say('advertiser_earns', rate=WORDS['some'])}\nBronze 15%, Diamond 32%. {WORDS['keeps_its_rate']}",
    }
    assert page.shown()[WORDS["earn"]] == earns[kind]
    steps = {
        "booster": ("step_send", "booster_2", "booster_3", "step_gold"), "advertiser": ("step_send", "advertiser_2", "advertiser_3", "step_gold"),
    }
    assert page.shown()[WORDS["steps"]].splitlines() == [f"{n}. {WORDS[step]}" for n, step in enumerate(steps[kind], 1)]

    await page.press("Both")
    assert page.is_chosen() == ["Both"]
    assert list(page.buttons()) == ["Booster", "Advertiser", "Both", *(WORDS[f"{part}_part"] for part in ("about", *BOTH)), WORDS["send_both"]]
    assert all(f"**{WORDS[one]}**\n{earns[one]}" in page.shown()[WORDS["earn"]] for one in BOTH)
    assert all(f"**{WORDS[one]}**\n1. {WORDS['step_send']}" in page.shown()[WORDS["steps"]] for one in BOTH)


async def test_without_the_rates_it_guesses_nothing(run, api):
    api.config = {}
    page = await run()
    await page.press("Both")

    assert say("booster_earns", rate=WORDS["some"]) in page.shown()[WORDS["earn"]] and "%" not in page.shown()[WORDS["earn"]]


# What it says before each part is written: all that the page says with the same boxes empty (frontend/tests/join-team.spec.ts)
ABOUT_IS_LEFT = "Still missing: Main Character, Realm, Region, Experience, Hours a Week, "
LEFT = {
    "booster": (f"{ABOUT_IS_LEFT}Specialties", "Still missing: Specialties"),
    "advertiser": (f"{ABOUT_IS_LEFT}Languages, Why You Want to Join", "Still missing: Languages, Why You Want to Join"),
    "both": (
        f"{ABOUT_IS_LEFT}Specialties, Languages, Why You Want to Join", "Still missing: Specialties, Languages, Why You Want to Join",
        "Still missing: Languages, Why You Want to Join",
    ),
}


@pytest.mark.parametrize("choice", ["booster", "advertiser", "both"])
async def test_the_form_asks_with_nothing_chosen_and_is_sent_once(choice, run, api, staff):
    page, kinds = await run(), BOTH if choice == "both" else (choice,)
    await page.press(WORDS[choice])
    send = WORDS["send_both" if choice == "both" else "send"]
    for part, said in zip(("about", *kinds), LEFT[choice], strict=True):
        assert page.embed.footer.text == said and page.buttons()[send].disabled
        await page.press(WORDS[f"{part}_part"])
        form = page.form
        assert (form.title, [box.text for box in form.children]) == (WORDS[f"{part}_part"], [WORDS[name] for name in ASKS[part]])
        assert [box.description for box in form.children] == [WORDS.get(f"{name}_hint") for name in ASKS[part]]
        for box in form.children:
            chosen = [option for option in getattr(box.component, "options", []) if option.default]
            assert not chosen and not getattr(box.component, "default", None), box.text
        assert page.buttons()[send].disabled
        await page.write(part)

    assert page.embed.footer.text is None and not page.buttons()[send].disabled
    await page.press(send)

    assert api.sent == [_body(*kinds)]
    assert page.embed.title == WORDS["sent_both" if choice == "both" else "sent"] and page.view is None
    assert page.shown()[WORDS["next"]].splitlines() == [
        f"{n}. {WORDS[step]}" for n, step in enumerate(("next_1_both" if choice == "both" else "next_1", "next_2", "next_3"), 1)
    ]
    # The staff answers each one on its own
    assert {kind: [message.embed.title for message in channel.sent] for kind, channel in staff.items()} == {
        kind: [f"New {WORDS[kind]} Application"] if kind in kinds else [] for kind in BOTH
    }


async def test_what_was_written_stays_when_the_choice_changes(run, api, staff):
    page = await run("advertiser")
    await page.write("about")
    await page.write("advertiser")
    await page.press("Booster")
    await page.write("booster")
    await page.press("Both")

    # Each part has it, to change it
    for part in ("about", *BOTH):
        await page.press(WORDS[f"{part}_part"])
        for name, box in zip(ASKS[part], page.form.children, strict=True):
            now = [option.value for option in box.component.options if option.default] if hasattr(box.component, "options") else box.component.default
            assert now == {**WRITTEN[part], "hours_per_week": "12", "warcraftlogs_url": None}[name], name
    assert "Thráll-Mal'Ganis · EU · 12 hours a week" in str(page.embed.to_dict())
    await page.press(WORDS["send_both"])
    assert api.sent == [_body(*BOTH)]


async def test_a_part_that_took_longer_than_the_buttons_live_is_not_lost(run, api, staff):
    """Nobody listens to the buttons after a while without a press, and the texts are long."""
    page = await run("advertiser")
    await page.write("about")
    await page.press(WORDS["advertiser_part"])
    form = page.form
    page.view._dispatch_timeout()  # what the library does when the time comes
    assert page.view.is_finished()
    fill(form, **WRITTEN["advertiser"])
    await form.on_submit(page.event())

    assert not page.view.is_finished() and page.is_chosen() == ["Advertiser"]
    await page.press(WORDS["send"])
    assert api.sent == [_body("advertiser")]


@pytest.mark.parametrize("written", ["many", "0", "169", "1.5", "²"])
async def test_hours_that_are_no_number_are_asked_again_and_the_rest_stays(written, run, api):
    page = await run("advertiser")
    await page.write("advertiser")
    await page.write("about", hours_per_week=written)

    assert page.said == [f"{WORDS['hours_per_week']}: {WORDS['hours_per_week_hint'].lower()}"]
    assert page.buttons()[WORDS["send"]].disabled and page.embed.footer.text == "Still missing: Hours a Week"
    await page.press(WORDS["about_part"])
    assert [box.component.default for box in page.form.children if hasattr(box.component, "default")] == ["Thráll", "Mal'Ganis", ABOUT["experience_description"], None]
    await page.write("about")
    await page.press(WORDS["send"])
    assert api.sent == [_body("advertiser")]


# ----------------------------------------------------------------------------------------------- the states


@KINDS
@pytest.mark.parametrize("state, title, text", [
    (WAITS, "waiting", say("waiting_text", day=SENT_ON)), (HAS_ROLE, "has_role", WORDS["has_role_text"]),
], ids=["waits", "has the role"])
async def test_one_that_cannot_be_sent_says_why_and_the_other_can_be_asked_for(state, title, text, kind, run, api):
    api.states[kind] = state
    page, other = await run(kind), OTHER[kind]

    assert list(page.shown()) == [say(title, kind=kind)]
    (said,) = page.shown().values()
    assert said.startswith(text) and said.endswith(say("other", kind=other))
    assert (f"https://app.test/{kind}" in said) is (state is HAS_ROLE)
    assert list(page.buttons()) == ["Booster", "Advertiser", "Both", say("other_button", kind=other)]
    await page.press(say("other_button", kind=other))

    assert page.is_chosen() == [WORDS[other]] and WORDS["send"] in page.buttons()


@KINDS
@pytest.mark.parametrize("state, title", [(WAITS, "waiting"), (HAS_ROLE, "has_role")], ids=["waits", "has the role"])
async def test_both_with_one_that_cannot_be_sent_sends_the_other_only_if_they_say_so(state, title, kind, run, api, staff):
    api.states[kind] = state
    page, other = await run(), OTHER[kind]
    await page.press("Both")

    assert list(page.shown()) == [say(title, kind=kind)] and WORDS["send_both"] not in page.buttons()
    assert page.shown()[say(title, kind=kind)].endswith(say("only", kind=other))
    await page.press(say("only_button", kind=other))

    assert page.is_chosen() == [WORDS[other]] and api.sent == []
    await page.write("about")
    await page.write(other)
    await page.press(WORDS["send"])
    assert api.sent == [_body(other)] and [len(channel.sent) for channel in staff.values()] == [int(one == other) for one in BOTH]


@KINDS
async def test_one_that_was_refused_says_when_and_can_be_sent_again(kind, run, api):
    api.states[kind] = REFUSED
    page = await run(kind)

    assert page.shown()[say("refused", kind=kind)] == say("refused_text", day=ANSWERED_ON)
    await page.press("Both")
    assert say("refused", kind=kind) in page.shown() and WORDS["send_both"] in page.buttons()


async def test_with_nothing_left_to_ask_for_it_offers_nothing(run, api):
    api.states = {"booster": HAS_ROLE, "advertiser": WAITS}
    page = await run()
    for choice, titles in (("Booster", ["has_role"]), ("Advertiser", ["waiting"]), ("Both", ["has_role", "waiting"])):
        await page.press(choice)
        kinds = BOTH if choice == "Both" else (choice.lower(),)
        assert list(page.shown()) == [say(title, kind=kind) for title, kind in zip(titles, kinds, strict=True)]
        assert list(page.buttons()) == ["Booster", "Advertiser", "Both"]


async def test_who_is_not_in_the_server_joins_it_first(run, api, fake_guild, customer_member, monkeypatch):
    monkeypatch.setattr(Config, "DISCORD_INVITE_URL", "https://discord.gg/test")
    del fake_guild.members[222]
    page = await run()

    assert page.shown() == {WORDS["outside"]: f"{WORDS['outside_text']}\n[Join Discord](https://discord.gg/test)"}
    assert list(page.buttons()) == ["Booster", "Advertiser", "Both", "I Have Joined It"]
    await page.press("I Have Joined It")
    assert page.said == ["Discord does not have you in it yet. It can take a minute."]
    fake_guild.add_member(customer_member)
    await page.press("I Have Joined It")
    assert WORDS["send"] in page.buttons()


async def test_an_outage_of_discord_leaves_nobody_out(run, fake_guild):
    fake_guild.unavailable = True
    del fake_guild.members[222]

    assert WORDS["send"] in (await run()).buttons()


async def test_if_the_api_does_not_answer_there_is_no_form(run, api):
    api.fails = True
    page = await run()

    assert page.said == ["We couldn't load your applications. The server does not answer. Try again, or use the website."] and page.view is None


# ----------------------------------------------------------------------------------------------- what the API refuses


@pytest.mark.parametrize("answer, said", [
    ((422, {"detail": [{"type": "value_error", "loc": ["body", "booster", "raiderio_url"], "msg": "Value error, URL domain must be one of: raider.io"}]}),
     "URL domain must be one of: raider.io"),
    ((500, {}), WORDS["failed"]),
], ids=["a wrong answer", "it fails"])
async def test_a_refusal_says_why_and_everything_can_be_sent_again(answer, said, run, api, staff):
    page = await run()
    await page.press("Both")
    for part in ("about", *BOTH):
        await page.write(part)
    api.answer = answer
    await page.press(WORDS["send_both"])

    assert page.said == [said] and [channel.sent for channel in staff.values()] == [[], []]
    api.answer = None
    await page.press(WORDS["send_both"])
    assert api.sent == [_body(*BOTH)] * 2 and page.embed.title == WORDS["sent_both"]


async def test_one_that_was_sent_from_the_web_meanwhile_is_said(run, api):
    page = await run()
    await page.press("Both")
    for part in ("about", *BOTH):
        await page.write(part)
    api.states["booster"] = WAITS
    reason = "Your booster application waits for an answer already. Nothing was sent: you can still apply only as an advertiser"
    api.answer = (400, {"detail": reason})
    await page.press(WORDS["send_both"])

    assert page.said == [reason] and list(page.shown()) == [say("waiting", kind="booster")]
    api.answer = None
    await page.press(say("only_button", kind="advertiser"))
    await page.press(WORDS["send"])
    assert api.sent[-1] == _body("advertiser")


async def test_a_second_press_sends_nothing(run, api):
    """Two presses can come before the message changes."""
    page = await run("advertiser")
    await page.write("about")
    await page.write("advertiser")
    send = page.buttons()[WORDS["send"]]

    await send.callback(page.event())
    await send.callback(page.event())

    assert len(api.sent) == 1 and page.said == [] and page.embed.title == WORDS["sent"]


# ----------------------------------------------------------------------------------------------- what Discord takes


@pytest.mark.parametrize("states", [
    {}, {"booster": REFUSED, "advertiser": REFUSED}, {"booster": WAITS}, {"booster": HAS_ROLE, "advertiser": HAS_ROLE},
], ids=["open", "refused", "one waits", "both roles"])
async def test_discord_takes_every_message_and_every_form(states, run, api):
    api.states |= states
    api.config["advertiser_rates"] = [{**RATES[0], "name": "A long name for a tier"}] * 8
    page = await run()
    for choice in ("Booster", "Advertiser", "Both"):
        await page.press(choice)
        for part in (part for part in ("about", *BOTH) if WORDS[f"{part}_part"] in page.buttons()):
            long = {"character_name": "Ñ" * 50, "character_realm": "Ñ" * 50, "experience_description": "x" * 1000} if part == "about" else {}
            await page.write(part, **long)
            await page.press(WORDS[f"{part}_part"])
            form = page.form.to_dict()
            assert len(form["title"]) <= 45 and 1 <= len(form["components"]) <= 5
            for box in form["components"]:
                assert len(box["label"]) <= 45 and len(box.get("description") or "") <= 100, box
        assert len(page.embed) <= 6000 and len(page.embed.fields) <= 25
        assert all(0 < len(field.name) <= 256 and 0 < len(field.value) <= 1024 for field in page.embed.fields)
        rows = page.view.to_components()
        assert len(rows) <= 5 and all(len(row["components"]) <= 5 for row in rows)
        assert all(len(button["label"]) <= 80 for row in rows for button in row["components"])
