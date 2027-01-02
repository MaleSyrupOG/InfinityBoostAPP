"""The bot closes the tickets of many orders at the same time, and says it when it cannot open one.

Covers:
- The payment tickets of the orders that were paid, and the ones of the orders that were cancelled, wait together
- An order that fails does not stop the others
- A payment ticket that does not open: whoever ordered here reads it, with where to pay, and the admins hear it
- The same for the ticket of a booster, when it is not something that passes by itself, and it opens when an admin has solved it
- The same for a support ticket: the admins hear it where they read their alerts
"""
from datetime import timedelta
from types import SimpleNamespace

import discord
import pytest

from cogs import tickets as tickets_cog
from cogs.orders import OrdersCog
from cogs.tickets import TicketsCog
from config import Config
from tests.fakes import FakeChannel, forbidden
from tests.test_check_orders import listing

NUMBERS = [f"WOW-000{n}" for n in range(1, 5)]
ROLL = {"roll_ends_at": "2030-01-01T01:00:00", "booster_earnings": 65000, "required_boosters": 1}


@pytest.fixture
def clock(monkeypatch):
    """How long the bot waits in all, when the waits that happen at once count once."""
    import asyncio
    from tests.conftest import REAL_SLEEP

    now, waiting = [0.0], []

    async def sleep(delay, *args):
        until = now[0] + delay
        waiting.append(until)
        for _ in range(200):  # whoever can go on does it before the time moves
            await REAL_SLEEP(0)
        if now[0] < until:
            now[0] = min(waiting)
        while now[0] < until:
            await REAL_SLEEP(0)
        waiting.remove(until)
    monkeypatch.setattr(asyncio, "sleep", sleep)
    return now


def tickets(fake_guild, make_order, **values) -> list[tuple[dict, FakeChannel]]:
    return [(
        make_order(order_number=number, id=f"id-{number}", discord_channel_id=str(100 + n), **values),
        fake_guild.add_channel(FakeChannel(id=100 + n, name=f"payment-{number.lower()}", category_id=30)),
    ) for n, number in enumerate(NUMBERS)]


async def test_the_payment_tickets_close_together(clock, booster_cog, fake_api, fake_guild, make_order, orders_channel):
    """It waited half a minute for each one: twenty payments confirmed at once took ten minutes to be offered."""
    paid = tickets(fake_guild, make_order, status="confirmed")
    orders = {order["order_number"]: order for order, _ in paid}
    fake_api.responses.update(list_orders=listing(confirmed=list(orders.values())), get_order=orders.get, start_roll=ROLL)

    await booster_cog.check_orders_task.coro(booster_cog)

    assert clock[0] == 30 and all(ticket.deleted for _, ticket in paid)
    assert sorted(message.embed.title for message in orders_channel.sent) == [f"🎲 Order Available: {number}" for number in NUMBERS]


async def test_an_order_without_a_ticket_does_not_wait_for_the_others(clock, booster_cog, fake_api, fake_guild, make_order, orders_channel):
    (paid, _), *_ = tickets(fake_guild, make_order, status="confirmed")
    free = make_order(order_number="WOW-0009", status="confirmed")
    offered = {}

    def start_roll(number, **_):
        offered[number] = clock[0]
        return dict(ROLL)
    fake_api.responses.update(list_orders=listing(confirmed=[paid, free]), get_order=lambda number: paid, start_roll=start_roll)

    await booster_cog.check_orders_task.coro(booster_cog)

    assert offered == {"WOW-0009": 0, "WOW-0001": 30}


async def test_the_cancelled_orders_close_together(clock, booster_cog, fake_api, fake_guild, make_order, customer_member):
    ended = tickets(fake_guild, make_order, status="cancelled")
    fake_api.responses["list_orders"] = [order for order, _ in ended]

    await booster_cog.check_cancellations_task.coro(booster_cog)

    assert clock[0] == 60 and all(ticket.deleted for _, ticket in ended)
    assert len(customer_member.dms) == 4 and len(fake_api.called("mark_cancellation_dm_sent")) == 4


