"""What the web lets do, Discord lets do too, and each place says the same of how to pay.

Covers:
- A booster moves an order to its last stage, and completes it from there: the API decides
- The ticket of a payment, /admin setprice, the quick reply and a character that was missing say whom to pay, in one way
- The code of a payment is only in the ticket where its customer pays, and nobody asks for a payment that was marked as sent
- The addon exports only the orders that the API gives to whoever asks
- Somebody who was refused can apply again, and an advertiser's order has no mark of the bot in its name
- The bot says which roles Discord did not change, and what being available really does
"""
import base64
import json
from types import SimpleNamespace

import discord
import pytest

import looks
import webhook_handlers
from cogs.admin import AdminCog
from cogs.advertiser import BookOrderModal
from cogs.applications import AdvertiserApplicationsCog, ApplicationsCog
from cogs.order_export import OrderExportCog
from cogs.orders import OrdersCog
from cogs.tickets import BoosterCog, CannedResponsesView, TicketsCog
from config import Config
from tests.fakes import FakeChannel, FakeMember, FakeReply, FakeRole, embed_fields, forbidden

NUMBER = "WOW-0001"
PAY_TO = {"character": "Bankalt", "realm": "Aggra (Português)", "region": "eu", "faction": "horde"}
PAYMENT = {"order_number": NUMBER, "left": 70000, "pay_to": PAY_TO, "code": "PAY-SECRET", "is_sent": False}
SENT = {"order_number": NUMBER, "left": 0, "pay_to": None, "code": None, "is_sent": True}
HOW = (
    "1. Trade **70,000g** to **Bankalt-Aggra (Português)** (EU Horde)\n"
    "2. Whisper your code `PAY-SECRET` during the trade\n"
    "3. Press **I Sent the Gold** below, or on [your order page](https://app.test/lookup?order=WOW-0001)\n"
    "4. An admin will confirm it. You can post a screenshot of the trade here, but you do not need one"
)


@pytest.fixture
def click(fake_guild):
    """Somebody uses a command or a button. `said` is what they read, in private unless `seen` says otherwise."""
    def build(member, **more):
        said = []

        async def send(content=None, **kwargs):
            said.append(content or kwargs["embed"])
            build.kwargs = kwargs

        async def nothing(*args, **kwargs):
            return None
        return SimpleNamespace(
            user=member, guild=fake_guild, said=said, delete_original_response=nothing,
            response=SimpleNamespace(defer=nothing, send_message=send), followup=SimpleNamespace(send=send), **more,
        )
    return build


# --------------------------------------------------------------------------------- the last stage, and completing


def test_a_booster_can_choose_every_stage_of_the_web():
    choices = BoosterCog.booster_group.get_command("track").get_parameter("step").choices

    assert {choice.value: choice.name for choice in choices} == {
        value: f"{icon} {name}" for value, (name, icon) in looks.STAGES.items()
    }
    assert "waiting_completion" in looks.STAGES


async def test_the_last_stage_says_what_comes_next(booster_cog, fake_api, booster_member, click, make_order):
    fake_api.responses.update(get_order=make_order(status="in_progress"), move_stage={"success": True})
    use = click(booster_member)

    await BoosterCog.update_track.callback(booster_cog, use, NUMBER, SimpleNamespace(value="waiting_completion"))

    assert fake_api.called("move_stage") == [((NUMBER, "111", "waiting_completion"), {})]
    assert "Waiting for Completion" in use.said[0] and "/booster complete" in use.said[0]


@pytest.mark.parametrize("answer, says", [
    ({"success": True, "status": "completed"}, "🏆 Order **WOW-0001** is completed. See what you earned with `/booster earnings`."),
    ({"error": "Move the order to its last stage first: Waiting for Completion"},
     "Move the order to its last stage first: Waiting for Completion"),
    (None, "The order could not be completed. Please try again later."),
])
async def test_a_booster_completes_their_order(answer, says, booster_cog, fake_api, booster_member, click):
    fake_api.responses["complete_order"] = answer
    use = click(booster_member)

    await BoosterCog.complete_order.callback(booster_cog, use, " wow-0001 ")

    assert fake_api.called("complete_order") == [((NUMBER, "111"), {})] and use.said == [says]


async def test_a_wrong_number_asks_nothing(booster_cog, fake_api, booster_member, click):
    use = click(booster_member)

    await BoosterCog.complete_order.callback(booster_cog, use, "the one of yesterday")

    assert fake_api.calls == [] and "Invalid order number" in use.said[0]


