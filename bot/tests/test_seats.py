"""The seat of a customer in Discord: they buy it with a button, see it in My raid, cancel it or say that they cannot come.

Covers:
- Buy a seat: what is read before, the menus and the form, a summary with the price and the balance, and then the ticket of the payment
- Whoever cannot buy reads why. The rules are of the API
- My raid of a customer: how their seat is, what is left to pay, and the two ways of not going: with their gold back and without it
- The payment ticket says what was bought and until when, that the gold is not sent yet, and closes when the seat is reserved, also without a
  channel of the runs. What the backend said while the bot was off is said later, once
- An admin makes room, moves and cancels a run with Manage, and gives back the gold that came without a seat
- The channel of the run shows who is a customer and who cannot come, and never what they paid
"""
import asyncio
from datetime import timedelta
from types import SimpleNamespace

import discord
import pytest
from discord.ext import tasks

import looks
from cogs.notices import notice_message
from cogs.orders import OrdersCog, add_how_to_pay, asks_for_gold, how_its_payment_is, sent_button
from cogs.tickets import BoosterCog
from config import Config
from gold import ask_for_code, ask_to_give_back
from gold_by_mail import ArrivedView
from raid_embed import about_a_seat, channel_embed, run_embed, run_view
from tests.fakes import FakeChannel, embed_fields, fill, iso_in
from tests.test_raid_crew import asked, button, crew, event, member, press, row, said  # noqa: F401  fixtures
from tests.test_raid_runs import CANCEL, START, api, channel, cog, run, sold  # noqa: F401  fixtures

LINK, SEEN = "[Eva](https://evil.test)", r"[Eva]\(https://evil.test)"


def seat(**more) -> dict:
    """What an order bought, as the API writes it in every order (raid_seats.seats_of)."""
    return {
        "run_number": 12, "run_name": "RUN-12", "run_status": "scheduled", "raid": "The Venomous Abyss Heroic", "start_at": "2100-01-02T20:00:00",
        "estimated_minutes": 180, "cancel_until": "2100-01-01T20:00:00", "sales_close_at": "2100-01-02T18:00:00", "seat": "VIP",
        "description": "All the loot of your armor", "item": "Voidheart", "item_description": "The trinket", "leader": "Ana",
        "leader_character": "Cruzada-Draenor", "can_cancel": True, "can_say_absent": False, "is_absent": False, "can_pay": False,
        "hold": False, "no_seat_left": None, "gets_in": None, **more,
    }


def mine(**more) -> dict:
    return {
        **seat(), "order_id": "o-1", "order_number": "WOW-0042", "status": "confirmed", "character_name": "Eva", "character_realm": "Draenor",
        "character_class": "paladin", "total_gold": 1_300_000, "gold_paid": 1_300_000, "balance_used": 100_000, "is_sent": True, "pay_before": None,
        **more,
    }


def page(**more) -> dict:
    """As GET /bot/raids/12/seat gives it."""
    shown = {name: value for name, value in run(sales="open").items() if name not in ("is_listed", "is_over", "message_id", "channel")}
    return {"run": shown, "cannot_buy": None, "seat": None, **more}


def price(**more) -> dict:
    return {
        "seat": 1_200_000, "full_seat": 1_200_000, "item": 200_000, "price": 1_400_000, "loyalty_discount_gold": 0, "loyalty_discount_display": None,
        "affiliate_balance": 0, "loyalty_balance": 0, "affiliate_balance_used": 0, "loyalty_balance_used": 0, "to_pay": 1_400_000, **more,
    }


@pytest.fixture
def shop(asked, fake_api, fake_bot, monkeypatch):  # noqa: F811
    """The API for whoever wants a seat: its page, its price and the order that comes out."""
    state = SimpleNamespace(page=page(), price=price(), order={
        "order_number": "WOW-0042", "status": "pending", "total_gold": 1_400_000, "paid_with_balance": False, "required_boosters": 1,
        "service_name": "The Venomous Abyss Heroic · RUN-12", "seat": seat(),
    }, tickets=[])
    fake_api.responses |= {
        "get_seat": lambda *_: state.page, "get_seat_price": lambda *_: state.price, "buy_seat": lambda *_: state.order,
        "cancel_seat": lambda *_: page(), "cannot_come_to_run": lambda *_: page(seat=mine(is_absent=True)),
    }
    orders = OrdersCog(fake_bot)

    async def ticket(interaction, number, **about):
        state.tickets.append((number, about))

    monkeypatch.setattr(orders, "give_payment_ticket", ticket)
    fake_bot.cogs["OrdersCog"] = orders
    return state


def _labels(view) -> list[str]:
    return [getattr(one, "item", one).label for one in view.children if getattr(getattr(one, "item", one), "label", None)]


def _menus(view) -> dict[str, discord.ui.Select]:
    return {one.placeholder: one for one in view.children if isinstance(one, discord.ui.Select)}


# ---------------------------------------------------------------------------------- the message of a run


async def test_the_button_of_a_seat_opens_with_the_sale():
    def first(**more):
        found = run_view(run(**more)).children[0]
        return getattr(found, "item", found)

    assert (first(sales="open").label, first(sales="open").disabled, first(sales="open").custom_id) == ("Buy a seat", False, "raid:seat:12")
    assert [(first(**more).label, first(**more).disabled) for more in ({"sales": "closed"}, {"sales": "open", "seats_left": 0})] == [
        ("Sales closed", True), ("Full", True)]


async def test_the_message_says_who_else_goes():
    """Before they pay: how many of each armor have the same. Not who they are."""
    fields = embed_fields(run_embed(run(sells=[sold(armors={"plate": 1, "cloth": 2}), sold("Shared loot", price=400_000, left=8, armors={})])))

    assert "**VIP** · 1,200,000g · 2 left · bought by 1 plate, 2 cloth" in fields["Seats for Sale"]
    assert "**Shared loot** · 400,000g · 8 left\n" in fields["Seats for Sale"]


