"""An advertiser collects the gold of their customer, in Discord: who is paid, what each one can say of it, and what an admin writes down.

Covers:
- The payment ticket says who really receives the gold, in the words of the web, and calls no admin while they have nothing to do. When
  an admin collects the order instead, or its customer says that they paid, the ticket says it. If the bot was off then, it finds it
  in its check of the orders, and says it once
- "I Sent the Gold" and "I Had Already Paid": who can press them, what they send, what they answer, and that they work after a restart
- /my-status, Payment Info and the message of a cancellation say where the gold is, and nobody but its advertiser reads the commission
- /book-order with `collect`, /hand-over in each state and without a number, /my-ad-orders and /ad-earnings
- /admin confirm asks who gave the gold, /admin refund waits for all of it, and /admin payments and /admin cancel say what was kept

What the API answers is in backend/tests/test_advertiser_collects.py, and the whole way of the gold in local/bot_check.py.
"""
from datetime import datetime, timezone
from types import SimpleNamespace

import discord
import pytest

import views
import webhook_handlers
from cogs.admin import AdminCog
from cogs.advertiser import Advertiser, BookOrderModal
from cogs.orders import OrdersCog
from config import Config
from tests.fakes import FakeMember, embed_fields, iso_in
from tests.test_gold_windows import button, window  # noqa: F401  a fixture
from tests.test_same_actions import click, hook, pay, quick  # noqa: F401  fixtures
from tests.test_sent_gold import buttons, one_pass, ticket, waiting  # noqa: F401  fixtures

NUMBER = "WOW-0001"
SENT, ALREADY = f"payment:sent:{NUMBER}:222", f"payment:already:{NUMBER}:222"
PAGE = f"[your order page](https://app.test/lookup?order={NUMBER})"
BANK = {"character": "Brunobank", "realm": "Ragnaros", "region": "eu", "faction": "horde"}
VAULT = {"character": "Goldvault", "realm": "Draenor", "region": "eu", "faction": "horde"}

# collected_by, as the API gives it: they collect it, they have the gold, or an admin collects it since then
COLLECTS = {"name": "Bruno", "has": 0, "before": None, "until": None, "can_say_paid": False}
BEFORE, UNTIL, OVER = iso_in(3600 * 20), "2026-12-28T18:06:00", iso_in(-3600)
HAS_IT = {**COLLECTS, "has": 100_000, "before": BEFORE}
MOVED = {**COLLECTS, "until": UNTIL, "can_say_paid": True}

TO_PAY = {
    "order_number": NUMBER, "left": 100_000, "pay_to": BANK, "code": "PAY-7F3K9Q2M", "is_sent": False, "waits": False, "collected_by": COLLECTS,
}
PAID = {**TO_PAY, "left": 0, "pay_to": None, "code": None, "is_sent": True, "collected_by": HAS_IT}
TO_AN_ADMIN = {**TO_PAY, "pay_to": VAULT, "collected_by": MOVED}


def at(iso: str) -> str:
    return f"<t:{int(datetime.fromisoformat(iso).replace(tzinfo=timezone.utc).timestamp())}:f>"


HANDS_IT = f"Bruno hands your gold to an admin, and has until {at(BEFORE)}. Your order starts then, and you'll be notified. If it has not started " \
           "by then, tell us with `/ticket`. You can also cancel it: an admin gives your gold back to you when Bruno hands it over."
COMES_BACK = "Bruno has your 100,000g. They hand it to an admin, and an admin gives it back to you in the game, with a code to confirm that you have " \
             "it. If it takes more than a day, tell us with `/ticket`."
IF_THEY_PAID = f"Until {at(UNTIL)} this order was paid to Bruno. If you had paid them already, do not pay again: press **I Had Already Paid**."
HOW = (
    "1. Trade **100,000g** to **Brunobank-Ragnaros** (EU Horde), the character of Bruno, your advertiser\n"
    "2. Whisper your payment code `PAY-7F3K9Q2M` during the trade\n"
    f"3. Press **I Sent the Gold** below, or on {PAGE}\n"
    "4. Bruno hands it to an admin, and your order starts then. Pay only this amount, and only to this character"
)


# --------------------------------------------------------------------------------------------- the payment ticket


async def test_the_payment_ticket_says_that_the_advertiser_is_paid(pay):  # noqa: F811
    channel = await pay(TO_PAY)

    message, = channel.sent  # and no admin is called: they have nothing to do yet
    assert embed_fields(message.embed)["📋 How to Pay"] == HOW and buttons(message) == [SENT]


async def test_a_payment_that_was_said_before_the_ticket_opened(pay):  # noqa: F811
    """On the web. Nobody asks for that gold again."""
    channel = await pay(PAID)

    message, = channel.sent
    fields = embed_fields(message.embed)
    assert fields["Paid to Bruno"] == HANDS_IT and "📋 How to Pay" not in fields and message.view is None


@pytest.fixture
def told(hook, ticket, fake_api, make_order):  # noqa: F811
    """The backend says that the payment of an order changed. What its ticket says then."""
    async def tell(payment, not_to=None, **order):
        order = {"status": "pending", "gold_paid": 0, "discord_channel_id": "77", "payment_due_at": None, **order}
        fake_api.responses.update(get_order=make_order(**order), get_payment=payment)
        answer = await hook(webhook_handlers.handle_payment_details, order_number=NUMBER, **({"not_to": not_to} if not_to else {}))
        assert answer == (200, {"success": True, "delivered": bool(ticket.sent)})
        return ticket.sent[-1] if ticket.sent else None
    return tell


async def test_the_ticket_says_that_an_admin_collects_it_now(told):
    said = await told(TO_AN_ADMIN, "Brunobank-Ragnaros")

    fields = embed_fields(said.embed)
    assert (said.content, said.embed.title) == ("<@222>", "Another Character Receives Your Gold")
    assert said.embed.description == f"Order **{NUMBER}** is paid to **Goldvault-Draenor** (EU Horde) now, and not to Brunobank-Ragnaros."
    assert fields["Had You Already Paid?"] == IF_THEY_PAID and buttons(said) == [SENT, ALREADY]
    assert fields["📋 How to Pay"].startswith("1. Trade **100,000g** to **Goldvault-Draenor** (EU Horde)\n") and "An admin will confirm it" in fields["📋 How to Pay"]


