"""An order for one booster has one ticket, with who has to be in it and nobody else, whoever named the booster and from wherever.

Covers:
- The notice of the web, /admin assign and the check of the orders end in the same ticket
- Whoever had the order leaves it, also if they left the server, and whoever has it now can read it and is called
- Nothing opens before the order is paid, and the ticket of the payment closes when the one of the booster opens. Each one is
  known also with another name, and in another category
- What a lost notice or a bot that was off left without a ticket is found, once, and only what started lately
- Whoever opens a ticket is alone at it, and what Discord refuses stops nothing else and is not repeated for ever
"""
import asyncio
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import discord
import pytest

import webhook_handlers
from cogs.admin import AdminCog
from config import Config
from tests.fakes import FakeChannel, FakeMember, embed_fields, forbidden
from ticket_access import kind_of_ticket

NUMBER = "WOW-0001"
READS = discord.PermissionOverwrite(read_messages=True, send_messages=True, attach_files=True)


def ago(**time) -> str:
    return (datetime.now(timezone.utc) - timedelta(**time)).replace(tzinfo=None).isoformat()


@pytest.fixture
def bea(fake_guild):
    return fake_guild.add_member(FakeMember(333, "Bea", role_ids=(50,)))


@pytest.fixture
def order(make_order, fake_api):
    """The order as the API has it now. What the bot writes on it is there the next time that somebody reads it."""
    def build(**changes) -> dict:
        now = make_order(**{
            "status": "in_progress", "booster_id": "b-1", "booster_discord_id": "111", "former_boosters": [],
            "started_at": ago(minutes=5), **changes,
        })
        now.setdefault("first_started_at", now["started_at"])

        def save(number, change):
            change = dict(change)
            if change.pop("deleted_channel_id", now["discord_channel_id"]) == now["discord_channel_id"]:
                now.update(change)
            return True

        fake_api.responses.update({
            "get_order": lambda number: dict(now), "update_order": save,
            "list_orders": lambda status=None, **kwargs: [dict(now)] if status == now["status"] else [],
        })
        return now
    return build


@pytest.fixture
def ticket(fake_guild, fake_bot, customer_member):
    """The ticket of the order, open with these people."""
    def build(*people, id=70, name="order-wow-0001", category_id=20) -> FakeChannel:
        channel = fake_guild.add_channel(FakeChannel(id=id, name=name, category_id=category_id))
        channel.overwrites = {who: READS for who in (customer_member, *people)}
        return channel
    return build


def readers(channel) -> set[int]:
    return {who.id for who, can in channel.overwrites.items() if can.read_messages and isinstance(who, FakeMember)} - {999}


@pytest.fixture
def told(monkeypatch, fake_bot, booster_cog):
    """What the backend sends when an admin names a booster on the web."""
    monkeypatch.setattr(webhook_handlers, "_bot", fake_bot)
    monkeypatch.setattr(Config, "BOT_API_KEY", "test-key")

    async def post(booster="111", former=None, action="assigned"):
        async def body():
            return {"order_number": NUMBER, "action": action, "booster_discord_id": booster, "former_discord_id": former}
        response = await webhook_handlers.handle_assignment_update(
            SimpleNamespace(headers={"X-Bot-Key": "test-key"}, json=body),
        )
        return response.status, json.loads(response.body)
    return post


@pytest.fixture
def assign(fake_bot, fake_guild, booster_cog):
    """/admin assign, as Discord runs it. Returns the message that everybody sees."""
    async def run(booster):
        said = []

        async def nothing(*args, **kwargs):
            return None

        async def send(content=None, **kwargs):
            said.append(kwargs["embed"])
        interaction = SimpleNamespace(
            guild=fake_guild, user=SimpleNamespace(id=888), delete_original_response=nothing,
            response=SimpleNamespace(defer=nothing), followup=SimpleNamespace(send=send),
        )
        await AdminCog.assign_booster.callback(AdminCog(fake_bot), interaction, NUMBER, booster)
        return said[0]
    return run


