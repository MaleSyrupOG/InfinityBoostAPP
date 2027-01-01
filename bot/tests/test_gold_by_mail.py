"""The lists of mails for the addon of the game and its codes, in Discord: the API makes and reads them, and the bot carries them.

Covers:
- /payout-export says who, how much and how many payouts it opens, and opens them only when the admin says yes. The list comes then
- What was open already is in the list without asking, and what is left out is said with who has it
- /hand-over has a button that gives the list of the order, or of all of them
- /gold-sent, for anybody, says what happened to each mail and what is left
- /admin arrived shows what each mail would do with the good ones chosen, and writes down only what the admin chooses
- A window does it once, and nothing is lost when the API does not answer
- What is long goes in a file, and nothing that somebody wrote is a link

The codes themselves are in backend/tests/test_addon_codes.py.
"""
from types import SimpleNamespace

import discord
import pytest

from cogs.admin import AdminCog
from cogs.payout_export import PayoutExportCog
from gold_by_mail import CopyButton
from hand_over import its_button
from tests.fakes import FakeMember, embed_fields

GOLD, SENT, ARRIVED = "[IBGold:1]", "[IBSent:1]", "[IBArrived:1]"
HOW = ["In the game, open a mailbox.", "The addon asks once.", "Then bring back the code. A mail can take an hour to arrive."]


def _list(*mails: dict, left_out=(), code: str = f"{GOLD}abcd") -> dict:
    return {"code": code if mails else None, "mails": list(mails), "total": sum(mail["gold"] for mail in mails), "left_out": list(left_out), "how": HOW}


MAIL = {"what": "WOW-0012", "to": "Goldvault-Draenor", "gold": 80_000, "subject": "PAY-7F3K9Q2M"}
OPEN = {
    "booster_id": "b-1", "discord_id": "111", "name": "[Ana](https://bad.test)", "to": "Ana-Draenor", "amount": 65_000,
    "orders": [{"order_number": f"WOW-{n:04}", "amount": 13_000} for n in range(1, 6)], "order_ids": ["o-1", "o-2"],
}
ALREADY = {"payment_id": "p-9", "name": "Boris", "to": "Boris-Draenor", "amount": 5_000, "orders": [{"order_number": "WOW-0009", "amount": 5_000}]}
LEFT = {"order_number": "WOW-0008", "reason": "Goldie opened their payout, so they send it", "boosters": ["Cid"]}


@pytest.fixture
def window(fake_bot, fake_api):
    """Somebody uses a command, or presses something. `said` is what they read, `view` what they can press then."""
    fake_bot.get_cog = lambda name: None

    def event(shown):
        async def defer(ephemeral=False, **_):
            shown.private.append(ephemeral)

        async def send(content=None, embed=None, view=None, files=(), ephemeral=False):
            shown.said.append(content or embed)
            shown.files += files
            shown.view = view or shown.view
            shown.private.append(ephemeral)

        async def edit(**changes):
            shown.closed += 1

        return SimpleNamespace(
            user=FakeMember(888, "Boss", role_ids=(40,)), response=SimpleNamespace(defer=defer, send_message=send),
            followup=SimpleNamespace(send=send), edit_original_response=edit)

    async def use(command, *args):
        shown = SimpleNamespace(said=[], files=[], view=None, private=[], closed=0)
        shown.event = event(shown)
        cog = {"PayoutExportCog": PayoutExportCog, "AdminCog": AdminCog}[command.callback.__qualname__.split(".")[0]](fake_bot)
        await command.callback(cog, shown.event, *args)
        return shown
    use.event = event
    return use


def _button(shown, label: str) -> discord.ui.Button:
    return next(one for one in shown.view.children if getattr(one, "label", None) == label)


async def _press(shown, label: str) -> None:
    await _button(shown, label).callback(shown.event)


# ------------------------------------------------------------------------------------------------- /payout-export


@pytest.fixture
def export(window, fake_api):
    async def use(to_open=(), open_already=(), left_out=()):
        fake_api.responses["payouts_to_send"] = {"to_open": list(to_open), "open_already": list(open_already), "left_out": list(left_out)}
        return await window(PayoutExportCog.payout_export, "wow-0001, WOW-0002")
    return use


