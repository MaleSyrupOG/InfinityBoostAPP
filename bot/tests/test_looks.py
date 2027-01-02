"""One table for the bot (looks.py) with the names, the colours and the icons of the web, read here from its own files.

Covers:
- Each status, each state of a team and each stage is the one of the web, for the staff and for the customers
- Nobody keeps another table: each message had its own, and the same tick was "paid" in one and "finished" in the next
- The words that both sides use for the same thing, in every text of the bot, and the lines of the sum of an order
- No text shouts, no colour is written by hand, and the names of what is shown and pressed have a capital in each word
"""
import ast
import json
import re
from pathlib import Path
from types import SimpleNamespace

import discord
import pytest

import looks
from cogs.applications import SPECIALTIES
from cogs.orders import BalanceView, customer_look
from service_prices import add_total
from views import PaymentSentButton

BOT = Path(__file__).resolve().parents[1]
WEB = BOT.parent / "frontend" / "src" / "utils"  # in the container, the files that checks.yaml puts there
STATUS, STAGES, PAYOUTS = [(WEB / name).read_text(encoding="utf-8") for name in ("status.ts", "boostSteps.ts", "payouts.ts")]
CATEGORIES = (WEB.parent / "services" / "api" / "services.ts").read_text(encoding="utf-8")
SUM, OF_AN_ORDER, OF_A_SEAT = [(WEB.parent / "components" / name).read_text(encoding="utf-8") for name in ("PriceSum.tsx", "OrderModal.tsx", "raids/BuySeat.tsx")]


def _table(name: str) -> str:
    """The body of a table of status.ts."""
    return re.search(rf"^const {name}\b.*?\{{$(.*?)^\}}$", STATUS, re.S | re.M)[1]


def _on_the_web(name: str) -> dict[str, tuple]:
    """Each status with its name, its colour and its icon, if it has one."""
    rows = re.findall(
        r"(\w+): \{ label: '([^']+)', className: 'bg-(\w+)-500/20 text-\3-400'(?:, icon: '([^']+)')? \}", _table(name),
    )
    return {status: (label, getattr(discord.Color, color)(), icon) for status, label, color, icon in rows}


def test_each_status_has_the_name_the_colour_and_the_icon_of_the_web():
    web = _on_the_web("ORDER")

    assert len(web) == 6 and {status: (look.name, look.color, look.icon) for status, look in looks.ORDER.items()} == web
    assert len({look.icon for look in looks.ORDER.values()}) == 6


def test_a_customer_reads_what_a_status_means_for_them_as_on_the_web():
    web = dict(re.findall(r"(\w+): '([^']+)'", _table("CUSTOMER_LABELS")))

    assert looks.FOR_CUSTOMERS == web and "rolling" in web


def test_both_sides_say_the_same_of_an_order_with_nothing_to_pay():
    """One of 0g, or one that waits for its price. The rule of the web is read as it is written in status.ts."""
    rule = re.search(r"^export const nothingToPay = \(order: \{[^}]+\}\) => (.+)$", STATUS, re.M)[1]
    in_python = compile(rule.replace("===", "==").replace("&&", "and"), "status.ts", "eval")

    for status in looks.ORDER:
        for total_gold in (0, 1, 80_000):
            order = {"status": status, "total_gold": total_gold}
            web = eval(in_python, {"order": SimpleNamespace(**order)})
            assert looks.nothing_to_pay(order) is web is (status == "pending" and not total_gold), order
    # Its name is the one of the queue: with the one of the others it would ask for a payment
    assert looks.FOR_CUSTOMERS["nothing_to_pay"] == looks.ORDER["pending"].name != looks.FOR_CUSTOMERS["pending"]


def test_a_team_has_the_names_and_the_colours_of_the_web():
    web = _on_the_web("ASSEMBLY")
    shared = re.findall(r"(\w+): ORDER\.(\w+),", _table("ASSEMBLY"))

    assert {status: (look.name, look.color) for status, look in looks.TEAM.items() if status in web} == {
        status: row[:2] for status, row in web.items()
    }
    assert shared and all(looks.TEAM[status] is looks.ORDER[same] for status, same in shared)
    assert looks.TEAM.keys() == {*web, *dict(shared)}