@pytest.mark.parametrize("check", ["check_orders_task", "check_cancellations_task"])
async def test_one_that_fails_does_not_stop_the_others(check, booster_cog, fake_api, fake_guild, make_order, monkeypatch):
    status = "confirmed" if check == "check_orders_task" else "cancelled"
    orders = tickets(fake_guild, make_order, status=status)
    fake_api.responses.update(
        list_orders=listing(**{status: [order for order, _ in orders]}), get_order=lambda number: orders[0][0], start_roll=ROLL,
    )

    async def broken(*args, **kwargs):
        raise RuntimeError("boom")
    monkeypatch.setattr(orders[1][1], "send", broken)

    await getattr(booster_cog, check).coro(booster_cog)

    assert [ticket.deleted for _, ticket in orders] == [True, False, True, True]


# --------------------------------------------------------------------------------------- a category that is full


def full() -> discord.HTTPException:
    return discord.HTTPException(
        SimpleNamespace(status=400, reason="Bad Request"),
        {"code": 50035, "message": "Invalid Form Body\nIn parent_id: Maximum number of channels in category reached (50)"},
    )


def broken() -> discord.HTTPException:
    return discord.DiscordServerError(SimpleNamespace(status=503, reason="Unavailable"), "upstream connect error")


@pytest.fixture
def refuses(fake_guild, monkeypatch):
    def with_(error):
        async def create_text_channel(**kwargs):
            raise error()
        monkeypatch.setattr(fake_guild, "create_text_channel", create_text_channel)
    return with_


PAGE = "[its page](https://app.test/lookup?order=WOW-0001)"


@pytest.mark.parametrize("gold, what_now", [(5000, f"{PAGE} says how to pay it."), (0, f"you can follow it on {PAGE}.")], ids=["to pay", "no price"])
@pytest.mark.parametrize("answer, says", [
    ({"success": True}, "The admins know it and will write to you."), (None, "Please tell an admin with `/ticket`."),
])
@pytest.mark.parametrize("error", [full, forbidden, broken])
async def test_whoever_orders_reads_that_they_have_no_ticket(
    error, answer, says, gold, what_now, refuses, fake_bot, fake_api, fake_guild, customer_member,
):
    """They read nothing, and waited in a ticket that was not there."""
    fake_guild.add_channel(FakeChannel(id=30, name="Payments"))
    refuses(error)
    fake_api.responses["no_ticket"] = answer
    said = []

    async def send(content, ephemeral):
        said.append((content, ephemeral))
    event = SimpleNamespace(guild=fake_guild, user=customer_member, followup=SimpleNamespace(send=send))

    await OrdersCog(fake_bot).give_payment_ticket(
        event, "WOW-0001", service_name="Mythic+ 10", total_gold=gold, character_name="Thrall", character_realm="Draenor", region="eu",
    )

    assert fake_api.called("no_ticket") == [(("WOW-0001",), {})]
    assert said == [(f"The ticket of your order could not be opened. {says} The order is saved, and {what_now}", True)]


@pytest.mark.parametrize("error, tells", [(full, True), (forbidden, True), (broken, False)])
async def test_the_admins_hear_that_a_booster_has_no_ticket(error, tells, refuses, booster_cog, fake_api, make_order, booster_member):
    """Once: every check of the orders tries it again. And not of something that the next one solves."""
    refuses(error)
    order = make_order(status="in_progress", booster_id="b-1", booster_discord_id="111")
    fake_api.responses.update(get_order=order, no_ticket={"success": True})

    for _ in range(3):
        try:
            await booster_cog.follow_booster("WOW-0001")
        except discord.HTTPException:
            pass  # the check of the orders writes it in the log

    assert fake_api.called("no_ticket") == ([(("WOW-0001",), {})] if tells else [])


async def test_the_admins_do_not_hear_of_a_ticket_that_is_open(booster_cog, fake_api, fake_guild, make_order, booster_member, monkeypatch):
    """Discord let the bot open it and not write in it: the next check calls them into it."""
    real = fake_guild.create_text_channel

    async def create_text_channel(**kwargs):
        channel = await real(**kwargs)

        async def send(*args, **kwargs):
            raise forbidden()
        monkeypatch.setattr(channel, "send", send)
        return channel
    monkeypatch.setattr(fake_guild, "create_text_channel", create_text_channel)
    fake_api.responses["no_ticket"] = {"success": True}

    order = make_order(status="in_progress", booster_id="b-1", booster_discord_id="111")
    assert await booster_cog.create_order_ticket(fake_guild, order, booster_member, 222) is None

    assert len(fake_guild.created) == 1 and fake_api.called("no_ticket") == []