async def test_the_ticket_says_not_to_pay_them_when_nobody_else_can_be_paid(told):
    said = await told({**TO_AN_ADMIN, "pay_to": None, "waits": True}, "Brunobank-Ragnaros")

    assert said.embed.description == (
        f"Do not pay Brunobank-Ragnaros for order **{NUMBER}**. An admin will tell you which character receives the gold.")
    assert embed_fields(said.embed)["📋 How to Pay"].startswith("1. Wait here: an admin will tell you which character receives the gold")
    assert buttons(said) == [ALREADY]


async def test_the_character_that_was_missing_comes_with_what_to_do_if_they_had_paid(told):
    """The list had none when an admin took the order, and it has one now."""
    said = await told(TO_AN_ADMIN)

    assert (said.embed.title, embed_fields(said.embed)["Had You Already Paid?"]) == ("Where to Send Your Gold", IF_THEY_PAID)
    assert buttons(said) == [SENT, ALREADY]


async def test_the_rest_is_paid_to_the_admin_who_has_a_part(told):
    said = await told({**TO_AN_ADMIN, "left": 70_000, "collected_by": {**MOVED, "can_say_paid": False}}, "Bruno", gold_paid=30_000)

    assert said.embed.description.endswith("now, and not to Bruno.") and "Had You Already Paid?" not in embed_fields(said.embed)
    assert "Trade **70,000g** to **Goldvault-Draenor**" in str(said.embed.to_dict()) and buttons(said) == [SENT]


async def test_the_ticket_says_that_its_customer_paid(told):
    """On the web, with the button or as an admin says it. Nobody is called."""
    said = await told(PAID)

    assert (said.content, said.embed.title, said.embed.description, said.view) == (None, "Paid to Bruno", HANDS_IT, None)


@pytest.mark.parametrize("who, order, text", [
    ({**HAS_IT, "before": OVER}, {}, f"Bruno had until {at(OVER)} to hand your gold to an admin. Tell us with `/ticket`. Your order starts when an "
                                     "admin has it, and you'll be notified. You can also cancel it: an admin gives your gold back to you when Bruno "
                                     "hands it over."),
    (HAS_IT, {"status": "cancelled"}, COMES_BACK),
], ids=["they are late", "it was cancelled"])
async def test_where_the_gold_is_depends_on_how_the_order_is(who, order, text, told):
    assert (await told({**PAID, "collected_by": who}, **order)).embed.description == text


async def test_an_ordinary_payment_that_was_sent_says_nothing_new(told):
    assert await told({**PAID, "collected_by": None}, "Brunobank-Ragnaros") is None


async def test_an_open_ticket_without_the_button_gets_the_one_of_its_advertiser(one_pass, ticket, make_order):  # noqa: F811
    await one_pass(waiting(make_order, collected_by=COLLECTS))

    said, = ticket.sent
    assert "press the button: Bruno hands your gold to an admin, and your order starts then." in said.embed.description
    assert "an admin will check it" not in said.embed.description


@pytest.fixture
async def says_bruno(ticket):  # noqa: F811
    """The ticket says to pay Bruno, with the button that says that it was sent."""
    await ticket.send(embed=discord.Embed(title=f"💰 Payment Required: {NUMBER}"), view=views.PaymentSentView(NUMBER, "222"))
    return ticket


NOBODY_YET = {**TO_AN_ADMIN, "pay_to": None, "waits": True}
A_PART = {**MOVED, "can_say_paid": False}


@pytest.mark.parametrize("payment, order, says, has", [
    (TO_AN_ADMIN, {"collected_by": MOVED}, "is paid to **Goldvault-Draenor** (EU Horde) now, and not to Bruno.", [SENT, ALREADY]),
    (NOBODY_YET, {"collected_by": MOVED, "asks_for_gold": False}, f"Do not pay Bruno for order **{NUMBER}**.", [ALREADY]),
    ({**TO_AN_ADMIN, "left": 70_000, "collected_by": A_PART}, {"collected_by": A_PART, "gold_paid": 30_000}, "now, and not to Bruno.", [SENT]),
], ids=["an admin receives it", "nobody receives it yet", "its customer paid an admin a part"])
async def test_a_ticket_that_nobody_told_says_who_is_paid_now(payment, order, says, has, one_pass, says_bruno, booster_cog, fake_api, make_order):  # noqa: F811
    """The bot was off when an admin took the order, and the backend says it once. Without this its customer would go on paying Bruno."""
    due = None if payment is NOBODY_YET or order.get("gold_paid") else BEFORE
    fake_api.responses.update(get_payment=payment, get_order=make_order(status="pending", **{"gold_paid": 0, **order}, payment_due_at=due))

    await one_pass(waiting(make_order, **order))

    _, said = says_bruno.sent
    assert (said.content, said.embed.title) == ("<@222>", "Another Character Receives Your Gold")
    assert says in said.embed.description and buttons(said) == has
    assert (due is not None) == ("Pay Before" in embed_fields(said.embed))  # the list of the orders does not have it

    await one_pass(waiting(make_order, **order))
    booster_cog._with_button.clear()  # the bot restarts: it reads the ticket again
    booster_cog._says_who_is_paid.clear()
    await one_pass(waiting(make_order, **order))
    assert len(says_bruno.sent) == 2


async def test_a_ticket_that_was_told_is_not_told_again(told, one_pass, says_bruno, make_order):  # noqa: F811
    await told(TO_AN_ADMIN, "Brunobank-Ragnaros")

    await one_pass(waiting(make_order, collected_by=MOVED))

    assert len(says_bruno.sent) == 2


@pytest.mark.parametrize("payment, who", [
    (TO_PAY, COLLECTS), (TO_AN_ADMIN, {**MOVED, "until": iso_in(-20)}), (PAID, {**HAS_IT, "until": UNTIL}), (None, MOVED), ({"left": 0, "pay_to": None}, MOVED),
], ids=["he collects it", "it was a moment ago", "he has the gold", "the API does not answer", "nobody pays now"])
async def test_no_other_ticket_says_that_somebody_else_is_paid(payment, who, one_pass, says_bruno, booster_cog, fake_api, make_order):  # noqa: F811
    """What the backend sends of a moment ago is on its way."""
    fake_api.responses.update(get_payment=payment, get_order=waiting(make_order))

    await one_pass(waiting(make_order, collected_by=who))

    assert len(says_bruno.sent) == 1 and not booster_cog._says_who_is_paid