def test_the_run_of_a_raid_has_the_names_the_colours_and_the_words_of_the_web():
    web = _on_the_web("RUN")
    shared = re.findall(r"(\w+): ORDER\.(\w+),", _table("RUN"))

    assert {status: (look.name, look.color, look.icon) for status, look in looks.RUN.items() if status in web} == web and len(web) == 2
    assert len(shared) == 3 and all(looks.RUN[status] is looks.ORDER[same] for status, same in shared)
    assert looks.RUN.keys() == {*web, *dict(shared)}
    assert looks.RUN_SALES == dict(re.findall(r"(\w+): '([^']+)'", _table("RUN_SALES")))
    assert looks.RUN_FACTION == dict(re.findall(r"(\w+): '([^']+)'", _table("RUN_FACTION")))
    assert looks.RUN_LOOT == re.search(r"^export const runLoot = .*`(.+)`$", STATUS, re.M)[1].replace("${", "{")


def test_the_same_thing_has_the_same_name_on_the_web():
    """Whoever takes no orders was "Unavailable", "Currently Busy" and "away", and a review was "Leave Feedback" and "Rate Now"."""
    assert looks.BOOSTER == _others("booster") == {"available": "Available", "unavailable": "Unavailable"}
    for name in ("LEAVE_A_REVIEW", "CUSTOM_ORDER"):
        assert getattr(looks, name) == re.search(rf"^export const {name} = '(.+)'$", STATUS, re.M)[1], name


def test_what_nobody_takes_back_asks_the_same_on_both_sides():
    """The title, what it says and its button. What changes in each one is filled in where it is asked."""
    asked = re.search(r"^export const QUESTIONS = \{$(.*?)^\}", STATUS, re.S | re.M)[1]
    web = {name: looks.Question(*words) for name, *words in re.findall(r"^  (\w+): \{\s+title: '([^']+)',\s+message: '([^']+)',\s+yes: '([^']+)',?\s+\},$", asked, re.M)}

    assert web == looks.QUESTIONS and len(web) == 3
    assert looks.WITH_NOTES == re.search(r"^export const WITH_NOTES = '(.+)'$", STATUS, re.M)[1]


def test_what_a_booster_does_is_called_as_the_services():
    names = dict(re.findall(r"^  (\w+): '([^']+)',$", re.search(r"^export const CATEGORY_DISPLAY.*?^\}", CATEGORIES, re.S | re.M)[0], re.M))

    assert {one: name for one, (name, _) in SPECIALTIES.items()} == {one: names[one.upper()] for one in SPECIALTIES} and len(SPECIALTIES) == 5


def _others(kind: str) -> dict[str, str]:
    """The names of the states of what is not an order, in status.ts."""
    rows = re.search(rf"^  {kind}: \{{$(.*?)^  \}},$", STATUS, re.S | re.M)[1]
    return dict(re.findall(r"(\w+): \{ label: '([^']+)'", rows))


def test_who_boosts_in_a_run_is_as_on_the_web():
    assert looks.SIGNUP == _others("signup") and "declined" in looks.SIGNUP


def test_what_a_dispute_is_about_is_as_on_the_web():
    rows = re.search(r"^export const DISPUTE_CATEGORIES\b.*?\{$(.*?)^\}$", STATUS, re.S | re.M)[1]

    assert looks.DISPUTE_CATEGORIES == dict(re.findall(r"(\w+): '([^']+)'", rows)) and len(looks.DISPUTE_CATEGORIES) == 8


def test_a_payout_is_as_on_the_web():
    """A code that was ready was "Pending" here, and a wrong amount was flagged there."""
    assert looks.PAYOUT == _others("payout") and "expired" in looks.PAYOUT
    said = re.search(r"^export const WRONG_AMOUNT = \{$(.*?)^\}$", PAYOUTS, re.S | re.M)[1]
    assert looks.WRONG_AMOUNT == dict(re.findall(r"(\w+): '([^']+)'", said)) and len(looks.WRONG_AMOUNT) == 4
    assert looks.PAYOUT_CODE == re.search(r"PAY-\w+", PAYOUTS)[0]