# ----------------------------------------------------------------------------------------------------- how to pay


@pytest.fixture
def pay(fake_bot, fake_api, fake_guild, customer_member, make_order):
    """The ticket where the order is paid, as it opens."""
    async def open(payment=PAYMENT, **order) -> FakeChannel:
        fake_guild.add_channel(FakeChannel(id=Config.WFPAYMENT_CATEGORY_ID, name="Payments"))
        fake_api.responses["get_order"] = make_order(status="pending", gold_paid=0, **{"total_gold": 70000, **order})
        fake_api.responses["get_payment"] = payment
        return await OrdersCog(fake_bot).create_payment_ticket(
            guild=fake_guild, order_number=NUMBER, customer=customer_member, service_name="Mythic+ 10",
            total_gold=order.get("total_gold", 70000), character_name="Thrall", character_realm="Draenor", region="eu",
        )
    return open


async def test_the_ticket_of_the_payment_says_whom_to_pay(pay):
    assert embed_fields((await pay()).sent[0].embed)["📋 How to Pay"] == HOW


@pytest.mark.parametrize("payment", [{**PAYMENT, "pay_to": None}, None], ids=["there is none", "the API does not say"])
async def test_without_a_character_the_customer_waits_for_an_admin(payment, pay):
    said = embed_fields((await pay(payment)).sent[0].embed)["📋 How to Pay"]

    assert said.startswith("1. Wait here: an admin will tell you which character receives the gold\n")
    assert ("PAY-SECRET" in said) == bool(payment) and "None" not in said


async def test_the_time_to_pay_starts_with_the_character(pay):
    """The API gives no date then, and says that no time runs yet."""
    channel = await pay({**PAYMENT, "pay_to": None, "waits": True})

    fields = embed_fields(channel.sent[0].embed)
    assert fields["📋 How to Pay"].startswith(
        "1. Wait here: an admin will tell you which character receives the gold. Your time to pay starts then\n",
    )
    assert "Pay Before" not in fields


async def test_a_custom_order_says_nothing_of_paying_until_it_has_a_price(pay, fake_api):
    channel = await pay(total_gold=0, needs_price=True)

    assert "📋 How to Pay" not in embed_fields(channel.sent[0].embed) and fake_api.called("get_payment") == []


GO_ON = "<@222> The price has been set! Please proceed with payment."


@pytest.mark.parametrize("name, payment, how, call", [
    ("payment-wow-0001", PAYMENT, HOW, GO_ON),
    # An order that went back to wait for its payment still has the ticket that its booster reads
    ("order-wow-0001", PAYMENT, "The steps are on [your order page](https://app.test/lookup?order=WOW-0001)", GO_ON),
    ("payment-wow-0001", SENT, None, "<@222> The price has been set!"),
], ids=["its payment ticket", "the ticket of its booster", "marked as sent"])
async def test_the_price_of_an_order_says_how_to_pay_it(name, payment, how, call, fake_bot, fake_api, fake_guild, make_order, click):
    ticket = fake_guild.add_channel(FakeChannel(id=77, name=name))
    fake_api.responses.update(
        get_order=make_order(status="pending", total_gold=0, discord_channel_id="77"), change_order={"success": True},
        get_payment=payment,
    )

    await AdminCog.set_price.callback(AdminCog(fake_bot), click(FakeMember(888, "Boss")), NUMBER, 70000)

    said, called = ticket.sent
    assert (embed_fields(said.embed).get("📋 How to Pay"), called.content) == (how, call)


@pytest.fixture
def hook(monkeypatch, fake_bot):
    monkeypatch.setattr(webhook_handlers, "_bot", fake_bot)
    monkeypatch.setattr(Config, "BOT_API_KEY", "test-key")

    async def post(handler, key="test-key", **body):
        async def read():
            return body
        response = await handler(SimpleNamespace(headers={"X-Bot-Key": key}, json=read))
        return response.status, json.loads(response.body)
    return post


