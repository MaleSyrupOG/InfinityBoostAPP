"""/report-session and /log-trades: what the addon exports goes to the audit channel of the staff.

Who can use them is in test_who_can_use.py. The text comes from the clipboard of somebody: a number that is not one is refused
with a message, and what is written in it is shown as text. Both are of the character that they linked, and whoever sends one reads
if it did not get to the staff.
"""
import base64
import json
from types import SimpleNamespace

import pytest

from cogs.addon_imports import AddonImportsCog
from config import Config
from tests.fakes import FakeChannel, FakeMember, FakeReply, embed_fields, forbidden

STATS, TRADES = AddonImportsCog.report_session, AddonImportsCog.log_trades
WHOSE = {"version": 1, "character": "Thrall", "realm": "Draenor"}
NUMBERS = {"macros_today": 12, "macros_total": 340, "gold_sent_today": 5000, "gold_sent_total": 1_250_000}
# The game counts the gold of a trade in copper, and so does the export: 7,000g and 2,000g
TRADE = {"partner": "Jaina", "gold_in": 70_000_000, "gold_out": 20_000_000, "items": [], "timestamp": 0}
HIDDEN = "[Draenor](https://a.test)"


def pasted(command, **data) -> str:
    """As the addon writes it. NaN and Infinity are no JSON, and Python reads them all the same."""
    prefix = "IBStats" if command is STATS else "IBTrades"
    return f"[{prefix}:1]" + base64.b64encode(json.dumps({**WHOSE, **data}).encode()).decode()


@pytest.fixture
def paste(fake_bot, fake_guild, monkeypatch):
    """Use the command with a text. What the person reads, and what reaches the staff."""
    monkeypatch.setattr(Config, "AUDIT_LOG_CHANNEL_ID", 80)
    audit = fake_guild.add_channel(FakeChannel(80, "audit"))
    fake_bot.api_client = SimpleNamespace(session=SimpleNamespace(
        get=lambda url: FakeReply(200, {"character_name": "Thrall", "character_realm": "Draenor"}),
    ))
    member = FakeMember(111, "Ana", role_ids=(50,))
    member.display_avatar = SimpleNamespace(url="https://cdn.test/avatar.png")

    async def run(command, text: str) -> tuple[str, list]:
        said = []

        async def defer(**kwargs):
            assert kwargs["ephemeral"]

        async def send(content, **kwargs):
            assert kwargs["ephemeral"]
            said.append(content)
        await command.callback(AddonImportsCog(fake_bot), SimpleNamespace(
            user=member, response=SimpleNamespace(defer=defer), followup=SimpleNamespace(send=send),
        ), text)
        answer, = said
        assert len(answer) <= 2000
        return answer, [message.embed for message in audit.sent]
    return run


async def test_the_staff_gets_the_session(paste):
    said, (embed,) = await paste(STATS, pasted(STATS, **NUMBERS))

    assert said == "Your session stats are sent to the admins."
    assert embed_fields(embed) == {
        "Character": "Thrall-Draenor", "Macros Today": "12", "Macros Total": "340", "Gold Sent Today": "5,000g",
        "Gold Sent Total": "1,250,000g",
    }


async def test_the_staff_gets_the_trades(paste):
    said, (embed,) = await paste(TRADES, pasted(TRADES, trades=[TRADE, {**TRADE, "gold_in": 0, "gold_out": 90_000_000}]))

    assert said == "Your trade log is sent to the admins: 2 trades."
    assert embed_fields(embed) == {
        "Character": "Thrall-Draenor", "Trades": "2", "Gold In": "7,000g", "Gold Out": "11,000g", "Net": "-4,000g",
    }


async def test_the_silver_of_the_trades_is_added_before_it_is_left_out(paste):
    """Three trades of 50 silver are 1 gold, and what was given is never one gold more than it was."""
    trade = {**TRADE, "gold_in": 0, "gold_out": 5_000}

    _, (embed,) = await paste(TRADES, pasted(TRADES, trades=[trade] * 3))

    fields = embed_fields(embed)
    assert (fields["Gold In"], fields["Gold Out"], fields["Net"]) == ("0g", "1g", "-1g")


