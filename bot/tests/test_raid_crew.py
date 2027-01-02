"""The boosters of a run in Discord: the buttons of its message, and its private channel with one pinned message.

Covers:
- Sign up: what is read before, the class, the form, and why somebody cannot. The rules are of the API, and the bot shows its reason
- My raid: how somebody is in the run, with a button to write their character or edit it, to withdraw or to say that they cannot come, which
  asks first
- Each one reads what they get, and nothing says that the leader gets another amount
- Manage: the table, and every answer of the leader and of the admins, with more people than a menu takes
- The channel: who gets in and who goes out, whoever is not in the server, one pinned message with 40 people, and its end
- A bot that restarts, an API that fails in the middle and a server that does not let it: nothing is done twice nor forgotten
"""
import inspect
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest

import looks
import run_buttons
from cogs.raids import RaidsCog
from raid_embed import channel_embed, run_view
from run_buttons import RunButton
from tests.fakes import FakeChannel, FakeMember, embed_fields, fill, forbidden, iso_in
from tests.test_raid_runs import CANCELLED, RAIDS, START, api, channel, cog, run  # noqa: F401  fixtures
from validation import as_text

CLASSES = [
    {"key": "mage", "name": "Mage", "armor": "cloth", "specs": [
        {"key": "arcane", "name": "Arcane", "role": "rdps"}, {"key": "fire", "name": "Fire", "role": "rdps"},
    ]},
    {"key": "paladin", "name": "Paladin", "armor": "plate", "specs": [
        {"key": "holy", "name": "Holy", "role": "healer"}, {"key": "protection", "name": "Protection", "role": "tank"},
    ]},
]
ROLES = [
    {"role": "tank", "filled": 1, "needed": 2}, {"role": "healer", "filled": 3, "needed": 4}, {"role": "mdps", "filled": 0, "needed": 6},
    {"role": "rdps", "filled": 0, "needed": 8},
]
ME = {
    "character_name": "Mago", "character_realm": "Draenor", "character_class": "mage", "spec": "fire", "killed_bosses": False, "note": "",
    "status": "applied", "faction": "horde",
}
NO_CHARACTER = {"character_name": None, "character_realm": None, "faction": None}  # a leader that an admin named
EVIL, SEEN = "[Ana](https://evil.test)", r"[Ana]\(https://evil.test)"


def member(name="Ana", ident="b-1", **more) -> dict:
    return {
        "booster_id": ident, "name": name, "character_name": "Cruzada", "character_realm": "Draenor", "character_class": "paladin",
        "spec": "protection", "role": "tank", "armor": "plate", "is_leader": False, "faction": "horde", **more,
    }


def row(name="Ana", ident="b-1", status="accepted", **more) -> dict:
    return {**member(name, ident), "status": status, "killed_bosses": False, "note": "", "problem": None, "warnings": [], "other_faction": None, **more}


def crew(**more) -> dict:
    """As GET /bot/raids/12/crew gives it to a booster (backend/tests/test_raid_boosters.py)."""
    page = {name: value for name, value in run().items() if name not in ("is_listed", "is_over", "message_id", "channel")}
    return {
        "run": page, "leader": "Ana", "leader_extra_bp": None, "spots_taken": 4, "roles": ROLES, "armor_filled": 3,
        "pay": {"sold": 2, "seats": 8, "share": 154_375, "leader": None}, "me": None, "is_leader": False, "waiting": None,
        "my_character": None, "cannot_sign_up": None, "can_manage": False, "can_choose_leader": False, "crew": None, "customers": None,
        "table": None, **more,
    }


def leads(**more) -> dict:
    """The same for who leads it, who reads what they get too."""
    return crew(**{
        "leader_extra_bp": 500, "pay": {"sold": 2, "seats": 8, "share": 154_375, "leader": 316_875}, "is_leader": True, "can_manage": True,
        "waiting": 0, "me": {**ME, "status": "accepted"}, **more,
    })


@pytest.fixture
def asked(fake_bot, fake_api, cog):  # noqa: F811
    """The answers of the API: `page` is the run as whoever presses reads it."""
    state = SimpleNamespace(page=crew())
    fake_api.responses |= {name: lambda *_, **__: state.page for name in (
        "get_run_crew", "sign_up_for_run", "withdraw_from_run", "accept_booster", "decline_booster", "change_run_spec", "choose_run_leader",
    )}
    fake_api.responses["get_classes"] = CLASSES
    fake_api.responses["get_seat"] = lambda *_: {"run": state.page["run"], "cannot_buy": None, "seat": None}  # test_seats.py has the customers
    return state


@pytest.fixture
def event(fake_bot):
    """Somebody presses a button or chooses in a menu."""
    def make(*values, user_id=111):
        return SimpleNamespace(
            user=FakeMember(user_id, "Ana"), client=fake_bot, data={"values": list(values)}, response=AsyncMock(), followup=AsyncMock(),
            edit_original_response=AsyncMock(), message=None, guild=None,
        )
    return make


@pytest.fixture
def press(event):
    async def do(what: str, number=12, user_id=111):
        """A button of the message of a run, as Discord gives it back after a restart: only its custom_id is there."""
        custom_id = f"raid:{what}:{number}"
        match = RunButton.__discord_ui_compiled_template__.fullmatch(custom_id)
        made = event(user_id=user_id)
        await (await RunButton.from_custom_id(made, None, match)).callback(made)
        made.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
        return made
    return do