async def test_it_says_what_it_opens_before_it_opens_it(export, fake_api):
    shown = await export([OPEN, {**OPEN, "booster_id": "b-2", "name": "Bea"}], [ALREADY], [LEFT])

    assert fake_api.called("payouts_to_send") == [((["WOW-0001", "WOW-0002"], "888"), {})]
    said, = shown.said
    assert said.description.startswith("This opens 2 payouts of 130,000g in all: their orders are yours to pay")
    fields = embed_fields(said)
    assert "65,000g to `Ana-Draenor` (WOW-0001, WOW-0002, WOW-0003...)" in fields["To Open"] and "](https" not in fields["To Open"]
    assert "**Boris**: 5,000g to `Boris-Draenor` (WOW-0009)" in fields["Open Already"]
    assert fields["Not Exported"] == "**WOW-0008**: Goldie opened their payout, so they send it (Cid)"
    assert fake_api.called("open_payouts") == [] and all(shown.private)


async def test_the_list_comes_when_they_are_open(export, fake_api):
    fake_api.responses["open_payouts"] = _list({**MAIL, "what": "Ana"}, left_out=[{"what": "Bea", "gold": 5, "why": "Goldie opened a payout of WOW-0002"}])
    shown = await export([OPEN], [ALREADY])

    await _press(shown, "Open 1 Payout")

    (seen, admin), _ = fake_api.called("open_payouts")[0]
    assert (seen["to_open"], seen["open_already"], admin) == ([OPEN], [ALREADY], 888)
    fields = embed_fields(shown.said[-1])
    assert fields["1 Mail, 80,000g"] == "**Ana**: 80,000g to `Goldvault-Draenor`"
    assert fields["Not in the List"] == "**Bea**, 5g: Goldie opened a payout of WOW-0002"
    assert fields["What to Do"] == "\n".join(f"{n}. {step}" for n, step in enumerate(HOW, 1))
    assert fields["Code"] == f"```\n{GOLD}abcd\n```"
    assert shown.closed == 1 and all(shown.private)

    await _press(shown, "Open 1 Payout")  # a second press
    assert len(fake_api.called("open_payouts")) == 1


async def test_what_is_open_already_is_not_asked_again(export, fake_api):
    fake_api.responses["open_payouts"] = _list(MAIL)

    shown = await export(open_already=[ALREADY])

    assert shown.view is None and embed_fields(shown.said[-1])["Code"].startswith("```\n[IBGold:1]")


async def test_a_suspended_account_is_said_before_anybody_pays_it(export, fake_api):
    """Also when there is nothing to open, and not among twenty lines that do not fit in the message."""
    fake_api.responses["open_payouts"] = _list(MAIL)
    suspended = {"problem": "Their account is suspended"}

    shown = await export([*({**OPEN, "name": f"Booster number {n}", "problem": None} for n in range(20)), {**OPEN, "name": "[Bea](https://bad.test)", **suspended}])
    assert embed_fields(shown.said[0])["Look at This"] == r"**\[Bea]\(https://bad.test)**: Their account is suspended"

    shown = await export(open_already=[{**ALREADY, **suspended}])
    before, gives = shown.said
    assert embed_fields(before)["Look at This"] == "**Boris**: Their account is suspended" and "Code" in embed_fields(gives)

    shown = await export([{**OPEN, "problem": None}])
    assert "Look at This" not in embed_fields(shown.said[0])


async def test_who_confirmed_the_gold_that_pays_them_is_said_before_it_goes_out(export, fake_api):
    """With a line for each of them, next to the suspended ones. It stops nothing."""
    fake_api.responses["open_payouts"] = _list(MAIL)
    both = {"problem": "Their account is suspended", "confirmed_gold_of": ["WOW-0001", "RUN-3 (2 seats)"]}

    shown = await export([{**OPEN, "problem": None, "confirmed_gold_of": []}, {**OPEN, "name": "Bea", **both}])

    says = "**Bea**: They confirmed the gold of WOW-0001, RUN-3 (2 seats) themselves"
    assert embed_fields(shown.said[0])["Look at This"] == f"**Bea**: Their account is suspended\n{says}"
    assert [one.label for one in shown.view.children] == ["Open 2 Payouts"]
    shown = await export(open_already=[{**ALREADY, "problem": None, "confirmed_gold_of": ["WOW-0009"]}])
    before, gives = shown.said
    assert embed_fields(before)["Look at This"] == "**Boris**: They confirmed the gold of WOW-0009 themselves" and "Code" in embed_fields(gives)