def test_what_a_booster_earns_is_as_on_the_web():
    assert looks.EARNING == _others("earning") == {"not_done": "Not done yet", "pending": "Not paid yet", "confirmed": "Paid"}


def test_the_commission_of_an_order_is_as_on_the_web():
    """"Confirmed" was an order in progress on one side, and what an advertiser was still owed was "Unpaid" on the other."""
    assert looks.COMMISSION == _others("commission") == {"not_done": "Not done yet", "waiting": "Waiting to be paid", "paid": "Paid"}


def _coloured(kind: str) -> dict[str, tuple]:
    """The names and the colours of the states of what is not an order. Grey has another name in Discord."""
    rows = re.search(rf"^  {kind}: \{{$(.*?)^  \}},$", STATUS, re.S | re.M)[1]
    found = re.findall(r"(\w+): \{ label: '([^']+)', className: 'bg-(\w+)-500/20 text-\3-400' \}", rows)
    return {state: (name, discord.Color.greyple() if color == "gray" else getattr(discord.Color, color)()) for state, name, color in found}


def test_a_refund_is_as_on_the_web():
    """The customer read "Awaiting your confirmation" here and "Awaiting customer confirmation" there."""
    assert looks.REFUND == _others("refund") and looks.REFUND["awaiting_confirmation"] == "Awaiting Confirmation"


def test_a_customer_reads_as_on_the_web_an_order_that_gave_back_a_part():
    """It is a completed order. The rule of the web is read as it is written in status.ts."""
    rule = re.search(r"^const gaveBackAPart = \(order: WithRefund\) => (.+)$", STATUS, re.M)[1]
    for there, here in (("?.", "."), ("!==", "!="), ("===", "=="), ("&&", "and")):
        rule = rule.replace(there, here)
    on_the_web = compile(rule, "status.ts", "eval")

    for status in ("completed", "cancelled"):
        for refund in ("pending", "awaiting_confirmation", "expired", "refunded"):
            hidden = eval(on_the_web, {"order": SimpleNamespace(status=status, refund=SimpleNamespace(status=refund))})
            _, reads = customer_look({"status": status, "total_gold": 5, "refund": {"status": refund}})
            assert reads == (looks.ORDER[status].name if hidden else f"{looks.ORDER[status].name} · {looks.REFUND[refund]}")
            assert hidden is (status == "completed" and refund == "refunded")


def test_an_order_that_takes_too_long_is_as_on_the_web():
    web = _coloured("sla")

    assert {state: (look.name, look.color) for state, look in looks.TIME_LIMIT.items()} == {state: web[state] for state in ("warning", "critical", "breached")}
    assert web.keys() - looks.TIME_LIMIT.keys() == {"resolved"}  # Discord only speaks of the ones that go on


def test_the_end_of_a_dispute_is_as_on_the_web():
    assert looks.DISPUTE_END == _coloured("resolution") and len(looks.DISPUTE_END) == 7
    assert looks.DISPUTE_END["no_action"] == ("No Action Needed", discord.Color.greyple())


def test_a_customer_says_with_the_same_words_that_they_sent_the_gold():
    """The web asked to mark a payment as submitted, and its question was another one."""
    for name in ("SENT_THE_GOLD", "ARE_YOU_SURE", "YES_SENT"):
        there = re.search(rf"""^export const {name} = (?:\(number: string\) => )?(['"`])(.+)\1$""", STATUS, re.M)[2]
        assert getattr(looks, name) == there.replace("${", "{"), name
    assert PaymentSentButton.LABEL == looks.SENT_THE_GOLD == "I Sent the Gold"


def test_nobody_is_told_to_mark_a_payment():
    """The page of an order has a button with that name, and nothing that is called "mark"."""
    gone = r"\b[Mm]ark (it|the payment)\b|been marked as sent"

    assert [(path.name, text) for path in SOURCES for text in _texts(path) if re.search(gone, text)] == []