def said(event) -> tuple[str | None, dict]:
    """The last thing that somebody reads, which nobody else does."""
    call = event.followup.send.call_args
    assert call.kwargs["ephemeral"] is True
    return (call.args[0] if call.args else call.kwargs.get("content")), call.kwargs


def button(view, label: str):
    return next(one for one in view.children if getattr(one, "label", None) == label)


def menu(view):
    found = next(one for one in view.children if isinstance(one, (discord.ui.Select, discord.ui.UserSelect)))
    for option in getattr(found, "options", []):  # Discord refuses the whole message for one that is empty or too long
        assert 1 <= len(option.value) <= 100 and 1 <= len(option.label) <= 100 and len(option.description or "") <= 100, option
    return found


# ---------------------------------------------------------------------------------------- the buttons


async def test_the_message_of_a_run_has_its_buttons():
    shown = [getattr(one, "item", one) for one in run_view(run()).children]

    assert [one.label for one in shown] == ["Buy a seat", "Sign up", "My raid", "Manage", "See the run"]
    assert [one.custom_id for one in shown[1:4]] == ["raid:signup:12", "raid:mine:12", "raid:manage:12"]
    assert len({one.row for one in shown}) == 1  # Discord takes five in a line
    over = [getattr(one, "item", one).label for one in run_view(run(**CANCELLED)).children]
    assert over == ["See the run"]


def test_the_buttons_work_after_a_restart():
    """The bot knows them by their custom_id, which has the number of the run."""
    import main

    assert "add_dynamic_items(RunButton)" in inspect.getsource(main.WoWBoostBot.load_components)


# ----------------------------------------------------------------------------------------- signing up


async def test_what_is_read_before_signing_up(press, asked):
    _, sent = said(await press("signup"))

    fields = embed_fields(sent["embed"])
    assert sent["embed"].title == "Sign up for RUN-12 · The Venomous Abyss Heroic"
    assert fields["When"].startswith(f"<t:{START}:F>") and fields["Lasts"] == "~3h"
    assert fields["Your Payout"] == "About **154,375g** at least. 2 of 8 seats are sold, and the others count at the cheapest price."
    assert fields["Leader"] == "Ana"
    assert fields["Boosters"] == "4 of 20 · Tank 1 of 2 · Healer 3 of 4 · Melee DPS 0 of 6 · Ranged DPS 0 of 8"
    assert fields["Armor"] == "3 of 20 wear plate"
    assert [option.label for option in menu(sent["view"]).options] == ["Mage", "Paladin"]


async def test_a_booster_signs_up(press, asked, event, fake_api):
    asked.page = crew(my_character={"name": "Mago", "realm": "Draenor", "faction": "horde"})
    _, sent = said(await press("signup"))
    chosen = event("mage")
    await menu(sent["view"]).callback(chosen)

    form = chosen.response.send_modal.call_args.args[0]
    assert form.title == "RUN-12 as Mage" and (form.character.default, form.realm.default) == ("Mago", "Draenor")
    assert [option.value for option in form.spec.component.options] == ["arcane", "fire"]
    fill(form, character="Mago", realm="Draenor", spec="fire", killed="yes", note="Arcane too")
    asked.page = crew(me={**ME, "note": "Arcane too"})
    sends = event()
    await form.on_submit(sends)

    assert fake_api.called("sign_up_for_run") == [((12, 111, {
        "character_name": "Mago", "character_realm": "Draenor", "character_class": "mage", "spec": "fire", "killed_bosses": True, "note": "Arcane too",
        "faction": "horde",
    }), {})]
    assert said(sends)[0] == "You signed up for **RUN-12** as Fire Mage. You will read here and on the website if you get a spot."


async def test_who_signed_up_corrects_what_they_wrote(press, asked, event):
    asked.page = crew(me={**ME, "killed_bosses": True, "note": "Arcane too"}, my_character={"name": "Other", "realm": "Other"})
    _, sent = said(await press("signup"))
    # Discord says nothing when somebody chooses what is chosen already, and then they could not correct the rest
    assert [option.default for option in menu(sent["view"]).options] == [False, False]
    assert menu(sent["view"]).placeholder == "Now Mage. Choose it again, or another class..."
    chosen = event("mage")
    await menu(sent["view"]).callback(chosen)

    form = chosen.response.send_modal.call_args.args[0]
    assert (form.character.default, form.note.default) == ("Mago", "Arcane too")
    assert [option.value for part in (form.spec, form.killed) for option in part.component.options if option.default] == ["fire", "yes"]
    fill(form, character="Mago", realm="Draenor", spec="fire", killed="no", note="")
    sends = event()
    await form.on_submit(sends)
    assert said(sends)[0].startswith("You signed up for **RUN-12** as Fire Mage")


@pytest.mark.parametrize("page, says", [
    (crew(cannot_sign_up="You have a seat in RUN-12, so you cannot be a booster of it too"), "You have a seat in RUN-12, so you cannot be a booster of it too"),
    ({"error": "Only a booster signs up for a run"}, "Only a booster signs up for a run"), (None, run_buttons.NO_ANSWER),
])
async def test_who_cannot_sign_up_reads_why(page, says, press, asked):
    asked.page = page

    assert said(await press("signup"))[0] == says