async def check(cog, times=1):
    for _ in range(times):
        await cog.check_orders_task.coro(cog)


async def done(cog):
    """What the bot goes on doing after it answers."""
    await asyncio.gather(*cog._cleanup_tasks)


# ------------------------------------------------------------------------------------------- the first booster


async def _by_the_notice(told, assign, booster_cog, member):
    assert await told() == (200, {"success": True})


async def _by_the_command(told, assign, booster_cog, member):
    await assign(member)
    await told()  # and the notice of the backend comes after


async def _by_the_check(told, assign, booster_cog, member):
    await check(booster_cog, 2)


WAYS = pytest.mark.parametrize("name_them", [_by_the_notice, _by_the_command, _by_the_check])


@WAYS
async def test_an_order_with_a_booster_gets_one_ticket(
    name_them, told, assign, booster_cog, order, fake_guild, booster_member, customer_member,
):
    now = order()

    await name_them(told, assign, booster_cog, booster_member)
    await told()
    await check(booster_cog, 2)

    made, = fake_guild.created
    channel = made["channel"]
    assert (made["name"], {who.id for who in made["overwrites"]}) == ("order-wow-0001", {1, 999, 111, 222, 40})
    assert now["discord_channel_id"] == str(channel.id)
    assert [message.content for message in channel.sent[1:]] == ["<@111> <@222> - Your order ticket is ready!"]
    assert booster_member.dms == [] and customer_member.dms == []  # the backend tells both


async def test_the_ticket_waits_for_the_payment(told, assign, booster_cog, order, fake_guild, booster_member):
    order(status="pending", started_at=None)

    embed = await assign(booster_member)
    assert await told() == (200, {"success": True})
    await check(booster_cog, 2)

    assert fake_guild.created == []
    assert embed_fields(embed) == {"Ticket Channel": "It opens when the order is paid, and then it starts."}


@pytest.mark.parametrize("status, extra", [
    ("cancelled", {}), ("completed", {}), ("in_progress", {"required_boosters": 4}), ("in_progress", {"booster_discord_id": None}),
    ("confirmed", {"pending_acceptance": True}),
])
async def test_nothing_opens_for_an_order_that_needs_no_ticket_of_a_booster(status, extra, told, booster_cog, order, fake_guild):
    order(status=status, **extra)

    assert await told() == (200, {"success": True})
    await check(booster_cog, 2)

    assert fake_guild.created == []


async def test_the_ticket_says_the_role_of_the_roll(told, booster_cog, order, fake_api, fake_guild):
    order()
    fake_api.responses["get_order_rolls"] = {"winner": {"discord_id": "111", "role": "healer"}}

    await told()

    assert embed_fields(fake_guild.created[0]["channel"].sent[0].embed)["Booster"] == "<@111> (Healer)"


# ----------------------------------------------------------------------------------------- changing the booster


@WAYS
async def test_whoever_had_the_order_leaves_the_ticket_and_the_new_one_enters(
    name_them, told, assign, booster_cog, order, ticket, fake_guild, booster_member, bea, customer_member,
):
    channel = ticket(bea)
    added_by_hand = fake_guild.add_member(FakeMember(444, "Friend"))
    channel.overwrites[added_by_hand] = READS
    order(former_boosters=["333"], discord_channel_id="70")

    await name_them(told, assign, booster_cog, booster_member)
    await told(former="333")
    await check(booster_cog, 2)

    assert readers(channel) == {111, 222, 444} and fake_guild.created == []
    # Both are called into it, once, with what the order is
    assert [message.content for message in channel.sent[1:]] == ["<@111> <@222> - Your order ticket is ready!"]
    assert channel.sent[0].embed.description == "Booster <@111> has been assigned to this order."


