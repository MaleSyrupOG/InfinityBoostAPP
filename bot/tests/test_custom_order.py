"""The "Custom Order" button: the form sends the whole request, and every text says that it waits for a price."""
from types import SimpleNamespace

import pytest

from cogs.admin import AdminCog
from cogs.orders import CustomOrderModal, OrdersCog
from config import Config
from shared_api import SharedAPIClient
from tests.fakes import FakeChannel, FakeMember, FakeReply, embed_fields, fill
from tests.test_gold_windows import GOLD

NUMBER = "WOW-0001"
ORDER = f"/bot/orders/{NUMBER}"
REQUEST = "Heroic raid with loot, on two evenings.\n" + "We need a tank, a healer and all the bosses. " * 10
NO_PRICE = "This order has no price yet. It needs one before it can be paid or confirmed."
ASK_FOR_A_PRICE = "<@&40> New custom order. Set its price with `/admin setprice`."


class Customer(FakeMember):
    display_avatar = SimpleNamespace(url="https://cdn.discordapp.com/embed/avatars/0.png")

    def __str__(self) -> str:
        return self.name


@pytest.fixture
def backend(fake_bot):
    """The real API client over a session with one answer for each request. Keeps what was asked."""
    answers = {("patch", ORDER): (200, {"success": True}), ("get", ORDER): (200, {"needs_price": True, "region": "eu", "faction": "horde"})}
    asked = []

    def verb(name):
        def request(url, **kwargs):
            asked.append((name, url, kwargs.get("json")))
            return FakeReply(*answers[name, url])
        return request

    session = SimpleNamespace(**{name: verb(name) for name in ("get", "post", "patch")})
    fake_bot.shared_api = SharedAPIClient(SimpleNamespace(api_client=SimpleNamespace(session=session)))
    return SimpleNamespace(answers=answers, asked=asked)


@pytest.fixture
def send_form(fake_bot, backend, fake_guild):
    """Fill the form like a customer. Tells what they read."""
    fake_guild.add_channel(FakeChannel(id=Config.WFPAYMENT_CATEGORY_ID, name="Payments"))

    async def run(**values):
        said = []

        async def defer(**kwargs):
            return None

        async def send(content=None, **kwargs):
            assert kwargs["ephemeral"]  # only who asks reads it
            said.append(kwargs.get("embed") or content)

        form = CustomOrderModal(OrdersCog(fake_bot))
        fill(form, **{
            "service_description": REQUEST, "character": "Thrall", "realm": "Draenor", "place": "eu:horde",
            "additional_info": "After 20:00, please", **values,
        })
        await form.on_submit(SimpleNamespace(
            guild=fake_guild, user=Customer(222, "newcomer"),
            response=SimpleNamespace(defer=defer), followup=SimpleNamespace(send=send),
        ))
        return said
    return run


async def test_the_form_creates_the_order_and_opens_its_ticket(send_form, backend, fake_guild):
    backend.answers["post", "/bot/orders"] = (200, {"order_number": NUMBER, "total_gold": 0, "needs_price": True})
    assert CustomOrderModal.service_description.max_length == 500 >= len(REQUEST)

    confirmation, link = await send_form()

    # backend/tests/test_custom_order.py sends this same payload to the real route, and test_order_asked_twice.py says what its id is for.
    assert len(backend.asked[0][2].pop("order_id")) == 36
    assert backend.asked[0] == ("post", "/bot/orders", {
        "discord_id": "222",
        "discord_username": "newcomer",
        "discord_avatar": "https://cdn.discordapp.com/embed/avatars/0.png",
        "service_name": f"[CUSTOM] {REQUEST}",
        "character_name": "Thrall",
        "character_realm": "Draenor",
        "region": "eu",
        "faction": "horde",
        "notes": "After 20:00, please",
        "total_gold": 0,
    })
    fields = embed_fields(confirmation)
    assert confirmation.title == "✨ Custom Order Created" and NUMBER in confirmation.description
    assert fields["Request"] == REQUEST and fields["Total"] == "Price TBD"
    assert fields["Next Steps"] == (
        "1. An admin writes its price in its ticket\n"
        "2. Your time to pay starts then\n"
        "3. When your payment is confirmed, we look for a booster\n\n"
        f"Use `/my-status {NUMBER}` to see the price and check your order."
    )

    opened, = fake_guild.created
    ticket = opened["channel"]
    assert opened["name"] == "payment-wow-0001"
    assert link == f"A payment ticket has been created for you: {ticket.mention}"
    assert backend.asked[-1] == ("patch", ORDER, {"discord_channel_id": str(ticket.id)})