async def test_the_reason_of_the_api_is_read_after_the_form_too(press, asked, event):
    asked.page = crew(my_character={"name": "Mago", "realm": "Draenor", "faction": "horde"})
    _, sent = said(await press("signup"))
    chosen = event("mage")
    await menu(sent["view"]).callback(chosen)
    form = chosen.response.send_modal.call_args.args[0]
    fill(form, character="Mago", realm="Draenor", spec="fire", killed="no", note="")
    asked.page = {"error": "RUN-12 is cancelled, so nobody signs up for it"}
    sends = event()
    await form.on_submit(sends)

    assert said(sends)[0] == "RUN-12 is cancelled, so nobody signs up for it"


# -------------------------------------------------------------------------------------------- my raid


async def test_my_raid_of_somebody_who_is_not_in_it(press, asked):
    assert said(await press("mine"))[0] == "You are not in **RUN-12**. To boost in it, press **Sign up**."


KEPT_OUT = "You said that a seat of RUN-12 was paid, so somebody else boosts in it"


async def test_who_said_that_a_seat_was_paid_reads_that_somebody_else_boosts_in_it(press, asked):
    """Neither the button, nor that their leader can still take them."""
    asked.page = crew(cannot_sign_up=KEPT_OUT, kept_out=KEPT_OUT)
    assert said(await press("signup"))[0] == KEPT_OUT
    assert said(await press("mine"))[0] == f"You are not in **RUN-12**. {KEPT_OUT}."

    for status, run_status in (("declined", "scheduled"), ("withdrawn", "scheduled"), ("left", "in_progress"), ("absent", "in_progress")):
        asked.page = crew(me={**ME, "status": status}, cannot_sign_up=KEPT_OUT, kept_out=KEPT_OUT)
        asked.page["run"] |= {"status": run_status}
        _, sent = said(await press("mine"))
        assert sent["embed"].description == f"You are not in it. {KEPT_OUT}."
        assert "view" not in sent or not [one for one in sent["view"].children if getattr(one, "label", None) in ("Edit", "Sign up")]


@pytest.mark.parametrize("me, says, buttons", [
    (ME, "You wait for an answer.", ["Edit", "Withdraw"]),
    ({**ME, "status": "accepted"}, "You have a spot.", ["I can't come"]),
    ({**ME, "status": "declined"}, "You were not chosen. You can still be accepted.", []),
    ({**ME, "status": "withdrawn"}, "You withdrew. Press **Sign up** if you can come after all.", []),
])
async def test_my_raid(me, says, buttons, press, asked):
    asked.page = crew(me=me, cannot_sign_up=None if me["status"] in ("applied", "withdrawn") else "No")
    _, sent = said(await press("mine"))

    assert sent["embed"].description == says and embed_fields(sent["embed"])["You Play"] == "Fire Mage · Mago-Draenor"
    assert [one.label for one in sent["view"].children] == buttons if buttons else "view" not in sent


@pytest.mark.parametrize("status, leads, says", [
    ("accepted", False, "This run is cancelled, so nobody is paid for it."), ("accepted", True, "This run is cancelled, so nobody is paid for it."),
    ("declined", False, "This run is cancelled, and your sign-up is over."), ("withdrawn", False, "This run is cancelled, and your sign-up is over."),
])
async def test_my_raid_in_a_run_that_is_cancelled(status, leads, says, press, asked):
    """Their spot, or that they can still be accepted, is of a run that comes."""
    page = crew(me={**ME, "status": status}, is_leader=leads, waiting=0 if leads else None, cannot_sign_up="RUN-12 is cancelled")
    page["run"] |= {"status": "cancelled", "sales": "closed"}
    asked.page = page

    _, sent = said(await press("mine"))

    assert sent["embed"].description == says and "view" not in sent and "Your Payout" not in embed_fields(sent["embed"])


async def test_a_leader_who_was_named_and_is_out_can_sign_up(press, asked):
    """They never signed up, so nobody said no to them."""
    asked.page = crew(me={**ME, "status": "declined"})
    _, sent = said(await press("mine"))

    assert sent["embed"].description == "You are out of it. Press **Sign up** to boost in it."


async def test_a_leader_who_was_named_and_stays_writes_their_character(press, asked, event):
    asked.page = crew(me={**ME, "status": "accepted", **NO_CHARACTER}, leader="Bea")
    _, sent = said(await press("mine"))
    assert [one.label for one in sent["view"].children] == ["Add your character", "I can't come"]
    click, chosen, sends = event(), event("mage"), event()
    await button(sent["view"], "Add your character").callback(click)
    asks = click.response.edit_message.call_args.kwargs["view"]
    await next(one for one in asks.children if one.placeholder == "Your faction").callback(event("horde"))
    await menu(asks).callback(chosen)
    form = chosen.response.send_modal.call_args.args[0]
    fill(form, character="Mago", realm="Draenor", spec="fire", killed="no", note="")
    await form.on_submit(sends)

    assert said(sends)[0] == "You are in **RUN-12** as Fire Mage."