@WAYS
async def test_a_ticket_whose_name_somebody_changed_is_still_the_one_of_the_order(
    name_them, told, assign, booster_cog, order, ticket, fake_guild, booster_member, bea,
):
    """The order has its id. A bot that had just started opened another one, and the former booster stayed in this one."""
    channel = ticket(bea, name="thrall-is-waiting")
    now = order(former_boosters=["333"], discord_channel_id="70")

    await name_them(told, assign, booster_cog, booster_member)
    await check(booster_cog, 2)

    assert readers(channel) == {111, 222} and fake_guild.created == [] and now["discord_channel_id"] == "70"


async def test_a_customer_who_joins_the_server_later_enters_the_ticket(told, booster_cog, order, fake_guild, customer_member):
    del fake_guild.members[222]
    order()
    await told()
    channel = fake_guild.created[0]["channel"]
    assert readers(channel) == {111}

    fake_guild.add_member(customer_member)
    await check(booster_cog, 2)

    assert readers(channel) == {111, 222}
    assert [message.content for message in channel.sent[2:]] == ["<@222> - Your order ticket is ready!"]


async def test_somebody_who_had_it_without_a_place_leaves_it_too(told, order, ticket, booster_cog, bea):
    """Discord used to name a booster without writing their place: only the notice says that they had it."""
    channel = ticket(bea)
    order(discord_channel_id="70")

    await told(former="333")

    assert readers(channel) == {111, 222}


async def test_somebody_who_left_the_server_loses_the_ticket(told, order, ticket, booster_cog, fake_bot):
    gone = fake_bot.users[555] = FakeMember(555, "Gone")
    channel = ticket(gone)
    order(former_boosters=["555"], discord_channel_id="70")

    await told()

    assert 555 not in {who.id for who in channel.overwrites}


async def test_the_former_booster_leaves_although_the_new_one_is_not_in_the_server(
    told, order, ticket, booster_cog, booster_member, bea, fake_guild,
):
    channel = ticket(bea)
    order(former_boosters=["333"], discord_channel_id="70")
    del fake_guild.members[111]

    assert await told(former="333") == (200, {"success": True})
    assert readers(channel) == {222}

    fake_guild.add_member(booster_member)  # and they enter when they join
    await check(booster_cog)
    assert readers(channel) == {111, 222}


async def test_whoever_gets_an_order_back_reads_its_ticket_again(told, order, ticket, booster_cog, bea):
    channel = ticket(bea)
    now = order(former_boosters=["333"], discord_channel_id="70")
    await told(former="333")

    now.update(booster_discord_id="333", former_boosters=["111"])
    await told(booster="333", former="111")

    assert readers(channel) == {333, 222}


async def test_an_order_with_two_tickets_keeps_its_own_and_the_former_booster_leaves_both(
    told, order, ticket, booster_cog, bea, fake_guild,
):
    """/admin assign used to open another one each time."""
    old, own = ticket(bea, id=70), ticket(bea, id=71)
    now = order(former_boosters=["333"], discord_channel_id="71")

    await told(former="333")

    assert 333 not in readers(old) | readers(own) and 111 in readers(own)
    assert now["discord_channel_id"] == "71" and fake_guild.created == []


# ------------------------------------------------------------------------------------ the ticket of the payment


@pytest.mark.parametrize("saved", ["77", None], ids=["the order has it", "the order lost it"])
async def test_the_ticket_of_the_payment_closes_when_the_one_of_the_booster_opens(
    saved, told, order, ticket, booster_cog, fake_guild, no_sleep,
):
    """If an admin was faster than the check of the paid orders, it stayed open until the order ended."""
    payment = ticket(id=77, name="payment-wow-0001", category_id=30)
    now = order(discord_channel_id=saved)

    assert await told() == (200, {"success": True})
    await done(booster_cog)

    opened = fake_guild.created[0]["channel"]
    assert payment.deleted and 30 in no_sleep
    assert payment.sent[0].embed.description.endswith("Your booster has been notified and will start shortly.")
    assert now["discord_channel_id"] == str(opened.id) and not opened.deleted