async def test_many_orders_of_one_leave_room_for_the_others(export):
    """Three of their numbers and how many more there are, and whoever is suspended goes first."""
    many = {"problem": None, "confirmed_gold_of": [f"WOW-{n:04}" for n in range(1, 121)]}

    shown = await export([*({**OPEN, "name": f"Booster number {n}", **many} for n in range(20)), {**OPEN, "name": "Bea", "problem": "Their account is suspended"}])

    first, second, *_ = embed_fields(shown.said[0])["Look at This"].split("\n")
    assert first == "**Bea**: Their account is suspended"
    assert second == "**Booster number 0**: They confirmed the gold of WOW-0001, WOW-0002, WOW-0003 and 117 more themselves"


@pytest.mark.parametrize("left_out", [[], [LEFT]])
async def test_nothing_to_open(left_out, export, fake_api):
    shown = await export(left_out=left_out)

    assert shown.said[0].description == "No payouts to export." and shown.view is None
    assert ("Not Exported" in embed_fields(shown.said[0])) is bool(left_out)


@pytest.mark.parametrize("answer, says, open_again", [
    ({"error": "Your admin account has no permission"}, "Your admin account has no permission", True),
    (None, "Use `/payout-export` again: it says which ones are.", False),
])
async def test_if_they_could_not_be_opened(answer, says, open_again, export, fake_api):
    fake_api.responses["open_payouts"] = answer
    shown = await export([OPEN])

    await _press(shown, "Open 1 Payout")

    assert says in shown.said[-1] and shown.view.is_finished() is not open_again


async def test_a_long_one_goes_in_files(export, fake_api):
    fake_api.responses["open_payouts"] = _list(*[{**MAIL, "what": f"Somebody {n}"} for n in range(50)], code=GOLD + "A" * 9_000)
    shown = await export([{**OPEN, "name": f"Somebody {n}"} for n in range(50)])
    assert all(len(value) <= 1024 for value in embed_fields(shown.said[0]).values()) and "Somebody 49" in shown.files[0].fp.read().decode()

    await _press(shown, "Open 50 Payouts")

    embed = shown.said[-1]
    assert all(len(value) <= 1024 for value in embed_fields(embed).values()) and len(embed) <= 6000
    assert [one.filename for one in shown.files[1:]] == ["ib_mails.txt", "ib_gold_list.txt"]
    assert shown.files[-1].fp.read().decode() == GOLD + "A" * 9_000


# ----------------------------------------------------------------------------------------------------- /hand-over


ORDER = {"state": "to_hand_over", "customer": "Ana", "price": 100_000, "left": 80_000, "to": None, "can_say_paid": False, "owes": 0}


async def test_what_has_to_be_handed_over_can_be_copied(window, fake_api):
    fake_api.responses["hand_overs_by_mail"] = _list(MAIL)
    view = its_button(fake_api, "WOW-0012", ORDER)
    shown = SimpleNamespace(said=[], files=[], view=view, private=[], closed=0)
    shown.event = window.event(shown)

    await _press(shown, "Copy for the Addon")

    assert fake_api.called("hand_overs_by_mail") == [(("888", "WOW-0012"), {})]
    assert embed_fields(shown.said[0])["Code"] == f"```\n{GOLD}abcd\n```"


def test_only_what_has_to_be_handed_over(fake_api):
    view = its_button(fake_api, "WOW-0012", {**ORDER, "state": "to_collect"})

    assert [one.label for one in view.children] == ["I Have the Gold"]


@pytest.mark.parametrize("answer, says", [
    (None, "The server does not answer. Try again, or use the website."), ({"error": "Order not found"}, "Order not found"),
    (_list(left_out=[{"what": "WOW-0012", "gold": None, "why": "You said already that you handed it over"}]),
     "**WOW-0012**: You said already that you handed it over"),
])
async def test_when_there_is_nothing_to_copy(answer, says, window, fake_api):
    fake_api.responses["hand_overs_by_mail"] = answer
    shown = SimpleNamespace(said=[], files=[], view=None, private=[], closed=0)
    shown.event = window.event(shown)

    await CopyButton(fake_api).callback(shown.event)

    said, = shown.said
    assert (said if isinstance(said, str) else embed_fields(said)["Not in the List"]) == says


# ----------------------------------------------------------------------------------------------------- /gold-sent