# --------------------------------------------------------------------------------------------- buying


@pytest.fixture
def chooses(shop, press, event):  # noqa: F811
    """Somebody chooses their seat and writes their character: the summary with the price."""
    async def do(item="line-Voidheart", character_class="paladin"):
        _, sent = said(await press("seat"))
        view = sent["view"]
        for what, value in (("Type of seat", "line-VIP"), ("An item on top of it, if you want one", item), ("Your class", character_class), ("Your faction", "horde")):
            select = _menus(view)[what]
            assert value in [option.value for option in select.options], (what, select.options)
            select._values = [value]
            await select.callback(event(value))
        goes_on = event()
        await button(view, "Next").callback(goes_on)
        form = goes_on.response.send_modal.call_args.args[0]
        fill(form, character="Eva", realm="Draenor")
        sends = event()
        await form.on_submit(sends)
        return sends
    return do


async def test_what_is_read_before_paying(shop, press):  # noqa: F811
    _, sent = said(await press("seat"))

    fields, text = embed_fields(sent["embed"]), str(sent["embed"].to_dict())
    assert sent["embed"].title == "A Seat in RUN-12 · The Venomous Abyss Heroic"
    assert fields["When"].startswith(f"<t:{START}:F>") and fields["Lasts"] == "~3h"
    assert fields["Cancel for Your Gold"].startswith(f"Until <t:{CANCEL}:f>")
    assert "VIP" in fields["Seats for Sale"] and "Voidheart" in fields["On Top of a Seat"]
    assert fields["Who Gets What"] == looks.WHO_GETS_WHAT and fields["Before You Pay"] == "\n".join(f"• {line}" for line in looks.BEFORE_A_SEAT)
    for said_there in ("not guaranteed", "your own character", "this week", "late"):
        assert said_there in fields["Before You Pay"]
    assert "Nothing is ordered" in text
    # Only the classes that wear the armor of the run
    assert [option.label for option in _menus(sent["view"])["Your class"].options] == ["Paladin"]


async def test_a_seat_that_can_no_longer_be_cancelled_says_it(shop, press):  # noqa: F811
    shop.page = page(run={**page()["run"], "cancel_until": "2020-01-01T20:00:00"})

    assert embed_fields(said(await press("seat"))[1]["embed"])["Cancel for Your Gold"] == "This seat can no longer be cancelled for gold"


async def test_a_customer_buys_a_seat(shop, chooses, event, fake_api):  # noqa: F811
    _, sent = said(await chooses())

    fields = embed_fields(sent["embed"])
    assert (sent["embed"].title, fields["Seat"], fields["Item"]) == ("Review Your Seat", "VIP · 1,200,000g", "Voidheart · 200,000g")
    assert fields["Character"] == "Eva-Draenor (EU Horde), Paladin" and fields["You Pay"] == "1,400,000g"
    assert _labels(sent["view"]) == ["Order for 1,400,000g", "Cancel"]
    assert fake_api.called("buy_seat") == []

    confirms = event()
    await button(sent["view"], "Order for 1,400,000g").callback(confirms)

    (number, user, order), _ = fake_api.called("buy_seat")[0]
    assert number == 12 and user.id == 111 and order.pop("order_id")
    assert order == {
        "price_id": "line-VIP", "item_id": "line-Voidheart", "character_name": "Eva", "character_realm": "Draenor", "character_class": "paladin",
        "faction": "horde", "use_affiliate_balance": False, "use_loyalty_balance": False, "expected_price": 1_400_000, "expected_to_pay": 1_400_000,
    }
    made = confirms.edit_original_response.call_args.kwargs["embed"]
    assert made.title == "📦 Order Created" and "WOW-0042" in made.description
    assert [(number, about["total_gold"], about["region"]) for number, about in shop.tickets] == [("WOW-0042", 1_400_000, "EU")]


async def test_the_balance_is_used_only_if_they_choose_it(shop, chooses, event, fake_api):  # noqa: F811
    shop.price = price(loyalty_balance=1_400_000)
    _, sent = said(await chooses())
    assert _labels(sent["view"]) == ["Use My Milestone Balance (1,400,000g)", "Order for 1,400,000g", "Cancel"]
    shop.price = price(loyalty_balance=1_400_000, loyalty_balance_used=1_400_000, to_pay=0)
    await button(sent["view"], "Use My Milestone Balance (1,400,000g)").callback(event())
    assert fake_api.called("get_seat_price")[-1][0][2]["use_loyalty_balance"] is True

    shop.order = {**shop.order, "status": "confirmed", "total_gold": 0, "paid_with_balance": True, "loyalty_balance_used": 1_400_000}
    confirms = event()
    await button(sent["view"], "Order With Your Balance").callback(confirms)

    fields = embed_fields(confirms.edit_original_response.call_args.kwargs["embed"])
    assert "your seat is reserved" in fields["Next Steps"] and shop.tickets == []


async def test_without_an_item_it_is_only_the_seat(shop, chooses, fake_api):  # noqa: F811
    shop.price = price(item=0, price=1_200_000, to_pay=1_200_000)

    _, sent = said(await chooses(item="none"))

    assert fake_api.called("get_seat_price")[-1][0][2]["item_id"] is None and "Item" not in embed_fields(sent["embed"])


async def test_nothing_goes_on_until_everything_is_chosen(shop, press, event):  # noqa: F811
    _, sent = said(await press("seat"))
    goes_on = event()

    await button(sent["view"], "Next").callback(goes_on)

    goes_on.response.send_modal.assert_not_awaited()
    assert "Choose your type of seat, your class and your faction" in goes_on.response.send_message.call_args.args[0]