@pytest.mark.parametrize("name, category_id, together, kind", [
    ("payment-wow-0001", 30, False, "payment"), ("order-wow-0001", 20, False, "order"),
    ("thrall", 30, False, "payment"), ("thrall", 20, False, "order"), ("thrall", 99, False, None), ("thrall", None, False, None),
    ("order-wow-0001", 30, False, "order"),  # somebody moved it
    ("payment-wow-0001", 20, True, "payment"), ("order-wow-0001", 20, True, "order"), ("thrall", 20, True, None),
])
def test_the_two_tickets_of_an_order_are_told_apart(name, category_id, together, kind, monkeypatch):
    if together:
        monkeypatch.setattr(Config, "WFPAYMENT_CATEGORY_ID", Config.TICKET_CATEGORY_ID)

    assert kind_of_ticket(FakeChannel(name=name, category_id=category_id), NUMBER) == kind


@pytest.mark.parametrize("name, category_id, together", [
    ("order-wow-0001", 20, True), ("thrall", 20, True), ("order-wow-0001", 30, False),
], ids=["one category for both", "and another name", "somebody moved it"])
async def test_the_ticket_of_the_booster_is_never_closed_as_the_one_of_the_payment(
    name, category_id, together, booster_cog, order, ticket, booster_member, monkeypatch,
):
    if together:
        monkeypatch.setattr(Config, "WFPAYMENT_CATEGORY_ID", Config.TICKET_CATEGORY_ID)
    channel = ticket(booster_member, name=name, category_id=category_id)
    order(discord_channel_id="70")

    await check(booster_cog, 2)
    await done(booster_cog)

    assert not channel.deleted and channel.sent == []


async def test_with_one_category_for_both_the_one_of_the_payment_still_closes(told, booster_cog, order, ticket, fake_guild, monkeypatch):
    monkeypatch.setattr(Config, "WFPAYMENT_CATEGORY_ID", Config.TICKET_CATEGORY_ID)
    payment = ticket(id=77, name="payment-wow-0001", category_id=20)
    order(discord_channel_id="77")

    await told()
    await done(booster_cog)

    assert payment.deleted and not fake_guild.created[0]["channel"].deleted


async def test_a_ticket_of_the_payment_that_cannot_be_deleted_says_it_once(told, booster_cog, order, ticket, monkeypatch):
    payment = ticket(id=77, name="payment-wow-0001", category_id=30)
    order(discord_channel_id="77")

    async def refuse(reason=None):
        raise forbidden()
    monkeypatch.setattr(payment, "delete", refuse)

    await told()
    await done(booster_cog)
    for _ in range(3):
        await check(booster_cog)
        await done(booster_cog)

    assert len(payment.sent) == 1


async def test_the_ticket_of_the_payment_is_closed_once(told, order, ticket, booster_cog, fake_guild, monkeypatch):
    payment = ticket(id=77, name="payment-wow-0001", category_id=30)
    order(discord_channel_id="77")
    waiting, go_on = asyncio.Event(), asyncio.Event()

    async def wait(seconds):
        waiting.set()
        await go_on.wait()
    monkeypatch.setattr(asyncio, "sleep", wait)

    await told()
    await waiting.wait()
    await check(booster_cog, 2)
    go_on.set()
    await done(booster_cog)

    assert len(payment.sent) == 1 and payment.deleted


# --------------------------------------------------------------------------------- a paid order with its booster


async def test_a_paid_order_starts_before_its_ticket_opens(booster_cog, order, fake_api, fake_guild, booster_member):
    now = order(status="confirmed", started_at=None)

    await check(booster_cog)

    started, saved = [change for (_, change), _ in fake_api.called("update_order")]
    assert (started, now["status"]) == ({"status": "in_progress"}, "in_progress")
    assert saved == {"discord_channel_id": str(fake_guild.created[0]["channel"].id)}
    assert booster_member.dms[0]["embed"].title == "🎯 Order Ready to Start!"
    assert embed_fields(booster_member.dms[0]["embed"])["Ticket"].startswith("Go to <#")