@pytest.fixture
def again(hook, fake_bot, fake_api, fake_guild, make_order, booster_cog):
    """An admin sent an order back to wait for its payment (open_payment_ticket in the backend)."""
    fake_bot.cogs["OrdersCog"] = OrdersCog(fake_bot)
    fake_guild.add_channel(FakeChannel(id=Config.WFPAYMENT_CATEGORY_ID, name="Payments"))

    async def send(**order):
        order = make_order(**{"status": "pending", "gold_paid": 0, "total_gold": 70000, **order})
        left = order["total_gold"] - order["gold_paid"]
        fake_api.responses.setdefault("get_order", order)
        fake_api.responses["get_payment"] = {**PAYMENT, "left": left} if left > 0 else {**SENT, "is_sent": False}
        return await hook(
            webhook_handlers.handle_order_created, order_number=NUMBER, customer_discord_id="222", service_name="Mythic+ 10",
            total_gold=order["total_gold"], character_name="Thrall", character_realm="Draenor", region="eu", again=True,
        )
    return send


async def test_an_order_that_has_to_be_paid_again_gets_a_payment_ticket(again, fake_api, fake_guild):
    """The one of its booster is not where it is paid, and it stays."""
    playing = fake_guild.add_channel(FakeChannel(id=70, name="order-wow-0001", category_id=20))

    status, answer = await again(discord_channel_id="70")

    opened = fake_guild.created[0]["channel"]
    assert (status, answer["channel_id"], opened.name) == (200, str(opened.id), "payment-wow-0001")
    first, call = opened.sent
    assert first.embed.title == "💰 Payment Required: WOW-0001" and "waits for its payment again" in first.embed.description
    assert embed_fields(first.embed)["📋 How to Pay"] == HOW and call.content == "<@&40> This order waits for its payment again."
    assert fake_api.called("update_order") == [((NUMBER, {"discord_channel_id": str(opened.id)}), {})]
    assert playing.sent == [] and not playing.deleted


async def test_an_order_whose_payment_ticket_is_open_does_not_get_another(again, fake_api, fake_guild):
    """It is the same one that says the new date on the page of the order. An admin can go back at once."""
    open_now = fake_guild.add_channel(FakeChannel(id=77, name="payment-wow-0001", category_id=30))

    assert await again(discord_channel_id="77") == (200, {"success": True, "channel_id": "77"})

    assert fake_guild.created == [] and fake_api.called("update_order") == []
    told, = open_now.sent
    assert told.content == "<@222>" and "waits for its payment again" in told.embed.description
    assert embed_fields(told.embed)["📋 How to Pay"] == HOW


async def test_a_payment_ticket_that_the_order_did_not_know_is_its_ticket_now(again, fake_api, fake_guild):
    """It has the one of its booster. The date, and that the payment was sent, are written in the one that the API knows."""
    fake_guild.add_channel(FakeChannel(id=70, name="order-wow-0001", category_id=20))
    open_now = fake_guild.add_channel(FakeChannel(id=77, name="payment-wow-0001", category_id=30))

    assert await again(discord_channel_id="70") == (200, {"success": True, "channel_id": "77"})

    assert fake_guild.created == [] and len(open_now.sent) == 1
    assert fake_api.called("update_order") == [((NUMBER, {"discord_channel_id": "77"}), {})]


@pytest.mark.parametrize("what", ["the API does not answer", "an outage of Discord"])
async def test_nobody_opens_a_second_payment_ticket_without_knowing_if_there_is_one(what, again, fake_api, fake_guild):
    """The backend waits a little more, and then the admins look at it."""
    open_now = fake_guild.add_channel(FakeChannel(id=77, name="payment-wow-0001", category_id=30))
    if what == "the API does not answer":
        fake_api.responses["get_order"] = None
    else:
        fake_guild.unavailable = True

    assert (await again(discord_channel_id="77"))[0] == 503

    assert fake_guild.created == [] and open_now.sent == [] and fake_api.called("update_order") == []


@pytest.mark.parametrize("why", ["_closing_payments", "_told_end"], ids=["it is closing", "Discord did not let the bot delete it"])
async def test_a_payment_ticket_that_is_closing_is_not_open(why, again, booster_cog, fake_guild):
    """It says that the payment is confirmed, and it is deleted in half a minute, or as soon as Discord lets."""
    closing = fake_guild.add_channel(FakeChannel(id=77, name="payment-wow-0001", category_id=30))
    getattr(booster_cog, why).add(closing.id)

    assert (await again(discord_channel_id="77"))[0] == 200

    assert [one["name"] for one in fake_guild.created] == ["payment-wow-0001"] and closing.sent == []