@pytest.mark.parametrize("why", ["The sales of RUN-12 are closed", "RUN-12 is full"])
async def test_who_cannot_buy_reads_why(why, shop, press):  # noqa: F811
    shop.page = page(cannot_buy=why)

    text, sent = said(await press("seat"))

    assert text == why and "view" not in sent


async def test_what_the_api_refuses_at_the_end_is_read(shop, chooses, event):  # noqa: F811
    """Somebody else took it meanwhile, or the price is another one: with new figures they can order again."""
    _, sent = said(await chooses())
    shop.order, shop.price = {"error": "The price is now 1,300,000g. Please check it and order again."}, price(seat=1_100_000, price=1_300_000, to_pay=1_300_000)
    confirms = event()
    await button(sent["view"], "Order for 1,400,000g").callback(confirms)

    shown = confirms.edit_original_response.call_args.kwargs
    assert shown["content"].startswith("The price is now 1,300,000g") and _labels(shown["view"]) == ["Order for 1,300,000g", "Cancel"]


# ------------------------------------------------------------------------------------- my raid, their seat


@pytest.mark.parametrize("more, says, buttons", [
    ({}, "Your seat is reserved.", ["Cancel seat"]),
    ({"can_cancel": False, "can_say_absent": True}, "Your seat is reserved.", ["I can't come (no gold back)"]),
    ({"can_cancel": False, "is_absent": True}, "You said that you cannot come. Its leader knows it.", []),
    ({"status": "pending", "gold_paid": 0, "is_sent": False, "can_pay": True}, "It is not yours until its payment is confirmed. 1,300,000g is left to pay", ["Cancel seat"]),
    ({"status": "pending", "gold_paid": 300_000, "is_sent": False, "can_pay": True}, "1,000,000g is left to pay", ["Cancel seat"]),
    ({"status": "pending", "gold_paid": 300_000, "is_sent": False}, "do not send the gold now. If you sent it already, tell an admin in your ticket. An admin decides about the 300,000g that arrived.", ["Cancel seat"]),
    ({"status": "pending", "gold_paid": 0, "is_sent": False, "hold": True}, "Wait, do not send the gold yet", ["Cancel seat"]),
    ({"status": "pending", "gold_paid": 0}, "An admin is looking for your payment.", ["Cancel seat"]),
    ({"status": "pending", "gold_paid": 0, "no_seat_left": "No seat left: the last seat of RUN-12 is taken"}, "gives your gold back", ["Cancel seat"]),
    ({"status": "in_progress", "can_cancel": False}, "Your seat is reserved.", []),
])
async def test_my_raid_of_a_customer(more, says, buttons, shop, press):  # noqa: F811
    shop.page = page(seat=mine(**more))

    _, sent = said(await press("mine"))

    fields = embed_fields(sent["embed"])
    assert says in sent["embed"].description, sent["embed"].description
    assert fields["Your Seat"] == "VIP with Voidheart" and fields["Character"] == "Eva-Draenor · Paladin"
    assert fields["Leader"] == "Ana. Cruzada-Draenor invites you in the game"
    assert _labels(sent["view"]) == [*buttons, "See My Order"]


async def test_my_raid_of_somebody_without_a_seat_is_the_one_of_a_booster(shop, press, asked):  # noqa: F811
    assert said(await press("mine"))[0] == "You are not in **RUN-12**. To boost in it, press **Sign up**."
    # A customer who is no booster is not sent to where they cannot go
    asked.page = {"error": "This is for the boosters. You can apply to be one"}
    assert said(await press("mine"))[0] == "You have no seat in **RUN-12**. To get one, press **Buy a seat**."


async def test_they_cancel_it_in_time_and_read_what_comes_back(shop, press, event, fake_api):  # noqa: F811
    shop.page = page(seat=mine())
    _, sent = said(await press("mine"))
    asks = event()
    await button(sent["view"], "Cancel seat").callback(asks)
    shown = asks.response.edit_message.call_args.kwargs
    assert "1,300,000g back in the game" in shown["content"] and "100,000g of balance" in shown["content"]
    assert fake_api.called("cancel_seat") == []

    yes = event()
    await button(shown["view"], "Yes, cancel my seat").callback(yes)

    assert fake_api.called("cancel_seat") == [((12, 111), {})]
    assert yes.edit_original_response.call_args.kwargs["content"] == "Your seat in **RUN-12** is cancelled."


@pytest.mark.parametrize("affiliate", [0, 40_000])
async def test_the_question_says_that_the_balance_of_an_affiliate_pays_first_what_they_owe(affiliate, shop, press, event):  # noqa: F811
    shop.page = page(seat=mine(affiliate_balance_used=affiliate))
    asks = event()

    await button(said(await press("mine"))[1]["view"], "Cancel seat").callback(asks)

    text = asks.response.edit_message.call_args.kwargs["content"]
    assert ("100,000g of balance again at once. If you owe gold as an affiliate, your affiliate balance pays that first. Is it right?" in text) is bool(affiliate)


@pytest.mark.parametrize("from_the_reminder", [True, False])
async def test_who_cannot_come_too_late_reads_that_nothing_comes_back(from_the_reminder, shop, press, event, fake_api):  # noqa: F811
    shop.page = page(seat=mine(can_cancel=False, can_say_absent=True))
    if from_the_reminder:
        text, shown = said(await press("absent"))
    else:
        asks = event()
        await button(said(await press("mine"))[1]["view"], "I can't come (no gold back)").callback(asks)
        shown = asks.response.edit_message.call_args.kwargs
        text = shown["content"]
    assert "not given back" in text and fake_api.called("cannot_come_to_run") == []

    yes = event()
    await button(shown["view"], "Yes, I can't come").callback(yes)

    assert fake_api.called("cannot_come_to_run") == [((12, 111), {})]
    assert "leader" in yes.edit_original_response.call_args.kwargs["content"]