async def test_the_ticket_of_an_order_that_nobody_paid_asks_for_it_again(hook, ticket, fake_bot, fake_api, booster_cog, make_order):  # noqa: F811
    """An admin had taken it, and nobody receives gold there now: it says to wait, and what to do if they had paid him."""
    fake_bot.cogs["OrdersCog"] = OrdersCog(fake_bot)
    fake_api.responses.update(get_order=make_order(status="pending", gold_paid=0, discord_channel_id="77"), get_payment=NOBODY_YET)

    assert (await hook(
        webhook_handlers.handle_order_created, order_number=NUMBER, customer_discord_id="222", service_name="Mythic+ 10", total_gold=100_000,
        character_name="Anabel", character_realm="Draenor", region="eu", again=True,
    ))[0] == 200

    said, = ticket.sent
    fields = embed_fields(said.embed)
    assert said.content == "<@222>" and "waits for its payment again" in said.embed.description and buttons(said) == [ALREADY]
    assert fields["Had You Already Paid?"] == IF_THEY_PAID
    assert fields["📋 How to Pay"].startswith("1. Wait here: an admin will tell you which character receives the gold")


# ------------------------------------------------------------------------------------------------- the two buttons


@pytest.fixture
def after(monkeypatch, fake_bot, fake_api, click, customer_member):  # noqa: F811
    """The customer presses a button that is made again from its id, as after a restart. What they read at the end."""
    monkeypatch.setattr(views, "_bot", fake_bot)

    async def press(custom_id, answer, who=customer_member):
        fake_api.responses["submit_payment"] = answer
        kind = views.PaymentSentButton if ":sent:" in custom_id else views.AlreadyPaidButton
        found = kind.__discord_ui_compiled_template__.fullmatch(custom_id)
        use = click(who)
        await (await kind.from_custom_id(use, discord.ui.Button(custom_id=custom_id), found)).callback(use)
        if kind is views.AlreadyPaidButton:
            return use.said[-1]
        shown = []

        async def edit(**changes):
            shown.append(changes["content"])
        yes, = click.kwargs["view"].children
        await yes.callback(SimpleNamespace(**{**vars(click(who)), "edit_original_response": edit}))
        return shown[-1]
    return press


KNOWS_IT = "✅ Bruno knows it, and hands your gold to an admin now. Your order starts then."


@pytest.mark.parametrize("custom_id, sent", [(SENT, {}), (ALREADY, {"paid_advertiser": True})], ids=["I Sent the Gold", "I Had Already Paid"])
@pytest.mark.parametrize("status, says", [
    ("pending", KNOWS_IT), ("cancelled", "✅ Bruno knows it. They hand your 100,000g to an admin, who gives it back to you."),
])
async def test_the_customer_says_that_they_paid_the_advertiser(custom_id, sent, status, says, after, fake_api):
    assert await after(custom_id, {"success": True, "status": status, "collected_by": HAS_IT}) == says

    assert fake_api.called("submit_payment") == [((NUMBER, "222"), sent)]


async def test_nobody_else_says_that_they_had_paid(after, fake_api):
    boss = FakeMember(888, "Boss", role_ids=(40,))

    assert await after(ALREADY, {"success": True}, boss) == "Only the customer of this order can say it." and fake_api.calls == []


@pytest.mark.parametrize("answer, says", [
    ({"error": "It was said already that this order is paid."}, "It was said already that this order is paid."),
    (None, f"The server does not answer. Try again, or press **I Had Already Paid** on {PAGE}."),
])
async def test_it_says_why_it_was_not_saved(answer, says, after):
    assert await after(ALREADY, answer) == says


def test_the_bot_knows_both_after_a_restart():
    from pathlib import Path

    source = (Path(views.__file__).parent / "main.py").read_text(encoding="utf-8")
    assert "self.add_dynamic_items(PaymentSentButton)" in source and "self.add_dynamic_items(AlreadyPaidButton)" in source


# --------------------------------------------------------------------------------- what the others say of that gold


async def test_the_quick_reply_says_no_name(quick, fake_api, make_order):  # noqa: F811
    """The boosters read it."""
    fake_api.responses.update(list_orders=[make_order(status="pending"), make_order(order_number="WOW-0002", status="pending")],
                              get_payment=lambda number: PAID if number == NUMBER else TO_PAY)

    (text,), _ = await quick()

    first, second = text.splitlines()[2:]
    assert first == f"• Order **{NUMBER}**: it was paid, and it starts when an admin has the gold"
    assert "trade **100,000g** to **Brunobank-Ragnaros** (EU Horde)" in second and "PAY-" not in text and "Bruno," not in text


@pytest.fixture
def status(fake_bot, fake_api, click, customer_member, make_order):  # noqa: F811
    async def read(**order) -> dict:
        fake_api.responses["get_order"] = make_order(**{"gold_paid": 0, "customer_discord_id": "222", **order})
        use = click(customer_member)
        await OrdersCog.check_status.callback(OrdersCog(fake_bot), use, NUMBER)
        return embed_fields(use.said[0])
    return read


async def test_my_status_says_where_the_gold_is(status):
    paid = await status(status="pending", collected_by=HAS_IT)
    assert (paid["Status"], paid["Payment"]) == ("⏳ Pending Payment", "It was paid, and it starts when an admin has the gold.")
    assert (await status(status="cancelled", collected_by=HAS_IT))["Gold With Your Advertiser"] == COMES_BACK
    for who in (COLLECTS, None):
        assert not {"Payment", "Gold With Your Advertiser"} & (await status(status="pending", collected_by=who)).keys()


@pytest.mark.parametrize("who, field, text, has_button", [
    (HAS_IT, "Gold With Your Advertiser", COMES_BACK, False),
    ({**COLLECTS, "can_say_paid": True}, "Had You Already Paid?", "Had you already paid Bruno? Press **I Had Already Paid**.", True),
    (MOVED, "Had You Already Paid?", "Had you already paid Bruno? Press **I Had Already Paid**.", True),
    (COLLECTS, None, None, False), (None, None, None, False),
], ids=["they have it", "nobody said it", "an admin collected it since then", "an admin closed it", "an ordinary order"])
async def test_the_message_of_a_cancellation(who, field, text, has_button, booster_cog, fake_api, make_order, customer_member):
    fake_api.responses["list_orders"] = [make_order(status="cancelled", gold_paid=0, cancellation_dm_sent=False, collected_by=who)]

    await booster_cog.check_cancellations_task.coro(booster_cog)

    said, = customer_member.dm_channel
    fields = embed_fields(said.embed)
    assert {"Gold With Your Advertiser", "Had You Already Paid?"} & fields.keys() == ({field} if field else set())
    assert fields.get(field) == text and buttons(said) == ([ALREADY] if has_button else [])