async def test_the_leader_writes_their_character_and_no_note(press, asked, event, fake_api):
    """An admin named them. A note is for the leader, so nobody asks them for one, and the one of when somebody else led it stays."""
    before = {**ME, "status": "accepted", "note": "Arcane too"}
    asked.page = leads(me={**before, **NO_CHARACTER}, waiting=2)
    _, sent = said(await press("mine"))

    assert sent["embed"].description == "You lead it. 2 boosters wait for your answer: press **Manage**."
    assert embed_fields(sent["embed"])["You Play"] == "Fire Mage\nWrite your character, so that the others know whom to look for."
    assert [one.label for one in sent["view"].children] == ["Add your character", "I can't come"]
    click, chosen, sends = event(), event("mage"), event()
    await button(sent["view"], "Add your character").callback(click)
    asks = click.response.edit_message.call_args.kwargs["view"]
    await next(one for one in asks.children if one.placeholder == "Your faction").callback(event("horde"))
    await menu(asks).callback(chosen)
    form = chosen.response.send_modal.call_args.args[0]
    assert form.note is None and form.children == [form.spec, form.character, form.realm, form.killed]
    fill(form, character="Mago", realm="Draenor", spec="fire", killed="no")
    asked.page = leads(me=before)
    await form.on_submit(sends)

    assert fake_api.called("sign_up_for_run")[0][0][2]["note"] == "Arcane too"
    assert said(sends)[0] == "You lead **RUN-12** as Fire Mage."
    _, sent = said(await press("mine"))
    assert embed_fields(sent["embed"])["You Play"] == "Fire Mage · Mago-Draenor"
    assert [one.label for one in sent["view"].children] == ["Edit", "I can't come"]


async def test_nobody_writes_a_character_once_the_run_is_over(press, asked):
    asked.page = leads(me={**ME, "status": "finished", **NO_CHARACTER}, cannot_sign_up="RUN-12 is over")
    asked.page["run"] |= {"status": "completed", "sales": "closed"}
    _, sent = said(await press("mine"))

    assert embed_fields(sent["embed"])["You Play"] == "Fire Mage · no character yet" and "view" not in sent


@pytest.mark.parametrize("status, final, gold, says", [
    ("scheduled", False, 154_375, "About **{}g** at least. 2 of 8 seats are sold, and the others count at the cheapest price."),
    ("scheduled", False, 0, "Nothing yet: no seat is sold, and the sales are closed."),
    ("in_progress", False, 154_375, "About **{}g**. An admin says it when they close the run."),
    ("completed", False, 154_375, "About **{}g**. The run is being closed now, and it is final after that."),
    ("completed", True, 154_375, "**{}g**. An admin sends it to you, and you confirm it."),
    ("completed", True, 0, "Nothing: everything went back to its customers."),
])
async def test_each_one_reads_what_they_get(status, final, gold, says, press, asked):
    """Before they sign up and in My raid, from the first day to the payment."""
    pay = {"sold": 2, "seats": 8, "share": gold, "is_final": final}
    me = {**ME, "status": "finished" if status == "completed" else "accepted"}
    for page, earns in ((crew(me=me, pay={**pay, "leader": None}), gold), (leads(me=me, pay={**pay, "leader": gold * 2}), gold * 2)):
        page["run"] |= {"status": status}
        asked.page = page
        shown = [said(await press(what))[1]["embed"] for what in ("signup", "mine")]
        for embed in shown:
            assert embed_fields(embed)["Your Payout"] == says.format(f"{earns:,}")
            assert not [word for word in ("extra", "organizing", "for the leader", "who gets", "%") if word in str(embed.to_dict())]


@pytest.mark.parametrize("from_the_reminder", [True, False])
async def test_who_cannot_come_is_asked_first(from_the_reminder, press, asked, event, fake_api):
    asked.page = crew(me={**ME, "status": "accepted"})
    if from_the_reminder:  # its button is under the private message
        _, sent = said(await press("leave"))
        asks, view = sent["content"], sent["view"]
    else:
        _, sent = said(await press("mine"))
        click = event()
        await button(sent["view"], "I can't come").callback(click)
        shown = click.response.edit_message.call_args.kwargs
        asks, view = shown["content"], shown["view"]
    assert asks == "Your spot in **RUN-12** goes to somebody else, and its leader is told. Is it right?"
    assert fake_api.called("withdraw_from_run") == []

    asked.page = crew(me={**ME, "status": "withdrawn"})
    sure = event()
    await button(view, "Yes, I can't come").callback(sure)

    assert fake_api.called("withdraw_from_run") == [((12, 111), {})]
    assert sure.edit_original_response.call_args.kwargs["content"] == "You are not in **RUN-12** any more. Its leader knows it."


async def test_who_cannot_come_to_a_run_without_a_leader(press, asked, event):
    asked.page = crew(me={**ME, "status": "accepted"}, leader=None)
    _, sent = said(await press("leave"))
    assert sent["content"] == "Your spot in **RUN-12** goes to somebody else, and the admins are told. Is it right?"
    sure = event()
    await button(sent["view"], "Yes, I can't come").callback(sure)

    assert sure.edit_original_response.call_args.kwargs["content"] == "You are not in **RUN-12** any more. The admins know it."


async def test_the_button_of_an_old_reminder(press, asked):
    asked.page = crew(me={**ME, "status": "declined"})

    assert said(await press("leave"))[0] == "You are not in **RUN-12**."


# --------------------------------------------------------------------------------------------- manage


TABLE = [
    row("Bea", "b-2", "applied", character_class="mage", spec="fire", role="rdps", armor="cloth", killed_bosses=True, note=EVIL,
        warnings=["Wears cloth, in a run of plate"]),
    row("Ana", "b-1", is_leader=True), row("Cruz", "b-3", problem="Their account is suspended"), row("Dana", "b-4", "declined"),
]