async def test_the_reminder_does_not_take_the_gold_of_who_can_still_cancel(shop, press):  # noqa: F811
    shop.page = page(seat=mine())

    text, sent = said(await press("absent"))

    assert "1,300,000g back in the game" in text and _labels(sent["view"]) == ["Yes, cancel my seat"]


async def test_an_old_reminder_of_somebody_without_a_seat(shop, press):  # noqa: F811
    assert said(await press("absent"))[0] == "You have no seat in **RUN-12**."


@pytest.mark.parametrize("look, custom_id", [("seat_soon", "raid:absent:12"), ("seat_last_call", "raid:mine:12"), ("seat_reserved", "raid:mine:12"), ("seat_wait", None)])
def test_a_notice_of_a_seat_has_its_button(look, custom_id):
    message = notice_message({"title": "RUN-12 Starts Soon" if look == "seat_soon" else "Seat Reserved", "message": "RUN-12 (The Raid) starts", "status": look, "url": "/lookup?order=WOW-0042", "order_number": "WOW-0042"})

    assert [one.item.custom_id for one in message["view"].children] == [custom_id] if custom_id else "view" not in message


# --------------------------------------------------------------------------------------- its payment ticket


async def test_the_ticket_says_what_they_bought(fake_bot, fake_api, fake_guild):
    fake_api.responses["get_payment"] = {"left": 1_400_000, "pay_to": None, "waits": False, "code": "PAY-SEAT01", "hold": False}
    order = {"order_number": "WOW-0042", "status": "pending", "total_gold": 1_400_000, "payment_due_at": None, "region": "eu", "faction": "horde", "seat": seat()}

    embed, view, _ = await OrdersCog(fake_bot)._ask_to_pay(
        "WOW-0042", order, SimpleNamespace(id=111, mention="<@111>"), service_name="The raid · RUN-12", total_gold=1_400_000, character="Eva-Draenor",
        region="eu", again=False,
    )

    fields = embed_fields(embed)
    assert fields["Your Seat"].startswith(f"VIP with Voidheart. It starts <t:{START}:F>") and f"until <t:{CANCEL}:f>" in fields["Your Seat"]
    assert "your seat is reserved then" in fields["📋 How to Pay"] and view is not None


async def test_the_ticket_says_that_the_gold_is_not_sent_yet():
    """And says it again when it is free, with how to pay it. Who had made the trade before they read it can still say it."""
    held, free = {"left": 0, "hold": True}, {"left": 5, "waits": False, "hold": False, "code": "PAY-SEAT01", "pay_to": {"character": "Bank", "realm": "Draenor", "region": "eu", "faction": "horde"}}
    order = {"order_number": "WOW-0042", "status": "pending", "customer_discord_id": "111", "seat": seat(), "payment_due_at": None}

    called, message = how_its_payment_is("WOW-0042", order, held, None)
    assert (called, message["embed"].title, _labels(message["view"])) == ("<@111>", "Wait, Do Not Send the Gold Yet", ["I Sent the Gold"])
    assert "If you had made the trade already" in message["embed"].description and not asks_for_gold(held)
    _, message = how_its_payment_is("WOW-0042", order, free, None)
    assert "You can pay order **WOW-0042** now." in message["embed"].description and message["view"]
    embed = discord.Embed()
    add_how_to_pay(embed, "WOW-0042", held)
    assert "Do not send the gold yet" in embed_fields(embed)["📋 How to Pay"] and _labels(sent_button("WOW-0042", "111", held)) == ["I Sent the Gold"]


async def test_a_seat_that_is_free_and_that_nobody_can_be_paid_for_says_who_tells_it():
    """The ticket said that it would say when it is free. Nobody receives that gold now, so it does not ask for it."""
    order = {"order_number": "WOW-0042", "status": "pending", "customer_discord_id": "111", "seat": seat(can_pay=True), "payment_due_at": None}
    nobody = {"left": 5, "waits": True, "hold": False, "code": "PAY-SEAT01", "pay_to": None}

    called, message = how_its_payment_is("WOW-0042", order, nobody, None)

    assert (called, message["embed"].title) == ("<@111>", "Your Seat Is Free Again") and "view" not in message
    assert "An admin will tell you which character receives its gold" in message["embed"].description
    assert how_its_payment_is("WOW-0042", {**order, "seat": None}, nobody, None) is None  # any other order was never told to wait


@pytest.fixture
def ticket_pass(fake_bot, fake_api, fake_guild, monkeypatch):
    """The payment ticket of a seat, and the pass of every minute with how the API says that its order is."""
    monkeypatch.setattr(Config, "WFPAYMENT_CATEGORY_ID", 44)
    monkeypatch.setattr(tasks.Loop, "start", lambda self, *args, **kwargs: None)
    ticket = fake_guild.add_channel(FakeChannel(501, "payment-wow-0042", 44))
    ticket.created_at = discord.utils.utcnow() - timedelta(minutes=10)
    pay_to = {"character": "Bank", "realm": "Draenor", "region": "eu", "faction": "horde"}
    payments = {
        "held": {"left": 0, "hold": True}, "free": {"left": 5, "hold": False, "waits": False, "code": "PAY-SEAT01", "pay_to": pay_to},
        "nobody": {"left": 5, "hold": False, "waits": True, "code": "PAY-SEAT01", "pay_to": None}, "sent": {"left": 0, "hold": False, "is_sent": True},
    }
    state = SimpleNamespace(ticket=ticket, cog=BoosterCog(fake_bot))

    async def look(how, now=None):
        """`now`: how it is when it is read again, if it is not as in the list."""
        order = {
            "order_number": "WOW-0042", "status": "pending", "customer_discord_id": "111", "discord_channel_id": "501", "gold_paid": 0, "total_gold": 5,
            "created_at": iso_in(-3600), "payment_due_at": None, "asks_for_gold": how == "free", "seat": seat(hold=how == "held", can_pay=how in ("free", "nobody")),
        }
        fake_api.responses |= {"list_orders": [order], "get_order": order, "get_payment": payments[now or how]}
        await state.cog.check_payment_tickets_task.coro(state.cog)
        return [message.embed.title for message in ticket.sent]

    state.look, state.restart = look, lambda: setattr(state, "cog", BoosterCog(fake_bot))
    return state