async def test_what_the_api_does_not_start_has_no_ticket(booster_cog, order, fake_api, fake_guild, booster_member):
    """An admin changed it after the list was read. The next check reads it as it is."""
    order(status="confirmed", started_at=None)
    fake_api.responses["update_order"] = False

    await check(booster_cog)

    assert fake_guild.created == [] and booster_member.dms == []


async def test_what_an_admin_took_back_is_not_started_again(booster_cog, order, fake_api, fake_guild):
    order(status="confirmed", sent_back=True, started_at=None)

    await check(booster_cog, 2)

    assert fake_api.called("update_order") == [] and fake_guild.created == []


async def test_an_order_given_to_another_while_it_starts_opens_for_them(
    booster_cog, order, fake_api, fake_guild, booster_member, bea,
):
    now = order(status="confirmed", started_at=None)

    def save(number, change):
        now.update(change)
        now.update(booster_discord_id="333", former_boosters=["111"])
        return True
    fake_api.responses["update_order"] = save

    await check(booster_cog)

    made, = fake_guild.created
    assert {111, 333} & {who.id for who in made["overwrites"]} == {333}
    assert booster_member.dms == [] and bea.dms == []  # the backend tells both


@pytest.fixture
def two_paid(make_order, fake_api):
    """Two paid orders of the same booster, that nobody has started."""
    orders = {number: make_order(
        order_number=number, status="confirmed", booster_id="b-1", booster_discord_id="111", former_boosters=[], started_at=None,
    ) for number in (NUMBER, "WOW-0002")}

    def save(number, change):
        orders[number].update(change)
        if change.get("status") == "in_progress":
            orders[number]["started_at"] = ago(minutes=0)
        return True
    fake_api.responses.update({
        "get_order": lambda number: dict(orders[number]), "update_order": save,
        "list_orders": lambda status=None, **kwargs: [dict(order) for order in orders.values() if order["status"] == status],
    })
    return orders


def server_error() -> discord.HTTPException:
    return discord.HTTPException(SimpleNamespace(status=500, reason="Server Error"), "try again")


async def test_a_ticket_that_fails_leaves_the_booster_told_and_the_other_orders_started(
    booster_cog, two_paid, fake_guild, booster_member, monkeypatch,
):
    """The order had started, so nobody told them afterwards. And the rest of that check was lost."""
    create, refused = fake_guild.create_text_channel, []

    async def fail_once(**kwargs):
        if not refused:
            refused.append(kwargs["name"])
            raise server_error()
        return await create(**kwargs)
    monkeypatch.setattr(fake_guild, "create_text_channel", fail_once)

    await check(booster_cog)

    assert refused == ["order-wow-0001"] and [order["status"] for order in two_paid.values()] == ["in_progress"] * 2
    first, second = [embed_fields(dm["embed"]) for dm in booster_member.dms]
    assert "Ticket" not in first and second["Ticket"].startswith("Go to <#")

    await check(booster_cog, 2)
    assert [made["name"] for made in fake_guild.created] == ["order-wow-0002", "order-wow-0001"]
    assert len(booster_member.dms) == 2


async def test_an_order_that_fails_does_not_stop_the_others(booster_cog, two_paid, fake_guild, booster_member, monkeypatch):
    find, asked = booster_cog._member, []

    async def fail_once(guild, discord_id):
        asked.append(discord_id)
        if len(asked) == 1:
            raise server_error()
        return await find(guild, discord_id)
    monkeypatch.setattr(booster_cog, "_member", fail_once)

    await check(booster_cog)
    assert [order["status"] for order in two_paid.values()] == ["confirmed", "in_progress"]

    await check(booster_cog)
    assert two_paid[NUMBER]["status"] == "in_progress" and len(booster_member.dms) == 2