SEAT = {"order_number": "WOW-0001", "customer": "Eva", "seat": "VIP", "item": None, "is_reserved": True, "to_give_back": 0}


@pytest.fixture
def manage(press, asked):
    async def open_it(**more):
        asked.page = crew(**{"can_manage": True, "waiting": 1, "table": TABLE, "crew": [], "customers": [], **more})
        return said(await press("manage"))[1]
    return open_it


async def test_only_the_leader_and_the_admins_manage(press, asked):
    assert said(await press("manage"))[0] == "Only the leader of **RUN-12** or an admin can do this."


async def test_the_table_of_a_run(manage):
    sent = await manage(customers=[{
        "character_name": "Thrall", "character_realm": "Draenor", "character_class": "shaman", "armor": "mail", "seat": "VIP", "item": "Voidheart",
    }])

    fields = embed_fields(sent["embed"])
    assert fields["Boosters"].startswith("4 of 20 · Tank 1 of 2") and fields["Armor"] == "3 of 20 wear plate"
    assert fields["Waiting (1)"] == "Bea · Fire Mage · Wears cloth, in a run of plate · has killed bosses this week"
    assert fields["Cannot Play"] == "Cruz: Their account is suspended"
    assert fields["Customers"] == "Thrall-Draenor · Shaman · VIP · Voidheart"
    assert [(option.label, option.value) for option in menu(sent["view"]).options] == [
        ("Bea · Fire Mage", "b-2"), ("Ana · Protection Paladin", "b-1"), ("Cruz · Protection Paladin", "b-3"), ("Dana · Protection Paladin", "b-4"),
    ]
    assert [option.description for option in menu(sent["view"]).options] == ["Waiting", "Leads the run", "In the Run", "Not Chosen"]
    assert not [one for one in sent["view"].children if getattr(one, "label", "") == "Another leader"]


async def test_a_run_with_nobody_in_it_gets_a_leader(manage):
    """An admin opens it for that, and there is nobody to choose in a menu."""
    sent = await manage(table=[], leader=None, waiting=0, can_choose_leader=True)

    assert [one.label for one in sent["view"].children] == ["Another leader"]
    assert sent["embed"].description == "Nobody has signed up yet."


async def _choose(manage, event, ident: str, **more):
    sent = await manage(**more)
    chosen = event(ident)
    await menu(sent["view"]).callback(chosen)
    return chosen.response.edit_message.call_args.kwargs


@pytest.mark.parametrize("ident, admin, buttons", [
    ("b-2", False, ["Accept", "Accept instead of...", "Decline", "Back"]), ("b-1", False, ["Another specialization", "Back"]),
    ("b-3", False, ["Take out", "Another specialization", "Back"]), ("b-4", False, ["Accept", "Accept instead of...", "Back"]),
    ("b-2", True, ["Accept", "Accept instead of...", "Decline", "Make them the leader", "Back"]), ("b-1", True, ["Another specialization", "Back"]),
])
async def test_what_can_be_done_with_each_one(ident, admin, buttons, manage, event):
    shown = await _choose(manage, event, ident, can_choose_leader=admin)

    assert [one.label for one in shown["view"].children] == buttons


async def test_who_is_not_put_in_the_run_has_no_button_for_it(manage, event):
    """They said that a seat of it was paid, or wrote what it pays: the reason is where the button would be."""
    why = "Dana said that a seat of RUN-12 was paid, so somebody else boosts in it"
    for ident, status, buttons in (("b-4", "declined", ["Back"]), ("b-2", "applied", ["Decline", "Back"])):
        table = [{**one, "kept_out": why, "status": status} if one["booster_id"] == ident else one for one in TABLE]
        shown = await _choose(manage, event, ident, can_choose_leader=True, table=table)

        assert [one.label for one in shown["view"].children] == buttons
        assert why in embed_fields(shown["embed"])["Look at This"].split("\n")


@pytest.mark.parametrize("run_status, status, buttons", [
    ("scheduled", "accepted", ["Take out", "Another specialization", "Back"]), ("reported", "finished", ["Back"]),
])
async def test_who_has_a_place_and_cannot_lead_it_keeps_the_other_buttons(run_status, status, buttons, manage, event):
    why = "Cruz said that a seat of RUN-12 was paid, so somebody else boosts in it"
    for cannot_lead, more in ((why, []), (None, ["Make them the leader"])):
        table = [{**one, "cannot_lead": cannot_lead, "problem": None, "status": status} if one["booster_id"] == "b-3" else one for one in TABLE]
        shown = await _choose(manage, event, "b-3", can_choose_leader=True, table=table, run={**crew()["run"], "status": run_status})

        assert [one.label for one in shown["view"].children] == [*buttons[:-1], *more, "Back"]
        assert embed_fields(shown["embed"]).get("Look at This") == cannot_lead


async def test_another_leader_says_who_it_cannot_be(manage, event):
    """It is asked before the menu, which has everybody of the server. Of a run without seats there is nothing to say."""
    asks = "Who leads it from now on? It can be somebody who is not in it."
    for seats, says in (([], asks), ([SEAT], f"{asks} Not whoever said that one of its seats was paid.")):
        sent = await manage(can_choose_leader=True, seats=seats)
        click = event()
        await button(sent["view"], "Another leader").callback(click)
        assert click.response.edit_message.call_args.kwargs["content"] == says