async def test_gold_sent_says_what_happened_to_each_mail(window, fake_api):
    fake_api.responses["gold_sent"] = {"says": "1 written down, 1 was there already, 1 refused.", "left": "30,000g of 1 order is left to hand over.", "rows": [
        {"what": "WOW-0012", "gold": 80_000, "outcome": "done", "says": "An admin looks for its 80,000g now."},
        {"what": "WOW-0013", "gold": 5_000, "outcome": "already", "says": "WOW-0013 was already said."},
        {"what": "[Boris](https://bad.test)", "gold": 6_000, "outcome": "refused", "says": "6,000g was sent, and this payout is of 5,000g."},
    ]}

    shown = await window(PayoutExportCog.gold_sent, f"{SENT}abcd")

    assert fake_api.called("gold_sent") == [(("888", f"{SENT}abcd"), {})]
    text = shown.said[0].description
    assert text.startswith("1 written down, 1 was there already, 1 refused. 30,000g of 1 order is left to hand over.\n\n")
    assert "✅ **WOW-0012**, 80,000g: An admin looks for its 80,000g now." in text and "☑️ **WOW-0013**" in text
    assert "❌" in text and "](https" not in text and all(shown.private)


@pytest.mark.parametrize("answer, says", [
    ({"error": "A part of this code is missing or changed. Copy all of it again from the addon."}, "A part of this code is missing or changed."),
    (None, "The server does not answer. Paste the same code again: nothing is said twice."),
])
async def test_gold_sent_says_why_not(answer, says, window, fake_api):
    fake_api.responses["gold_sent"] = answer

    shown = await window(PayoutExportCog.gold_sent, "x")

    assert says in shown.said[0]


async def test_fifty_answers_fit(window, fake_api):
    fake_api.responses["gold_sent"] = {"says": "50 refused.", "left": None, "rows": [
        {"what": f"WOW-{n:04}", "gold": 80_000, "outcome": "refused", "says": "An admin wrote down a part of it since you copied the list. " * 3}
        for n in range(50)]}

    shown = await window(PayoutExportCog.gold_sent, "x")

    assert len(shown.said[0].description) <= 4096 and "WOW-0049" in shown.files[0].fp.read().decode()


# ------------------------------------------------------------------------------------------------- /admin arrived


def _arrived(number: str | None = "WOW-0012", **more) -> dict:
    return {
        "sender": "Brunobank-Ragnaros", "code": "PAY-7F3K9Q2M", "copper": 800_000_000, "at": 1_798_600_000, "gold": 80_000, "order_number": number,
        "service": "A key", "customer": "Ana", "advertiser": "Bruno", "arrived_before": 0, "given_by": "advertiser", "notes": [], "doubts": [],
        "why_not": None, "tick": True, "outcomes": [
            {"given_by": "advertiser", "happens": "The order starts. Bruno keeps 20,000g.", "left": 0, "why_not": None},
            {"given_by": "customer", "happens": None, "left": None, "why_not": "This order says that its gold is with Bruno."},
        ], **more}


STRANGER = _arrived(
    "WOW-0015", given_by=None, tick=False, notes=["Stranger-Draenor is not a character of Bruno that we know. Say who gave it."], outcomes=[
        {"given_by": "advertiser", "happens": "The order starts.", "left": 0, "why_not": None},
        {"given_by": "customer", "happens": "20,000g is left to pay.", "left": 20_000, "why_not": None}])
AT = "<t:4071067200:f>"  # 2 January 2099, 20:00 UTC
AGAIN = _arrived("WOW-0016", tick=False, doubts=[f"It looks like the one that Goldie wrote down on {AT}."])
NOBODY = _arrived(None, tick=False, outcomes=[], why_not="No order has this code.")


@pytest.fixture
def arrived(window, fake_api):
    async def use(*mails: dict):
        fake_api.responses["what_arrived"] = {"character": "Goldvault-Draenor", "mails": list(mails)}
        return await window(AdminCog.arrived, f"{ARRIVED}abcd")
    return use


def _menu(shown) -> discord.ui.Select:
    return next(one for one in shown.view.children if isinstance(one, discord.ui.Select))


async def _choose(shown, *values: str) -> None:
    menu = _menu(shown)
    menu._values = list(values)
    await menu.callback(shown.event)