@pytest.mark.parametrize("order", [
    {"gold_paid": 70000}, {"total_gold": 0}, {"total_gold": 0, "affiliate_balance_used": 70000},
], ids=["its gold arrived", "a sale took the whole price off", "the balance covers it"])
async def test_an_order_with_nothing_left_to_pay_says_that_an_admin_looks_at_it(order, again, fake_guild):
    """An admin took back the confirmation: nobody has to trade it twice. The private message of then says the same."""
    assert (await again(**order))[0] == 200

    first, call = fake_guild.created[0]["channel"].sent
    fields = embed_fields(first.embed)
    assert first.embed.title == "📦 Payment Under Review: WOW-0001" and "📋 How to Pay" not in fields
    assert fields["📋 What Happens Next"] == "There is no gold to trade now. An admin is looking at its payment."
    assert call.content == "<@&40> This order waits for its payment again."


async def test_a_ticket_that_waited_for_a_character_says_it_when_there_is_one(pay, hook, fake_api, make_order):
    channel = await pay({**PAYMENT, "pay_to": None})
    fake_api.responses["get_order"] = make_order(status="pending", discord_channel_id=str(channel.id))
    fake_api.responses["get_payment"] = PAYMENT

    assert await hook(webhook_handlers.handle_payment_details, order_number=NUMBER) == (200, {"success": True, "delivered": True})

    told = channel.sent[-1]
    assert (told.content, told.embed.title, embed_fields(told.embed)["📋 How to Pay"]) == ("<@222>", "Where to Send Your Gold", HOW)


@pytest.mark.parametrize("change", [
    "it was paid", "they say that they sent it", "its ticket is gone", "it is the ticket of its booster", "the API does not answer",
])
async def test_it_says_nothing_where_nobody_pays(change, pay, hook, fake_api, fake_guild, make_order):
    channel = await pay({**PAYMENT, "pay_to": None})
    playing = fake_guild.add_channel(FakeChannel(id=70, name="order-wow-0001", category_id=20))
    order = make_order(status="pending", discord_channel_id="70" if change == "it is the ticket of its booster" else str(channel.id))
    fake_api.responses["get_order"] = None if change == "the API does not answer" else order
    fake_api.responses["get_payment"] = {
        "it was paid": {**SENT, "is_sent": False}, "they say that they sent it": SENT,
    }.get(change, PAYMENT)
    if change == "its ticket is gone":
        channel.deleted = True
    before = len(channel.sent)

    status, answer = await hook(webhook_handlers.handle_payment_details, order_number=NUMBER)

    assert (status, answer.get("delivered")) == ((503, None) if change == "the API does not answer" else (200, False))
    assert len(channel.sent) == before and playing.sent == []


async def test_only_the_backend_asks_for_it(hook):
    assert (await hook(webhook_handlers.handle_payment_details, key="wrong", order_number=NUMBER))[0] == 401
    assert (await hook(webhook_handlers.handle_payment_details))[0] == 400


# ------------------------------------------------------------------------------------------------ the quick reply


@pytest.fixture
def quick(fake_api, fake_guild, customer_member, click):
    """The admin presses Payment Info in a ticket. Returns what the ticket says, and what only the admin reads."""
    async def press(name="ticket-customer"):
        channel = fake_guild.add_channel(FakeChannel(id=70, name=name, category_id=20))
        can = discord.PermissionOverwrite(read_messages=True)
        channel.overwrites = {customer_member: can, fake_guild.me: can, fake_guild.get_role(40): can}
        view = CannedResponsesView(channel, fake_api)
        use = click(FakeMember(888, "Boss", role_ids=(40,)))
        await next(button for button in view.children if button.label == "Payment Info").callback(use)
        return [message.content for message in channel.sent], use.said
    return press


async def test_the_quick_reply_says_the_character_of_each_order_of_the_customer(quick, fake_api, make_order):
    waiting = [make_order(order_number=number, status="pending") for number in ("WOW-0001", "WOW-0002", "WOW-0003")]
    fake_api.responses["list_orders"] = waiting
    fake_api.responses["get_payment"] = lambda number: {
        "WOW-0001": PAYMENT, "WOW-0002": {**PAYMENT, "left": 5000, "pay_to": None}, "WOW-0003": {"left": 0, "pay_to": None},
    }[number]

    (text,), said = await quick()

    assert fake_api.called("list_orders") == [((), {"status": "pending", "customer_discord_id": "222"})]
    assert text.startswith("**Payment Information**")
    assert "Order **WOW-0001**: trade **70,000g** to **Bankalt-Aggra (Português)** (EU Horde)" in text
    assert "Order **WOW-0002**: **5,000g**. An admin will tell you here which character receives it" in text
    assert "WOW-0003" not in text and "[Character Name]" not in text
    # The boosters read this ticket too: the code is on the page of the order.
    assert "PAY-SECRET" not in text and "https://app.test/lookup?order=WOW-0001" in text
    assert said == ["Sent: Payment Info"]