async def test_somebody_of_the_table(manage, event):
    shown = await _choose(manage, event, "b-2")

    fields = embed_fields(shown["embed"])
    assert shown["embed"].title == "Bea in RUN-12" and fields["Plays"] == "Fire Mage · Ranged DPS · cloth · Cruzada-Draenor"
    assert fields["Look at This"] == "Wears cloth, in a run of plate\nHas killed bosses of it this week" and fields["Note"] == SEEN


@pytest.mark.parametrize("ident, label, called, given", [
    ("b-2", "Accept", "accept_booster", (12, "b-2", 111, None)), ("b-2", "Decline", "decline_booster", (12, "b-2", 111)),
    ("b-3", "Take out", "decline_booster", (12, "b-3", 111)),
])
async def test_an_answer_goes_to_the_api_and_the_table_is_shown_again(ident, label, called, given, manage, event, fake_api):
    shown = await _choose(manage, event, ident)
    click = event()
    await button(shown["view"], label).callback(click)

    assert fake_api.called(called) == [(given, {})]
    click.response.defer.assert_awaited_once_with()
    assert "Waiting (1)" in embed_fields(click.edit_original_response.call_args.kwargs["embed"])


async def test_what_the_api_refuses_is_read_and_the_person_stays(manage, event, asked, fake_api):
    shown = await _choose(manage, event, "b-2")
    asked.page = {"error": "RUN-12 has its 20 boosters. Take somebody out first, or swap them in one step"}
    click = event()
    await button(shown["view"], "Accept").callback(click)

    assert said(click)[0] == asked.page["error"]
    click.edit_original_response.assert_not_awaited()


async def test_a_swap(manage, event, fake_api):
    shown = await _choose(manage, event, "b-2")
    click = event()
    await button(shown["view"], "Accept instead of...").callback(click)
    who = menu(click.response.edit_message.call_args.kwargs["view"])
    assert [option.label for option in who.options] == ["Cruz · Protection Paladin"]  # not the leader
    chosen = event("b-3")
    await who.callback(chosen)

    assert fake_api.called("accept_booster") == [((12, "b-2", 111, "b-3"), {})]


async def test_another_specialization(manage, event, fake_api):
    shown = await _choose(manage, event, "b-3")
    click = event()
    await button(shown["view"], "Another specialization").callback(click)
    specs = menu(click.response.edit_message.call_args.kwargs["view"])
    assert [option.label for option in specs.options] == ["Holy · Healer"]
    chosen = event("holy")
    await specs.callback(chosen)

    assert fake_api.called("change_run_spec") == [((12, "b-3", 111, "holy"), {})]


@pytest.mark.parametrize("label, keep", [("Ana stays as a booster", True), ("Ana leaves the run", False)])
async def test_somebody_of_the_run_leads_it(label, keep, manage, event, fake_api):
    shown = await _choose(manage, event, "b-3", can_choose_leader=True)
    click = event()
    await button(shown["view"], "Make them the leader").callback(click)
    asks = click.response.edit_message.call_args.kwargs
    assert "If no spot is free, Ana leaves" in asks["content"]
    sure = event()
    await button(asks["view"], label).callback(sure)

    assert fake_api.called("choose_run_leader") == [((12, 111, {"user_id": "b-3", "keep": keep}), {})]


async def test_a_leader_from_outside_says_what_they_play(manage, event, fake_api):
    sent = await manage(can_choose_leader=True, leader=None)
    click = event()
    await button(sent["view"], "Another leader").callback(click)
    people = menu(click.response.edit_message.call_args.kwargs["view"])
    assert isinstance(people, discord.ui.UserSelect)
    chosen = event("333")
    await people.callback(chosen)
    classes = menu(chosen.response.edit_message.call_args.kwargs["view"])
    a_class = event("paladin")
    await classes.callback(a_class)
    spec = event("holy")
    await menu(a_class.response.edit_message.call_args.kwargs["view"]).callback(spec)

    # The run had no leader, so there is nothing more to ask
    assert fake_api.called("choose_run_leader") == [((12, 111, {"discord_id": "333", "character_class": "paladin", "spec": "holy", "keep": False}), {})]


async def test_a_run_with_more_people_than_a_menu_takes(manage, event):
    many = [row(f"Booster{n:02}", f"b-{n}", "applied") for n in range(60)]
    sent = await manage(table=many, waiting=60)
    assert len(menu(sent["view"]).options) == 25 and len(embed_fields(sent["embed"])["Waiting (60)"]) <= 1024
    assert "more in the menu" in embed_fields(sent["embed"])["Waiting (60)"]
    for _ in range(2):
        await button(sent["view"], "Next").callback(event())

    assert [option.value for option in menu(sent["view"]).options] == [f"b-{n}" for n in range(50, 60)]


# --------------------------------------------------------------------------------------- the channel


def in_channel(*people, outside=(), customers=(), **more) -> dict:
    """What GET /bot/raids says of the channel of a run."""
    return {
        "id": None, "pinned_id": None, "is_over": False, "made_at": iso_in(-3600), "roles": ROLES, "customers": list(customers),
        "crew": [{**member(name, f"b-{ident}", is_leader=not n), "discord_id": str(ident)} for n, (name, ident) in enumerate(people)],
        "inside": [str(ident) for _, ident in people], "outside": [str(ident) for ident in outside], **more,
    }