@pytest.mark.parametrize("later", ["they join the server", "it has another booster"])
async def test_an_order_whose_booster_was_not_there_starts_when_there_is_one(
    later, booster_cog, order, fake_guild, booster_member, bea,
):
    now = order(status="confirmed", started_at=None)
    del fake_guild.members[111]
    await check(booster_cog, 2)
    assert now["status"] == "confirmed"

    if later == "they join the server":
        fake_guild.add_member(booster_member)
    else:
        now.update(booster_discord_id="333", former_boosters=["111"])
    await check(booster_cog)

    assert now["status"] == "in_progress" and len(fake_guild.created) == 1


# --------------------------------------------------------------------------------------------- one at a time


async def test_the_command_waits_for_whoever_is_opening_the_ticket(
    told, assign, booster_cog, order, fake_guild, booster_member, monkeypatch,
):
    """It could not see the ticket yet, and opened a second one."""
    order()
    create, opening, go_on = fake_guild.create_text_channel, asyncio.Event(), asyncio.Event()

    async def slow(**kwargs):
        opening.set()
        await go_on.wait()
        return await create(**kwargs)
    monkeypatch.setattr(fake_guild, "create_text_channel", slow)

    notice = asyncio.create_task(told())
    await opening.wait()
    command = asyncio.create_task(assign(booster_member))
    for _ in range(20):
        await asyncio.sleep(0)
    go_on.set()

    assert (await notice)[0] == 200
    assert len(fake_guild.created) == 1
    assert embed_fields(await command) == {"Ticket Channel": fake_guild.created[0]["channel"].mention}
    assert not booster_cog.is_opening(NUMBER)


async def test_the_check_is_at_it_since_it_looks_for_the_booster(booster_cog, order, booster_member, monkeypatch):
    """Discord can take a while to say who they are, and /admin assign began meanwhile."""
    order(status="confirmed", started_at=None)
    opening = []

    async def look(guild, discord_id):
        opening.append(booster_cog.is_opening(NUMBER))
        return booster_member
    monkeypatch.setattr(booster_cog, "_member", look)

    await check(booster_cog)

    assert opening == [True]


# ------------------------------------------------------------------------------- what the bot missed, or could not do


@pytest.mark.parametrize("started, opens", [
    ({"minutes": 5}, True), ({"days": 6}, True), ({"days": 8}, False), (None, False),
])
async def test_only_what_started_lately_gets_the_ticket_that_it_missed(started, opens, booster_cog, order, fake_guild):
    """The winner accepted on the web while the bot was off. An order of before, or from a file, never had one."""
    order(started_at=started and ago(**started))

    await check(booster_cog, 3)

    assert len(fake_guild.created) == opens


async def test_a_notice_has_until_the_next_check_to_arrive(booster_cog, order, told, fake_guild, booster_member):
    order()

    await check(booster_cog)
    assert fake_guild.created == []
    await told(action="accepted")
    await check(booster_cog, 2)

    assert len(fake_guild.created) == 1
    assert [dm["embed"].title for dm in booster_member.dms] == ["🎯 Order Ready to Start!"]


async def test_a_ticket_that_somebody_deleted_stays_deleted(booster_cog, order, ticket, booster_member, fake_guild):
    channel = ticket(booster_member)
    order(discord_channel_id="70")
    await check(booster_cog)

    channel.deleted = True
    await check(booster_cog, 3)

    assert fake_guild.created == []


