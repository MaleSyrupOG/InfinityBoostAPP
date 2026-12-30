"""The addon of the game (addon/InfinityBoostTools) sends the gold of a list and says what arrived. Its real files run over a small copy of
the game (addon.py): it moves gold, so this is not only tried by hand.

Covers:
- One mail for each row, in order, with its own subject, also for the same recipient. It says the whole and asks once
- It never sends again by itself something that may have gone: without an answer, its money says it, or a person does. The same after a
  /reload in the middle, when the mailbox closes and when the game asks if they trust somebody
- The same list again goes on where it was, on this character or on another one of the account. A row that changed is not sent
- It says what is wrong before it sends any: no mailbox, not enough gold, more than a mail takes, a list that is not right
- The code that says what was sent is there at the end and at any time after
- The mails with gold and a code of an order are kept once, also if they are seen another day or in another place of the mailbox, and
  after their gold is taken
- The lists of before (/ib payout) still work
- Profit Tracker tells what arrived by mail and in a trade from what went out, and counts once a mail that an older version wrote twice
- What somebody saved with an older version still loads, also a macro or a code of a macro, and nothing asks the game for what it does not
  have any more

What the game does was read, and not seen: modules/IBMailSender.lua says where. With the API on the other side: test_addon_and_api.py.
"""

from __future__ import annotations

import string
import zlib
from pathlib import Path

import pytest

from tests.addon import FOLDER, Addon, coded, gold_list, read

VAULT = "Goldvault-Draenor"
FIRST = ("o:WOW-0012:0", VAULT, 80_000, "PAY-7F3K9Q2M")
SECOND = ("o:WOW-0015:0", VAULT, 30_000, "PAY-8G4M2R5N")
THIRD = ("b:" + "0a" * 16, "Zânkor-Azjol-Nerub", 5_000, "InfinityBoost WOW-0003")
THREE = gold_list(FIRST, SECOND, THIRD)
MAILS = [(VAULT, "PAY-7F3K9Q2M", 80_000), (VAULT, "PAY-8G4M2R5N", 30_000), ("Zânkor-AzjolNerub", "InfinityBoost WOW-0003", 5_000)]


@pytest.fixture
def addon() -> Addon:
    one = Addon()
    one.unlock()
    return one


@pytest.fixture
def at_the_mailbox(addon) -> Addon:
    addon.game.open()
    addon.load(THREE)
    return addon


def _statuses(addon: Addon) -> list[str]:
    return [how for _, _, how in addon.rows]


# ------------------------------------------------------------------------------------------------------- it sends


def test_one_mail_for_each_row_in_order(at_the_mailbox):
    """The first two are for the same character: nothing is added up."""
    addon = at_the_mailbox
    assert addon.rows == [("PAY-7F3K9Q2M", 80_000, "Waiting"), ("PAY-8G4M2R5N", 30_000, "Waiting"), ("InfinityBoost WOW-0003", 5_000, "Waiting")]
    before = addon.game.money

    addon.press("send")

    assert addon.asks == "3 mails, 115,000g and the postage, to 2 characters. Send them?" and addon.sent == []
    addon.yes()
    addon.wait()
    assert addon.sent == MAILS and _statuses(addon) == ["Sent"] * 3
    assert before - addon.game.money == 115_000 * 10_000 + 3 * 30
    assert addon.asks is None  # once for all of them
    assert not addon.can("send")


def test_nothing_goes_without_a_yes(at_the_mailbox):
    at_the_mailbox.press("send")
    at_the_mailbox.no()
    at_the_mailbox.wait()

    assert at_the_mailbox.sent == [] and _statuses(at_the_mailbox) == ["Waiting"] * 3 and at_the_mailbox.can("send")


def test_the_code_says_what_was_sent(at_the_mailbox):
    addon = at_the_mailbox
    assert addon.code == ""
    addon.send()

    prefix, said = read(addon.code)
    assert (prefix, said["list"], said["character"]) == ("[IBSent:1]", "a-list", "Brunobank-Ragnaros")
    assert [(row["id"], row["gold"]) for row in said["sent"]] == [(FIRST[0], 80_000), (SECOND[0], 30_000), (THIRD[0], 5_000)]
    assert all(0 <= addon.game.now - row["at"] < 60 and isinstance(row["at"], int) for row in said["sent"])
    assert "Copy this code" in addon.notice and "/gold-sent" in addon.notice

    later = Addon(addon.leave())  # and at any time after
    later.do("/ib gold-list")
    assert later.code == addon.code


def test_the_code_comes_by_itself_when_all_of_them_left(at_the_mailbox):
    """Also if somebody closed the window meanwhile."""
    addon = at_the_mailbox
    window, focused = addon.IBGoldList.window, []
    addon.press("send")
    addon.yes()
    window.Hide(window)
    addon.lua.globals().Focused = focused.append
    addon.do("local box = LibStub('AceAddon-3.0'):GetAddon('InfinityBoostTools'):GetModule('IBGoldList').codeBox.editBox "
             "box.HighlightText = function() Focused(#Game.sent) end")

    addon.wait()

    assert window.IsShown(window) and focused == [3]  # once, and with all of them in it


def test_the_longest_name_is_taken(addon):
    """Fifty letters and a realm of a hundred, in an alphabet where each one is written with two."""
    addon.load(gold_list(("b:" + "0a" * 16, "Б" * 50 + "-" + "Г" * 100, 5, "InfinityBoost")))

    assert _statuses(addon) == ["Waiting"]