@pytest.fixture
def rooms(cog, channel, api, fake_guild, fake_api):  # noqa: F811
    """The runs with their channel, which the API remembers."""
    fake_guild.add_member(FakeMember(333, "Bea"))
    fake_guild.get_channel(RAIDS).category = SimpleNamespace(id=900)
    api.runs = [run(channel=in_channel(("Ana", 111), ("Bea", 333)))]
    api.kept_channels, api.no_channel = [], []

    def keep(number, channel_id, pinned_id):
        if "channel" in api.fails:
            return None
        api.kept_channels.append((number, channel_id, pinned_id))
        for one in api.runs:
            if one["number"] == number and one["channel"]:
                one["channel"] |= {"id": channel_id, "pinned_id": pinned_id}
        return {"success": True}

    fake_api.responses |= {"save_run_channel": keep, "run_has_no_channel": lambda number: api.no_channel.append(number) or {"success": True}}

    def of(number=12):
        return [one for one in fake_guild.text_channels if one.name == f"raid-{number}"]
    return of


async def _pass(cog) -> None:  # noqa: F811
    await cog.follow_runs_task.coro(cog)


def reads(room, ident: int) -> bool | None:
    return room.overwrites_for(discord.Object(ident)).read_messages


async def test_the_channel_opens_once_with_who_is_in(cog, rooms, api, fake_guild):  # noqa: F811
    for _ in range(3):
        await _pass(cog)

    room, = rooms()
    assert (reads(room, 111), reads(room, 333), reads(room, fake_guild.default_role.id), reads(room, 40)) == (True, True, False, True)
    assert room.category_id == 900  # next to the channel of the runs
    pinned, = room.sent
    assert pinned.pinned and pinned.edits == [] and api.kept_channels == [(12, str(room.id), str(pinned.id))]
    assert room.permissions == []  # everybody was let in when it opened


async def test_a_run_that_is_only_here_for_its_channel_has_no_message(cog, rooms, api, channel, monkeypatch):  # noqa: F811
    """Its hour came before it had one. Nobody looks for it in every pass."""
    read = []
    history = FakeChannel.history

    def looked(self, *args, **kwargs):
        read.append(self.id)
        return history(self, *args, **kwargs)

    monkeypatch.setattr(FakeChannel, "history", looked)
    api.runs[0] |= {"is_listed": False, "sales": "closed"}
    for _ in range(3):
        await _pass(cog)

    assert channel.sent == [] and RAIDS not in read and len(rooms()) == 1


async def test_nobody_needs_a_channel_yet(cog, rooms, api):  # noqa: F811
    api.runs[0]["channel"] = None

    await _pass(cog)

    assert rooms() == [] and api.kept_channels == []


async def test_who_comes_in_and_who_goes_out(cog, rooms, api, fake_guild):  # noqa: F811
    fake_guild.add_member(FakeMember(444, "Cruz"))
    await _pass(cog)
    room, = rooms()
    api.runs[0]["channel"] |= {key: value for key, value in in_channel(("Ana", 111), ("Cruz", 444), outside=(333,)).items() if key not in ("id", "pinned_id")}

    await _pass(cog)
    await _pass(cog)

    assert (reads(room, 111), reads(room, 333), reads(room, 444)) == (True, None, True)
    pinned, = room.sent
    assert len(pinned.edits) == 1 and "<@444>" in pinned.embed.description and "<@333>" not in pinned.embed.description
    assert len(room.permissions) == 2  # each one once


async def test_somebody_who_is_not_in_the_server_gets_in_when_they_join(cog, rooms, api, fake_guild, monkeypatch):  # noqa: F811
    api.runs[0]["channel"] = in_channel(("Ana", 111), ("Gone", 555))
    looked = []
    fetch = fake_guild.fetch_member

    async def fetch_member(ident):
        looked.append(ident)
        return await fetch(ident)

    monkeypatch.setattr(fake_guild, "fetch_member", fetch_member)
    for _ in range(3):
        await _pass(cog)
    room, = rooms()
    assert reads(room, 555) is None and looked == [555]  # Discord says who joins: nobody asks for them in every pass
    assert "\nGone · Protection Paladin" in room.sent[0].embed.description and "<@555>" not in room.sent[0].embed.description

    fake_guild.add_member(FakeMember(555, "Gone"))
    await _pass(cog)

    assert reads(room, 555) is True and "<@555>" in room.sent[0].embed.description


async def test_a_bot_that_restarts_goes_on_with_the_same_channel(fake_bot, cog, rooms, api):  # noqa: F811
    await _pass(cog)
    await _pass(RaidsCog(fake_bot))

    room, = rooms()
    assert len(room.sent) == 1


async def test_a_channel_that_could_not_be_saved_is_not_opened_twice(fake_bot, cog, rooms, api):  # noqa: F811
    api.fails = {"channel"}
    await _pass(cog)
    await _pass(cog)
    await _pass(RaidsCog(fake_bot))  # it restarts: only the server knows

    room, = rooms()
    assert len(room.sent) == 1
    api.fails = set()
    await _pass(cog)
    assert api.kept_channels == [(12, str(room.id), str(room.sent[0].id))] and rooms() == [room]