async def _opens(ticket, payment) -> None:
    """The first message of a payment ticket."""
    embed = discord.Embed(title="💰 Payment Required: WOW-0042")
    add_how_to_pay(embed, "WOW-0042", payment, is_seat=True)
    await ticket.send(embed=embed, view=sent_button("WOW-0042", "111", payment))


WAIT, PAY, FREE = "Wait, Do Not Send the Gold Yet", "Where to Send Your Gold", "Your Seat Is Free Again"
FIRST = "💰 Payment Required: WOW-0042"
HOLDS, TO_PAY = {"left": 0, "hold": True}, {"left": 5, "waits": False, "pay_to": {"character": "Bank", "realm": "Draenor", "region": "eu", "faction": "horde"}}


@pytest.mark.parametrize("opened, how, says", [
    (TO_PAY, "held", WAIT), (HOLDS, "free", PAY), (HOLDS, "nobody", FREE),
], ids=["it has to wait", "it is free", "it is free and nobody can be paid"])
async def test_a_ticket_that_missed_what_the_backend_said_says_it_once(opened, how, says, ticket_pass):  # noqa: F811
    """The bot was off, or Discord failed: a customer who only reads the ticket would send the gold for nothing, or lose their seat waiting."""
    await _opens(ticket_pass.ticket, opened)

    assert await ticket_pass.look(how) == [FIRST, says]
    assert await ticket_pass.look(how) == [FIRST, says]
    ticket_pass.restart()
    assert await ticket_pass.look(how) == [FIRST, says]


async def test_a_ticket_follows_each_change_and_not_only_the_first(ticket_pass):
    await _opens(ticket_pass.ticket, TO_PAY)

    for how in ("held", "free", "held", "sent", "nobody"):
        said = await ticket_pass.look(how)

    assert said == [FIRST, WAIT, PAY, WAIT, FREE]
    assert ticket_pass.ticket.sent[1].content == "<@111>"


@pytest.mark.parametrize("opened, how, now", [
    (TO_PAY, "free", None), (HOLDS, "held", None), (HOLDS, "sent", None), (HOLDS, "free", "held"), (TO_PAY, "held", "free"),
], ids=["nothing changed", "it waits already", "they say that they sent it", "it has to wait again since", "it is free again since"])
async def test_a_ticket_that_says_how_it_is_says_nothing_new(opened, how, now, ticket_pass):  # noqa: F811
    await _opens(ticket_pass.ticket, opened)

    assert await ticket_pass.look(how, now) == [FIRST]


async def test_a_ticket_that_the_backend_told_is_not_told_again(ticket_pass):
    await _opens(ticket_pass.ticket, TO_PAY)
    await ticket_pass.look("free")
    order = {"status": "pending", "customer_discord_id": "111", "seat": seat(hold=True)}
    called, message = how_its_payment_is("WOW-0042", order, HOLDS, None)
    await ticket_pass.ticket.send(called, **message)  # its webhook

    assert await ticket_pass.look("held") == [FIRST, WAIT]


async def test_a_reserved_seat_closes_its_payment_ticket(cog, api, channel, fake_guild, fake_bot, fake_api, monkeypatch):  # noqa: F811
    """And its customer reads where they talk now. It is not in the lists of the bot, so its run says it. One that somebody deleted by hand is
    forgotten."""
    monkeypatch.setattr(Config, "WFPAYMENT_CATEGORY_ID", 44)
    fake_bot.cogs["BoosterCog"] = tickets = BoosterCog(fake_bot)
    ticket = fake_guild.add_channel(FakeChannel(501, "payment-wow-0042", 44))
    older = fake_guild.add_channel(FakeChannel(503, "payment-wow-0044", 44))  # of another copy of the app, with the same numbers
    made = {"created_at": iso_in(-60)}
    api.runs = [run(channel={
        "id": None, "pinned_id": None, "is_over": False, "made_at": "2026-12-01T00:00:00", "crew": [], "roles": [], "customers": [], "inside": [],
        "outside": [], "paid_tickets": [
            {"order_number": "WOW-0042", "discord_channel_id": "501", **made}, {"order_number": "WOW-0043", "discord_channel_id": "502", **made},
            {"order_number": "WOW-0044", "discord_channel_id": "503", "created_at": iso_in(3600)},
        ],
    })]
    fake_api.responses["update_order"] = True

    await cog.follow_runs()
    await asyncio.gather(*tickets._cleanup_tasks)

    said, = ticket.sent
    room = next(one for one in fake_guild.text_channels if one.name == "raid-12")
    assert ticket.deleted and "Your seat in **RUN-12** is reserved." in said.embed.description and room.mention in said.embed.description
    assert not older.deleted and older.sent == []
    assert {(args[0], args[1]["deleted_channel_id"]) for args, _ in fake_api.called("update_order")} == {("WOW-0042", "501"), ("WOW-0043", "502")}