@pytest.mark.parametrize("answers, statuses, sent", [
    (["failed"], ["Not sent", "Sent", "Sent"], 2), (["ok", "failed"], ["Sent", "Not sent", "Sent"], 2),
])
def test_one_that_the_game_refuses_does_not_stop_the_others(answers, statuses, sent, at_the_mailbox):
    """It says that it did not go, so it can be sent again."""
    addon = at_the_mailbox
    addon.game.answers = addon.lua.table_from(answers)

    addon.send()

    assert _statuses(addon) == statuses and len(addon.sent) == sent
    assert addon.notice == "1 mail was not sent: the game refused it. Look at the name, and press Send to try again."
    addon.press("send")
    assert addon.asks.startswith("1 mail, ")
    addon.yes()
    addon.wait()
    assert sorted(addon.sent) == sorted(MAILS) and _statuses(addon) == ["Sent"] * 3


# --------------------------------------------------------------------------------------- it may have gone, or not


def test_without_an_answer_its_money_says_that_it_went(at_the_mailbox):
    at_the_mailbox.game.answers = at_the_mailbox.lua.table_from(["silent"])
    at_the_mailbox.press("send")
    at_the_mailbox.yes()
    at_the_mailbox.wait(5)
    at_the_mailbox.game.waiting = None  # the game is free again
    at_the_mailbox.wait(60)

    assert at_the_mailbox.sent == MAILS and _statuses(at_the_mailbox) == ["Sent"] * 3


def test_if_it_cannot_tell_a_person_says_it(at_the_mailbox):
    """It never sends it again by itself, and nothing goes after it: the game could still be busy with that one."""
    addon = at_the_mailbox
    addon.game.answers = addon.lua.table_from(["ok", "lost"])

    addon.send(120)

    assert _statuses(addon) == ["Sent", "Not sure", "Waiting"] and len(addon.sent) == 1
    assert "Look at your gold" in addon.notice and "Mail Log" in addon.notice
    assert [row["id"] for row in read(addon.code)[1]["sent"]] == [FIRST[0]]
    assert not addon.can("send") and addon.can("sentIt") and addon.can("didNot")

    addon.game.waiting = None
    addon.press("didNot")
    assert _statuses(addon) == ["Sent", "Waiting", "Waiting"]
    addon.send()
    assert addon.sent == MAILS


def test_a_person_can_say_that_it_went(at_the_mailbox):
    addon = at_the_mailbox
    addon.game.answers = addon.lua.table_from(["lost"])
    addon.send(120)

    addon.press("sentIt")

    assert _statuses(addon) == ["Sent", "Waiting", "Waiting"]
    addon.game.waiting = None
    addon.send()
    assert [subject for _, subject, _ in addon.sent] == ["PAY-8G4M2R5N", "InfinityBoost WOW-0003"]
    assert len(read(addon.code)[1]["sent"]) == 3


def test_an_answer_that_comes_late_is_heard(at_the_mailbox):
    """After it said that it was not sure."""
    addon = at_the_mailbox
    addon.game.answers = addon.lua.table_from(["late"])
    addon.send(30)
    assert _statuses(addon) == ["Not sure", "Waiting", "Waiting"]

    addon.wait(60)

    assert _statuses(addon) == ["Sent", "Waiting", "Waiting"] and len(addon.sent) == 1
    addon.send()
    assert addon.sent == MAILS


def test_the_game_asks_before_it_sends_gold_to_a_stranger(at_the_mailbox):
    """Only a person can press that button: it waits for as long as they need, and does not say that it is not sure."""
    addon = at_the_mailbox
    addon.game.answers = addon.lua.table_from(["stranger"])

    addon.send(300)

    assert _statuses(addon) == ["The game asks", "Waiting", "Waiting"] and addon.sent == []
    assert "press its button" in addon.notice and addon.can("didNot")
    addon.game.accept()
    addon.wait()
    assert addon.sent == MAILS and _statuses(addon) == ["Sent"] * 3


def test_whoever_says_no_to_the_game_says_it_here(at_the_mailbox):
    addon = at_the_mailbox
    addon.game.answers = addon.lua.table_from(["stranger"])
    addon.send(300)

    addon.game.waiting = None  # they pressed Cancel: the game tells nobody
    addon.press("didNot")

    assert _statuses(addon) == ["Waiting"] * 3 and addon.can("send")
    addon.send()
    assert addon.sent == MAILS


def test_a_yes_to_the_game_after_saying_that_it_did_not_go(at_the_mailbox):
    """Its question can still be open. If the answer were lost, it would be sent again."""
    addon = at_the_mailbox
    addon.game.answers = addon.lua.table_from(["stranger"])
    addon.send(300)
    addon.press("didNot")

    addon.game.accept()

    assert _statuses(addon) == ["Sent", "Waiting", "Waiting"] and len(addon.sent) == 1
    addon.send()
    assert addon.sent == MAILS


def test_nor_if_they_paste_the_list_again_before_that_yes(at_the_mailbox):
    """The row is the same one, so the answer of the game finds it."""
    addon = at_the_mailbox
    addon.game.answers = addon.lua.table_from(["stranger"])
    addon.send(300)
    addon.press("didNot")
    addon.load(THREE)

    addon.game.accept()

    assert _statuses(addon) == ["Sent", "Waiting", "Waiting"]
    addon.send()
    assert addon.sent == MAILS


def test_a_mail_that_somebody_sends_by_hand_is_not_one_of_the_list(at_the_mailbox):
    addon = at_the_mailbox
    addon.game.answers = addon.lua.table_from(["lost"])
    addon.send(120)
    addon.game.waiting = None

    addon.do('SetSendMailMoney(50000) SendMail("Ana", "Hello", "")')
    addon.wait()

    assert _statuses(addon) == ["Not sure", "Waiting", "Waiting"]
    log = addon.lua.globals().InfinityBoostTools.db.char.mailLog
    assert [(row.to, row.subject, row.goldAmount) for row in log.values()] == [("Ana", "Hello", 50_000)]