NAME = "[a](http://b.c)[d](http://e.f)"  # Discord takes 32 characters
AS_TEXT = r"[a]\(http://b.c)[d]\(http://e.f)"


def _in_the_ticket(payment, **order):
    async def said(told, **_) -> str:
        return str((await told(payment, NAME, **order)).embed.to_dict())
    return said


def _of_the_advertiser(order):
    async def said(handing, **_) -> str:
        return (await handing(NUMBER, order))[0].description
    return said


def _of_the_admin(order, **more):
    async def said(confirm, **_) -> str:
        return str((await confirm(80_000, order, _saved(100_000), **more)).said[-1].to_dict())
    return said


@pytest.mark.parametrize("read", [
    _in_the_ticket({**PAID, "collected_by": {**HAS_IT, "name": NAME}}), _in_the_ticket({**TO_PAY, "collected_by": {**COLLECTS, "name": NAME}}),
    _in_the_ticket({**TO_AN_ADMIN, "collected_by": {**MOVED, "name": NAME}}),
    _in_the_ticket({**PAID, "collected_by": {**HAS_IT, "name": NAME}}, status="cancelled"),
    lambda **use: use["after"](SENT, {"success": True, "status": "pending", "collected_by": {**HAS_IT, "name": NAME}}),
    lambda **use: _of_the_advertiser({**GOLD, "customer": NAME})(**use), lambda **use: _of_the_advertiser({**STATES["only the customer says it"][0], "customer": NAME})(**use),
    lambda **use: _of_the_admin({**ORDER, "collected_by": {**HAS_IT, "name": NAME}})(**use),
    lambda **use: _of_the_admin({**ORDER, "collected_by": {**HAS_IT, "name": NAME}}, given_by="advertiser")(**use),
    lambda **use: _of_the_admin({**ORDER, "collected_by": {**HAS_IT, "name": NAME}}, given_by="advertiser", code="PAY-7F3K9Q2M")(**use),
], ids=["paid", "to pay", "moved", "comes back", "the button", "to collect", "only she says so", "who gave it", "the code", "written down"])
async def test_a_name_shows_where_its_links_go(read, told, after, handing, confirm):
    said = (await read(told=told, after=after, handing=handing, confirm=confirm)).replace("\\\\", "\\")

    assert AS_TEXT in said and "](http://b.c)" not in said and "](http://e.f)" not in said, said


# ------------------------------------------------------------------------------------------------ the advertiser


GOLD = {
    "state": "to_collect", "is_cancelled": False, "kept": 0, "left": 80_000, "before": None, "customer": "Ana", "price": 100_000, "keep": 20_000,
    "commission": 20_000, "rate_display": "20%", "arrived": 0, "code": "PAY-7F3K9Q2M", "collect_with": BANK, "to": VAULT, "since": None,
    "is_late": False, "only_customer_says": False, "can_say_paid": False, "owes": 0, "pay_back_to": None,
}
WITH_THEM = {**GOLD, "state": "to_hand_over", "collect_with": None, "before": BEFORE, "since": iso_in(-3600)}
CANCELLED = {"is_cancelled": True, "keep": 0, "left": 100_000}
ARRIVED = {**GOLD, "state": "arrived", "collect_with": None, "left": 0, "arrived": 80_000, "kept": 20_000}
TO_VAULT = "Trade it to **Goldvault-Draenor** (EU Horde) and whisper the payment code `PAY-7F3K9Q2M`, or mail it with the code as the subject, or let the addon do it."
CLOSED = {**GOLD, "state": "closed", "is_cancelled": True, "keep": 0, "left": 100_000, "collect_with": None, "code": None}

STATES = {
    "to collect": (GOLD, [
        "Collect **100,000g** from Ana with **Brunobank-Ragnaros** (EU Horde). They whisper you the payment code `PAY-7F3K9Q2M`.",
        "You keep 20,000g (20%) and hand over 80,000g to an admin. The order starts then."], "I Have the Gold"),
    "to hand over": (WITH_THEM, [
        f"**Hand over 80,000g before {at(BEFORE)}.**", TO_VAULT, "You keep 20,000g: it is your commission."], "I Handed It Over"),
    "a part arrived": ({**WITH_THEM, "arrived": 50_000, "left": 30_000}, [
        "An admin has 50,000g. 30,000g is left to hand over.", f"**Hand over 30,000g before {at(BEFORE)}.**", TO_VAULT,
        "You keep 20,000g: it is your commission."], "I Handed It Over"),
    "only the customer says it": ({**WITH_THEM, "only_customer_says": True}, [
        f"**Hand over 80,000g before {at(BEFORE)}.**", TO_VAULT, "You keep 20,000g: it is your commission.",
        f"Ana says that they paid you. If they did not, tell an admin with `/ticket` before {at(BEFORE)}."], "I Handed It Over"),
    "nobody receives it": ({**WITH_THEM, "to": None}, [
        f"**Hand over 80,000g before {at(BEFORE)}.**", "An admin will tell you which character receives it.",
        "You keep 20,000g: it is your commission."], "I Handed It Over"),
    "late": ({**WITH_THEM, "before": OVER, "is_late": True}, [
        "**Hand over 80,000g.**", f"It was due on {at(OVER)}. Hand it over now: you can collect other orders again when an admin writes it down.", TO_VAULT,
        "You keep 20,000g: it is your commission."], "I Handed It Over"),
    "cancelled": ({**WITH_THEM, **CANCELLED}, [
        "This order was cancelled, so its customer gets everything back.", f"**Hand over all 100,000g before {at(BEFORE)}.**", TO_VAULT,
        "If you keep your 20,000g, you owe them, and they come off your next commissions."], "I Handed It Over"),
    "handed over": ({**WITH_THEM, "state": "handed_over"}, ["You said that you handed it over. An admin is checking it."], None),
    "handed over, late": ({**WITH_THEM, "state": "handed_over", "before": OVER, "is_late": True}, [
        "You said that you handed it over. An admin is checking it.",
        "You said it when its day had passed, so you can collect other orders again when an admin writes it down."], None),
    "handed over, cancelled": ({**WITH_THEM, **CANCELLED, "state": "handed_over"}, [
        "You said that you handed it over. An admin is checking it.",
        "The order was cancelled, so there is no commission. If you kept your 20,000g, hand them over too, or you owe them and they come off your "
        "next commissions."], None),
    "arrived": (ARRIVED, ["An admin has the 80,000g. Your commission of 20,000g is paid: you kept it."], None),
    "arrived, with a part": ({**ARRIVED, "arrived": 90_000, "kept": 10_000}, [
        "An admin has the 90,000g. You kept 10,000g of your commission, and the other 10,000g is paid to you when the order is completed."], None),
    "arrived whole": ({**ARRIVED, "arrived": 100_000, "kept": 0}, [
        "An admin has the 100,000g. Your commission of 20,000g is paid to you when the order is completed."], None),
    "arrived, cancelled": ({**ARRIVED, "is_cancelled": True, "keep": 0, "owes": 35_000, "pay_back_to": VAULT}, [
        "This order was cancelled, and its customer gets everything back. The 20,000g that you kept count as gold that was already paid to you.",
        "You owe 35,000g in all. It comes off your next commissions. To pay it back now, trade or mail it to **Goldvault-Draenor** (EU Horde), and "
        "tell an admin."], None),
    "closed": (CLOSED, ["This order was cancelled. Do not take its gold."], None),
    "closed, and it can be said": ({**CLOSED, "can_say_paid": True}, ["This order was cancelled. Do not take its gold."], "I Have the Gold"),
    "moved": ({**GOLD, "state": "moved", "collect_with": None, "code": None, "can_say_paid": True}, [
        "An admin collects this order now. Do not take its gold. Your commission is paid to you when it is completed."], "I Have the Gold"),
}