async def test_the_quick_reply_asks_nobody_to_pay_twice(quick, fake_api, make_order):
    fake_api.responses.update(get_payment=SENT, get_order=make_order(status="pending"))

    (text,), _ = await quick("payment-wow-0001")

    assert text == "**Payment Information**\n\n• Order **WOW-0001**: its payment was marked as sent. An admin is checking it"


async def test_the_quick_reply_in_the_ticket_of_an_order_is_about_that_one(quick, fake_api, make_order):
    fake_api.responses.update(get_payment=PAYMENT, get_order=make_order(status="pending"))

    (text,), _ = await quick("payment-wow-0001")

    assert "WOW-0001" in text and fake_api.called("list_orders") == []


@pytest.mark.parametrize("orders, says", [
    ([], "Nobody in this ticket has an order that waits for its payment."), (None, "The API does not answer. Please try again later."),
])
async def test_the_quick_reply_without_an_order_tells_only_the_admin(orders, says, quick, fake_api):
    def answer(**kwargs):
        if orders is None:
            raise RuntimeError("no route")
        return orders
    fake_api.responses["list_orders"] = answer

    assert await quick() == ([], [says])


async def test_it_counts_as_an_answer_of_the_staff(fake_bot, fake_guild, customer_member):
    """The bot writes it for whoever pressed the button: the ticket does not wait for us any more."""
    channel = fake_guild.add_channel(FakeChannel(id=70, name="ticket-customer", category_id=20))
    channel.overwrites = {customer_member: discord.PermissionOverwrite(read_messages=True)}
    await channel.send("**Payment Information**\n\nOrder **WOW-0001**: trade **70,000g** to somebody")

    wait = await TicketsCog(fake_bot)._read_wait(channel)

    assert wait.for_staff is False


# ---------------------------------------------------------------------------------------- the exports of the addon


@pytest.mark.parametrize("command", [OrderExportCog.order_export, OrderExportCog.roster_export, OrderExportCog.whisper_export],
                         ids=lambda command: command.name)
async def test_an_export_says_who_asks_and_takes_what_the_api_gives(command, fake_bot, click, booster_member):
    asked = []

    def get(url, params=None):
        asked.append((url, params))
        if url.startswith("/bot/characters/"):
            return FakeReply(200, {"character_name": "Boosty", "character_realm": "Draenor"})
        return FakeReply(200, {
            "order_number": NUMBER, "service_name": "Mythic+ 10", "character_name": "Buyer", "character_realm": "Argent Dawn",
            "boosters": [{"discord_id": "111", "discord_username": "Ana", "role": "tank", "status": "active"}],
        }) if "0001" in url else FakeReply(404, {"detail": "Order not found"})
    fake_bot.api_client = SimpleNamespace(session=SimpleNamespace(get=get))
    use = click(booster_member)

    await command.callback(OrderExportCog(fake_bot), use, "wow-0001, wow-0002")

    orders = [one for one in asked if one[0].startswith("/bot/orders")]
    assert orders == [(f"/bot/orders/WOW-000{n}/export", {"discord_id": "111"}) for n in (1, 2)]
    fields = embed_fields(use.said[0])
    assert fields["Not Found"] == "WOW-0002"
    text = json.loads(base64.b64decode(fields["String"].split("]", 1)[1].removesuffix("\n```")))
    assert "Buyer" in str(text) or "Boosty" in str(text)


# ----------------------------------------------------------------------------------------- applying, and booking


@pytest.mark.parametrize("cog, command, kind", [
    (ApplicationsCog, ApplicationsCog.apply_booster, "booster"),
    (AdvertiserApplicationsCog, AdvertiserApplicationsCog.apply_advertiser, "advertiser"),
], ids=["booster", "advertiser"])
@pytest.mark.parametrize("state, says", [
    ("refused", "Your last {} application was not approved"), ("waiting", "Your {} application waits for an answer"),
])
async def test_whoever_was_refused_can_apply_again(cog, command, kind, state, says, fake_bot, fake_api, click, customer_member):
    """The web let them, and Discord said "You may reapply in the future" for ever."""
    fake_bot.applications_api = fake_api
    at = "2026-12-01T10:00:00"
    fake_api.responses |= {
        "applications_of": {one: {"state": state if one == kind else "open", "applied_at": at, "answered_at": at} for one in ("booster", "advertiser")},
        "get_advertiser_rates": "", "get_booster_rate": "",
    }
    use = click(customer_member)

    await command.callback(cog(fake_bot), use)

    fields = embed_fields(use.said[0])
    assert says.format(kind) in fields and ("About You" in fields) is (state == "refused")