@pytest.mark.parametrize("channel_id", [0, 999], ids=["without the setting", "with a channel that is not there"])
async def test_a_reserved_seat_closes_its_ticket_also_without_the_channel_of_the_runs(channel_id, cog, api, fake_guild, fake_bot, monkeypatch):  # noqa: F811
    """The web sells seats all the same, and their tickets would go on asking for gold that was paid."""
    monkeypatch.setattr(Config, "WFPAYMENT_CATEGORY_ID", 44)
    monkeypatch.setattr(Config, "RAIDS_CHANNEL_ID", channel_id)
    fake_bot.cogs["BoosterCog"] = tickets = BoosterCog(fake_bot)
    ticket = fake_guild.add_channel(FakeChannel(501, "payment-wow-0042", 44))
    api.runs = [run(), run(13, channel={
        "id": None, "pinned_id": None, "is_over": False, "made_at": "2026-12-01T00:00:00", "crew": [], "roles": [], "customers": [], "inside": [],
        "outside": [], "paid_tickets": [{"order_number": "WOW-0042", "discord_channel_id": "501", "created_at": iso_in(-60)}],
    })]

    assert await cog.follow_runs() is (channel_id == 0)
    await asyncio.gather(*tickets._cleanup_tasks)

    said, = ticket.sent
    assert ticket.deleted and "Your seat in **RUN-13** is reserved." in said.embed.description
    assert "https://app.test/lookup?order=WOW-0042" in said.embed.description  # there is no message of the run with My raid
    assert [one.name for one in fake_guild.text_channels if one.name.startswith("raid-")] == []


# ------------------------------------------------------------------------------------------- the admins


@pytest.fixture
def runs_it(asked, press):  # noqa: F811
    """The table of an admin of the orders."""
    async def open_it(**more):
        asked.page = crew(**{"can_manage": True, "can_choose_leader": True, "waiting": 0, "table": [row()], "seats": [], "version": 3, "customers": [], **more})
        return said(await press("manage"))[1]
    return open_it


def paying(number="WOW-0042", **more) -> dict:
    return {
        "order_id": "o-1", "order_number": number, "customer": LINK, "character_name": "Eva", "character_realm": "Draenor", "character_class": "paladin",
        "armor": "plate", "seat": "VIP", "item": None, "is_absent": False, "total_gold": 1_200_000, "gold_paid": 0, "balance_used": 0, "is_reserved": False,
        "is_sent": True, "no_seat_left": None, "to_give_back": 0, **more,
    }


async def test_an_admin_reads_the_payments_that_wait(runs_it):
    sent = await runs_it(seats=[
        paying(is_reserved=True), paying("WOW-0043"), paying("WOW-0044", is_sent=False), paying("WOW-0045", no_seat_left="No seat left: the last seat of RUN-12 is taken"),
        paying("WOW-0046", to_give_back=900_000), paying("WOW-0047", is_sent=False, gold_paid=200_000),
        paying("WOW-0048", is_reserved=True, to_give_back=500_000),  # its run is closed, and a part of it goes back
    ])

    text = embed_fields(sent["embed"])["Payments"]
    assert "WOW-0042" not in text  # it is reserved: it is among the customers
    assert "**WOW-0043** · " + SEEN in text and "1,200,000g, they say that they sent it" in text and "WOW-0044" in text and "not paid" in text
    assert "No seat left" in text and "900,000g to give back with `/admin refund`" in text
    assert "**WOW-0048**" in text and "500,000g to give back with `/admin refund`" in text
    assert "1,200,000g, and only 200,000g of it arrived" in text
    assert [label for label in _labels(sent["view"]) if label != "Another leader"] == ["Seats", "Move", "Cancel the run"]


async def test_who_boosts_in_the_run_reads_that_another_admin_does_it(runs_it):
    """How each payment is, without the command that would say no, and why once for all of them. Nothing while none of them waits."""
    why = "You boost in RUN-12, or signed up for it: another admin, or the owner, writes down the gold and the price of its seats."
    theirs = {"another_writes": why}
    sent = await runs_it(cannot_report="You were in RUN-12", seats=[
        paying(**theirs), paying("WOW-0045", no_seat_left="No seat left: the last seat of RUN-12 is taken", **theirs), paying("WOW-0046", to_give_back=900_000, **theirs),
    ])

    fields = embed_fields(sent["embed"])
    assert [line.rsplit(" · ", 1)[1] for line in fields["Payments"].split("\n")] == [
        "1,200,000g, they say that they sent it", "No seat left: the last seat of RUN-12 is taken. If its 1,200,000g arrived, it goes back", "900,000g to give back",
    ]
    assert fields["For Another Admin"] == f"You were in RUN-12\n{why}"

    sent = await runs_it(seats=[paying(is_reserved=True, **theirs)])
    assert not {"Payments", "For Another Admin"} & embed_fields(sent["embed"]).keys()


async def test_a_leader_has_no_buttons_of_the_admins(runs_it):
    sent = await runs_it(can_choose_leader=False, seats=None, version=None)

    assert _labels(sent["view"]) == [] and "Payments" not in embed_fields(sent["embed"])


@pytest.mark.parametrize("label, written, called, given", [
    ("Seats", {"how_many": "9"}, "set_run_seats", (12, 111, {"seats": 9, "version": 3})),
    ("Move", {"new_date": "2100-02-03 20:00"}, "move_run", (12, 111, {"start_at": "2100-02-03T20:00:00+00:00", "version": 3})),
])
async def test_an_admin_changes_the_run(label, written, called, given, runs_it, event, fake_api, asked):  # noqa: F811
    fake_api.responses |= {name: lambda *_: asked.page for name in ("set_run_seats", "move_run", "cancel_run")}
    sent = await runs_it()
    opens = event()
    await button(sent["view"], label).callback(opens)
    form = opens.response.send_modal.call_args.args[0]
    fill(form, **written)
    sends = event()
    await form.on_submit(sends)

    if label == "Move":  # everybody hears it, so it asks first
        shown = sends.response.edit_message.call_args.kwargs
        assert "RUN-12" in shown["content"] and "<t:" in shown["content"] and fake_api.called(called) == []
        sends = event()
        await button(shown["view"], "Yes, move it").callback(sends)
    assert fake_api.called(called) == [(given, {})]
    assert sends.edit_original_response.call_args.kwargs["embed"].title.startswith("RUN-12")