async def test_its_ticket_asks_for_a_price_and_not_for_gold(send_form, backend, fake_guild):
    backend.answers["post", "/bot/orders"] = (200, {"order_number": NUMBER})

    await send_form()

    details, ping = fake_guild.created[0]["channel"].sent
    fields = embed_fields(details.embed)
    assert fields["Request"] == REQUEST  # whoever sets the price reads all of it
    assert fields["📋 What Happens Next"] == (
        "1. An admin will review your request\n"
        "2. We'll discuss the details here and set the price\n"
        "3. You trade the gold and an admin confirms your payment\n"
        "4. Boosters roll for your order, and a new ticket opens when one is assigned"
    )
    assert details.embed.footer.text == "There is nothing to pay until the price is set."
    assert "Pay Before" not in fields
    assert ping.content == ASK_FOR_A_PRICE


@pytest.fixture
def ticket_of(fake_bot, fake_api, fake_guild, customer_member):
    """The payment ticket of an order that the web or an advertiser made. Tells its details and its ping."""
    async def run(order, service_name, total_gold):
        fake_guild.add_channel(FakeChannel(id=Config.WFPAYMENT_CATEGORY_ID, name="Payments"))
        fake_api.responses["get_order"] = order
        channel = await OrdersCog(fake_bot).create_payment_ticket(
            guild=fake_guild, order_number=NUMBER, customer=customer_member, service_name=service_name,
            total_gold=total_gold, character_name="Thrall", character_realm="Draenor", region="eu",
        )
        details, ping = channel.sent
        return details.embed, ping.content
    return run


async def test_a_ticket_with_a_price_still_calls_for_the_payment(ticket_of, make_order):
    details, ping = await ticket_of(make_order(status="pending", needs_price=False), "Mythic+ 10", 100000)

    assert details.title == f"💰 Payment Required: {NUMBER}" and "📋 How to Pay" in embed_fields(details)
    assert ping == "<@&40> New order that waits for its payment."


@pytest.mark.parametrize("read", [True, False], ids=["order read", "no answer"])
async def test_an_order_that_costs_nothing_asks_for_no_price_and_no_gold(read, ticket_of, make_order):
    """A sale can take the whole price off. One paid with balance gets no payment ticket."""
    order = make_order(status="pending", total_gold=0, needs_price=False) if read else None

    details, ping = await ticket_of(order, "Mythic+ 10", 0)

    assert details.title == f"📦 Order Created: {NUMBER}" and details.footer.text is None
    fields = embed_fields(details)
    assert (fields["Service"], fields["Total"]) == ("Mythic+ 10", "0g") and "Price" not in fields
    assert "📋 How to Pay" not in fields
    assert fields["📋 What Happens Next"] == (
        "The total is 0g: there is no gold to trade now. An admin will review your order."
    )
    assert ping == "<@&40> New order with a total of 0g. Review it in the admin panel."


@pytest.mark.parametrize("read", [True, False], ids=["order read", "no answer"])
async def test_a_custom_order_of_the_web_asks_for_a_price_too(read, ticket_of, make_order):
    order = make_order(status="pending", total_gold=0, needs_price=True) if read else None

    details, ping = await ticket_of(order, "Custom Order", 0)

    assert details.title == f"✨ Custom Order: {NUMBER}" and ping == ASK_FOR_A_PRICE


async def test_the_customer_reads_why_the_request_was_refused(send_form, backend, fake_guild):
    backend.answers["post", "/bot/orders"] = (422, {"detail": "The price cannot be negative"})

    assert await send_form() == ["The price cannot be negative"]

    assert fake_guild.created == []


# ------------------------------------------------------------- while it has no price