@pytest.fixture
def bruno() -> FakeMember:
    """Without the role: they can have lost it with the gold in their hands."""
    return FakeMember(333, "Bruno")


@pytest.fixture
def handing(fake_bot, fake_api, click, bruno):  # noqa: F811
    """/hand-over: the command, and what it says with its view."""
    async def use(number=None, answer=None):
        if number:
            fake_api.responses["get_hand_over"] = answer
        event = click(bruno)
        await Advertiser.hand_over.callback(Advertiser(fake_bot), event, number)
        return event.said[0], click.kwargs.get("view"), click.kwargs["ephemeral"]
    return use


@pytest.mark.parametrize("name", STATES)
async def test_what_to_do_with_the_gold(name, handing, fake_api):
    order, lines, label = STATES[name]

    said, view, is_private = await handing(" wow-0001 ", order)

    assert (said.title, said.description.split("\n\n"), is_private) == (f"The Gold of {NUMBER}", lines, True)
    copies = ["Copy for the Addon"] if label == "I Handed It Over" else []
    assert [one.label for one in view.children] == [label, *copies] if label else view is None
    assert fake_api.called("get_hand_over") == [((NUMBER, "333"), {})]


@pytest.mark.parametrize("number, answer, says", [
    ("the one of Ana", None, "Invalid order number format. Expected e.g. WOW-0001."),
    (NUMBER, {"error": "Order not found"}, "Order not found"), (NUMBER, None, "The server does not answer. Try again, or use the website."),
])
async def test_an_order_that_is_not_theirs(number, answer, says, handing):
    assert (await handing(number, answer))[0] == says


def _listed(number: str, **gold) -> dict:
    return {"order_number": number, "total_gold": 100_000, "status": "pending", "hand_over": {
        "state": "to_hand_over", "is_cancelled": False, "kept": 0, "left": 80_000, "before": BEFORE, **gold}}


async def test_without_a_number_it_lists_what_they_have_and_have_to_collect(handing, fake_api):
    fake_api.responses.update(gold_to_hand_over={"orders": [
        _listed("WOW-0002", before=OVER), _listed("WOW-0003"), _listed("WOW-0004", state="handed_over"), _listed("WOW-0005", state="to_collect", before=None),
    ]}, get_advertiser_earnings={"owes": 20_000, "pay_back_to": None})

    said, view, is_private = await handing()

    assert embed_fields(said) == {
        "WOW-0002": f"Hand over 80,000g, it was due on {at(OVER)}: `/hand-over WOW-0002`",
        "WOW-0003": f"Hand over 80,000g, before {at(BEFORE)}: `/hand-over WOW-0003`",
        "WOW-0004": "Being checked: you said that you handed it over",
        "WOW-0005": "You collect it, and hand over 80,000g: `/hand-over WOW-0005`",
    }
    assert said.description == "You owe 20,000g in all. It comes off your next commissions. To pay it back now, ask an admin which character receives it."
    assert [one.label for one in view.children] == ["Copy for the Addon"]  # of all the ones that they have to hand over
    assert is_private and fake_api.called("gold_to_hand_over") == [(("333",), {})]


async def test_a_long_list_says_how_many_more_there_are(handing, fake_api):
    """Discord takes 25 fields in a message, and refuses the whole of it with one more."""
    fake_api.responses.update(gold_to_hand_over={"orders": [_listed(f"WOW-{one:04}") for one in range(1, 27)]}, get_advertiser_earnings=None)

    said, *_ = await handing()

    fields = embed_fields(said)
    assert fields.pop("On the Website") == "6 more are in [My Orders](https://app.test/advertiser/orders)"
    assert list(fields) == [f"WOW-{one:04}" for one in range(1, 21)]


@pytest.mark.parametrize("earnings, says", [
    (None, "You have no gold of a customer to collect or to hand over."),
    ({"owes": 20_000, "pay_back_to": VAULT}, "You have no gold of a customer to collect or to hand over. You owe 20,000g in all. It comes off your next "
                                             "commissions. To pay it back now, trade or mail it to **Goldvault-Draenor** (EU Horde), and tell an admin."),
])
async def test_somebody_who_has_none_reads_what_they_owe(earnings, says, handing, fake_api):
    fake_api.responses.update(gold_to_hand_over={"orders": []}, get_advertiser_earnings=earnings)

    assert (await handing())[0] == says


@pytest.fixture
def sure(handing, fake_api, click, bruno):  # noqa: F811
    """Presses the button of /hand-over and then Yes. What it asked, and how the message is after that. `now`: how the order is then."""
    async def press(order, now=..., **answers):
        _, view, _ = await handing(NUMBER, order)
        event = click(bruno)
        await view.children[0].callback(event)
        yes, = click.kwargs["view"].children
        fake_api.responses.update(get_hand_over=order if now is ... else now, **answers)
        fake_api.calls.clear()
        shown = []

        async def edit(**changes):
            shown.append(changes)
        await yes.callback(SimpleNamespace(**{**vars(click(bruno)), "edit_original_response": edit}))
        return event.said[0], shown[-1]
    return press