async def test_the_admins_hear_that_the_category_of_the_tickets_is_gone(booster_cog, fake_api, fake_guild, make_order, booster_member):
    del fake_guild.channels[Config.TICKET_CATEGORY_ID]
    fake_api.responses["no_ticket"] = {"success": True}

    order = make_order(status="in_progress", booster_id="b-1", booster_discord_id="111")
    assert await booster_cog.create_order_ticket(fake_guild, order, booster_member, 222) is None

    assert fake_api.called("no_ticket") == [(("WOW-0001",), {})]


async def test_the_ticket_opens_by_itself_when_the_bot_has_the_permission(
    booster_cog, fake_api, fake_guild, make_order, booster_member, monkeypatch,
):
    """The notice says so, and the bot did not try again until it was started again."""
    allowed, tries, real = [], [], fake_guild.create_text_channel

    async def create_text_channel(**kwargs):
        tries.append(kwargs["name"])
        if not allowed:
            raise forbidden()
        return await real(**kwargs)
    monkeypatch.setattr(fake_guild, "create_text_channel", create_text_channel)
    now = discord.utils.utcnow()
    monkeypatch.setattr(tickets_cog.discord.utils, "utcnow", lambda: now)
    order = make_order(
        status="in_progress", booster_id="b-1", booster_discord_id="111", started_at=now.replace(tzinfo=None).isoformat(),
    )
    fake_api.responses.update(get_order=order, no_ticket={"success": True})

    async def checks(times: int = 3):
        for _ in range(times):
            await booster_cog.follow_tickets([order])

    await checks()
    assert len(tries) == 1  # it would fail in every check

    now += timedelta(minutes=11)
    await checks()
    assert len(tries) == 2 and fake_api.called("no_ticket") == [(("WOW-0001",), {})]

    allowed.append(True)
    now += timedelta(minutes=11)
    await checks()
    assert len(tries) == 3 and len(fake_guild.created) == 1


@pytest.mark.parametrize("where, says", [
    ("their channel", "The admins know it and will write to you."), ("nowhere", "Please write to an admin."),
    ("a channel where it cannot write", "Please write to an admin."),
])
@pytest.mark.parametrize("error", [full, forbidden, broken])
async def test_whoever_asks_for_help_reads_that_they_have_no_ticket(
    error, where, says, refuses, fake_bot, fake_guild, customer_member, monkeypatch,
):
    """With its category full nobody read anything."""
    refuses(error)
    alerts = fake_guild.add_channel(FakeChannel(id=70, name="alerts"))
    monkeypatch.setattr(Config, "SLA_ALERT_CHANNEL_ID", 0 if where == "nowhere" else 70)
    monkeypatch.setattr(Config, "AUDIT_LOG_CHANNEL_ID", 0)
    if where == "a channel where it cannot write":
        async def send(*args, **kwargs):
            raise forbidden()
        monkeypatch.setattr(alerts, "send", send)
    said = []

    async def send_to_them(content, ephemeral):
        said.append((content, ephemeral))

    async def defer(ephemeral):
        pass
    event = SimpleNamespace(
        guild=fake_guild, user=customer_member, response=SimpleNamespace(defer=defer), followup=SimpleNamespace(send=send_to_them),
    )

    await TicketsCog.create_ticket.callback(TicketsCog(fake_bot), event, "Help [me](https://bad.test)")

    assert said == [(f"Your ticket could not be opened. {says}", True)]
    if where == "their channel":
        called, = alerts.sent
        assert called.content == f"<@&{Config.ADMIN_ROLE_ID}>" and customer_member.mention in called.embed.description
        assert called.embed.fields[0].value == r"Help [me]\(https://bad.test)"
    else:
        assert alerts.sent == []