@pytest.fixture
def read(fake_bot, fake_api):
    """Run a command of the customer. Tells the embed they read."""
    async def run(command, order, *args):
        fake_api.responses.update(get_order=order, list_orders=[order])
        said = []

        async def defer(**kwargs):
            return None

        async def send(content=None, **kwargs):
            said.append(kwargs["embed"])

        await command.callback(OrdersCog(fake_bot), SimpleNamespace(
            user=SimpleNamespace(id=222), response=SimpleNamespace(defer=defer), followup=SimpleNamespace(send=send),
        ), *args)
        return said[0]
    return run


@pytest.mark.parametrize("args", [(), (NUMBER,)], ids=["the last order", "by number"])
async def test_my_status_says_that_the_price_comes_first(args, read, make_order):
    embed = await read(OrdersCog.check_status, make_order(status="pending", total_gold=0, needs_price=True), *args)

    fields = embed_fields(embed)
    assert fields["Total"] == "Price TBD" and fields["Status"] == "⏳ Pending"  # the words of the web: there is nothing to pay
    assert fields["Awaiting Quote"] == "An admin will review your request and set the price. There is nothing to pay yet."


@pytest.mark.parametrize("order", [
    {"status": "pending", "needs_price": False},
    {"status": "cancelled", "needs_price": True, "total_gold": 0},
], ids=["with a price", "cancelled"])
async def test_my_status_expects_no_price_otherwise(order, read, make_order):
    assert "Awaiting Quote" not in embed_fields(await read(OrdersCog.check_status, make_order(**order)))


async def test_my_status_of_an_order_that_costs_nothing_says_what_its_ticket_says(read, ticket_of, make_order):
    order = make_order(status="pending", total_gold=0, needs_price=False)
    ticket, _ = await ticket_of(order, "Mythic+ 10", 0)

    fields = embed_fields(await read(OrdersCog.check_status, order))

    assert (fields["Status"], fields["Total"]) == ("⏳ Pending", "0g")
    assert fields["What Happens Next"] == embed_fields(ticket)["📋 What Happens Next"]
    for other in ({"total_gold": 90000}, {"status": "confirmed", "total_gold": 0}, {"total_gold": 0, "paid_with_balance": True}):
        assert "What Happens Next" not in embed_fields(await read(OrdersCog.check_status, make_order(**{"status": "pending", **other})))


@pytest.mark.parametrize("order, price", [
    ({"total_gold": 0, "needs_price": True}, "Price TBD"),
    ({"total_gold": 0, "needs_price": False, "paid_with_balance": True}, "Paid with balance"),
    ({"total_gold": 0, "needs_price": False}, "0g"),  # a sale took the whole price off
    ({"total_gold": 90000}, "90,000g"),
], ids=["no price", "balance", "nothing to pay", "a price"])
async def test_the_lists_say_the_price_only_when_there_is_one(order, price, read, make_order):
    order = make_order(status="pending", **order)

    listed, = (await read(OrdersCog.my_orders, order)).fields

    assert listed.value == f"**Mythic+ 10**\n{price} | " + ("Pending Payment" if order["total_gold"] else "Pending")
    assert embed_fields(await read(OrdersCog.check_status, order))["Total"] == price


# ---------------------------------------------------------------- the admin commands


@pytest.fixture
def command(fake_bot, backend, fake_guild, make_order):
    """Run an admin command on an order. Tells what the admin reads."""
    async def run(name, *args, **order):
        backend.answers["get", ORDER] = (200, make_order(**order))
        backend.answers["get", f"{ORDER}/group"] = (404, {"detail": "Not a group"})
        backend.answers["get", f"{ORDER}/gold?admin_discord_id=333"] = (200, {**GOLD, "gold_paid": 0, **order})
        backend.answers["get", f"/bot/transactions/{NUMBER}?admin_discord_id=333"] = (200, {"order_number": NUMBER, "boosters_earn": 65000, "transactions": []})
        said = []

        async def defer(ephemeral):
            assert ephemeral

        async def send(content=None, **kwargs):
            assert kwargs["ephemeral"]
            said.append(kwargs.get("embed") or content)

        await getattr(AdminCog, name).callback(AdminCog(fake_bot), SimpleNamespace(
            guild=fake_guild, user=SimpleNamespace(id=333, display_name="Admin"),
            response=SimpleNamespace(defer=defer), followup=SimpleNamespace(send=send),
        ), NUMBER, *args)
        return said
    return run