async def test_they_say_that_they_have_the_gold(sure, fake_api):
    asked, after = await sure(GOLD, submit_payment={"success": True, "status": "pending", "hand_over": WITH_THEM})

    assert asked == "Has Ana given you the 100,000g? They hear that you have it, and you have 24 hours to hand it over."
    assert fake_api.called("submit_payment") == [((NUMBER, "333"), {"paid_advertiser": True})]
    assert after["embed"].description.startswith("**Hand over 80,000g before ") and [one.label for one in after["view"].children] == [
        "I Handed It Over", "Copy for the Addon"]


async def test_they_say_that_they_handed_it_over(sure, fake_api):
    asked, after = await sure(WITH_THEM, hand_over={**WITH_THEM, "state": "handed_over"})

    assert asked == "Have you traded or mailed the 80,000g to **Goldvault-Draenor** (EU Horde)? The admins look for it now."
    assert fake_api.called("hand_over") == [((NUMBER, "333"), {})] and fake_api.called("submit_payment") == []
    assert after["embed"].description == "You said that you handed it over. An admin is checking it." and after["view"] is None


@pytest.mark.parametrize("before, now", [(GOLD, {**GOLD, "price": 120_000, "left": 96_000}), (GOLD, WITH_THEM), (WITH_THEM, {**WITH_THEM, **CANCELLED})],
                         ids=["another price", "the customer said it", "it was cancelled"])
async def test_a_yes_to_another_question_is_never_sent(before, now, sure, fake_api):
    """The order changed while they read it: they see how it is, and it asks again."""
    _, after = await sure(before, now)

    assert [name for name, *_ in fake_api.calls] == ["get_hand_over"]
    assert after["content"] == "This order has changed. Look at it again." and after["embed"].title == f"The Gold of {NUMBER}" and after["view"]


@pytest.mark.parametrize("now, answer, says", [
    (..., {"error": "You said it already. An admin is checking it."}, "You said it already. An admin is checking it."),
    (..., None, f"The server does not answer. See how it is with `/hand-over {NUMBER}` before you try again."),
    ({"error": "Order not found"}, None, "Order not found"),
])
async def test_it_says_why_that_was_not_saved(now, answer, says, sure):
    _, after = await sure(WITH_THEM, now, hand_over=answer)

    assert after == {"content": says, "view": None}


# ------------------------------------------------------------------------------------------------ when they book


@pytest.fixture
def seller(monkeypatch) -> FakeMember:
    monkeypatch.setattr(Config, "ADVERTISER_ROLE_ID", 70)
    return FakeMember(333, "Bruno", role_ids=(70,))


@pytest.fixture
def book(fake_bot, fake_api, click, seller):  # noqa: F811
    async def send(collect: bool, answer: dict):
        fake_api.responses["create_order"] = answer
        event = click(seller)

        async def send_modal(form):
            event.form = form
        event.response.send_modal = send_modal
        await Advertiser.book_order.callback(Advertiser(fake_bot), event, *([True] if collect else []))
        assert isinstance(event.form, BookOrderModal)
        for name, value in {
            "customer_discord_id": "222", "service_description": "A raid", "character_info": "Anabel - Draenor (EU/Horde)", "total_gold": "100000", "notes": "",
        }.items():
            getattr(event.form, name)._value = value
        await event.form.on_submit(event)
        return event.said[-1]
    return send


MADE = {"order_number": NUMBER, "total_gold": 100_000, "advertiser_cut": 20_000, "commission_rate_display": "20%"}


async def test_whoever_books_it_says_if_they_collect(book, fake_api):
    fields = embed_fields(await book(True, {**MADE, "hand_over": GOLD}))

    (sent,), _ = fake_api.called("create_order")[0]
    assert sent["advertiser_collects"] is True and "Commission" not in fields
    assert (fields["Collect"], fields["You Keep"]) == ("100,000g with **Brunobank-Ragnaros** (EU Horde)", "20,000g (20%)")
    assert fields["Hand Over"].startswith("80,000g to an admin, within 24 hours") and f"`/hand-over {NUMBER}`" in fields["Hand Over"]


async def test_an_admin_collects_if_they_say_nothing(book, fake_api):
    fields = embed_fields(await book(False, {**MADE, "hand_over": None}))

    (sent,), _ = fake_api.called("create_order")[0]
    assert sent["advertiser_collects"] is False and fields["Commission"] == "20,000g (20%)" and not {"Collect", "You Keep", "Hand Over"} & fields.keys()


async def test_whoever_may_not_collect_reads_why(book, fake_api):
    why = "You cannot collect gold in EU Horde: an admin has to allow it in Gold Receivers. Book it with an admin as the one who collects."

    assert await book(True, {"error": why}) == why


async def test_my_orders_say_what_to_do_with_each_one(fake_bot, fake_api, click, seller):  # noqa: F811
    order = {"service_name": "A raid", "status": "pending", "total_gold": 100_000, "advertiser_cut": 20_000, "commission_rate_display": "20%",
             "commission_state": "not_done", "commission_paid": 0}
    fake_api.responses["get_advertiser_orders"] = [
        {**order, **_listed("WOW-0002")},
        {**order, **_listed("WOW-0003", state="arrived", kept=20_000, before=None), "commission_state": "paid", "commission_paid": 20_000},
        {**order, "order_number": "WOW-0004", "hand_over": None},
    ]
    event = click(seller)

    await Advertiser.my_ad_orders.callback(Advertiser(fake_bot), event)

    assert [field.value.splitlines()[2:] for field in event.said[0].fields[:3]] == [
        ["Total: 100,000g | Commission: 20,000g (20%) · Not done yet", f"Hand over 80,000g, before {at(BEFORE)}: `/hand-over WOW-0002`"],
        ["Total: 100,000g | Commission: 20,000g (20%) · Paid", "Kept 20,000g"], ["Total: 100,000g | Commission: 20,000g (20%) · Not done yet"],
    ]


async def test_my_earnings_say_what_to_hand_over_and_what_they_owe(fake_bot, fake_api, click, seller):  # noqa: F811
    earnings = {
        "total_orders": 3, "completed_orders": 1, "commissions": {"not_done": 0, "waiting": 5_000, "paid": 10_000}, "owes": 0, "pay_back_to": None,
        "to_hand_over": {"gold": 0, "orders": 0}, "current_tier": "Silver", "current_rate_display": "20%", "next_tier": None,
    }

    async def read(**changes) -> dict:
        fake_api.responses["get_advertiser_earnings"] = {**earnings, **changes}
        event = click(seller)
        await Advertiser.ad_earnings.callback(Advertiser(fake_bot), event)
        return embed_fields(event.said[0])

    assert (nothing := await read())["Waiting to be paid"] == "5,000g" and not {"To Hand Over", "What You Owe"} & nothing.keys()
    fields = await read(
        commissions={"not_done": 0, "waiting": 0, "paid": 10_000}, owes=20_000, pay_back_to=VAULT, to_hand_over={"gold": 80_000, "orders": 1},
    )
    assert (fields["Waiting to be paid"], fields["To Hand Over"]) == ("0g", "80,000g, 1 order. `/hand-over` says which") and "You Owe" not in fields
    assert fields["What You Owe"].startswith("You owe 20,000g in all.") and "**Goldvault-Draenor**" in fields["What You Owe"]