async def test_it_shows_what_each_mail_would_do(arrived, fake_api):
    shown = await arrived(_arrived(), STRANGER, AGAIN, NOBODY)

    assert fake_api.called("what_arrived") == [((f"{ARRIVED}abcd", 888), {})] and fake_api.called("write_arrived") == []
    text = shown.said[0].description
    assert text.startswith("Nothing is written down yet.")
    assert "☑️ **WOW-0012**, 80,000g from `Brunobank-Ragnaros`: The order starts. Bruno keeps 20,000g." in text
    assert "▫️ **WOW-0015**, 80,000g from `Brunobank-Ragnaros`: Stranger-Draenor is not a character of Bruno that we know." in text
    assert f"It looks like the one that Goldie wrote down on {AT}." in text and "**PAY-7F3K9Q2M**, 80,000g" in text and "No order has this code." in text
    options = [(option.label, option.value, option.default) for option in _menu(shown).options]
    assert options == [
        ("WOW-0012, 80,000g from Bruno", "0:advertiser", True), ("WOW-0015, 80,000g from Bruno", "1:advertiser", False),
        ("WOW-0015, 80,000g from Ana", "1:customer", False), ("WOW-0016, 80,000g from Bruno", "2:advertiser", False)]
    # Discord writes an hour on the clock of who reads it in a message, and not in a menu
    assert "wrote down on Jan 2, 2099" in _menu(shown).options[-1].description and "<t:" not in str(shown.view.to_components())
    assert all(shown.private)


async def test_only_what_is_chosen_is_written_down(arrived, fake_api):
    fake_api.responses["write_arrived"] = {"says": "2 written down.", "rows": [
        {"order_number": "WOW-0012", "gold": 80_000, "outcome": "done", "says": "80,000g written down. The order starts."}]}
    shown = await arrived(_arrived(), STRANGER, AGAIN, NOBODY)

    await _choose(shown, "2:advertiser", "1:customer")
    await _press(shown, "Write Them Down")

    (character, mails, admin), _ = fake_api.called("write_arrived")[0]
    assert (character, admin) == ("Goldvault-Draenor", 888)
    assert mails == [
        {"sender": "Brunobank-Ragnaros", "code": "PAY-7F3K9Q2M", "copper": 800_000_000, "at": 1_798_600_000, "arrived_before": 0,
         "given_by": given_by, "sure": sure, "give_back": False} for given_by, sure in (("customer", False), ("advertiser", True))]
    assert shown.said[-1].description.startswith("2 written down.") and shown.closed == 1
    await _press(shown, "Write Them Down")
    assert len(fake_api.called("write_arrived")) == 1


async def test_the_ones_with_a_tick_are_chosen_already(arrived, fake_api):
    fake_api.responses["write_arrived"] = {"says": "1 written down.", "rows": []}
    shown = await arrived(_arrived(), STRANGER)

    await _press(shown, "Write Them Down")

    (_, mails, _), _ = fake_api.called("write_arrived")[0]
    assert [mail["given_by"] for mail in mails] == ["advertiser"]


@pytest.mark.parametrize("chosen, says", [
    ([], "Choose at least one."), (["1:advertiser", "1:customer"], "Choose one of the two who can have given WOW-0015."),
])
async def test_what_cannot_be_written_as_it_was_chosen(chosen, says, arrived, fake_api):
    shown = await arrived(_arrived(), STRANGER)

    await _choose(shown, *chosen)
    await _press(shown, "Write Them Down")

    assert shown.said[-1] == says and fake_api.called("write_arrived") == [] and not shown.view.is_finished()


async def test_nothing_that_can_be_written(arrived):
    shown = await arrived(NOBODY)

    assert _button(shown, "Write Them Down").disabled


async def test_when_the_api_does_not_say_if_it_wrote_them(arrived, fake_api):
    fake_api.responses["write_arrived"] = None
    shown = await arrived(_arrived())

    await _press(shown, "Write Them Down")

    assert "some may be written down already" in shown.said[-1] and shown.view.is_finished()


async def test_forty_mails_fit(arrived):
    """As many as a code of Discord can have."""
    shown = await arrived(*[_arrived(f"WOW-{n:04}", outcomes=STRANGER["outcomes"], doubts=["It looks like another one."] * 5) for n in range(40)])

    menus = [one for one in shown.view.children if isinstance(one, discord.ui.Select)]
    assert sum(len(menu.options) for menu in menus) == 80 and all(len(menu.options) <= 25 for menu in menus)
    assert len(shown.said[0].description) <= 4096 and all(len(option.description) <= 100 for menu in menus for option in menu.options)
    assert "WOW-0039" in shown.files[0].fp.read().decode()