def test_no_text_sends_a_booster_to_a_page_that_is_gone():
    """Assigned is the first group of My Orders, and Rolling the one of Available Orders."""
    gone = r"booster/(assigned|rolling)|\b[Ii]n (Assigned|Rolling)\b|(your|no) assigned orders"

    assert [(path.name, text) for path in SOURCES for text in _texts(path) if re.search(gone, text)] == []


def test_each_stage_has_the_name_and_the_icon_of_the_web():
    web = {
        value: (label, json.loads(f'"{icon}"'))
        for value, label, icon in re.findall(r"value: '(\w+)', label: '([^']+)', icon: '([^']+)'", STAGES)
    }
    completed = web.pop("completed")  # the order has that status then

    assert len(web) == 6 and looks.STAGES == web
    assert completed == (looks.ORDER["completed"].name, looks.ORDER["completed"].icon)
    # The tick is of the payment alone: it was the last stage too, and an order that had ended
    assert [name for name, icon in [*web.values(), completed] if icon == looks.ORDER["confirmed"].icon] == []
    # Where an order is being done it has its icon, and not its name: "In Progress" said nothing of where it is
    assert looks.STAGES["in_progress"] == ("Boosting", looks.ORDER["in_progress"].icon)
    assert not {name for name, _ in web.values()} & {look.name for look in looks.ORDER.values()}


def test_a_status_that_the_bot_does_not_know_stays_readable():
    assert looks.of("on_hold")[:2] == ("On Hold", "•")


# --------------------------------------------------------------------------------------------- every text of the bot

SOURCES = sorted(path for path in BOT.rglob("*.py") if "tests" not in path.parts)