# ---------------------------------------------------------------------------------------- an admin writes it down

ORDER = {
    "order_number": NUMBER, "status": "pending", "service_name": "A raid", "character_name": "Anabel", "character_realm": "Draenor",
    "total_gold": 100_000, "gold_paid": 0, "left": 100_000, "is_sent": True, "code": "PAY-7F3K9Q2M", "refund": None, "customer_discord_id": "222",
    "collected_by": HAS_IT, "hand_over": WITH_THEM,
}
ENDED = {**ORDER, "status": "cancelled", "hand_over": {**WITH_THEM, **CANCELLED}}


def _saved(paid: int, status: str = "confirmed", still: int = 0) -> dict:
    return {
        "transaction_id": "t-12345678", "order_status": status, "gold_paid": paid, "total_gold": 100_000, "with_advertiser": still,
        "fully_paid": status != "cancelled" and paid >= 100_000, "refund_open": status == "cancelled" and not still,
    }


@pytest.fixture
def confirm(window, fake_api):  # noqa: F811
    async def use(gold, order=ORDER, saved=None, **more):
        fake_api.responses.update(get_gold=order, create_transaction=saved)
        shown = await window(AdminCog.confirm_payment, NUMBER, gold, "Goldvault", "Draenor", **more)

        async def edit_message(*, embed, view):
            shown.said.append(embed)
            shown.view = view
        shown.event.response.edit_message = edit_message
        return shown
    return use


@pytest.mark.parametrize("order, gold, asks, saved, title, says, fields", [
    (ORDER, 80_000, "80,000g arrived. Bruno keeps 20,000g of the 100,000g, and 80,000g is left to hand over", _saved(100_000), "Payment Recorded",
     "It is paid in full, and a booster can do the order.", {"Total Paid": "100,000g / 100,000g", "Kept by Bruno": "20,000g"}),
    (ORDER, 50_000, "50,000g arrived. Bruno keeps 20,000g of the 100,000g, and 80,000g is left to hand over", _saved(50_000, "pending", 50_000),
     "Payment Recorded", "Part of the payment is written down. 30,000g is left to hand over.", {"Total Paid": "50,000g / 100,000g"}),
    (ENDED, 50_000, "50,000g arrived. Bruno hands over all of it, and 100,000g is left to hand over. If they keep 20,000g, they owe them",
     _saved(50_000, "cancelled", 50_000), "Gold Written Down",
     f"Order **{NUMBER}** stays cancelled. **Do not give anything back yet: 50,000g is still with Bruno.**", {"Arrived": "50,000g / 100,000g"}),
    (ENDED, 80_000, "80,000g arrived. Bruno hands over all of it, and 100,000g is left to hand over. If they keep 20,000g, they owe them",
     _saved(100_000, "cancelled"), "Gold Written Down",
     f"Order **{NUMBER}** stays cancelled. Trade the gold back in the game, and then use `/admin refund`.",
     {"To Give Back": "100,000g", "Kept by Bruno": "20,000g. The customer gets all of it back"}),
], ids=["all of it", "a part", "a part of a cancelled one", "all of a cancelled one"])
async def test_an_admin_writes_down_a_hand_over(order, gold, asks, saved, title, says, fields, confirm, fake_api):
    shown = await confirm(gold, order, saved, given_by="advertiser")
    assert embed_fields(shown.said[0])["Gold"] == asks and fake_api.called("create_transaction") == []

    await button(shown, "It Came Without a Code").callback(shown.event)

    (sent,), _ = fake_api.called("create_transaction")[0]
    assert (sent["given_by"], sent["arrived_before"], sent["gold_amount"]) == ("advertiser", 0, gold)
    told = shown.said[-1]
    assert (told.title, told.description) == (title, says)
    assert {name: value for name, value in embed_fields(told).items() if name in ("Total Paid", "Arrived", "To Give Back", "Kept by Bruno")} == fields


async def test_without_who_gave_it_the_window_asks(confirm, fake_api):
    """80,000g of the customer is a part, and of the advertiser it is the whole order."""
    shown = await confirm(80_000, saved=_saved(100_000))

    assert shown.said[0].title == f"Who Gave You This Gold? {NUMBER}" and all(shown.private)
    assert shown.said[0].description == (
        "Ana pays 100,000g. Bruno keeps 20,000g and hands over 80,000g. If less arrives, the order goes on waiting for the rest.")
    assert [(one.label, one.disabled) for one in shown.view.children] == [("Bruno, its advertiser", False), ("Ana, its customer", False)]
    asked = shown.view
    await button(shown, "Bruno, its advertiser").callback(shown.event)
    assert asked.is_finished() and shown.said[-1].title == f"Whose Is This Gold? {NUMBER}" and fake_api.called("create_transaction") == []

    await button(shown, "It Came Without a Code").callback(shown.event)

    (sent,), _ = fake_api.called("create_transaction")[0]
    assert (sent["given_by"], sent["arrived_before"], sent["without_code"]) == ("advertiser", 0, True)


async def test_with_the_code_it_only_asks_who_gave_it(confirm, fake_api):
    shown = await confirm(80_000, saved=_saved(80_000, "pending"), code="PAY-7F3K9Q2M")
    assert fake_api.called("create_transaction") == []

    await button(shown, "Ana, its customer").callback(shown.event)

    (sent,), _ = fake_api.called("create_transaction")[0]
    assert (sent["given_by"], sent["payment_code"]) == ("customer", "PAY-7F3K9Q2M")
    assert shown.said[-1].description == "Part of the payment is written down. 20,000g is left to pay." and shown.closed == 1


async def test_gold_of_the_customer_says_what_it_changes(confirm):
    order = {**ORDER, "collected_by": COLLECTS, "hand_over": GOLD}

    shown = await confirm(80_000, order, given_by="customer")

    assert shown.said[0].description.startswith(
        "Bruno does not collect this order any more: what is left is paid to you, and their commission is paid when it is completed.")
    assert embed_fields(shown.said[0])["Gold"] == "80,000g arrived. 100,000g of 100,000g is left to pay"