@pytest.mark.parametrize("label, written", [("Seats", {"how_many": "many"}), ("Move", {"new_date": "tomorrow"})])
async def test_what_cannot_be_read_changes_nothing(label, written, runs_it, event, fake_api):  # noqa: F811
    opens = event()
    await button((await runs_it())["view"], label).callback(opens)
    form = opens.response.send_modal.call_args.args[0]
    fill(form, **written)
    sends = event()

    await form.on_submit(sends)

    assert sends.response.send_message.call_args.kwargs["ephemeral"] is True and not fake_api.called("set_run_seats") + fake_api.called("move_run")


async def test_an_admin_cancels_the_run_and_reads_first_what_it_does(runs_it, event, fake_api, asked):  # noqa: F811
    fake_api.responses["cancel_run"] = lambda *_: asked.page
    sent = await runs_it(seats=[paying(is_reserved=True), paying("WOW-0043")])
    asks = event()
    await button(sent["view"], "Cancel the run").callback(asks)
    shown = asks.response.edit_message.call_args.kwargs
    assert "Its 2 customers get everything back" in shown["content"] and fake_api.called("cancel_run") == []

    await button(shown["view"], "Yes, cancel it").callback(event())

    assert fake_api.called("cancel_run") == [((12, 111, 3), {})]


async def test_an_admin_with_a_seat_that_is_late_reads_who_cancels_the_run(runs_it):
    why = ("You have a seat in RUN-12 that can no longer be cancelled for gold. Another admin, or the owner, cancels the run, or gives it another date "
           "or another limit to cancel: you can only delay it, 3 hours at most")

    sent = await runs_it(seats=[paying(is_reserved=True)], cannot_cancel=why)

    assert [label for label in _labels(sent["view"]) if label != "Another leader"] == ["Seats", "Move"]
    assert embed_fields(sent["embed"])["For Another Admin"] == why


@pytest.mark.parametrize("why", [None, "You have a seat in RUN-12 that can no longer be cancelled for gold. Another admin, or the owner, cancels the run"])
async def test_so_it_is_with_a_run_where_no_boss_died(why, runs_it, asked):  # noqa: F811
    sent = await runs_it(
        run={**crew()["run"], "status": "reported"}, report={"bosses_killed": 0, "bosses_total": 8, "note": "", "number": 1}, cannot_cancel=why)

    assert ("Cancel the run" in _labels(sent["view"])) is (why is None)
    assert embed_fields(sent["embed"]).get("For Another Admin") == why


@pytest.mark.parametrize("why, says", [
    (None, "After more than 3 hours of delay, or with an earlier date, its customers can cancel and get everything back."),
    ("Another admin does it", "You have a seat in it, so you can only delay it, 3 hours at most: with another date it could be cancelled again."),
])
async def test_before_it_moves_they_read_what_they_can_do(why, says, runs_it, event):  # noqa: F811
    opens, sends = event(), event()
    await button((await runs_it(cannot_cancel=why))["view"], "Move").callback(opens)
    form = opens.response.send_modal.call_args.args[0]
    fill(form, new_date="2100-02-03 20:00")

    await form.on_submit(sends)

    asks = sends.response.edit_message.call_args.kwargs["content"]
    assert asks.endswith(f"Everybody in it is told. {says} Is it right?") and asks.count("3 hours") == 1


def gold(**more) -> dict:
    return {
        "order_number": "WOW-0042", "status": "pending", "service_name": "The raid · RUN-12", "character_name": "Eva", "character_realm": "Draenor",
        "total_gold": 400_000, "gold_paid": 0, "left": 400_000, "is_sent": True, "code": "PAY-SEAT01", "refund": None, "customer_discord_id": "111",
        "collected_by": None, "hand_over": None, "seat": seat(), **more,
    }


SENT = {
    "order_number": "WOW-0042", "gold_amount": 400_000, "character_received": "Bank", "realm_received": "Draenor", "payment_method": "trade",
    "payment_code": "PAY-SEAT01", "without_code": False,
}


async def test_an_admin_reads_what_is_bought_with_the_gold():
    fields = embed_fields(ask_for_code(gold(), SENT))

    assert fields["Seat"] == "VIP with Voidheart in RUN-12"


async def test_gold_without_a_seat_is_given_back_with_a_button(fake_bot, fake_api, event):  # noqa: F811
    from cogs.admin import AdminCog

    taken = "No seat left: the last seat of RUN-12 is taken"
    fake_api.responses |= {
        "get_gold": gold(seat=seat(no_seat_left=taken)),
        "create_transaction": {"transaction_id": "12345678-1", "order_status": "cancelled", "gold_paid": 400_000, "total_gold": 400_000, "refund_open": True},
    }
    made = event(user_id=5)
    made.user.display_name = "Boss"

    await AdminCog.confirm_payment.callback(AdminCog(fake_bot), made, "WOW-0042", 400_000, "Bank", "Draenor", total_gold=450_000, code="PAY-SEAT01")

    shown = made.followup.send.call_args.kwargs
    assert taken in shown["embed"].description and "Manage" in shown["embed"].description and fake_api.called("create_transaction") == []
    await button(shown["view"], "Give the Gold Back").callback(gives := event(user_id=5))
    sent, = fake_api.called("create_transaction")[0][0]
    assert sent["give_back"] is True and sent["payment_code"] == "PAY-SEAT01" and "total_gold" not in sent  # its price does not change any more
    assert "/admin refund" in gives.followup.send.call_args.kwargs["embed"].description