def _texts(path: Path) -> list[str]:
    """What people can read of a file: neither its comments and docstrings, nor what goes to the log or to the backend."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    hidden = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
            hidden.add(body[0].value)
        if isinstance(node, ast.Call) and (
            getattr(getattr(node.func, "value", None), "id", None) == "logger" or getattr(node.func, "attr", None) == "json_response"
        ):
            hidden |= set(ast.walk(node))
    return [
        node.value for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node not in hidden
    ]


def test_nobody_keeps_another_table():
    own = {
        path.name: found for path in SOURCES if path.name != "looks.py"
        and (found := re.findall(r"""["'](?:in_progress|confirmed)["']: ["'(d]\S*""", path.read_text(encoding="utf-8")))
    }

    assert own == {}


@pytest.mark.parametrize("instead_of, says", [
    # A team and its leader, never a group, a party nor a lead. "Group" is a word of the game too: the addon, /invite and the Group Finder there
    (r"\b[Gg]roups?\b(?! invite)(?! Inviter)(?! Finder)|\bparty\b|\bLead\b|\blead booster", "Team and Leader"),
    (r"\bPayment Alt\b|\bpayment alt\b|/set-payment-alt", "Payout Character and /set-payout-alt"),
    (r"admin dashboard|Command Center", "admin panel"),
    (r"Your Earnings|Your share|Estimated Payout|Booster Earnings", "Your Payout"),
    (r"Verification Code|verification code", "Payout Code"),
    (r"Total Gold Earned", "Value of Completed Orders"),
    # A payment is what a customer sends, and a payout what the platform sends
    (r"\b(Booster|Advertiser) Pays\b", "Booster Payouts and Advertiser Payouts"),
    (r"Currently Busy|Available Now|\baway\b", "Available and Unavailable"),
    (r"\bfeedback\b|[Ll]eave Feedback|Rate Now", "Leave a Review"),
    (r"\[Custom( Order)?\]|Unknown Service|Boost Service", "Custom Order"),
    (r"Payment Pref|payment method\b", "Payout Preference"),
    (r"PAY-X|Amount Disputed|Pending Payouts|[Ee]nter Code\b|/my-earnings", "the words of the payouts of the web"),
    (r"To Be Discussed", "Price TBD"),
    (r"\d ?% cut", "the rate that the API gives"),
    (r"\b[Yy]our [Cc]ut\b", "Commission"),
    (r"Create Order\b", "Browse Services or Custom Order"),
    (r"\bAPI\b(?! client)|Could not reach|[Tt]ry again later|Failed to (?!submit application)", "NO_ANSWER of talk.py, and what was not saved"),
    (r"\b[Ss]taff\b", "an admin, or the boosters and the admins"),
    (r"\b[Ss]lots?\b", "a place in a team, and a spot in a raid run"),
    (r"[Tt]racking (update|step)|[Cc]urrent [Ss]tep|boost step", "Stage"),
    (r"guidelines|[Cc]ontact an admin|permission to use|role required|[Oo]nly staff", "an admin with /ticket, and RoleNeeded"),
    (r"\[Admin\]|\((Advertiser|Staff)\b", "(admins) or (advertisers)"),
    (r"\b[Ss]trings?\b|\bBuyers\b|\bTargets\b", "Code and Customers"),
    (r"\bin-game\b", "in the game"),
    (r"Verification Token|Code of the (Order|payment)|the code of your order", "Payment Code"),
    (r"Total Gold\b|Total Price", "Total"),
    (r"View on website|Web Dashboard|Open it on the website", "On the Website, with the name of the page"),
    (r"Payout Phase|Recovery Scan|Flagged|fully loaded", "a plain sentence"),
    (r"\bSelect an? ", "Choose a"),
    (r"\bLeft to Pay\b|\bUse (Affiliate|Milestone) Balance", "You Pay before they order, Total after it, and Use My ..."),
], ids=lambda value: value if len(value) < 40 else "")
def test_a_thing_has_one_name(instead_of, says):
    """Each name is the one of the web. What is not for people has no space and is in lower case: a path, a key."""
    found = [
        (path.name, text) for path in SOURCES for text in _texts(path)
        if re.search(instead_of, text) and (re.search(r"\s", text) or text != text.lower())
        and "Group Assembly" not in text  # the title of before, to find the messages that have it
    ]

    assert found == [], says


def test_what_comes_off_an_order_and_what_they_pay_have_the_names_of_the_web():
    """A name of a line has a capital in each word here, and only in the first one there. The first line is another one: the
    web begins with "Service" or "Seat" and has the sale and the item in lines apart. In a message those two name what was bought, and Price is all of it."""
    quote = {
        "price": 100_000, "to_pay": 60_000, "loyalty_discount_gold": 5000, "loyalty_discount_display": "Gold discount (5%)",
        "affiliate_balance": 40_000, "loyalty_balance": 20_000, "affiliate_balance_used": 25_000, "loyalty_balance_used": 10_000,
    }
    embed = discord.Embed()
    add_total(embed, {**quote, "total_gold": quote["to_pay"]}, "You Pay")
    names = [field.name for field in embed.fields]

    assert names == ["Price", "Gold Discount (5%)", "Affiliate Balance", "Milestone Balance", "You Pay"]
    assert re.search(r"<dt>(You \w+)</dt>", SUM)[1].lower() == names[-1].lower()
    for window in (OF_AN_ORDER, OF_A_SEAT):
        assert re.findall(r"\['(\w+ balance)', -", window) == [name.capitalize() for name in names[2:4]]
    ticks = re.search(r"(Use my \{name\} balance) \(", SUM)[1]
    view = BalanceView(None, {"name": "A key"}, {}, quote)
    assert [button.label.split(" (")[0].lower() for button in view.children[:2]] == [ticks.format(name=name).lower() for name in ("affiliate", "milestone")]


# What a player reads in the chat of the game is written as they write there, and the form to join has the words of the web
OF_THE_GAME, OF_THE_WEB = ("order_export.py", "macro_export.py"), ("apply_form.py",)


def test_no_text_shouts():
    found = [
        (path.name, text) for path in SOURCES if path.name not in (*OF_THE_GAME, *OF_THE_WEB, "main.py") for text in _texts(path)
        if re.search(r"!(\s|$|\*)", text) or "successfully" in text
    ]
    found += [(path.name, text) for path in SOURCES if path.name == "main.py" for text in _texts(path) if re.search(r"\w!(\s|$)", text)]

    assert found == []


def test_no_colour_is_written_by_hand():
    """Two golds and two oranges were not the ones of the table. A tier has the colour that the API gives."""
    found = [(path.name, line.strip()) for path in SOURCES for line in path.read_text(encoding="utf-8").splitlines() if re.search(r"0x[0-9A-Fa-f]{6}|[\"']#[0-9A-Fa-f]{6}", line)]

    assert found == []


def test_what_happened_has_the_icon_of_the_table():
    """A tick, a cross and a clock were written by hand in some titles, each one with the colour that somebody chose."""
    found = [
        (path.name, text) for path in SOURCES for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "Embed"
        for word in node.keywords if word.arg == "title" for text in _written(word.value)[:1] if re.match("[✅❌⏰⚠🚨🎲↩]", text)
    ]

    assert found == []


SMALL = {"a", "an", "the", "of", "to", "for", "in", "on", "or", "and", "with", "by", "at", "from"}


def _titles(path: Path) -> list[str]:
    """The titles of the messages and of the forms, and the names of the fields and of the buttons, if they are written there."""
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, (ast.Call, ast.ClassDef)):
            continue
        called = getattr(node.func, "attr", getattr(node.func, "id", "")) if isinstance(node, ast.Call) else "Modal"
        if called == "heading":  # looks.heading("price_set", "Price Set")
            found.append(node.args[1])
        names = {"add_field": ("name",), "Embed": ("title",), "Modal": ("title",), "Button": ("label",), "button": ("label",), "TextInput": ("label",), "_add": ()}.get(called, ())
        found += [word.value for word in node.keywords if word.arg in names]
        if called == "_add":  # of BalanceView: the label is the first
            found.append(node.args[0])
    return [text for value in found for text in _written(value) if re.search("[A-Za-z]", text)]


def _written(value: ast.expr) -> list[str]:
    """What is written of it there, without what is filled in."""
    if isinstance(value, ast.Constant):
        return [value.value] if isinstance(value.value, str) else []
    parts = {ast.JoinedStr: lambda: value.values, ast.IfExp: lambda: [value.body, value.orelse], ast.BinOp: lambda: [value.left, value.right]}.get(type(value), list)()
    return [text for part in parts for text in _written(part)]


def test_what_is_a_name_has_capitals():
    """The raid runs keep the ones of their page, and what the form to join asks has the words of the web."""
    of_the_runs = {"run_buttons.py", "night_buttons.py", "seat_buttons.py", "raid_embed.py", "talk.py"}
    found = [
        (path.name, title) for path in SOURCES if path.name not in (*of_the_runs, *OF_THE_WEB, "specialties.py") for title in _titles(path)
        if not title.endswith("?")  # a question of a form
        and [word for word in re.findall(r"(?<![\w/`.'])[a-z][a-z']+", re.sub(r"\(.*?\)|`.*?`|/[a-z\-]+", "", title)) if word not in SMALL]
    ]

    assert found == []


def test_the_links_are_the_ones_of_the_settings():
    """In a copy of the app they led to the real site, and one invitation to nowhere."""
    found = [
        (path.name, text) for path in SOURCES if path.name != "config.py" for text in _texts(path)
        if re.search(r"infinityboost\.me|discord\.gg", text)
    ]

    assert found == []


def test_a_customer_reads_the_same_before_they_pay_a_seat():
    """What is said of the gold that does not come back cannot be another thing on each side."""
    listed = re.search(r"^export const BEFORE_A_SEAT = \[\n(.+?)\n\]", STATUS, re.M | re.S)[1]

    assert list(looks.BEFORE_A_SEAT) == re.findall(r"^  '(.+)',$", listed, re.M) and len(looks.BEFORE_A_SEAT) == 5
    for name in ("WHO_GETS_WHAT", "CANCEL_SEAT", "CANNOT_COME", "WAIT_FOR_A_SEAT", "SALES_ARE_CLOSED"):
        assert getattr(looks, name) == re.search(rf"""^export const {name} = (['"])(.+)\1$""", STATUS, re.M)[2], name