async def test_what_comes_after_the_hand_over_is_of_the_customer(confirm):
    """The price went up."""
    order = {**ORDER, "status": "confirmed", "total_gold": 120_000, "gold_paid": 100_000, "collected_by": COLLECTS, "hand_over": {**ARRIVED, "price": 120_000}}

    shown = await confirm(20_000, order)

    assert shown.said[0].description == "An admin has all the gold that Bruno had to hand over. What comes now is of Ana."
    assert [one.disabled for one in shown.view.children] == [True, False]
    await button(shown, "Ana, its customer").callback(shown.event)
    assert "does not collect" not in shown.said[-1].description


@pytest.mark.parametrize("why, has_link", [
    ("This order says that its gold is with Bruno. If Ana never paid them, close it with Nobody Paid first.", True),
    ("An admin has all the gold of this order already. What Bruno pays back is written down in Advertiser Payouts.", True),
    ("Only 80,000g can arrive for this order.", False),
])
async def test_a_refusal_that_sends_them_to_the_web_has_the_link(why, has_link, confirm):
    shown = await confirm(80_000, saved={"error": why}, given_by="advertiser", code="PAY-7F3K9Q2M")

    assert shown.said == [why + ("\n[Advertiser Payouts](https://app.test/admin/payments/advertiser#gold-with-advertisers)" if has_link else "")]


async def test_an_ordinary_order_is_asked_nothing_new(confirm, fake_api):
    shown = await confirm(80_000, {**ORDER, "collected_by": None, "hand_over": None}, _saved(80_000, "pending"), code="PAY-7F3K9Q2M")

    (sent,), _ = fake_api.called("create_transaction")[0]
    assert "given_by" not in sent and sent["arrived_before"] == 0 and shown.said[0].title == "Payment Recorded"


async def test_with_a_part_of_the_hand_over_it_asks_if_this_is_other_gold(confirm, fake_api):
    """Also when they say who gave it in the window, and the code is in the command."""
    order = {**ORDER, "gold_paid": 50_000}

    for said in ({"given_by": "advertiser"}, {}):
        shown = await confirm(30_000, order, _saved(100_000), code="PAY-7F3K9Q2M", **said)
        if not said:
            await button(shown, "Bruno, its advertiser").callback(shown.event)
        assert shown.said[-1].title == f"Is This Other Gold? {NUMBER}" and fake_api.called("create_transaction") == []

    await button(shown, "It Is Other Gold: Write It Down").callback(shown.event)

    (sent,), _ = fake_api.called("create_transaction")[0]
    assert (sent["given_by"], sent["arrived_before"]) == ("advertiser", 50_000)


# ------------------------------------------------------------------------------------------------- it goes back


async def test_nothing_is_given_back_while_the_advertiser_has_some(window, fake_api):  # noqa: F811
    fake_api.responses["get_gold"] = {**ENDED, "gold_paid": 50_000, "collected_by": {**HAS_IT, "has": 50_000}}

    shown = await window(AdminCog.refund_order, NUMBER)

    assert shown.view is None and shown.said == [
        "Bruno still has 50,000g of the customer. Write it down with `/admin confirm` when they hand it over: then all of it is given back at once."]


@pytest.mark.parametrize("gold, more", [
    ({}, "\n\nBruno kept 20,000g of it, and the customer gets all of it back. They owe 35,000g now in all."),
    ({"owes": 0}, "\n\nBruno kept 20,000g of it, and the customer gets all of it back."), ({"kept": 0, "owes": 0}, ""),
], ids=["they owe", "it was paid back", "they kept nothing"])
async def test_the_refund_says_what_was_kept(gold, more, window, fake_api):  # noqa: F811
    fake_api.responses["get_gold"] = {
        **ENDED, "gold_paid": 100_000, "collected_by": COLLECTS, "refund": {"status": "pending", "amount": 100_000},
        "hand_over": {**ARRIVED, "is_cancelled": True, "keep": 0, "owes": 35_000, **gold},
    }

    shown = await window(AdminCog.refund_order, NUMBER)

    assert shown.said[0].description == (
        "Trade the gold back in the game first. This only writes it down, and gives you the code that the customer confirms it with." + more)
    assert button(shown, "I Returned 100,000g")


async def test_the_payments_say_which_gold_nobody_received(window, fake_api):  # noqa: F811
    row = {"type": "payment", "gold_amount": 80_000, "character_received": "Goldvault", "realm_received": "Draenor", "payment_method": "trade", "notes": None}
    stayed = {**row, "gold_amount": 20_000, "character_received": "Bruno", "realm_received": "N/A", "payment_method": "other"}
    fake_api.responses["get_transactions"] = {"order_number": NUMBER, "gold_paid": 100_000, "total_gold": 100_000, "transactions": [
        row, {**stayed, "notes": "Kept by its advertiser as their commission"}, {**stayed, "notes": "Not handed over by its advertiser"},
        {**stayed, "character_received": "Admin confirmation"},
    ]}

    shown = await window(AdminCog.view_payments, NUMBER)

    assert [field.value.splitlines()[0] for field in shown.said[0].fields] == [
        "To: Goldvault-Draenor", "Kept by its advertiser", "Not handed over by its advertiser", "To: The platform"]


@pytest.mark.parametrize("answer, says", [
    ({"collected_by": HAS_IT, "kept": 0},
     "Bruno has the 100,000g of the customer. An admin with Manage Payments records it once it is handed over, and then gives it back to the customer."),
    ({"collected_by": COLLECTS, "kept": 20_000}, "Bruno kept 20,000g of it. The customer gets all of the 100,000g back."),
    ({"collected_by": COLLECTS, "kept": 0}, None), ({}, None),
], ids=["they have it", "they kept a part", "nobody paid", "an ordinary order"])
async def test_whoever_cancels_it_reads_where_the_gold_is(answer, says, window, fake_api, make_order):  # noqa: F811
    """Only they do: everybody in the channel reads that it was cancelled, and the customer does not read what was kept."""
    fake_api.responses.update(get_order=make_order(), change_order={"success": True, "order_number": NUMBER, "status": "cancelled", **answer})

    shown = await window(AdminCog.cancel_order, NUMBER)

    first, *rest = shown.said
    assert first.title == "❌ Order Cancelled" and "Bruno" not in str(first.to_dict()) and rest == ([says] if says else [])
    assert shown.private == [False, False, *([True] if says else [])]