def test_if_the_game_wants_a_press_for_each_mail_there_is_a_button(at_the_mailbox):
    addon = at_the_mailbox
    addon.game.answers = addon.lua.table_from(["blocked"])

    addon.send()

    assert _statuses(addon) == ["Waiting"] * 3 and addon.sent == []
    button = addon.IBGoldList.sendBtn
    assert button.GetText(button) == "Send the Next One"
    for n in (1, 2, 3):
        addon.press("send")
        assert addon.asks is None  # they said yes to all of them already
        addon.wait()
        assert addon.sent == MAILS[:n]


@pytest.mark.parametrize("went", [True, False], ids=["it went", "it did not"])
def test_a_reload_between_a_mail_and_its_answer(went, at_the_mailbox):
    addon = at_the_mailbox
    addon.game.answers = addon.lua.table_from(["ok", "silent" if went else "lost"])
    addon.press("send")
    addon.yes()
    addon.wait(1.2)
    assert _statuses(addon) == ["Sent", "Sending", "Waiting"]

    after = Addon(addon.leave(), gold=addon.game.money // 10_000, copper=addon.game.money % 10_000)
    after.do("/ib gold-list")

    assert _statuses(after) == ["Sent", "Sent" if went else "Not sure", "Waiting"]
    assert after.can("send") is went


def test_the_mailbox_closes_in_the_middle(at_the_mailbox):
    addon = at_the_mailbox
    addon.press("send")
    addon.yes()
    addon.wait(0.3)
    addon.game.close()
    addon.wait()

    assert addon.sent == MAILS[:1] and _statuses(addon) == ["Sent", "Waiting", "Waiting"]
    assert "mailbox" in addon.notice
    addon.game.open()
    addon.send()
    assert addon.sent == MAILS


def test_a_mail_whose_answer_the_mailbox_took_away(at_the_mailbox):
    addon = at_the_mailbox
    addon.game.answers = addon.lua.table_from(["lost"])
    addon.press("send")
    addon.yes()
    addon.wait(0.1)

    addon.game.close()

    assert _statuses(addon) == ["Not sure", "Waiting", "Waiting"]


def test_cancel_stops_and_it_goes_on_from_there(at_the_mailbox):
    addon = at_the_mailbox
    addon.press("send")
    addon.yes()
    addon.wait(0.1)
    addon.press("cancel")
    addon.wait()

    # The one that was on its way got its answer
    assert addon.sent == MAILS[:1] and _statuses(addon) == ["Sent", "Waiting", "Waiting"]
    addon.send()
    assert addon.sent == MAILS


# ------------------------------------------------------------------------------------------------- the same list again


def test_the_same_list_again_sends_nothing_twice(at_the_mailbox):
    addon = at_the_mailbox
    addon.press("send")
    addon.yes()
    addon.wait(0.3)
    addon.press("cancel")

    addon.load(THREE)

    assert _statuses(addon) == ["Sent", "Waiting", "Waiting"]
    addon.send()
    addon.load(THREE)
    assert _statuses(addon) == ["Sent"] * 3 and not addon.can("send") and addon.sent == MAILS


def test_nor_on_another_character_of_the_account(at_the_mailbox):
    """Which nobody unlocked: the character with the gold is not the one that they linked."""
    addon = at_the_mailbox
    addon.press("send")
    addon.yes()
    addon.wait(0.3)

    other = Addon(addon.leave(), name="Brunoalt", realm="Argent Dawn")
    other.game.open()
    other.load(THREE)

    assert _statuses(other) == ["Sent", "Waiting", "Waiting"]
    other.send()
    assert other.sent == MAILS[1:]
    said = read(other.code)[1]
    assert (said["character"], len(said["sent"])) == ("Brunoalt-ArgentDawn", 3)


def test_nor_with_another_list_that_has_it(at_the_mailbox):
    """Copied again later, with one more."""
    addon = at_the_mailbox
    addon.send()

    addon.load(gold_list(FIRST, ("o:WOW-0020:0", VAULT, 7_000, "PAY-NEWONE22"), name="another"))

    assert _statuses(addon) == ["Sent", "Waiting"]
    addon.send()
    assert addon.sent == [*MAILS, (VAULT, "PAY-NEWONE22", 7_000)]
    assert [row["id"] for row in read(addon.code)[1]["sent"]] == [FIRST[0], "o:WOW-0020:0"]
    addon.press("older")
    assert [row["id"] for row in read(addon.code)[1]["sent"]] == [FIRST[0], SECOND[0], THIRD[0]]


@pytest.mark.parametrize("was_sent", [True, False], ids=["sent", "not yet"])
def test_a_row_that_changed_is_not_sent(was_sent, at_the_mailbox):
    addon = at_the_mailbox
    if was_sent:
        addon.send()

    addon.load(gold_list((FIRST[0], VAULT, 100_000, FIRST[3]), name="a-list"))

    assert _statuses(addon) == ["Changed"] and not addon.can("send")
    assert "PAY-7F3K9Q2M" in addon.notice and "80,000g" in addon.notice and "100,000g" in addon.notice


def test_one_that_was_never_sent_takes_the_gold_of_a_newer_list(at_the_mailbox):
    """Its order was cancelled since then, for example."""
    addon = at_the_mailbox

    addon.load(gold_list((FIRST[0], VAULT, 100_000, FIRST[3]), name="another"))

    assert addon.rows == [("PAY-7F3K9Q2M", 100_000, "Waiting")]


# --------------------------------------------------------------------------------------------- before it sends any


def test_without_a_mailbox_it_says_so(addon):
    addon.load(THREE)

    addon.press("send")

    assert addon.asks is None and "Open a mailbox" in addon.notice


def test_without_the_gold_it_sends_none(addon):
    addon.game.money = 115_000 * 10_000 + 89  # and the postage of the third one is missing
    addon.game.open()
    addon.load(THREE)

    addon.press("send")

    assert addon.asks is None and "You need 1c more" in addon.notice and addon.sent == []


def test_a_mail_that_is_too_much_for_the_game(addon):
    addon.game.money = 99_999_999 * 10_000
    addon.game.open()

    says = addon.load(gold_list((FIRST[0], VAULT, 10_000_000, FIRST[3])))

    assert says == "PAY-7F3K9Q2M is of 10,000,000g, and a mail takes 9,999,999g. Trade it." and addon.IBGoldList.shownRows is None


def test_the_game_does_not_take_the_gold(at_the_mailbox):
    """Then the mail would go empty."""
    at_the_mailbox.game.refusesMoney = True

    at_the_mailbox.send()

    assert len(at_the_mailbox.game.calls) == 0 and _statuses(at_the_mailbox)[0] == "Not sent"


def test_what_was_left_in_the_send_window_does_not_go_with_it(at_the_mailbox):
    at_the_mailbox.game.attach()

    at_the_mailbox.send()

    assert not any(mail.item for mail in at_the_mailbox.game.sent.values())


@pytest.mark.parametrize("code, says", [
    ("", "Paste a list first."),
    ("I sent it", "This is not a list of mails. Copy it again from the website or from Discord."),
    ("[IBGold:2]abc", "This list is for another version of the addon. Update it."),
    ("[IBGold:1]%%%", "A part of this list is missing or changed. Copy all of it again."),
    (coded("[IBGold:1]", {"list": "x", "rows": []}), "A part of this list is missing or changed. Copy all of it again."),
    (gold_list(FIRST, FIRST), "A part of this list is missing or changed. Copy all of it again."),
    *[(gold_list(tuple(wrong if n == at else value for n, value in enumerate(FIRST))),
       "A part of this list is missing or changed. Copy all of it again.")
      for at, wrong in ((0, 5), (1, "Goldvault"), (2, "80000"), (2, 0), (2, -5), (2, 1.5), (3, ""), (3, "x" * 65))],
    (coded("[IBSent:1]", {}), "This is not a list of mails. Copy it again from the website or from Discord."),
], ids=str)
def test_what_is_no_list_sends_nothing(code, says, addon):
    addon.game.open()

    assert addon.load(code) == says
    assert addon.IBGoldList.shownRows is None and not addon.can("send")


def test_a_list_can_be_pasted_where_any_other_text_is(addon):
    """/ib import"""
    addon.do("/ib import")
    macros = addon.IBMacros
    macros.importMlBox.editBox.SetText(macros.importMlBox.editBox, THREE)
    macros.ProcessImport(macros)

    assert len(addon.rows) == 3


# ------------------------------------------------------------------------------------------------ the lists of before


def _old(*rows: tuple[str, str, int]) -> str:
    return coded("[IBPayout:1]", {"version": 1, "orders": [], "payouts": [{"name": n, "realm": r, "amount": g} for n, r, g in rows]})


def test_a_list_of_before_is_sent_as_before(addon):
    addon.do("/ib payout")
    macros, sender = addon.IBMacros, addon.IBMailSender
    macros.importMlBox.editBox.SetText(macros.importMlBox.editBox, _old(("Boris", "Draenor", 5_000), ("Boris", "Draenor", 6_000)))
    macros.ProcessImport(macros)
    addon.game.open()

    sender.startBtn.Click(sender.startBtn)
    addon.wait()

    assert addon.sent == [("Boris-Draenor", "Payout", 5_000), ("Boris-Draenor", "Payout", 6_000)]


def test_and_it_does_not_say_that_one_failed_if_it_may_have_gone(addon):
    addon.do("/ib payout")
    macros, sender = addon.IBMacros, addon.IBMailSender
    macros.importMlBox.editBox.SetText(macros.importMlBox.editBox, _old(("Boris", "Draenor", 5_000)))
    macros.ProcessImport(macros)
    addon.game.open()
    addon.game.answers = addon.lua.table_from(["lost"])

    sender.startBtn.Click(sender.startBtn)
    addon.wait(120)

    assert [row.status for row in sender.mailList.values()] == ["Not sure"]
    assert not sender.startBtn.IsEnabled(sender.startBtn)


# --------------------------------------------------------------------------------------------- what arrived in the mail

DAY = 86_400


@pytest.fixture
def vault() -> Addon:
    one = Addon(name="Goldvault", realm="Draenor")
    one.unlock()
    return one


def _mail(addon: Addon, gold: int = 80_000, ago: float = 3_600, **more) -> dict:
    return {"sender": "Brunobank-Ragnaros", "subject": "PAY-7F3K9Q2M", "gold": gold, "at": int(addon.game.now - ago), **more}


def test_what_arrived_is_given_once(vault):
    first, second = _mail(vault), _mail(vault, 30_000, subject="for pay-8g4m2r5n, thanks", sender="Anabel")
    vault.put(first, second, _mail(vault, subject="Hello"), _mail(vault, 0), _mail(vault, returned=True))
    vault.look()

    said = vault.arrived()

    assert said["character"] == "Goldvault-Draenor"
    assert said["mails"] == [
        {"sender": "Brunobank-Ragnaros", "code": "PAY-7F3K9Q2M", "copper": 800_000_000, "at": first["at"]},
        {"sender": "Anabel-Draenor", "code": "PAY-8G4M2R5N", "copper": 300_000_000, "at": second["at"]},
    ]
    assert vault.arrived() is None  # there is no new one
    assert vault.arrived(everything=True)["mails"] == said["mails"]


def test_the_same_mail_is_known_another_day_and_in_another_place(vault):
    """And after a /reload."""
    first = _mail(vault, ago=100)
    vault.put(first)
    vault.look()
    vault.arrived()
    vault.wait(2 * DAY + 137)
    later = Addon(vault.leave(), name="Goldvault", realm="Draenor", now=int(vault.game.now))
    new = _mail(later, 5_000)
    later.put(new, first)
    later.look()
    later.wait(DAY)
    later.look()

    assert [mail["copper"] // 10_000 for mail in later.arrived()["mails"]] == [5_000]
    assert len(later.arrived(everything=True)["mails"]) == 2


def test_two_mails_that_are_alike_are_two(vault):
    """The advertiser sent it in two parts, one after the other."""
    vault.put(_mail(vault, ago=100), _mail(vault, ago=160))
    vault.look()
    vault.look()

    assert len(vault.arrived()["mails"]) == 2


def test_one_that_comes_when_the_other_is_gone_is_another(vault):
    """Its gold was taken, and the game deleted it. Then another one like it arrives."""
    vault.put(_mail(vault, ago=300))
    vault.look()
    vault.put()
    vault.look()
    vault.put(_mail(vault, ago=10))
    vault.look()

    assert len(vault.arrived()["mails"]) == 2


def test_one_that_the_mailbox_does_not_show_now_is_not_gone(vault):
    """It shows a hundred at most."""
    first = _mail(vault, ago=300)
    vault.put(first)
    vault.look()
    vault.game.more = 5
    vault.put(_mail(vault, 1_000, subject="Hello"))
    vault.look()
    vault.game.more = 0
    vault.put(first)
    vault.look()

    assert len(vault.arrived()["mails"]) == 1


def test_whoever_takes_the_gold_first_does_not_lose_it(vault):
    mail = _mail(vault)
    vault.put(mail)
    vault.look()
    vault.put({**mail, "gold": 0})
    vault.look()

    assert [one["copper"] for one in vault.arrived()["mails"]] == [800_000_000]


def test_the_name_of_who_sent_it_can_come_later(vault):
    """The game does not know it yet the first time."""
    mail = _mail(vault)
    vault.put({**mail, "sender": None})
    vault.look()
    assert vault.arrived() is None
    vault.put(mail)
    vault.look()

    assert [one["sender"] for one in vault.arrived()["mails"]] == ["Brunobank-Ragnaros"]


def test_the_mail_of_every_character_of_the_account(vault):
    vault.put(_mail(vault))
    vault.look()
    other = Addon(vault.leave(), name="Secondvault", realm="Draenor")
    other.put(_mail(other, 5_000))
    other.look()

    said = other.arrived()

    # A code is of the character that got the gold: the rest is in another one
    assert (said["character"], [mail["copper"] // 10_000 for mail in said["mails"]]) == ("Secondvault-Draenor", [5_000])
    said = other.arrived()
    assert (said["character"], [mail["copper"] // 10_000 for mail in said["mails"]]) == ("Goldvault-Draenor", [80_000])
    assert other.arrived() is None


def test_a_code_has_fifty_mails_at_most(vault):
    vault.put(*(_mail(vault, 1_000 + n, ago=100 * n) for n in range(60)))
    vault.look()

    assert [len(vault.arrived()["mails"]) for _ in range(2)] == [50, 10]


def test_the_mail_log_does_not_repeat_a_mail(vault):
    """Nor when its gold was taken, nor the ones that it wrote before this version."""
    mails = [_mail(vault), _mail(vault, 10, subject="Hello", sender="Ana")]
    log = lambda one: [(row.subject, row.goldAmount) for row in one.lua.globals().InfinityBoostTools.db.char.mailLog.values()]  # noqa: E731
    vault.put(*mails)
    vault.look()
    seen = log(vault)
    assert sorted(seen) == [("Hello", 100_000), ("PAY-7F3K9Q2M", 800_000_000)]

    vault.wait(2 * DAY)
    vault.put(*mails[::-1])
    vault.look()
    vault.put({**mails[0], "gold": 0}, mails[1])
    vault.look()

    assert log(vault) == seen
    for row in vault.lua.globals().InfinityBoostTools.db.char.mailLog.values():
        row.arrivedAt = None
    before = Addon(vault.leave(), name="Goldvault", realm="Draenor", now=int(vault.game.now))
    before.put(*mails)
    before.look()
    assert log(before) == seen


def test_the_mail_log_has_what_was_sent_once(at_the_mailbox):
    at_the_mailbox.send()

    log = at_the_mailbox.lua.globals().InfinityBoostTools.db.char.mailLog
    assert [(row.subject, row.goldAmount, row.direction) for row in log.values()] == [
        (subject, gold * 10_000, "sent") for _, subject, gold in MAILS]
    stats = at_the_mailbox.lua.globals().InfinityBoostTools.db.char.stats
    assert (stats.goldSentToday, stats.goldSentTotal) == (115_000, 115_000)


# -------------------------------------------------------------------------------------------------------- the profit


def _profit(addon: Addon) -> list[str]:
    """What the window says: gold in, gold out, the difference and the mails."""
    addon.do("/ib profit")
    module = addon.IBProfitTracker
    return [addon._labels(module, name) for name in ("goldInValue", "goldOutValue", "netValue", "mailCountLabel")]


def test_what_arrived_by_mail_is_gold_in(at_the_mailbox):
    addon = at_the_mailbox
    addon.put(_mail(addon, 40_000), _mail(addon, 10_000, subject="Hello", sender="Ana"))
    addon.look()
    addon.game.open()
    addon.send()

    assert _profit(addon) == ["+50k", "-115k", "-65k", "Mails sent: 3"]


def test_only_with_what_arrived_there_is_a_profit(vault):
    vault.put(_mail(vault))
    vault.look()

    assert _profit(vault) == ["+80k", "-0g", "+80k", "Mails sent: 0"]


def test_a_mail_that_came_back_costs_nothing(at_the_mailbox):
    """Its gold went out and it is here again."""
    addon = at_the_mailbox
    addon.send()
    addon.put(_mail(addon, returned=True))
    addon.look()

    assert _profit(addon)[:3] == ["+80k", "-115k", "-35k"]


def test_the_gold_of_the_trades(addon):
    """The Trade Log writes it in copper: half a gold and half a gold are one."""
    for who, gives, gets in (("Ana", 0, 40_000 * 10_000), ("Boris", 1_200 * 10_000, 0), ("Eva", 5_000, 5_000), ("Eva", 5_000, 5_000)):
        addon.game.trade(who, gives, gets)
    addon.game.trade("Carla", 0, 90_000 * 10_000, True)  # nobody accepted it in the end

    assert _profit(addon) == ["+40k", "-1k", "+39k", "Mails sent: 0"]
    module = addon.IBProfitTracker
    assert module.AggregateGold(module, 0) == (40_001, 1_201)
    assert addon._labels(module, "tradeCountLabel") == "Trades: 4"


def test_the_trades_and_the_mails_together(at_the_mailbox):
    addon = at_the_mailbox
    addon.put(_mail(addon, 40_000), _mail(addon, 0, copper=5_000, subject="Hello", sender="Ana"))
    addon.look()
    addon.game.open()
    addon.send()
    addon.game.trade("Boris", 20_000 * 10_000, 10_000 * 10_000 + 5_000)

    module = addon.IBProfitTracker
    assert _profit(addon) == ["+50k", "-135k", "-85k", "Mails sent: 3"]
    assert module.AggregateGold(module, 0) == (50_001, 135_000)


# ------------------------------------------------------------------------------------------- an update, and a new patch

SAVED = Path(__file__).resolve().parent / "addon_saved"
MACRO = "WTS Mythic+ 10, fast and safe! Whisper ..pname..!"


def _older(version: str) -> Addon:
    """Somebody had that version, and enters with this one."""
    return Addon((SAVED / f"{version}.lua").read_text(encoding="utf-8"), now=1_772_800_000)


@pytest.mark.parametrize("version, macros, channels", [("1.0.0", 2, ["Trade"]), ("1.0.1", 1, ["Trade", "Services"])])
def test_what_an_older_version_saved_still_loads(version, macros, channels):
    addon = _older(version)

    assert not [line for line in addon.said if "Failed" in line]
    module, saved = addon.IBMacros, addon.lua.globals().InfinityBoostTools.db
    assert len(saved["global"].macro) == macros
    first = saved["global"].macro[1]
    assert (first.macrotext, first.defaultCD, first.isMainMacro, first.syntaxError) == (MACRO, 90, True, None)
    assert [first.channels[n + 1] for n in range(len(first.channels))] == channels
    assert module.DryRunPreview(module, first.localvars, first.macrotext) == ("WTS Mythic+ 10, fast and safe! Whisper Brunobank!", None)
    assert (module.GetSyncPassword(module), module.GetSyncInterval(module)) == ("ourword", 3)

    again = Addon(addon.leave(), now=1_772_800_100)  # and what this version writes is read again
    assert again.lua.globals().InfinityBoostTools.db["global"].macro[1].macrotext == MACRO


def test_the_settings_of_the_first_version_are_kept():
    saved = _older("1.0.0").lua.globals().InfinityBoostTools.db

    assert (saved["global"].minimapIcon.hide, saved["global"].macroSettings.defaultCooldown, saved.char.stats.macrosSentTotal) == (True, 45, 7)
    assert [saved.char.windowPositions.macro[n] for n in (1, 2, 3, 4)] == ["CENTER", "CENTER", 10, 20]


def test_whoever_unlocked_it_before_does_not_do_it_again():
    """With the mails that it had written, in gold or in copper."""
    addon = _older("1.0.1")

    assert _profit(addon)[0] == "+0g"  # it was not today
    module = addon.IBProfitTracker
    week = module.tabButtons.week
    week.Click(week)

    assert addon._labels(module, "goldInValue") == "+2k"
    assert not [line for line in addon.said if "You must verify" in line]
    addon.game.open()
    addon.load(THREE)
    addon.send()
    assert addon.sent == MAILS


def _of_the_week(addon: Addon) -> list[str]:
    """Profit Tracker for the last seven days, and the last line of the Mail Log."""
    _profit(addon)
    week = addon.IBProfitTracker.tabButtons.week
    week.Click(week)
    addon.do("/ib maillog")
    labels = ("goldInValue", "goldOutValue", "mailCountLabel")
    return [*(addon._labels(addon.IBProfitTracker, name) for name in labels), addon._labels(addon.IBMailLog, "summaryLabel")]


def test_a_mail_that_an_older_version_wrote_twice_counts_once():
    """Its Mail Sender wrote each mail in gold, and its Mail Log wrote the same one in copper. The one that somebody sent by hand was there once."""
    addon = _older("1.0.1")

    assert _of_the_week(addon) == ["+2k", "-5k", "Mails sent: 2", "Entries: 3 | Gold Sent: 5007g | Gold Received: 2000g"]
    assert len(addon.lua.globals().InfinityBoostTools.db.char.mailLog) == 4  # nothing that somebody saved is taken away


def test_nor_one_that_it_wrote_again_because_its_place_changed():
    """Two of the three are alike, and they are two."""
    addon = _older("1.0.1-mailbox")
    addon.unlock()

    assert _of_the_week(addon) == ["+500g", "-0g", "Mails sent: 0", "Entries: 3 | Gold Sent: 0c | Gold Received: 500g"]
    addon.IBMailLog.allCharsCheck.SetChecked(addon.IBMailLog.allCharsCheck, True)
    addon.IBMailLog.showAllCharacters = True
    addon.IBMailLog.RefreshLogTable(addon.IBMailLog)
    assert addon._labels(addon.IBMailLog, "summaryLabel").startswith("Entries: 3 |")
    log = addon.lua.globals().InfinityBoostTools.db.char.mailLog
    assert [log[n]["from"] for n in (1, 2, 3)] == ["Ana", "Eva", "Eva"]  # the first one had no name when it was seen


def test_whoever_pays_the_same_twice_in_a_day_pays_twice():
    """The gold of the first one had been taken when the second one came, and the log says it."""
    addon = _older("1.0.1-paid-twice")
    addon.unlock()

    assert _of_the_week(addon) == ["+401g", "-0g", "Mails sent: 0", "Entries: 3 | Gold Sent: 0c | Gold Received: 401g"]


def test_but_the_same_gold_another_day_is_another_mail():
    """Somebody who is paid the same each day."""
    later = _older("1.0.1-mailbox")
    log = later.lua.globals().InfinityBoostTools.db.char.mailLog
    log[7] = later.lua.table_from({**dict(log[4].items()), "timestamp": log[4].timestamp + 26 * 3_600})
    later.unlock()

    assert _of_the_week(later)[0] == "+600g"


def test_it_is_the_same_addon_for_who_updates_it():
    """The game looks for what somebody saved by these names, and CurseForge puts the new version in the folder of the old one."""
    toc = (FOLDER / "InfinityBoostTools.toc").read_text(encoding="utf-8")

    assert FOLDER.name == "InfinityBoostTools" and "## SavedVariables: InfinityBoostToolsDB, IBMacrosDB\n" in toc


def test_the_menu_of_the_minimap_closes_when_somebody_clicks_elsewhere(addon):
    """The game took MouseIsOver away in 12.1.0, and an open menu gave an error in every frame."""
    tools = addon.lua.globals().InfinityBoostTools
    tools.ShowPopupMenu(tools)
    menu = tools.CreatePopupMenu(tools)
    looks = menu.GetScript(menu, "OnUpdate")

    looks(menu)
    assert menu.IsShown(menu)
    addon.game.pressed = True
    menu.IsMouseOver = lambda _: True
    looks(menu)
    assert menu.IsShown(menu)
    menu.IsMouseOver = lambda _: False
    looks(menu)
    assert not menu.IsShown(menu)


def test_the_link_of_an_item_in_a_macro(addon):
    """The game took GetItemInfo away in 12.1.5: it is C_Item.GetItemInfo."""
    macros = addon.IBMacros
    item, = (one for one in macros.GetPredefinedVariables(macros).values() if one.label == "Item")
    localvars, text, _ = macros.InsertVariable(macros, item, "", "WTS", "19019")

    assert macros.DryRunPreview(macros, localvars, text) == ("WTS [Item 19019]", None)


OLD_CALL = "select(2, GetItemInfo(19019))"
NEW_CALL = "select(2, C_Item.GetItemInfo(19019))"


def _macro(addon: Addon, n: int = 1):
    return addon.lua.globals().InfinityBoostTools.db["global"].macro[n]


def _what_it_says(addon: Addon, n: int = 1) -> tuple:
    macros, macro = addon.IBMacros, _macro(addon, n)
    return macros.DryRunPreview(macros, macro.localvars, macro.macrotext)


def _with_the_macro(localvars: str, text: str) -> str:
    """What 1.0.1 saved, with this macro in the place of its own."""
    saved = (SAVED / "1.0.1.lua").read_text(encoding="utf-8")
    for old, new in (('local pname = UnitName(\\"player\\")', localvars.replace('"', '\\"').replace("\n", "\\n")), (MACRO, text)):
        assert saved.count(old) == 1
        saved = saved.replace(old, new)
    return saved


@pytest.mark.parametrize("localvars, text", [
    (f"local item = {OLD_CALL}", "WTS ..item.."),
    (f'local pname = UnitName("player")\nlocal item = {OLD_CALL}', "WTS ..item.."),
    ("local function GetItemInfoOf(id) return GetItemInfo ( id ) end\nlocal _, item = GetItemInfoOf(19019)", "WTS ..item.."),
    ("local GetItemInfo = GetItemInfo\nlocal _, item = GetItemInfo(19019)", "WTS ..item.."),
    ('local item = "["..GetItemInfo(19019).."]"', "WTS ..item.."),
    ('local item = "[".._G.GetItemInfo(19019).."]"', "WTS ..item.."),
    ("local item = select(2, _G.GetItemInfo(19019))", "WTS ..item.."),
    ("", f"WTS ..({OLD_CALL}).."),
])
def test_a_macro_with_the_old_link_of_an_item_works_again(localvars, text):
    """Somebody saved it before the game took GetItemInfo away."""
    addon = Addon(_with_the_macro(localvars, text), now=1_772_800_000)

    assert _what_it_says(addon) == ("WTS [Item 19019]", None)
    assert (_macro(addon).syntaxError, _macro(addon).charactercount) == (None, len("WTS [Item 19019]"))
    once = addon.leave()
    assert "C_Item.GetItemInfo" in once
    assert (_macro(Addon(once)).localvars, _macro(Addon(once)).macrotext) == (_macro(addon).localvars, _macro(addon).macrotext)


@pytest.mark.parametrize("own", [
    "local function GetItemInfo(id) return C_Item.GetItemInfo(id) end",
    "function GetItemInfo(id) return C_Item.GetItemInfo(id) end",
    "function _G.GetItemInfo(id) return C_Item.GetItemInfo(id) end",
    'local GetItemInfo = function(id) return id, "[Item "..id.."]" end',
])
def test_a_macro_with_a_function_of_that_name_stays_as_it_is(own):
    """Somebody put it right by hand before this version did."""
    localvars, text = f"{own}\nlocal item = {OLD_CALL}", f"WTS ..item.. ..({OLD_CALL}).."

    addon = Addon(_with_the_macro(localvars, text), now=1_772_800_000)

    assert (_macro(addon).localvars, _macro(addon).macrotext) == (localvars, text)
    assert _what_it_says(addon) == ("WTS [Item 19019] [Item 19019]", None)


def test_the_words_of_a_macro_are_nobody_elses(addon):
    """Only a call is put right."""
    macros = addon.IBMacros
    macros.AddMacro(macros, addon.lua.table_from({
        "localvars": f"local item = {NEW_CALL}", "macrotext": "I teach GetItemInfo(5) ..item..", "channels": addon.lua.table_from(["Trade"])}))

    again = Addon(addon.leave())

    assert (_macro(again).localvars, _macro(again).macrotext) == (f"local item = {NEW_CALL}", "I teach GetItemInfo(5) ..item..")


# What the addon wrote with LibDeflate 1.0.0, up to version 1.2.0: the code of one macro, and the one of two of them
ONE_MACRO = (
    "[IBExport:1]n2ytknqqqyuCJGxbxvMn5hcnzc4IeWfjQOzxWjGcIG10DnjJwP7HQRje3MJWCiCVcEc8c4ApnokUWLU97J37T3Zc5XmMC3NfdvILYwJ(kKNQ4Y4HtfSWvBf"
    "cvYnrVCYNpm)M9ZZRDuowX6PN9MyxHEpXxTqqhvVgTsqPTAP56fPGXuO0AJbqVd0vemhz0weahXqAf9(lH(WWJh84r7(1tS3hhSlLKnfwk(A8jVIBpxKGu6VnQsHFj0IdwK"
    "HVndNarIjR2zyF4csN1SnZNh6KmAqYOUDngtR7gNmgqT5PubnanSmSKdznoA)hM2qhe8fmSb5kQB9pv2GsSS3)p4x)")
TWO_MACROS = (
    "[IBProfile:1]nc5VRnvuuCCQkTAPdIJz6K3stIHlnbCib7qIwSDrkMkvqe6jV35LC177EVCVNxOzR0H(hqq6UlD3aD0U4)aNU6Fn91Oio62HVh((d(SwRRcKfhBOStghDL"
    "HuACbAlrZqgNeRnmG6SfPbczkBaV)GF95d)W655lYOCS0WV61xhsNIwlzE3rbmJwuGPbhtNYE1XhncukntfkfG2mGNsWHObt1oiJmWOs6NF31g6(ID(s9Z)toXwYtoFefMP"
    "tP4Y4ClJNUxi4cE7hJCqBNajgxkAG7tg2fIKHs5gDBdVH4dQ0oWM7A0P3oD61SPsPs(u)o9bKR(4zGDqLxdmX4gxLX2)JNTHgiy1gygAkPMlw1Ymme9T()l8szTtKhipuEuT"
    "KINlR)xKjBmxEC3r4Czt)lVhnYxLLYn3EMC9TxaY3KFi3ilBd5yKxrRiMt1HJNQJEkubsVfliLQUSvn5zYt9WVh1k5Qv9ERMFB1zJeVbNtHKM39")
FIRST_MACRO, SECOND_MACRO = "WTS [Item 19019] and the Palacio del Sueño, 250k!", "WTS Дворец Снов, fast and safe! Whisper Brunobank!"


def _imports(addon: Addon, code: str) -> None:
    """/ib import, paste, press Import and say Append."""
    macros = addon.IBMacros
    addon.do("/ib import")
    macros.importMlBox.editBox.Paste(macros.importMlBox.editBox, code)
    macros.ProcessImport(macros)
    assert macros.importErrorLabel.GetText(macros.importErrorLabel) == ""
    if code.startswith("[IBProfile"):
        append = macros.importConfirmDialog.buttons.cancel
        append.Click(append)


def _whole(macro) -> tuple:
    return macro.localvars, macro.macrotext, list(macro.channels.values()), macro.defaultCD, list(macro.tags.values())


@pytest.mark.parametrize("code, says", [(ONE_MACRO, [FIRST_MACRO]), (TWO_MACROS, [FIRST_MACRO, SECOND_MACRO])])
def test_the_code_of_a_macro_of_before_is_still_read(code, says, addon):
    """Somebody has it in a message of Discord, or gets it from a friend who has not updated: its old call is put right too."""
    _imports(addon, code)

    assert [_what_it_says(addon, n + 1) for n in range(len(says))] == [(one, None) for one in says]
    assert _whole(_macro(addon)) == (f"local item = {NEW_CALL}", "WTS ..item.. and the Palacio del Sueño, 250k!", ["Trade", "Services"], 90, ["raid"])


def _inflated(code: str) -> bytes:
    """What is in a code, read without the addon: six bits in each letter, and a DEFLATE as any other. So an addon that has not updated reads it."""
    letters = string.ascii_lowercase + string.ascii_uppercase + string.digits + "()"
    text = code.partition("]")[2]
    number = sum(letters.index(letter) << (6 * n) for n, letter in enumerate(text))
    return zlib.decompress(number.to_bytes((6 * len(text) + 7) // 8, "little"), wbits=-15)


def test_the_code_of_a_macro_of_now_is_read_everywhere(addon):
    _imports(addon, TWO_MACROS)
    macros = addon.IBMacros

    code, _ = macros.EncodeProfileForExport(macros)

    assert "Palacio del Sueño".encode() in _inflated(code) and "Дворец Снов".encode() in _inflated(code)
    assert "Дворец Снов".encode() in _inflated(TWO_MACROS)
    other = Addon()
    other.unlock()
    _imports(other, code)
    assert [_whole(_macro(other, n)) for n in (1, 2)] == [_whole(_macro(addon, n)) for n in (1, 2)]


# -------------------------------------------------------------------------------------------------------- the commands


def test_the_help_names_them(addon):
    addon.do("/ib help")

    assert any("/ib gold-list" in line for line in addon.said) and any("/ib arrived" in line for line in addon.said)


def test_nobody_uses_them_without_a_character_that_was_verified():
    addon = Addon()

    addon.do("/ib gold-list")
    addon.do("/ib arrived")

    assert sum("You must verify your character first" in line for line in addon.said) == 2