async def test_a_channel_of_another_copy_of_the_app_is_not_the_one_of_this_run(cog, rooms, api, fake_guild):  # noqa: F811
    """Its RUN-12 was another one."""
    old = fake_guild.add_channel(FakeChannel(808, "raid-12"))
    api.runs[0]["channel"]["made_at"] = iso_in(3600)

    await _pass(cog)

    assert len(rooms()) == 2 and old.sent == []


async def test_a_channel_that_somebody_deleted_is_opened_again(cog, rooms, api):  # noqa: F811
    await _pass(cog)
    await rooms()[0].delete()

    await _pass(cog)

    room, = rooms()
    assert len(room.sent) == 1 and api.kept_channels[-1] == (12, str(room.id), str(room.sent[0].id))


async def test_the_end_of_the_channel(cog, rooms, api):  # noqa: F811
    await _pass(cog)
    room, = rooms()
    api.runs[0] |= CANCELLED
    await _pass(cog)
    assert not room.deleted and "❌ Cancelled" in room.sent[0].embed.description  # who went reads it for a day more

    api.runs[0]["channel"]["is_over"] = True
    await _pass(cog)

    assert room.deleted and api.kept_channels[-1] == (12, None, None)


async def test_a_run_that_ended_without_its_channel_gets_none(cog, rooms, api):  # noqa: F811
    api.runs = [run(**CANCELLED, channel=in_channel(("Ana", 111), id="123456"))]

    await _pass(cog)

    assert rooms() == [] and api.kept_channels == [(12, None, None)]


@pytest.mark.parametrize("error", [forbidden(), discord.HTTPException(SimpleNamespace(status=400, reason="Full"), "Maximum number of channels")])
async def test_the_admins_hear_once_that_it_cannot_open(error, cog, rooms, api, fake_guild, monkeypatch):  # noqa: F811
    create, tries = fake_guild.create_text_channel, []

    async def refuse(**_):
        tries.append(1)
        raise error

    monkeypatch.setattr(fake_guild, "create_text_channel", refuse)
    for _ in range(3):
        await _pass(cog)
    assert (len(tries), api.no_channel) == (1, [12])  # it tries again later, and not in every pass

    monkeypatch.setattr(fake_guild, "create_text_channel", create)
    cog._refused_at[12] -= timedelta(minutes=11)
    await _pass(cog)
    assert len(rooms()) == 1 and api.no_channel == [12]


async def test_a_message_that_cannot_be_pinned_is_still_there(cog, rooms, api, monkeypatch):  # noqa: F811
    from tests.fakes import FakeMessage

    async def no(self, **_):
        raise forbidden()

    monkeypatch.setattr(FakeMessage, "pin", no)
    for _ in range(2):
        await _pass(cog)

    room, = rooms()
    assert len(room.sent) == 1 and api.kept_channels == [(12, str(room.id), str(room.sent[0].id))]


async def test_what_is_pinned(cog):  # noqa: F811
    customers = [{
        "character_name": "Thrall", "character_realm": "Draenor", "character_class": "shaman", "armor": "mail", "seat": EVIL, "item": "Voidheart",
    }]
    people = in_channel(("Ana", 111), customers=customers)
    people["crew"].append({**member("Bea", "b-2", character_class="mage", spec="fire", role="rdps", character_name=None, character_realm=None), "discord_id": "333"})

    embed = channel_embed(run(channel=people))

    assert embed.title == "RUN-12 · The Venomous Abyss Heroic"
    assert embed.description == "\n".join((
        "**Tank 1 of 2**", "👑 <@111> · Protection Paladin · Cruzada-Draenor", "**Healer 3 of 4**", "**Melee DPS 0 of 6**", "**Ranged DPS 0 of 8**",
        "<@333> · Fire Mage", "", "**Customers 1 of 8**", f"Thrall-Draenor · Shaman · {as_text(EVIL, 18)} · Voidheart",
    ))
    fields = embed_fields(embed)
    assert fields["When"].startswith(f"<t:{START}:F>") and fields["Who Gets What"] == looks.WHO_GETS_WHAT


async def test_40_people_with_the_longest_names_fit():
    """Discord takes 4,096 characters there, and 6,000 in all."""
    long = {"character_name": "É" * 50, "character_realm": "Ñ" * 50}
    boosters = [
        {**member("x" * 32, f"b-{n}", character_class="hunter", spec="beast_mastery", role="rdps", is_leader=not n, **long), "discord_id": "9" * 20}
        for n in range(20)
    ]
    customers = [{**long, "character_class": "demon_hunter", "armor": "leather", "seat": "V" * 100, "item": "I" * 100} for _ in range(20)]
    for crew_of, who_buys in ((boosters, customers), (boosters * 2, []), (boosters[:2], customers * 2)):
        for absent in (set(), {"9" * 20}):
            embed = channel_embed(run(channel=in_channel(crew=crew_of, customers=who_buys)), absent)
            assert len(embed.description) <= 4096 and len(embed) <= 6000
            assert embed.description.count("Beast Mastery Hunter") == len(crew_of)
            assert embed.description.count("Demon Hunter") == len(who_buys)


async def test_the_channel_says_nothing_of_gold():
    """A customer reads it too, and what each one pays is theirs."""
    everything = str(channel_embed(run(channel=in_channel(("Ana", 111)))).to_dict())

    assert "1,200,000" not in everything and "gold" not in everything.lower() and "Sale" not in everything