async def test_with_gold_of_it_written_down_already_it_asks_if_this_is_other_gold(fake_bot, fake_api, event):  # noqa: F811
    """The command again would write the same gold a second time, and twice as much would go back."""
    from cogs.admin import AdminCog

    fake_api.responses |= {
        "get_gold": gold(gold_paid=100_000, seat=seat(no_seat_left="No seat left: the last seat of RUN-12 is taken")),
        "create_transaction": {"transaction_id": "12345678-1", "order_status": "cancelled", "gold_paid": 200_000, "total_gold": 400_000, "refund_open": True},
    }
    made = event(user_id=5)
    made.user.display_name = "Boss"
    await AdminCog.confirm_payment.callback(AdminCog(fake_bot), made, "WOW-0042", 100_000, "Bank", "Draenor", code="PAY-SEAT01")

    await button(made.followup.send.call_args.kwargs["view"], "Give the Gold Back").callback(gives := event(user_id=5))

    asks = gives.response.edit_message.call_args.kwargs
    assert asks["embed"].title == "Is This Other Gold? WOW-0042" and "100,000g of this order is written down already" in asks["embed"].description
    assert fake_api.called("create_transaction") == []
    await button(asks["view"], "It Is Other Gold: Write It Down").callback(event(user_id=5))
    sent, = fake_api.called("create_transaction")[0][0]
    assert (sent["give_back"], sent["arrived_before"]) == (True, 100_000)


async def test_the_window_to_give_it_back_asks_for_the_code_if_it_was_not_said():
    shown = ask_to_give_back(gold(seat=seat(no_seat_left="No seat left")), {**SENT, "payment_code": None})

    assert "400,000g" in str(shown.to_dict())


async def test_a_mail_for_a_seat_that_is_taken_says_that_it_goes_back(fake_api, event):  # noqa: F811
    """What they choose is what they read: it is sent with it, and the API refuses another thing."""
    outcome = {"given_by": "customer", "happens": "The seat is taken: the order is cancelled, and 400,000g goes back to Eva.", "left": 0, "why_not": None}
    mails = [{
        "sender": "Eva-Draenor", "code": f"PAY-SEAT0{n}", "copper": 4_000_000_000, "at": 1_798_600_000, "gold": 400_000, "order_number": f"WOW-004{n}",
        "service": "The raid", "customer": "Eva", "advertiser": None, "arrived_before": 0, "given_by": "customer", "outcomes": [{**outcome, "gives_back": back}],
        "notes": [], "doubts": [], "why_not": None, "tick": True,
    } for n, back in ((1, True), (2, False))]
    fake_api.responses["write_arrived"] = {"rows": [], "says": "2 written down."}
    view = ArrivedView(fake_api, {"character": "Bank-Draenor", "mails": mails})

    await view.write.callback(event(user_id=5))

    assert [mail["give_back"] for mail in fake_api.called("write_arrived")[0][0][1]] == [True, False]


# ----------------------------------------------------------------------------------- the channel of the run


def test_the_channel_says_who_cannot_come_and_never_what_they_paid():
    customer = {"character_name": LINK, "character_realm": "Draenor", "character_class": "paladin", "armor": "plate", "seat": "VIP", "item": None, "is_absent": True}
    shown = run(channel={
        "id": "1", "pinned_id": None, "is_over": False, "made_at": "2026-12-01T00:00:00", "crew": [{**member(), "discord_id": "1"}],
        "roles": [{"role": "tank", "filled": 1, "needed": None}], "customers": [customer], "paid_tickets": [], "inside": ["1"], "outside": [],
    })

    text = channel_embed(shown).description
    assert "cannot come" in text and "000g" not in text and SEEN[:10] in text


def test_an_order_that_is_a_seat_says_it_in_my_status(fake_bot):
    order = {
        "order_number": "WOW-0042", "status": "confirmed", "total_gold": 5, "service_name": "The raid · RUN-12", "character_name": "Eva",
        "character_realm": "Draenor", "region": "eu", "faction": "horde", "seat": seat(),
    }

    fields = embed_fields(OrdersCog(fake_bot).create_order_embed(order))
    # Once its run is closed it says how many boosters finished it: they are no team of this customer
    assert "Team" not in embed_fields(OrdersCog(fake_bot).create_order_embed({**order, "status": "completed", "required_boosters": 19}))

    assert fields["Status"].endswith("Seat Reserved") and fields["Your Seat"].startswith("VIP with Voidheart")
    assert "**My raid**" in fields["Your Seat"] and "Booster" not in fields  # the ones of its run do it


@pytest.mark.parametrize("status, more, says", [
    ("pending", {"can_cancel": True}, f"You can cancel it and get everything back until <t:{CANCEL}:f>."),
    ("pending", {"can_cancel": True, "cancel_until": "2020-01-01T20:00:00"}, "Once it is paid, it can no longer be cancelled for gold."),
    ("confirmed", {}, f"You can cancel it and get everything back until <t:{CANCEL}:f>."),
    ("confirmed", {"can_cancel": False, "cancel_until": "2020-01-01T20:00:00"}, "It can no longer be cancelled for gold."),
])
def test_my_status_says_until_when_a_seat_is_cancelled(status, more, says):
    assert f"\n{says} In its run, **My raid** says how it is." in about_a_seat({"status": status, "seat": seat(**more)})


@pytest.mark.parametrize("status, run_status", [("cancelled", "scheduled"), ("cancelled", "cancelled"), ("in_progress", "in_progress"), ("completed", "completed")])
def test_a_seat_that_cannot_be_cancelled_any_more_does_not_say_until_when(status, run_status):
    said = about_a_seat({"status": status, "seat": seat(run_status=run_status, can_cancel=False)})

    assert said.startswith("VIP with Voidheart. It starts") and "cancel" not in said
    assert ("My raid" in said) is (status == "in_progress")