CONFIRM = ("confirm_payment", 5000, "Bank", "Draenor", "trade", None, "PAY-ABC123")
PAYOUT = ("record_payout", 5000, "Bank", "Draenor")


@pytest.mark.parametrize("args, order, answer, said", [
    (CONFIRM, {"status": "pending"}, (400, {"detail": NO_PRICE}), NO_PRICE),
    (CONFIRM, {"status": "pending"}, (500, {"detail": "Internal server error"}), (
        f"The server does not answer, so the gold may be written down already. See `/admin payments` of order **{NUMBER}** before you try again."
    )),
    (PAYOUT, {"booster_discord_id": "111"}, (409, {"detail": "Already paid"}), "Already paid"),
    (PAYOUT, {"booster_discord_id": "111"}, (500, {"detail": "Internal server error"}), (
        f"The server does not answer, so the payout may be written down already. See `/admin payments` of order **{NUMBER}** before you try again."
    )),
], ids=["payment without a price", "payment error", "payout refused", "payout error"])
async def test_the_admin_reads_why_the_gold_was_not_recorded(
    args, order, answer, said, command, backend, customer_member, booster_member,
):
    backend.answers["post", "/bot/transactions"] = answer

    assert await command(*args, **order) == [said]

    assert customer_member.dms == [] and booster_member.dms == []


async def test_a_payment_is_recorded_and_the_backend_tells_the_customer(command, backend, customer_member):
    backend.answers["post", "/bot/transactions"] = (200, {
        "success": True, "transaction_id": "0123456789", "order_status": "confirmed",
        "gold_paid": 5000, "total_gold": 5000, "fully_paid": True,
    })

    answer, = await command(*CONFIRM, status="pending", total_gold=5000)

    assert answer.title == "Payment Recorded"
    assert embed_fields(answer)["Total Paid"] == "5,000g / 5,000g"
    assert customer_member.dms == []


async def test_setprice_answers_discord_before_it_waits_for_the_api(fake_bot, fake_api, fake_guild, make_order):
    """After three seconds Discord drops the command, and the ticket would not say the price."""
    done = []

    def api(name, answer):
        def call(*args):
            done.append(name)
            return answer
        return call

    async def defer(**kwargs):
        done.append(("defer", kwargs))

    async def send(content=None, **kwargs):
        assert kwargs["ephemeral"]
        done.append(kwargs["embed"].title)

    fake_api.responses.update(
        read_order=api("read_order", make_order(status="pending", total_gold=0, needs_price=True)),
        change_order=api("change_order", {"success": True}),
    )
    await AdminCog.set_price.callback(AdminCog(fake_bot), SimpleNamespace(
        guild=fake_guild, user=SimpleNamespace(id=888), response=SimpleNamespace(defer=defer), followup=SimpleNamespace(send=send),
    ), NUMBER, 90000)

    assert done == [("defer", {"ephemeral": True}), "read_order", "change_order", "💰 Price Set"]


# ------------------------------------------------------------- the ticket of the job


@pytest.mark.parametrize("notes, shown", [
    (f"Custom Request: {REQUEST}\n\nAfter 20:00, please", f"{REQUEST}\n\nAfter 20:00, please"),
    ("Please play after 20:00", None),
    (None, None),
], ids=["custom", "notes", "no notes"])
async def test_the_booster_reads_the_whole_request(
    notes, shown, fake_guild, booster_cog, booster_member, make_order,
):
    """The payment ticket is gone by then, and the name of the order is only the beginning."""
    order = make_order(notes=notes, service_name="[Custom] Heroic raid with loot, on two evenings.")
    channel = await booster_cog.create_order_ticket(fake_guild, order, booster_member, 222)

    assigned = f"Booster {booster_member.mention} has been assigned to this order."
    assert channel.sent[0].embed.description == assigned + (f"\n\n**Request**\n{shown}" if shown else "")