@pytest.mark.parametrize("command, sent", [(STATS, "session stats"), (TRADES, "trade log")], ids=["session", "trades"])
@pytest.mark.parametrize("why", ["it is not set", "it is not there", "the bot cannot write in it"])
async def test_whoever_sends_it_reads_that_the_staff_did_not_get_it(why, command, sent, paste, fake_guild, monkeypatch):
    """Both of them said that it was submitted, and nobody got it."""
    if why == "it is not set":
        monkeypatch.setattr(Config, "AUDIT_LOG_CHANNEL_ID", 0)
    elif why == "it is not there":
        fake_guild.channels[80].deleted = True
    else:
        async def refused(*args, **kwargs):
            raise forbidden()
        monkeypatch.setattr(fake_guild.channels[80], "send", refused)

    said, there = await paste(command, pasted(command, **NUMBERS, trades=[TRADE]))

    assert there == [] and said == (
        f"Your {sent} could not be sent to the admins: their channel is not set up, or I cannot write in it. Tell them with `/ticket`."
    )


async def test_a_number_that_the_addon_does_not_write_is_zero_and_a_large_one_has_its_exponent(paste):
    """Lua writes 1e+15 from there on."""
    _, (embed,) = await paste(STATS, pasted(STATS, gold_sent_total=1e14))

    fields = embed_fields(embed)
    assert (fields["Macros Today"], fields["Gold Sent Total"]) == ("0", "100,000,000,000,000g")


WRONG = {
    "a word": "a lot", "nothing": None, "true": True, "a list": [5], "negative": -1, "not a number": float("nan"),
    "without end": float("inf"), "with thousands of digits": 10**4000,
}


@pytest.mark.parametrize("value", WRONG.values(), ids=WRONG)
@pytest.mark.parametrize("field", NUMBERS)
async def test_a_number_of_the_session_that_is_not_one(field, value, paste):
    said, sent = await paste(STATS, pasted(STATS, **{**NUMBERS, field: value}))

    assert sent == [] and said == (
        f"The number in `{field}` is not right: it has to be 0 or more. Copy the code again from `/ib stats export`."
    )


@pytest.mark.parametrize("value", WRONG.values(), ids=WRONG)
@pytest.mark.parametrize("field", ["gold_in", "gold_out"])
async def test_a_number_of_a_trade_that_is_not_one(field, value, paste):
    said, sent = await paste(TRADES, pasted(TRADES, trades=[TRADE, {**TRADE, field: value}]))

    assert sent == [] and said == (
        f"The number in `{field}` is not right: it has to be 0 or more. Copy the code again from `/ib tradelog export`."
    )


@pytest.mark.parametrize("trades", ["many", 5, {"gold_in": 5}, [5], ["one"], [None], [TRADE, []]], ids=str)
async def test_trades_that_are_not_trades(trades, paste):
    assert await paste(TRADES, pasted(TRADES, trades=trades)) == (
        "This is not the code of `/ib tradelog export`, which starts with `[IBTrades:1]`.", [],
    )


async def test_an_export_without_trades(paste):
    assert await paste(TRADES, pasted(TRADES, trades=[])) == ("There are no trades in this code.", [])


@pytest.mark.parametrize("command, prefix, export", [
    (STATS, "IBStats", "/ib stats export"), (TRADES, "IBTrades", "/ib tradelog export"),
], ids=["session", "trades"])
@pytest.mark.parametrize("inside", ["[]", "5", '"text"', "null", "{", ""])
async def test_a_text_that_is_not_an_export(command, prefix, export, inside, paste):
    text = f"[{prefix}:1]" + base64.b64encode(inside.encode()).decode()

    for one in (text, "hello", f"[{prefix}:1]áé"):
        assert await paste(command, one) == (f"This is not the code of `{export}`, which starts with `[{prefix}:1]`.", [])


@pytest.mark.parametrize("command", [STATS, TRADES], ids=["session", "trades"])
async def test_what_is_written_in_it_is_shown_as_text(command, paste):
    """The realm is whatever is in the text, and the staff reads it."""
    _, (embed,) = await paste(command, pasted(command, realm=HIDDEN + "x" * 3000, trades=[TRADE]))

    shown = embed_fields(embed)["Character"]
    assert shown.startswith(r"Thrall-[Draenor]\(https://a.test)") and len(shown) <= 1024


@pytest.mark.parametrize("command, what", [(STATS, "stats"), (TRADES, "trades")], ids=["session", "trades"])
async def test_what_is_of_another_character_is_refused(command, what, paste):
    said, sent = await paste(command, pasted(command, character=HIDDEN + "x" * 3000, trades=[TRADE]))

    assert sent == [] and said.startswith(rf"These {what} are of **[Draenor]\(https://a.test)")
    assert said.endswith("and your linked character is **Thrall**.")