@pytest.mark.parametrize("made, first, now, opens", [(4, 5, 5, 0), (60, 20, 20, 1), (60, 61, 20, 0)], ids=[
    "the one of its booster", "the one of its payment", "the one of its booster, and the order began again later",
])
async def test_a_ticket_that_somebody_deleted_stays_deleted_after_a_restart(made, first, now, opens, booster_cog, order, fake_guild):
    """The bot did not see it open: the API has its id, so it opened once, as with the ticket of a team. The id says when Discord
    made it, and the one where the order was paid is from before its first start: nobody has opened the other one. An order that is
    given to another booster, or sent back, begins again with the ticket that it has."""
    channel_id = discord.utils.time_snowflake(datetime.now(timezone.utc) - timedelta(minutes=made))
    order(first_started_at=ago(minutes=first), started_at=ago(minutes=now), former_boosters=["333"], discord_channel_id=str(channel_id))

    await check(booster_cog, 3)

    assert len(fake_guild.created) == opens


async def test_an_order_that_still_has_only_the_ticket_of_its_payment_gets_its_own(booster_cog, order, ticket, fake_guild):
    """Its winner accepted on the web while the bot was off: the id that the order has is of the channel where it was paid."""
    payment = ticket(name="payment-wow-0001", category_id=30)
    order(discord_channel_id="70")

    await check(booster_cog, 3)
    await done(booster_cog)

    assert [channel["name"] for channel in fake_guild.created] == ["order-wow-0001"] and payment.deleted


async def test_the_check_asks_nothing_when_the_tickets_are_right(booster_cog, order, ticket, booster_member, fake_api):
    ticket(booster_member)
    order(discord_channel_id="70")

    await check(booster_cog, 2)

    assert fake_api.called("get_order") == [] and fake_api.called("update_order") == []


async def test_what_discord_does_not_allow_is_tried_once(booster_cog, order, ticket, bea, monkeypatch, fake_api):
    channel = ticket(bea)
    order(former_boosters=["333"], discord_channel_id="70")

    async def refuse(*args, **kwargs):
        raise forbidden()
    monkeypatch.setattr(channel, "set_permissions", refuse)

    await check(booster_cog, 3)

    assert len(fake_api.called("get_order")) == 1


@pytest.mark.parametrize("why, asked", [("discord refuses", 1), ("its category is gone", 1), ("there is no category", 0)])
async def test_a_ticket_that_cannot_be_opened_is_tried_once(why, asked, booster_cog, order, fake_guild, fake_api, monkeypatch):
    order()

    async def refuse(**kwargs):
        raise forbidden()
    if why == "discord refuses":
        monkeypatch.setattr(fake_guild, "create_text_channel", refuse)
    elif why == "its category is gone":
        fake_guild.get_channel(20).deleted = True
    else:
        monkeypatch.setattr(Config, "TICKET_CATEGORY_ID", 0)

    await check(booster_cog, 5)

    assert len(fake_api.called("get_order")) == asked and fake_guild.created == []


async def test_the_backend_repeats_what_could_not_be_attended(told, booster_cog, order, fake_api, fake_guild):
    order()
    answer, fake_api.responses["get_order"] = fake_api.responses["get_order"], None
    assert (await told())[0] == 503  # the API does not say how it is

    fake_api.responses["get_order"] = answer
    async with booster_cog.opening_ticket(NUMBER):
        assert (await told())[0] == 503  # /admin assign is at it
    assert fake_guild.created == []

    assert (await told())[0] == 200
    assert len(fake_guild.created) == 1


@pytest.mark.parametrize("booster, former", [("who", None), ("111", "who")])
async def test_a_notice_with_a_wrong_id_is_refused(booster, former, told, order, fake_guild):
    order()

    assert (await told(booster=booster, former=former))[0] == 400
    assert fake_guild.created == []


async def test_the_command_says_that_it_is_assigned_when_discord_fails(assign, order, fake_guild, booster_member, monkeypatch):
    """The order is theirs already: the check of the orders opens the ticket later."""
    order()

    async def fail(**kwargs):
        raise discord.HTTPException(SimpleNamespace(status=500, reason="Server Error"), "try again")
    monkeypatch.setattr(fake_guild, "create_text_channel", fail)

    embed = await assign(booster_member)

    assert embed.description == "**Ana** has been assigned to order **WOW-0001**"