async def test_the_ticket_of_a_booked_order_has_its_name_and_the_whole_request(fake_bot, fake_api, fake_guild, click, booster_member, make_order):
    """The name is the one of every page, which is only the beginning of what was asked, and without the mark of the bot."""
    asked = "A raid with all of its bosses, on two evenings, and the loot of a tank"
    fake_guild.add_channel(FakeChannel(id=Config.WFPAYMENT_CATEGORY_ID, name="Payments"))
    fake_bot.cogs["OrdersCog"] = OrdersCog(fake_bot)
    fake_api.responses.update(
        create_order={"order_number": NUMBER, "advertiser_cut": 1, "commission_rate_display": "15%"},
        get_order=make_order(
            status="pending", total_gold=70000, service_name=f"[Custom] {asked[:50]}", notes=f"Custom Request: {asked}\n\n[Booked by advertiser: Ana]\n",
        ), get_payment=PAYMENT,
    )
    form = BookOrderModal(SimpleNamespace(api=fake_api, bot=fake_bot))
    for name, value in {
        "customer_discord_id": "222", "service_description": asked, "character_info": "Thrall - Draenor (EU/Horde)", "total_gold": "70000",
        "notes": "",
    }.items():
        getattr(form, name)._value = value

    await form.on_submit(click(booster_member))

    ticket = fake_guild.created[0]["channel"].sent[0].embed
    assert embed_fields(ticket)["Service"] == f"[Custom] {asked[:50]}"
    assert f"**Request**\n{asked}" in ticket.description


# ------------------------------------------------------------------------------- the roles, and being available


@pytest.fixture
def member(fake_guild, monkeypatch):
    monkeypatch.setattr(Config, "ADVERTISER_ROLE_ID", 60)
    who = fake_guild.add_member(FakeMember(555, "Somebody", role_ids=(50,)))
    who.refuses = False

    async def add_roles(role, reason=None):
        if who.refuses:
            raise forbidden()
        who.roles.append(role)

    async def remove_roles(role, reason=None):
        if who.refuses:
            raise forbidden()
        who.roles.remove(role)
    who.add_roles, who.remove_roles = add_roles, remove_roles
    who.roles = [fake_guild.get_role(50)]
    return who


CHANGE = {"discord_id": "555", "old_roles": ["customer", "booster"], "new_roles": ["customer", "advertiser"]}


async def test_the_roles_of_somebody_change_in_the_server(member, hook, fake_guild):
    fake_guild.roles[60] = FakeRole(60, "Advertiser")

    assert await hook(webhook_handlers.handle_role_change, **CHANGE) == (200, {"success": True, "failed": []})
    assert [role.id for role in member.roles] == [60]
    # What it has already is right as it is.
    assert await hook(webhook_handlers.handle_role_change, **CHANGE) == (200, {"success": True, "failed": []})


@pytest.mark.parametrize("why, failed", [("discord refuses", ["advertiser", "booster"]), ("there is no such role", ["advertiser"])])
async def test_the_backend_hears_which_roles_did_not_change(why, failed, member, hook, fake_guild):
    if why == "discord refuses":
        fake_guild.roles[60] = FakeRole(60, "Advertiser")
        member.refuses = True

    assert await hook(webhook_handlers.handle_role_change, **CHANGE) == (200, {"success": False, "failed": failed})


@pytest.mark.parametrize("available", [True, False])
async def test_being_available_says_what_it_does(available, booster_cog, fake_api, booster_member, click):
    """An admin can still choose whoever is not: Discord said that they did not see them."""
    fake_api.responses["toggle_booster_availability"] = {"is_available": available}
    use = click(booster_member)

    await BoosterCog.toggle_available.callback(booster_cog, use)

    text = str(use.said[0].to_dict())
    assert "will NOT appear" not in text and "assign booster list" not in text
    assert f"Your public profile says **{looks.BOOSTER['available' if available else 'unavailable']}**" in text
    assert "click **Roll**" not in text  # the buttons are the roles of the order
    assert "goes back to following your status in Discord" in text
    if not available:
        assert "can still choose you" in text
