"""Exercise the actual slash command callbacks against the isolated API."""
import asyncio
import base64
import json
import re
import time
import uuid
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from itertools import count
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import aiohttp
import discord

import crowd
import looks
from addon_codes import code_of
from config import Config
from fakes import FakeBot, FakeChannel, FakeGuild, FakeMember, fill, forbidden
from gold import CHANGED
from main import bot
from roll_embed import ROLE_LABELS, countdown, seconds_left, won_title
from wording import percent

SERVICE = "11111111-2222-4333-8444-000000000001"
TEAM_SERVICE = "11111111-2222-4333-8444-000000000004"
ADMIN = 900000000000000004  # Local Admin, the owner of the demo, who has every permission
EU_HORDE = SimpleNamespace(value="EU"), SimpleNamespace(value="Horde")  # what somebody chooses of a character


class TestCustomer(SimpleNamespace):
    def __str__(self):
        return "Local Customer"


def interaction():
    customer = TestCustomer(
        id=900000000000000001, name="Local Customer", avatar=None, display_name="Local Customer",
        display_avatar=SimpleNamespace(url="http://127.0.0.1:13000/favicon.ico"),
        guild_permissions=SimpleNamespace(administrator=False), roles=[],
    )
    return SimpleNamespace(
        guild=SimpleNamespace(get_member=lambda _: customer), user=customer,
        response=AsyncMock(), followup=AsyncMock(), delete_original_response=AsyncMock(),
        edit_original_response=AsyncMock(), data={},
    )


def new_channel_id():
    """As Discord makes it: the id says when. The API takes no channel older than the order for its ticket."""
    return discord.utils.time_snowflake(datetime.now(timezone.utc))


async def end_roll(number):
    """End a round now: the backend ends it by itself, and this check does not wait for it."""
    async with bot.api_client.session.post(f"/bot/orders/{number}/end-roll") as response:
        response.raise_for_status()
        return await response.json()


async def cancel(number):
    """As /admin cancel, without its message."""
    answer = await bot.shared_api.change_order(number, {"status": "cancelled"}, ADMIN)
    # Of one that its advertiser collects it also says where the gold is
    assert answer and answer.items() >= {"success": True, "order_number": number, "status": "cancelled"}.items(), answer


async def cancel_and_give_back(number):
    """It ends cancelled, as the orders of the commands, and without gold that somebody has to give back: its customer confirms the receipt. An
    order that nobody does gives back all of its gold in no other way."""
    await cancel(number)
    order = await bot.shared_api.get_order(number)
    if order["gold_paid"]:
        back = await bot.shared_api.send_refund(number, order["gold_paid"], False, ADMIN)
        status, answer = await bot.shared_api.confirm_refund(number, order["customer_discord_id"], back["code"])
        assert status == 200, answer


async def invoke(name, role=None, *written, user_id=None):
    root, _, subcommand = name.partition(" ")
    command = bot.tree.get_command(root)
    if subcommand:
        command = command.get_command(subcommand)
    event = interaction()
    if role:
        event.user.id = {"booster": 900000000000000002, "advertiser": 900000000000000003, "admin": ADMIN}[role]
        event.user.roles = [SimpleNamespace(id=getattr(Config, role.upper() + "_ROLE_ID"))]
        event.user.guild_permissions.administrator = role == "admin"
    event.user.id = user_id or event.user.id
    args = [command.binding] if command.binding else []
    await command.callback(*args, event, *written)
    return event


def as_the_addon(message, character="Localbank-Draenor"):
    """The addon of the game in this check: it takes the list of a message, sends every mail of it, and says so. Returns the list and the
    code that it gives back. The real one runs in backend/tests/test_addon_and_api.py."""
    code = next(field.value for field in message["embed"].fields if field.name == "Code").strip("`\n")
    if not code.startswith("[IBGold:1]"):  # it is too long for the message
        code = message["files"][-1].fp.read().decode()
    said = json.loads(base64.b64decode(code.removeprefix("[IBGold:1]")))
    return said["rows"], addon_code("[IBSent:1]", {"list": said["list"], "character": character, "sent": [
        {"id": row["id"], "gold": row["gold"], "at": int(time.time())} for row in said["rows"]]})


def addon_code(prefix, said):
    return prefix + base64.b64encode(json.dumps(said).encode()).decode()


async def check_status_embed():
    command = bot.tree.get_command("my-status")
    order = {
        "order_number": "WOW-0001", "status": "in_progress", "current_step": "preparing",
        "character_name": "Test", "character_realm": "Silvermoon", "region": "eu", "faction": "horde",
        "service_name": "Mythic+ 10", "total_gold": 50000, "customer_discord_id": str(interaction().user.id),
    }
    with patch.object(bot.shared_api, "list_orders", AsyncMock(return_value=[order])), \
            patch.object(bot.shared_api, "read_order", AsyncMock(return_value=order)):
        for number in (None, order["order_number"]):
            event = interaction()
            await command.callback(command.binding, event, number)
            reply = event.followup.send.call_args.kwargs
            fields = {f.name: f.value for f in reply["embed"].fields}
            assert reply["ephemeral"] and fields["Status"].endswith(" Preparing"), fields["Status"]
            assert "Current stage" not in fields
        for status, step, expected in (
            ("in_progress", "waiting", "Waiting to Start"),
            ("in_progress", "preparing", "Preparing"),
            ("in_progress", "in_progress", "Boosting"),
            ("in_progress", "final_stage", "Final Stage"),
            ("in_progress", "wrapping_up", "Wrapping Up"),
            ("in_progress", "waiting_completion", "Waiting for Completion"),
            ("pending", None, "Pending Payment"),
            ("confirmed", "waiting", "Payment Confirmed"),
            ("completed", "waiting_completion", "Completed"),
            ("cancelled", "preparing", "Cancelled"),
        ):
            order.update(status=status, current_step=step)
            result = await invoke("my-status")
            fields = {f.name: f.value for f in result.followup.send.call_args.kwargs["embed"].fields}
            assert fields["Status"].split(" ", 1)[1] == expected, fields["Status"]
            history = await invoke("my-orders")
            entry = history.followup.send.call_args.kwargs["embed"].fields[0]
            assert entry.value.endswith(f" | {expected}"), entry.value
        order["refund"] = {"status": "awaiting_confirmation", "amount": 50000}
        result = await invoke("my-status")
        msg = result.followup.send.call_args.kwargs
        assert msg["ephemeral"] and "Awaiting" in str(msg["embed"].to_dict())
        button = msg["view"].children[0]
        assert button.label == "Confirm Refund"
        await button.callback(result)
        modal = result.response.send_modal.call_args.args[0]
        modal.code._value = "REF-000000000001"
        with patch.object(bot.shared_api, "confirm_refund", AsyncMock(return_value=(200, {"amount": 50000}))) as send:
            wrong = interaction()
            wrong.user.id += 1
            await modal.on_submit(wrong)
            send.assert_not_awaited()
            event = interaction()
            await modal.on_submit(event)
            send.assert_awaited_once_with(order["order_number"], str(event.user.id), modal.code.value)
            reply = event.followup.send.call_args
            assert reply.kwargs["ephemeral"] and "50,000g" in reply.args[0] and modal.code.value not in str(reply)
        order["refund"]["status"] = "refunded"
        result = await invoke("my-status")
        msg = result.followup.send.call_args.kwargs
        assert not msg.get("view") and "Refunded" in str(msg["embed"].to_dict())
    print("OK /my-status, /my-orders and private refund receipt")


async def price_now(service=SERVICE):
    """The catalog price is not enough: a sale may cover this service."""
    return next(item for item in await bot.shared_api.fetch_services() if item["id"] == service)["price_eu"]


async def press(view, label):
    """Press a button of a message that only this customer sees."""
    click = interaction()
    click.edit_original_response = AsyncMock()
    await next(button for button in view.children if button.label.startswith(label)).callback(click)
    return click.edit_original_response.call_args.kwargs


async def checkout(name):
    price = await price_now()
    event = await invoke(name)
    view = event.followup.send.call_args.kwargs["view"]
    assert SERVICE in [o.value for o in view.children[0].options]
    event.data = {"values": [SERVICE]}
    await view.children[0].callback(event)
    modal = event.response.send_modal.call_args.args[0]
    fill(modal, character="Localcheck", realm="Silvermoon", place="eu:alliance")
    if name == "schedule":
        when = datetime.now(timezone.utc) + timedelta(days=2)
        modal.schedule_time._value = when.strftime("%Y-%m-%d %H:%M")
    event = interaction()
    created = []

    async def create(payload):
        order = await real_create(payload)
        if order:
            created.append(order["order_number"])
        return order

    api = bot.shared_api
    real_create = api.create_order
    try:
        with patch.object(api, "create_order", create):
            await modal.on_submit(event)
            reply = event.followup.send.call_args_list[0].kwargs
            assert reply.get("ephemeral")
            if reply.get("view"):  # whoever used this demo before has balance, and it is not about that
                reply = await press(reply["view"], "Order for")
        assert len(created) == 1, f"/{name} did not create an order"
        embed = reply["embed"]
        assert "ticket has been created" not in str(embed.to_dict())
        item = await api.get_order(created[0])
        assert item["total_gold"] == price and item["status"] == "pending"
        assert item["customer_discord_id"] == str(event.user.id)
        async with web_client() as web:  # the page of the customer has the side that they chose here
            buyer, _ = await sign_in(web, "customer")
            async with web.get(f"/orders/lookup/{created[0]}", headers=buyer) as response:
                page = await response.json()
        assert (page["region"], page["faction"]) == ("eu", "alliance"), page
        if name == "schedule":
            assert item["scheduled_for"].startswith(when.strftime("%Y-%m-%dT%H:%M"))
        status = await invoke("my-status")
        result = status.followup.send.call_args.kwargs["embed"]
        assert created[0] in result.title and "??" not in str(result.to_dict())
        history = await invoke("my-orders")
        listing = history.followup.send.call_args.kwargs["embed"]
        assert created[0] in listing.fields[0].name and "??" not in listing.fields[0].name
        print(f"OK /{name}, /my-status, /my-orders")
    finally:
        for number in created:
            await cancel(number)


async def check_custom_order():
    """The Custom Order form against the real API: it waits for its price, then for its payment, then for a roll."""
    from cogs.orders import CustomOrderModal

    api, request = bot.shared_api, "[Heroic raid](https://raid.test) " + "with loot. " * 42
    shown = r"[Heroic raid]\(https://raid.test)"  # where the link goes is read, in every message with the name of the order
    modal, event = CustomOrderModal(bot.get_cog("OrdersCog")), interaction()
    fill(
        modal, service_description=request, character="Customcheck", realm="Silvermoon", place="eu:horde",
        additional_info="Evenings",
    )
    await modal.on_submit(event)
    first, last = event.followup.send.call_args_list
    embed = first.kwargs["embed"]
    assert embed.title == "✨ Custom Order Created", embed.title
    # Discord has no category for the tickets here: nobody is sent to one that is not there
    assert last.args[0].startswith("The ticket of your order could not be opened. The admins know it"), last
    number = (await api.list_orders(customer_discord_id=str(event.user.id), limit=1))[0]["order_number"]
    assert number in embed.description and any(shown in field.value for field in embed.fields), embed.to_dict()
    gold = {
        "order_number": number, "gold_amount": 50000, "character_received": "Localtest",
        "realm_received": "Silvermoon", "confirmed_by_discord_id": "900000000000000004",
    }
    try:
        # Discord has no category for the tickets here, so there is none: the admins read it, as with an order of the web.
        async with web_client() as web:
            boss, _ = await sign_in(web, "admin")
            async with web.get("/notifications", headers=boss) as response:
                bell = (await response.json())["notifications"]
        assert [(entry["title"], entry["order_number"]) for entry in bell].count(("No Payment Ticket", number)) == 1, bell

        order = await api.get_order(number)
        assert request in order["notes"] and order["needs_price"] and order["payment_due_at"] is None
        listed = next(one for one in (await api.newest_orders("pending", 5))[0] if one["order_number"] == number)
        assert order["public_name"] == listed["public_name"] == looks.CUSTOM_ORDER, listed  # what the board of the orders says of it
        status = (await invoke("my-status")).followup.send.call_args.kwargs["embed"]
        reads = {field.name: field.value for field in status.fields}
        assert (reads["Total"], reads["Status"]) == ("Price TBD", "⏳ Pending"), reads  # there is nothing to pay yet
        assert reads["Service"].startswith(f"[Custom] {shown}"), reads
        assert "no price yet" in (await api.create_transaction({**gold, "type": "payment", "without_code": True, "arrived_before": 0}))["error"]
        assert (await api.get_transactions(number, ADMIN))["transactions"] == []

        with patch.object(bot, "fetch_user", AsyncMock()) as customer:
            await invoke("admin setprice", "admin", number, 50000)
        customer.assert_not_awaited()  # the backend tells the customer
        # And the admins read in Discord too that it has no ticket
        await told_of(number, ("admin-notice", "No Payment Ticket"), ("notification", "Price Set for Your Order", str(event.user.id)))
        order, payment = await api.get_order(number), await api.get_payment(number)
        assert order["total_gold"] == 50000 and order["status"] == "pending"
        # Its time to pay runs from now, if this server has a character that receives its gold
        assert bool(order["payment_due_at"]) == bool(payment["pay_to"]) != payment["waits"], (order, payment)

        assert (await api.create_transaction({**gold, "type": "payment", "without_code": True, "arrived_before": 0}))["order_status"] == "confirmed"
        async with asyncio.timeout(15):  # offline_bot.py opens the round of a paid order, as the real bot does
            while (await api.get_order(number))["status"] != "rolling":
                await asyncio.sleep(0.5)
    finally:
        await cancel_and_give_back(number)
    print("OK Custom Order without a price, first price, payment and roll")


async def check_team_discord():
    """Run the actual webhook and roll view of a team without Discord. check_team_invitations does the rest."""
    from webhook_handlers import handle_roll_state

    number = "WOW-9123"
    order = {
        "order_number": number, "status": "rolling", "required_boosters": 4,
        "service_name": "Team", "region": "eu", "faction": "horde", "total_gold": 50000, "booster_earnings": 8125,
        "character_name": "Local", "character_realm": "Silvermoon",
    }
    lead = {"role": "lead", "status": "active", "discord_id": "900000000000000002"}
    group = {"boosters": [lead], "required_boosters": 4, "filled_slots": 1, "assembly_status": "assembling"}
    with patch.object(bot.shared_api, "list_orders", AsyncMock(return_value=[dict(
        order, customer_discord_id=str(interaction().user.id), status="confirmed", assembly_status="assembling", booster_names=["Local Booster"],
    )])), patch.object(bot.shared_api, "get_group", AsyncMock(return_value=group)):
        event = await invoke("my-status")
        status = event.followup.send.call_args.kwargs
        fields = {f.name: f.value for f in status["embed"].fields}
        assert status["ephemeral"] and fields["Team"] == "1/4 boosters\nLocal Booster\nThe leader is recruiting the team.", fields
        assert "8,125" not in str(fields)
    message = SimpleNamespace(edit=AsyncMock())
    channel = SimpleNamespace(send=AsyncMock(return_value=message))
    async def history(limit):
        for item in []:
            yield item
    channel.history = history
    guild = SimpleNamespace(get_channel=lambda i: channel if i == 42 else None, unavailable=False)
    cog = bot.get_cog("BoosterCog")

    async def show_round(**changes):
        """Send the whole round, as the backend does."""
        state = {
            "order_id": "11111111-2222-4333-8444-000000009123", "order_number": number, "status": "rolling",
            "closed": False, "required_boosters": 4, "roll_ends_at": None, "rolls": [], "winner": None,
            "booster": None, "pending_acceptance": False, "invitation_expires_at": None, **changes,
        }
        request = SimpleNamespace(headers={"X-Bot-Key": Config.BOT_API_KEY}, json=AsyncMock(return_value=state))
        assert (await handle_roll_state(request)).status == 200

    with patch.object(Config, "ORDER_CHANNEL_ID", 42), patch.object(bot, "get_guild", return_value=guild), \
            patch.object(bot.shared_api, "get_order", AsyncMock(return_value=order)):
        await show_round()
        view = channel.send.call_args.kwargs["view"]
        assert "Highest roll leads" in channel.send.call_args.kwargs["embed"].description
        rolls = [{"discord_id": lead["discord_id"], "username": "Local", "role": "tank", "roll_value": 98}]
        await show_round(rolls=rolls, roll_ends_at=(datetime.now(timezone.utc) + timedelta(seconds=60)).isoformat())
        channel.send.assert_awaited_once()
        painted = str(message.edit.call_args.kwargs["embed"].to_dict())
        assert "8,125g each" in painted and "Local (Tank): **98**" in painted
        assert view.rolls == rolls
        view.stop()
        cog._active_roll_views.pop(number)
    stats = {
        "completed_orders": 1, "in_progress_orders": 0, "confirmed_earnings": 0, "pending_earnings": 8125, "on_its_way": 0,
        "lifetime_earnings": 8125,
        "recent_entries": [{"order_number": number, "service_name": "Team", "gold_amount": 8125, "status": "pending"}],
    }
    with patch.object(bot.shared_api, "get_booster_info", AsyncMock(return_value=stats)), \
            patch.object(bot.shared_api, "get_booster_orders", AsyncMock(return_value=[dict(order, status="completed", pending_acceptance=False)])):
        for command in ("booster earnings", "booster my-orders"):
            event = await invoke(command, "booster")
            reply = event.followup.send.call_args.kwargs
            assert reply["ephemeral"] and "8,125g" in str(reply["embed"].to_dict())
    print("OK Active Orders, shared roll and individual earnings")


async def deliveries():
    """How many notices of each kind the backend sent to Discord. offline_bot.py receives and counts them."""
    async with bot.api_client.session.get("http://127.0.0.1:8080/local/events") as response:
        response.raise_for_status()
        return Counter((await response.json())["events"])


async def told_of(number, *expected, timeout=10):
    """Wait until the backend has told Discord exactly this of an order: the route, the title and who it is for (the notices for the
    admins are for all of them). Returns what
    it sent. The rounds are not here: they are repeated."""
    async with asyncio.timeout(timeout):
        while True:
            async with bot.api_client.session.get("http://127.0.0.1:8080/local/events") as response:
                response.raise_for_status()
                sent = [(route, body) for route, body in (await response.json())["told"]
                        if number in (body.get("order_number"), *(body.get("order_numbers") or ())) and not route.startswith("roll")]
            said = [
                (route, body.get("title"), body.get("discord_id")) if route == "notification"
                else (route, body["title"]) if route == "admin-notice" else (route,) for route, body in sent
            ]
            if Counter(said) == Counter(expected):
                return sent
            assert len(said) <= len(expected), f"{number} was told more than once: {said}"
            await asyncio.sleep(0.25)


async def live_message(page, order_id, kind, status=None, timeout=10):
    """Wait for a live message about an order, as an open page of the web does. What it says."""
    async with asyncio.timeout(timeout):
        while True:
            message = await page.receive_json()
            data = message.get("data") or {}
            if (message["type"] == kind and order_id in (data.get("id"), data.get("order_id"))
                    and status in (None, data.get("status"))):
                return data


addresses = count(1)


def web_client():
    """A client of the web that opens its page on a connection of its own, as a browser does.

    uvicorn cuts a WebSocket after 5 seconds if it took over the connection of an answer that had not quite ended.
    Each one comes from an address of its own, as the proxy of a server says it: the API takes a few orders a minute from each
    address, and one check would wait for what the others have used.
    """
    return aiohttp.ClientSession(
        Config.API_URL, connector=aiohttp.TCPConnector(force_close=True), headers={"X-Forwarded-For": f"198.51.100.{next(addresses)}"},
    )


async def sign_in(web, profile):
    """A web session of one of the demo profiles, with its page open."""
    async with web.post(f"/local/session/{profile}", headers={
        "Origin": "http://127.0.0.1:13000", "X-Local-Demo": "1",
    }) as response:
        response.raise_for_status()
        token = (await response.json())["access_token"]
    page = await web.ws_connect("/ws/orders")
    await page.send_json({"type": "auth", "token": token})
    return {"Authorization": "Bearer " + token}, page


async def at_the_full_price(*profiles):
    """Each check completes more orders of the same customers, and with five of them they have a discount. These buy without it, because the
    check knows what they pay to the last coin. They have it again with the next order that they complete."""
    async with web_client() as web:
        boss, _ = await sign_in(web, "admin")
        for profile in profiles:
            session, _ = await sign_in(web, profile)
            async with web.get("/auth/me", headers=session) as response:
                who = (await response.json())["id"]
            async with web.post(f"/admin/loyalty-tiers/override/{who}", headers=boss, json={"new_tier": "bronze", "reason": "The local check"}) as response:
                assert response.status == 200, await response.text()


async def check_team_invitations():
    """A team built from the web, answered in Discord and changed after its start, against the real API.

    Local Booster leads it until an admin chooses Local Booster 2. The notices of the backend end in offline_bot.py: here each one is given
    to the same webhook handler, or lost, as when the bot is off.
    """
    from webhook_handlers import handle_team_update

    api, cog = bot.shared_api, bot.get_cog("RecruitmentCog")
    leader, admin = FakeMember(900000000000000002, "Local Booster"), FakeMember(900000000000000004, "Local Admin", [Config.ADMIN_ROLE_ID])
    healer, tank, shy = (
        FakeMember(900000000000000005, "Local Booster 2"), FakeMember(900000000000000006, "Local Booster 3"),
        FakeMember(900000000000000007, "Local Booster 4", dm_error=forbidden()),
    )
    channel = FakeChannel(42, "orders")
    guild = FakeGuild([channel], [leader, admin, healer, tank, shy])
    before = await deliveries()

    async with web_client() as web:
        (lead_session, lead_page), (guest_session, guest_page), (admin_session, _) = [
            await sign_in(web, profile) for profile in ("booster", "booster2", "admin")
        ]

        async def call(session, method, path, status=200, **body):
            async with web.request(method, f"/orders/{order_id}/team{path}", headers=session, json=body or None) as response:
                assert response.status == status, (path, response.status, await response.text())
                return await response.json()

        async def manage(what, **body):
            """What only an admin does with a team whose time runs."""
            async with web.post(f"/admin/orders/{order_id}/assembly/{what}", headers=admin_session, json=body or None) as response:
                assert response.status == 200, (what, response.status, await response.text())

        async def told(action, member_id=None, member=None, **more):
            """Give Discord the notice that the backend sends."""
            about = {"discord_id": str(member.id), "member_id": member_id} if member else {}
            payload = {"order_number": number, "action": action, **about, **more}
            request = SimpleNamespace(headers={"X-Bot-Key": Config.BOT_API_KEY}, json=AsyncMock(return_value=payload))
            assert (await handle_team_update(request)).status == 200

        async def seen(member):
            """What the panel of the leader says of somebody."""
            team = await call(lead_session, "GET", "")
            return next(({"status": m["status"], "delivery": m["delivery"], "plays": m["plays"]}
                         for m in team["members"] if m["name"] == member.name), None)

        order = await api.create_order({
            "discord_id": "900000000000000001", "discord_username": "Local Customer",
            "service_id": TEAM_SERVICE, "service_name": "Mythic+ Team", "total_gold": await price_now(TEAM_SERVICE),
            "character_name": "Teamcheck", "character_realm": "Silvermoon", "region": "eu", "faction": "horde",
        })
        number, order_id = order["order_number"], order["id"]
        gold = {  # with a few orders behind them, a customer pays less
            "order_number": number, "gold_amount": order["total_gold"], "character_received": "Localtest",
            "realm_received": "Silvermoon", "confirmed_by_discord_id": str(admin.id),
        }

        async def this_team():
            return [await api.get_group(number)]
        try:
            assert (await api.create_transaction({**gold, "type": "payment", "without_code": True, "arrived_before": 0}))["order_status"] == "confirmed"
            await live_message(lead_page, order_id, "rolling_update")  # offline_bot.py opens the round
            assert (await api.roll_on_order(number, str(leader.id), "mdps"))["your_roll"]
            assert (await end_roll(number))["winner"]["discord_id"] == str(leader.id)
            # The web tells whoever won that they lead, and their role takes one of the places.
            await live_message(lead_page, order_id, "team_lead")
            assert (await seen(leader))["plays"] == "mdps"

            # Discord did not let the bot open its ticket, and the bot was started again: the API says that it has none.
            guild.add_channel(FakeChannel(45, "tickets"))
            with patch.object(Config, "TICKET_CATEGORY_ID", 45), patch.object(bot, "get_guild", return_value=guild), \
                    patch.object(type(bot), "user", guild.me), patch.object(api, "get_teams", this_team):
                assert (await this_team())[0]["discord_channel_id"] is None
                for _ in range(2):  # the end of a roll has until the second check
                    await cog.follow_teams_task.coro(cog)
            (opened,) = guild.created
            ticket = opened["channel"]
            assert ticket.overwrites_for(leader).read_messages and "This is the ticket of your order" in ticket.sent[1].content
            assert (await this_team())[0]["discord_channel_id"] == str(ticket.id)

            with patch.object(Config, "ORDER_CHANNEL_ID", 42), patch.object(bot, "get_guild", return_value=guild), \
                    patch.object(type(bot), "user", guild.me):
                # Invited on the web: they hear it there and in Discord, and the leader reads that it arrived.
                people = {c["name"]: c["id"] for c in (await call(lead_session, "GET", ""))["candidates"]}
                first = (await call(lead_session, "POST", "/invite", booster_id=people[healer.name], role="healer"))["id"]
                await live_message(guest_page, order_id, "team_invitation")
                assert await seen(healer) == {"status": "invited", "delivery": None, "plays": "healer"}
                await told("invite", first, healer)
                await told("invite", first, healer)
                (question,) = healer.dm_channel
                text, share = str(question.embed.to_dict()), (await api.get_group(number))["order"]["payout_per_booster"]
                assert "**Local Booster** invites you" in text and f"'{share:,}g each'" in text and share, text
                assert (await seen(healer))["delivery"] == "sent"

                # They accept with the button of Discord: the web knows it and the ticket opens for them.
                async def press(message, member):
                    click = interaction()
                    click.client, click.user, click.message = bot, member, message
                    await message.view.children[0].callback(click)
                    return click.followup.send.call_args.args[0]

                assert await press(question, tank) == "This invitation is not for you."
                assert await press(question, healer) == "You have accepted the invitation."
                assert question.view is None and (await seen(healer))["status"] == "accepted"
                assert ticket.overwrites_for(healer).read_messages

                # An admin invites from the web with the bot off: it sends the message when it is back.
                second = (await call(admin_session, "POST", "/invite", booster_id=people[tank.name], role="tank"))["id"]
                await cog.follow_teams_task.coro(cog)
                assert "**Local Admin** invites you" in tank.dm_channel[0].embed.description
                assert (await seen(tank))["delivery"] == "sent"
                await call(admin_session, "POST", f"/{second}/remove")
                await told("remove", second, tank)
                assert tank.dm_channel[0].view is None and "withdrawn" in tank.dm_channel[0].content
                assert await seen(tank) is None

                # With the private messages closed, they are called in the channel and the leader knows.
                third = (await call(lead_session, "POST", "/invite", booster_id=people[shy.name], role="rdps"))["id"]
                await told("invite", third, shy)
                assert channel.sent[-1].content.startswith(shy.mention) and (await seen(shy))["delivery"] == "dm_closed"

                # Removed on the web: they lose the ticket.
                await call(guest_session, "POST", f"/{first}/remove", status=403)
                await call(lead_session, "POST", f"/{first}/remove")
                await told("remove", first, healer)
                assert healer not in ticket.overwrites

                # Whoever declines is asked once: until they press that button, they are still invited.
                fourth = (await call(lead_session, "POST", "/invite", booster_id=people[tank.name], role="tank"))["id"]
                await told("invite", fourth, tank)
                question, click = tank.dm_channel[-1], interaction()
                click.client, click.user, click.message = bot, tank, question
                await question.view.children[1].callback(click)
                asks = click.response.send_message.call_args
                assert asks.args[0].startswith("**Decline Invitation?**") and (await seen(tank))["status"] == "invited", asks
                click = interaction()
                click.client, click.user = bot, tank
                await asks.kwargs["view"].yes.callback(click)
                assert question.view is None and await seen(tank) is None  # their place is free
                assert click.followup.send.call_args.args[0] == "You have declined the invitation."

                # An admin gives them the team in Discord: the ticket changes hands.
                place = (await api.change_leader(number, str(healer.id), "mdps", str(admin.id)))["order_booster_id"]
                await cog.sync_team(number, {place: "lead"}, by=str(admin.id))
                assert ticket.overwrites_for(healer).read_messages and leader not in ticket.overwrites
                assert "You lead the team" in healer.dm_channel[-1].content, healer.dm_channel[-1].content
                assert "not paid for it" in leader.dm_channel[-1].content, leader.dm_channel[-1].content

                # With one more it starts with fewer, and the new leader starts it on the web.
                fourth = (await call(admin_session, "POST", "/invite", booster_id=people[tank.name], role="tank"))["id"]
                await told("invite", fourth, tank)
                assert await press(tank.dm_channel[-1], tank) == "You have accepted the invitation."
                await manage("partial-approve")
                await told("fewer")
                assert any("can start with 2 boosters" in (line.content or "") for line in ticket.sent)
                await call(guest_session, "POST", "/start")
                await told("start")
                assert (await api.get_group(number))["status"] == "in_progress"

                # Taken out after the start: they lose the ticket, and the order is back to its team with more time.
                await call(admin_session, "POST", f"/{fourth}/remove")
                await told("remove", fourth, tank, by=str(admin.id))
                assert tank not in ticket.overwrites and "not paid for it" in tank.dm_channel[-1].content
                team = await api.get_group(number)
                assert (team["status"], team["assembly_status"]) == ("confirmed", "assembling")
                await manage("extend-timeout", minutes=30)
                await told("time")
                assert (await api.get_group(number))["assembly_timeout_at"] > team["assembly_timeout_at"]
                assert any("has more time" in (line.content or "") for line in ticket.sent)

                # Sent back to be paid, it has another ticket. Paid again, that one closes and the order has the one of its team.
                booster_cog = bot.get_cog("BoosterCog")
                payment = guild.add_channel(FakeChannel(new_channel_id(), f"payment-{number.lower()}", category_id=44))
                async with web.post(f"/admin/orders/{order_id}/override-status", headers=admin_session, json={
                    "status": "pending", "reason": "By mistake",
                }) as response:
                    assert response.status == 200, await response.text()
                assert await api.update_order(number, {"discord_channel_id": str(payment.id)})  # create_payment_ticket
                async with web.patch(f"/orders/{order_id}", headers=admin_session, json={"status": "confirmed"}) as response:
                    assert response.status == 200, await response.text()
                with patch.object(Config, "WFPAYMENT_CATEGORY_ID", 44), patch("cogs.tickets.asyncio.sleep", AsyncMock()):
                    paid = next(one for one in await api.list_orders(status="confirmed", limit=200) if one["order_number"] == number)
                    await booster_cog._attend_paid_order(paid)
                    await asyncio.gather(*booster_cog._cleanup_tasks)
                assert "Your team goes on" in payment.sent[-1].embed.description and payment.deleted and not ticket.deleted
                assert (await api.get_order(number))["discord_channel_id"] == str(ticket.id)

            async with asyncio.timeout(10):  # the backend sent every notice by itself
                while (await deliveries() - before)["/webhook/team-update"] < 10:
                    await asyncio.sleep(0.25)
        finally:
            await cancel_and_give_back(number)
    print("OK Team invitations from the web to Discord and back, repair, closed messages, removal and ticket access")
    print("OK Another leader, fewer boosters, start, removal after the start and more time")


async def check_team_money():
    """A team finishes its order: all of it is rated, reads the dispute and is paid, and its ticket does not say how much.

    Local Advertiser buys it, so that the prices of Local Customer stay as they are for the other checks. The order,
    its review and its payouts cannot be deleted: they stay, with everybody paid.
    """
    from webhook_handlers import handle_payment_initiated

    api, export = bot.shared_api, bot.get_cog("PayoutExportCog")
    admin = FakeMember(900000000000000004, "Local Admin", [Config.ADMIN_ROLE_ID])
    leader, healer, tank = team = [
        FakeMember(900000000000000000 + number, name)
        for number, name in ((2, "Local Booster"), (5, "Local Booster 2"), (6, "Local Booster 3"))
    ]
    guild, before = FakeGuild([], [admin, *team]), await deliveries()

    async with web_client() as web:
        buyer, boss, leads, heals = [
            (await sign_in(web, profile))[0] for profile in ("advertiser", "admin", "booster", "booster2")
        ]

        async def call(session, method, path, **body):
            async with web.request(method, path, headers=session, json=body or None) as response:
                assert response.status == 200, (path, response.status, await response.text())
                return await response.json()

        order = await api.create_order({
            "discord_id": "900000000000000003", "discord_username": "Local Advertiser",
            "service_id": TEAM_SERVICE, "service_name": "Mythic+ Team", "total_gold": await price_now(TEAM_SERVICE),
            "character_name": "Moneycheck", "character_realm": "Silvermoon", "region": "eu", "faction": "horde",
        })
        number, order_id = order["order_number"], order["id"]
        gold = {  # with a few orders behind them, a customer pays less
            "order_number": number, "gold_amount": order["total_gold"], "character_received": "Localtest",
            "realm_received": "Silvermoon", "confirmed_by_discord_id": str(admin.id),
        }
        ticket = guild.add_channel(FakeChannel(new_channel_id(), f"order-{number.lower()}"))

        async def exported():
            """What /payout-export sends for this order, and what it says of the rest."""
            event = interaction()
            event.guild, event.user = guild, admin
            with patch.object(bot.get_cog("CharactersCog"), "_require_linked_character", AsyncMock(return_value=True)):
                await export.payout_export.callback(export, event, number)
            return event, str(event.followup.send.call_args.kwargs["embed"].to_dict())

        async def start_payout(member):
            return await call(boss, "POST", "/booster-payments/initiate", booster_id=people[member.name],
                              amount=share, order_ids=[order_id])

        linked = []
        try:
            for member, letter in zip(team, "abc", strict=True):  # without a character nobody can mail them anything
                async with bot.api_client.session.post("/bot/characters/link", json={
                    "discord_id": str(member.id), "character_name": f"Alt{letter}", "character_realm": "Silvermoon", "region": "eu", "faction": "horde",
                }) as response:
                    if response.status == 200:
                        linked.append(member.id)
            assert (await api.create_transaction({**gold, "type": "payment", "without_code": True, "arrived_before": 0}))["order_status"] == "confirmed"
            async with asyncio.timeout(15):  # offline_bot.py opens the round
                while (await api.get_order(number))["status"] != "rolling":
                    await asyncio.sleep(0.5)
            assert (await api.roll_on_order(number, str(leader.id), "mdps"))["your_roll"]
            assert (await end_roll(number))["winner"]["discord_id"] == str(leader.id)
            view = await call(boss, "GET", f"/orders/{order_id}/team")
            people = {person["name"]: person["id"] for person in view["candidates"]}
            for member, role in ((healer, "healer"), (tank, "tank")):
                place = await call(boss, "POST", f"/orders/{order_id}/team/invite", booster_id=people[member.name], role=role)
                assert "error" not in await api.accept_invitation(place["id"])
            people[leader.name] = (await call(leads, "GET", "/auth/me"))["id"]
            await call(boss, "POST", f"/admin/orders/{order_id}/assembly/partial-approve")
            await call(leads, "POST", f"/orders/{order_id}/team/start")
            assert "not completed yet" in (await exported())[1]
            refused = await api.payouts_to_send([number], str(leader.id))
            assert refused["error"].startswith("Only an admin with permission to manage payments can do this."), refused
            share = (await api.get_group(number))["order"]["payout_per_booster"]
            assert 3 * share <= order["total_gold"] * 65 // 100 < 3 * share + 3, share
            await call(boss, "POST", f"/orders/{order_id}/complete")

            # The review counts for the three of them, and each one hears it. What an earlier run of this check left counts too
            tanks = str(tank.id)
            average_before = (await api.get_booster_info(tanks))["average_rating"]
            await call(buyer, "POST", "/customer/reviews", order_id=order_id, rating=4)
            for member in team:
                newest = (await call(buyer, "GET", f"/customer/boosters/{people[member.name]}/reviews"))["reviews"][0]
                assert (newest["order_id"], newest["rating"], newest["team_size"]) == (order_id, 4, 3), newest
                assert (await api.get_booster_info(str(member.id)))["average_rating"]
            # While an admin hides it, it is in no profile and counts for none of them. Its customer reads it as before
            hides, average = f"/admin/reviews/{newest['id']}/hidden", (await api.get_booster_info(tanks))["average_rating"]
            assert (await call(boss, "PUT", hides, is_hidden=True))["hidden"]["by"]
            assert order_id not in {row["order_id"] for row in (await call(buyer, "GET", f"/customer/boosters/{people[tank.name]}/reviews"))["reviews"]}
            assert (await api.get_booster_info(tanks))["average_rating"] == average_before
            assert (await call(buyer, "GET", f"/customer/orders/{order_id}/review"))["rating"] == 4
            assert (await call(boss, "PUT", hides, is_hidden=False))["hidden"] is None
            assert (await api.get_booster_info(tanks))["average_rating"] == average

            # A member reads the dispute, and an admin sees who they are.
            opened = (await call(buyer, "POST", "/operations/disputes", order_id=order_id, category="behavior",
                                 subject="One of them", description="Somebody of the team was rude"))["id"]
            assert (opened, True) in [(row["id"], row["can_open"]) for row in (await call(heals, "GET", "/operations/disputes/my"))["disputes"]]
            # Discord has no channel for it here, and that channel is what calls the admins: they read it on the web
            bell = (await call(boss, "GET", "/notifications"))["notifications"]
            assert ("No Dispute Ticket", number, f"/admin/orders/disputes?dispute={opened}") in [
                (entry["title"], entry.get("order_number"), entry.get("url")) for entry in bell], bell
            assert (await call(boss, "GET", "/operations/disputes/stats"))["open"] >= 1
            assert (await call(boss, "GET", "/operations/disputes"))["disputes"][0]["status"] == "open"
            page = await call(boss, "GET", f"/operations/disputes/{opened}")
            assert [(row["name"], row["plays"], row["state"]) for row in page["team"]] == [
                (leader.name, "mdps", "leader"), (healer.name, "healer", "member"), (tank.name, "tank", "member"),
            ]
            # The evidence opens with the link that a member gets, and with nothing else. The ticket waits for its end.
            async with web.post(f"/operations/disputes/{opened}/evidence", headers=buyer, data=picture_form()) as response:
                assert response.status == 200, await response.text()
            link = (await call(heals, "GET", f"/operations/disputes/{opened}"))["evidence"][0]["file_url"]
            assert await opens(link) == (200, PICTURE) and (await opens(link.partition("?")[0]))[0] == 403
            tickets = [{"channel_id": str(ticket.id), "order_number": number}]
            assert await api.ended_tickets(tickets) == []
            await call(boss, "POST", f"/operations/disputes/{opened}/resolve",
                       resolution_type="no_action", resolution_notes="They talked about it")

            # What decides which booster is recommended adds up to 100, and the points of each one to their score.
            ranking = await call(boss, "GET", "/operations/booster-recommendations")
            assert sum(factor["points"] for factor in ranking["factors"]) == 100
            assert ranking["recommendations"] and all(
                round(sum(row["points"].values()), 1) == row["score"] for row in ranking["recommendations"]), ranking

            # Everybody is owed the same, until somebody is paid or has a payout on its way.
            assert f"This opens 3 payouts of {3 * share:,}g in all" in (await exported())[1]
            payments = {member.name: await start_payout(member) for member in (healer, tank)}
            await call(boss, "POST", f"/booster-payments/{payments[healer.name]['id']}/mark-sent")
            event, said = await exported()
            assert f"This opens 1 payout of {share:,}g in all" in said and f"sent, and not confirmed yet ({healer.name})" in said, said
            fields = {field.name: field.value for field in event.followup.send.call_args.kwargs["embed"].fields}
            assert leader.name in fields["To Open"] and tank.name in fields["Open Already"], fields

            # The ticket of the team has a button instead of the code, and only who is paid sees what is behind it.
            code = payments[healer.name]["payment_code"]

            async def press(button, member):
                click = interaction()
                click.user, click.channel, click.edit_original_response = member, ticket, AsyncMock()
                await button.callback(click)
                return click.followup.send.call_args

            with patch.object(Config, "GUILD_ID", 1), patch.object(bot, "get_guild", return_value=guild), \
                    patch.object(bot, "fetch_user", guild.fetch_member):
                request = SimpleNamespace(headers={"X-Bot-Key": Config.BOT_API_KEY}, json=AsyncMock(return_value={
                    "booster_discord_id": str(healer.id), "amount": share, "payment_code": code,
                    "payment_id": payments[healer.name]["id"], "order_numbers": [number],
                }))
                assert (await handle_payment_initiated(request)).status == 200
                posted, = ticket.sent
                assert (await press(posted.view.children[0], tank)).args[0] == "This payout is not yours."
                shown = (await press(posted.view.children[0], healer)).kwargs
                assert shown["ephemeral"] and code in str(shown["embed"].to_dict()) and f"{share:,}g" in str(shown["embed"].to_dict())
                assert (await press(shown["view"].children[0], healer)).args[0] == "Your payout is confirmed."
            assert ticket.sent[-1].embed.description == f"{healer.mention} has confirmed their payout."
            written = str([(line.content, line.embed.to_dict(), [b.custom_id for b in line.view.children] if line.view else [])
                           for line in ticket.sent])
            assert code not in written and f"{share:,}" not in written, written

            # The others are paid with the addon: the admin says yes to the one that is not open, and what comes back marks both as sent.
            await event.followup.send.call_args.kwargs["view"].open.callback(event)
            mails, code = as_the_addon(event.followup.send.call_args.kwargs)
            assert [(mail["gold"], mail["subject"]) for mail in mails] == [(share, f"InfinityBoost {number}")] * 2, mails
            for outcome in ("2 written down.", "2 were there already."):
                event = await invoke("gold-sent", "admin", code)
                assert event.followup.send.call_args.kwargs["embed"].description.startswith(outcome), event.followup.send.call_args
            for member in (tank, leader):
                waits, = [one for one in await api.get_pending_payments(str(member.id)) if number in one["order_numbers"]]
                for again in (False, True):  # Discord can lose the first answer: it is confirmed, and paid once
                    receipt = await api.confirm_booster_payment(str(member.id), waits["payment_code"])
                    assert (receipt["success"], receipt["already_confirmed"], receipt["amount"]) == (True, again, share), receipt
            assert [ended["status"] for ended in await api.ended_tickets(tickets)] == ["completed"]
            _, said = await exported()
            assert "No payouts to export." in said and "already paid" in said, said

            top = {row["discord_id"]: row for row in await api.top_boosters(ADMIN, limit=50)}
            assert all(top[str(member.id)]["orders"] >= 1 and top[str(member.id)]["gold"] >= share for member in team), top
            summary = (await invoke("admin summary", "admin")).followup.send.call_args.kwargs["embed"]
            first, = await api.top_boosters(ADMIN, limit=1)
            assert f"{first['gold']:,}g" in next(field.value for field in summary.fields if field.name == "Top Boosters")

            async with asyncio.timeout(10):  # the backend sent every notice by itself
                while True:
                    sent = await deliveries() - before
                    if (sent["/webhook/new-review"], sent["/webhook/dispute-created"], sent["/webhook/payment-initiated"]) == (3, 1, 3):
                        break
                    await asyncio.sleep(0.25)
        finally:
            if (await api.get_order(number))["status"] != "completed":  # as in the other checks
                await cancel_and_give_back(number)
            for one in linked:
                async with bot.api_client.session.delete(f"/bot/characters/{one}?admin_discord_id={ADMIN}") as response:
                    assert response.status == 200, await response.text()
    print("OK The review, the dispute, the payouts, their export with the codes of the addon and the leaderboard of a team")


async def check_notices():
    """An order from its payment to its payout, changed on the two sides: Discord hears each thing once, with the body that the
    backend really sends, and the real handlers of the bot show it.

    Local Advertiser buys it, as in check_team_money: its orders are completed and stay.
    """
    import webhook_handlers

    api, buyer_id = bot.shared_api, "900000000000000003"
    admin = FakeMember(ADMIN, "Local Admin", [Config.ADMIN_ROLE_ID])
    buyer, first, second = (
        FakeMember(int(buyer_id), "Local Advertiser"), FakeMember(900000000000000002, "Local Booster"),
        FakeMember(900000000000000005, "Local Booster 2"),
    )
    ticket, alerts = FakeChannel(new_channel_id(), "order-notices"), FakeChannel(60, "alerts")
    guild = FakeGuild([ticket, alerts], [buyer, first, second, admin])

    async def show(handler, sent, route):
        """Give the bot the last notice of this kind, as the backend sent it."""
        body = [body for name, body in sent if name == route][-1]
        request = SimpleNamespace(headers={"X-Bot-Key": Config.BOT_API_KEY}, json=AsyncMock(return_value=body))
        answer = await handler(request)
        assert answer.status == 200 and b'"delivered": true' in answer.body, (route, answer.body)
        return body

    async with web_client() as web:
        (buys, page), (boss, _), (plays, _) = [await sign_in(web, profile) for profile in ("advertiser", "admin", "booster2")]

        async def call(session, method, path, params=None, **body):
            async with web.request(method, path, headers=session, params=params, json=body or None) as response:
                assert response.status == 200, (path, response.status, await response.text())
                return await response.json()

        order = await call(buys, "POST", "/orders/", service_id=SERVICE, character_name="Noticecheck",
                           character_realm="Silvermoon", faction="horde", region="eu")
        number, order_id = order["order_number"], order["id"]
        ticket.name = f"order-{number.lower()}"
        gold = {
            "order_number": number, "gold_amount": order["total_gold"], "character_received": "Localtest",
            "realm_received": "Silvermoon", "confirmed_by_discord_id": str(ADMIN),
        }
        try:
            with patch.object(Config, "GUILD_ID", 1), patch.object(bot, "get_guild", return_value=guild), \
                    patch.object(Config, "SLA_ALERT_CHANNEL_ID", 60), patch.object(bot, "fetch_user", guild.fetch_member):
                heard = [("order-created",)]
                await told_of(number, *heard)
                assert await api.update_order(number, {"discord_channel_id": str(ticket.id)})

                # The customer says that they paid: the ticket calls the admins, and their bell has it.
                await call(buys, "POST", f"/orders/{order_id}/submit-payment")
                heard.append(("admin-notice", "Payment Marked as Sent"))
                await show(webhook_handlers.handle_admin_notice, await told_of(number, *heard), "admin-notice")
                assert ticket.sent[-1].content == f"<@&{Config.ADMIN_ROLE_ID}>" and alerts.sent == [], ticket.sent[-1].content
                bell = (await call(boss, "GET", "/notifications"))["notifications"]
                assert ("Payment Marked as Sent", number) in [(entry["title"], entry.get("order_number")) for entry in bell], bell

                await call(boss, "POST", f"/admin/orders/{order_id}/confirm-payment", payment_code=order["verification_code"].lower(), left=order["total_gold"])
                heard.append(("notification", "Payment Confirmed", buyer_id))
                await show(webhook_handlers.handle_notification, await told_of(number, *heard), "notification")
                assert f"/lookup?order={number}" in str(buyer.dms[-1]["embed"].to_dict())

                # Named on the web, and changed for another one in Discord. offline_bot.py can have opened the roll meanwhile.
                people = {person["discord_id"]: person["id"] for person in await call(boss, "GET", "/admin/boosters")}
                await call(boss, "POST", f"/admin/orders/{order_id}/assign", params={"booster_id": people[str(first.id)]})
                heard += [("notification", "Booster Assigned", buyer_id), ("notification", "New Order Assigned", str(first.id)),
                          ("assignment-update",)]  # its ticket: check_one_ticket
                await told_of(number, *heard)
                assert (await api.assign_booster(number, str(second.id), "in_progress", ADMIN))["success"]
                heard += [("notification", "Booster Assigned", buyer_id), ("notification", "New Order Assigned", str(second.id)),
                          ("notification", "Order Reassigned", str(first.id)), ("assignment-update",)]
                await told_of(number, *heard)

                # A stage of the web is in the ticket, and what the booster writes in Discord in the page that is open.
                await call(plays, "PATCH", f"/orders/{order_id}/tracking", step="preparing")
                heard.append(("tracking-update",))
                await show(webhook_handlers.handle_tracking_update, await told_of(number, *heard), "tracking-update")
                assert "By Local Booster 2" in str(ticket.sent[-1].embed.to_dict())
                assert (await api.post_progress(number, str(second.id), "Second boss down", 40, None))["success"]
                heard.append(("notification", "Progress Update", buyer_id))
                await live_message(page, order_id, "progress_update")
                await told_of(number, *heard)

                await call(boss, "POST", f"/orders/{order_id}/complete")
                async with asyncio.timeout(10):  # with it come a tier or a milestone, if this account had not reached them
                    while True:
                        async with bot.api_client.session.get("http://127.0.0.1:8080/local/events") as response:
                            told = (await response.json())["told"]
                        about = [(route, body) for route, body in told if body.get("order_number") == number]
                        if [route for route, _ in about].count("order-complete") == 1 and about[-1][0] == "admin-notice":
                            break
                        await asyncio.sleep(0.25)
                # The admins of the payments read who has to be paid, in their channel and without a call: the bell opens the same page
                await show(webhook_handlers.handle_admin_notice, about, "admin-notice")
                owed, share = alerts.sent[-1], (await api.get_order(number))["booster_earnings"]
                assert owed.content is None and f"Order {number} is completed. To pay: Local Booster 2 {share:,}g." == owed.embed.description, (
                    owed.content, owed.embed.to_dict())
                due = next(entry for entry in (await call(boss, "GET", "/notifications"))["notifications"] if entry["title"] == "Payouts to Start")
                assert due["message"] == owed.embed.description and f"({Config.FRONTEND_URL}{due['url']})" in str(owed.embed.to_dict()), due

                # The payout: nothing while an admin prepares it. Once it is sent, the booster says that it is another amount.
                payout = await call(boss, "POST", "/booster-payments/initiate", booster_id=people[str(second.id)],
                                    amount=share, order_ids=[order_id])
                early = await api.confirm_booster_payment(str(second.id), payout["payment_code"])
                assert not early["success"] and "has not been sent yet" in early["error"], early
                await call(boss, "POST", f"/booster-payments/{payout['id']}/mark-sent")
                async with asyncio.timeout(10):
                    while True:
                        async with bot.api_client.session.get("http://127.0.0.1:8080/local/events") as response:
                            sent = [(route, body) for route, body in (await response.json())["told"]
                                    if body.get("payment_id") == payout["id"]]
                        if sent:
                            break
                        await asyncio.sleep(0.25)
                assert len(sent) == 1
                await show(webhook_handlers.handle_payment_initiated, sent, "payment-initiated")
                # Its ticket has a button, also of an order for one booster, and only who is paid sees what is behind it
                show_it, = ticket.sent[-1].view.children
                click = interaction()
                click.user, click.channel, click.edit_original_response = buyer, ticket, AsyncMock()
                await show_it.callback(click)
                assert click.followup.send.call_args.args[0] == "This payout is not yours.", click.followup.send.call_args
                click.user = second
                await show_it.callback(click)
                mine = click.followup.send.call_args.kwargs
                assert mine["ephemeral"] and payout["payment_code"] in str(mine["embed"].to_dict()) and f"{share:,}g" in str(mine["embed"].to_dict()), mine
                buttons = mine["view"].children
                assert [button.item.label for button in buttons] == ["Confirm Payout", "Amount Is Wrong"]
                await buttons[1].callback(click)
                form = click.response.send_modal.call_args.args[0]
                form.reason._value = "I got less"
                await form.on_submit(click)
                assert "An admin will look at it" in click.followup.send.call_args.args[0], click.followup.send.call_args
                marked = [(row["wrong_amount"], row["orders"]) for row in (await call(boss, "GET", "/booster-payments/queue"))["active_payments"]
                          if row["id"] == payout["id"]]
                assert marked == [("I got less", [{"order_number": number, "order_id": order_id, "run_number": None, "confirmed_its_gold": False}])], marked
                await buttons[0].callback(click)
                assert click.followup.send.call_args.args[0] == "Your payout is confirmed.", click.followup.send.call_args
                assert ticket.sent[-1].embed.description == f"{second.mention} has confirmed their payout."
                written = str([(line.content, line.embed.to_dict() if line.embed else "") for line in ticket.sent])
                assert payout["payment_code"] not in written and f"{share:,}" not in written, written
        finally:
            if (await api.get_order(number))["status"] != "completed":
                await cancel_and_give_back(number)
    print("OK Discord hears an order once, from its payment to its payout, and shows what the backend sends")


async def check_one_ticket():
    """An order from its payment to its end: whom to pay, one ticket that changes hands, and the booster who
    completes it from Discord. Each notice is the one that the backend sends, given to the real handler of the bot.

    Local Advertiser buys it, as in check_notices: the order is completed and stays.
    """
    import webhook_handlers

    api, cog = bot.shared_api, bot.get_cog("BoosterCog")
    buyer, first, second = (
        FakeMember(900000000000000003, "Local Advertiser"), FakeMember(900000000000000002, "Local Booster"),
        FakeMember(900000000000000005, "Local Booster 2"),
    )
    guild = FakeGuild([FakeChannel(43, "tickets"), FakeChannel(44, "payments")], [buyer, first, second])

    async def show(handler, number, route):
        """Give the bot the last notice of this kind about an order, as the backend sent it."""
        async with asyncio.timeout(10):
            while True:
                async with bot.api_client.session.get("http://127.0.0.1:8080/local/events") as response:
                    sent = [body for name, body in (await response.json())["told"] if name == route and body.get("order_number") == number]
                if len(sent) > shown[route, number]:
                    break
                await asyncio.sleep(0.25)
        shown[route, number] = len(sent)
        answer = await handler(SimpleNamespace(headers={"X-Bot-Key": Config.BOT_API_KEY}, json=AsyncMock(return_value=sent[-1])))
        assert answer.status == 200, (route, answer.status, answer.body)
        return sent[-1]

    def readers(channel):
        return {who.id for who, can in channel.overwrites.items() if can.read_messages} & {buyer.id, first.id, second.id}

    def text(message):
        return str(message.embed.to_dict())

    shown, added, number, back = Counter(), None, None, None
    async with web_client() as web:
        (buys, page), (boss, _) = [await sign_in(web, profile) for profile in ("advertiser", "admin")]

        async def call(session, method, path, params=None, **body):
            async with web.request(method, path, headers=session, params=params, json=body or None) as response:
                assert response.status == 200, (path, response.status, await response.text())
                return await response.json()

        async def order(place):
            """Bought in Discord, where the bot opens the ticket of its payment by itself."""
            price = next(one for one in await api.fetch_services() if one["id"] == SERVICE)[f"price_{place['region']}"]
            made = await api.create_order({
                "discord_id": str(buyer.id), "discord_username": buyer.name, "service_id": SERVICE, "service_name": "Mythic+ 10",
                "total_gold": price, "character_name": "Ticketcheck", "character_realm": "Silvermoon", **place,
            })
            await bot.get_cog("OrdersCog").create_payment_ticket(
                guild=guild, order_number=made["order_number"], customer=buyer, service_name="Mythic+ 10", total_gold=price,
                character_name="Ticketcheck", character_realm="Silvermoon", region=place["region"],
            )
            return await call(buys, "GET", f"/orders/lookup/{made['order_number']}")

        # A place where nobody receives the gold yet, whatever the admins of this server have in the list
        missing = [{"region": one["region"], "faction": one["faction"]}
                   for one in (await call(boss, "GET", "/admin/gold-receivers"))["missing"] if not one["waiting"]]
        place = missing[-1] if missing else {"region": "eu", "faction": "horde"}
        try:
            with patch.object(Config, "GUILD_ID", 1), patch.object(Config, "TICKET_CATEGORY_ID", 43), \
                    patch.object(Config, "WFPAYMENT_CATEGORY_ID", 44), patch.object(bot, "get_guild", return_value=guild), \
                    patch.object(bot, "fetch_user", guild.fetch_member), patch("cogs.tickets.asyncio.sleep", AsyncMock()):
                made = await order(place)
                number, order_id = made["order_number"], made["id"]
                payment = guild.created[0]["channel"]
                assert made["verification_code"] in text(payment.sent[0]), text(payment.sent[0])
                if missing:
                    assert made.get("pay_to") is None and "Wait here: an admin will tell you" in text(payment.sent[0])
                    # No time runs while nobody can be paid, so no side says a date
                    assert "Your time to pay starts then" in text(payment.sent[0]) and "Pay Before" not in text(payment.sent[0])
                    assert made.get("payment_due_at") is None and (await api.get_order(number))["payment_due_at"] is None
                    # An admin adds a character: the order that waited gets it, and says it on both sides.
                    added = await call(boss, "POST", "/admin/gold-receivers", **place, character_name="Checkbank", character_realm="Draenor")
                    await show(webhook_handlers.handle_payment_details, number, "payment-details")
                    assert payment.sent[-1].content == buyer.mention and "**Checkbank-Draenor**" in text(payment.sent[-1])
                    read = await call(buys, "GET", f"/orders/lookup/{number}")
                    assert (read["pay_to"]["character"], read["pay_to"]["realm"]) == ("Checkbank", "Draenor"), read["pay_to"]
                    due = datetime.fromisoformat(read["payment_due_at"]).replace(tzinfo=timezone.utc)
                    assert due > datetime.now(timezone.utc) + timedelta(hours=1) and "Pay Before" in text(payment.sent[-1]), due
                    bell = (await call(boss, "GET", "/notifications"))["notifications"]
                    assert "Gold Receivers Changed" in [entry["title"] for entry in bell], bell
                else:
                    assert made["pay_to"]["character"] in text(payment.sent[0])

                # The button of the ticket says that it was sent, and an open page and the ticket show it at once. Nobody confirms it
                # with the code of another order.
                sent, = payment.sent[-1 if missing else 0].view.children
                click = interaction()
                click.user = buyer
                await sent.callback(click)
                yes, = click.response.send_message.call_args.kwargs["view"].children
                await yes.callback(click)
                assert "The admins know that you sent it" in click.edit_original_response.call_args.kwargs["content"], click.edit_original_response.call_args
                await live_message(page, order_id, "order_update")
                assert (await call(buys, "GET", f"/orders/lookup/{number}"))["payment_submitted_at"]
                await show(webhook_handlers.handle_admin_notice, number, "admin-notice")
                assert payment.sent[-1].embed.title == "Payment Marked as Sent"
                confirm = f"/admin/orders/{order_id}/confirm-payment"
                async with web.post(confirm, headers=boss, json={"payment_code": "PAY-0THER0", "left": made["total_gold"]}) as response:
                    assert response.status == 400 and "is not the code of order" in (await response.json())["detail"], await response.text()
                async with web.post(confirm, headers=boss, json={"payment_code": made["verification_code"], "left": 5}) as response:
                    says = (await response.json())["detail"]  # what they looked for in the game is not what the order asks for
                    assert response.status == 409 and f"{made['total_gold']:,}g is left to pay of this order now, and not 5g" in says, says
                await call(boss, "POST", confirm, payment_code=made["verification_code"], left=made["total_gold"])
                people = {person["discord_id"]: person["id"] for person in await call(boss, "GET", "/admin/boosters")}

                # Named on the web: the ticket opens, and the one of the payment closes.
                await call(boss, "POST", f"/admin/orders/{order_id}/assign", params={"booster_id": people[str(first.id)]})
                await show(webhook_handlers.handle_assignment_update, number, "assignment-update")
                await asyncio.gather(*cog._cleanup_tasks)
                _, opened = guild.created
                ticket = opened["channel"]
                assert opened["name"] == f"order-{number.lower()}" and readers(ticket) == {buyer.id, first.id}, readers(ticket)
                assert payment.deleted and (await api.get_order(number))["discord_channel_id"] == str(ticket.id)

                # Given to somebody else on the web: it goes on at once, in the same ticket, without the first one.
                changed = await call(boss, "POST", f"/admin/orders/{order_id}/reassign", new_booster_id=people[str(second.id)], reason="Shift")
                assert (changed["status"], changed["current_step"]) == ("in_progress", "waiting"), changed
                await show(webhook_handlers.handle_assignment_update, number, "assignment-update")
                assert readers(ticket) == {buyer.id, second.id} and len(guild.created) == 2, readers(ticket)
                assert second.mention in ticket.sent[-1].content
                assert (await api.get_order(number))["former_boosters"] == [str(first.id)]

                # A notice that never arrives: the check of the orders finds it, and does not touch what is right.
                given = await api.assign_booster(number, str(first.id), "in_progress", ADMIN)
                assert given["success"], given
                await cog.follow_tickets(await api.list_orders(status="in_progress", limit=200))
                assert readers(ticket) == {buyer.id, first.id} and len(guild.created) == 2, readers(ticket)
                said = len(ticket.sent)
                await cog.follow_tickets(await api.list_orders(status="in_progress", limit=200))
                assert len(ticket.sent) == said

                # Only who is in the order exports it, and whoever does it completes it from Discord, at its last stage.
                exports = bot.get_cog("OrderExportCog")
                assert (await exports._fetch_order(number, first))["character_name"] == "Ticketcheck"
                assert await exports._fetch_order(number, second) is None
                early = await invoke("booster complete", "booster", number)
                assert "Waiting for Completion" in early.followup.send.call_args.args[0], early.followup.send.call_args
                for stage in ("preparing", "in_progress", "final_stage", "wrapping_up", "waiting_completion"):
                    await invoke("booster track", "booster", number, SimpleNamespace(value=stage))
                done = await invoke("booster complete", "booster", number)
                assert "is completed" in done.followup.send.call_args.args[0], done.followup.send.call_args
                await live_message(page, order_id, "order_update")
                assert (await api.get_order(number))["status"] == "completed"

                # Confirmed by mistake, and sent back to be paid: the ticket where it is paid says it, or another one opens. With
                # its booster, nobody offers it meanwhile.
                back = await order(place)
                payment = guild.created[-1]["channel"]
                await call(boss, "POST", f"/admin/orders/{back['id']}/assign", params={"booster_id": people[str(second.id)]})
                for is_open in (True, False):
                    said = len(payment.sent)
                    await call(boss, "PATCH", f"/orders/{back['id']}", status="confirmed")
                    await call(boss, "POST", f"/admin/orders/{back['id']}/override-status", status="pending", reason="By mistake")
                    await show(webhook_handlers.handle_order_created, back["order_number"], "order-created")
                    now = guild.created[-1]["channel"]
                    assert (now is payment) is is_open and "waits for its payment again" in text(now.sent[said if is_open else 0])
                    assert "How to Pay" in text(now.sent[-1 if is_open else 0]), text(now.sent[-1])
                    assert (await api.get_order(back["order_number"]))["discord_channel_id"] == str(now.id)
                    payment.deleted = True
        finally:
            if back:
                await cancel(back["order_number"])
            if added:
                await call(boss, "DELETE", f"/admin/gold-receivers/{added['id']}")
            if number and (await api.get_order(number))["status"] != "completed":
                await cancel_and_give_back(number)
    print("OK Whom to pay on both sides, one ticket that changes hands with the booster, and its booster completes it in Discord")


# A picture of one point
PICTURE = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108020000009077"
    "53de0000000c49444154789c63f8cfc0000003010100c9fe92ef0000000049454e44ae426082"
)
# As a phone sends it: with where it was. The API takes that out, and it is the same picture
FROM_A_PHONE = PICTURE[:33] + bytes.fromhex("0000000d74455874506c61636500417420686f6d654297ce4c") + PICTURE[33:]


async def check_late_gold():
    """The gold of an order that was cancelled, from Discord to the web and back: it is written down, given back and confirmed.

    Local Advertiser buys it in Discord, as in check_one_ticket. The order ends cancelled, with nothing in it.
    """
    api, buyer_id = bot.shared_api, "900000000000000003"
    price = await price_now()
    made = await api.create_order({
        "discord_id": buyer_id, "discord_username": "Local Advertiser", "service_id": SERVICE, "service_name": "Mythic+ 10",
        "total_gold": price, "character_name": "Lategold", "character_realm": "Silvermoon", "region": "eu", "faction": "horde",
    })
    number = made["order_number"]
    await cancel(number)
    async with web_client() as web:
        (buys, _), (boss, _) = [await sign_in(web, profile) for profile in ("advertiser", "admin")]

        async def call(session, method, path, **body):
            async with web.request(method, path, headers=session, json=body or None) as response:
                assert response.status == 200, (path, response.status, await response.text())
                return await response.json()

        # The admin reads whose it is before anything is saved, and it came without a code.
        event = await invoke("admin confirm", "admin", number, 5000, "Localtest", "Silvermoon")
        window = event.followup.send.call_args.kwargs
        read = {field.name: field.value for field in window["embed"].fields}
        assert read["Character"] == "Lategold-Silvermoon" and read["Payment Code"] == f"`{(await api.get_gold(number, ADMIN))['code']}`", read
        assert (await api.get_order(number))["gold_paid"] == 0
        await next(button for button in window["view"].children if button.label == "It Came Without a Code").callback(event)
        assert event.followup.send.call_args.kwargs["embed"].title == "Gold Written Down", event.followup.send.call_args
        order = await api.get_order(number)
        assert (order["status"], order["gold_paid"], order["refund"]["status"]) == ("cancelled", 5000, "pending"), order
        await told_of(number, ("notification", "Your Gold Will Be Returned", buyer_id))
        listed = (await invoke("admin payments", "admin", number)).followup.send.call_args.kwargs["embed"]
        assert "Without a code" in listed.fields[0].value, listed.to_dict()

        # The admin gives it back in Discord, and the customer confirms it on the page of the order.
        event = await invoke("admin refund", "admin", number)
        await event.followup.send.call_args.kwargs["view"].children[0].callback(event)
        said = event.followup.send.call_args.args[0]
        code = next(word.strip("`.") for word in said.split() if "REF-" in word)
        page = await call(buys, "GET", f"/orders/lookup/{number}")
        assert page["refund"]["status"] == "awaiting_confirmation" and code not in str(page), page["refund"]
        assert (await call(buys, "POST", f"/orders/{page['id']}/refund/confirm", code=code))["status"] == "refunded"
        again = await invoke("admin refund", "admin", number)
        assert "has confirmed already" in again.followup.send.call_args.args[0], again.followup.send.call_args
        order = await call(boss, "GET", f"/orders/{page['id']}")
        assert (order["status"], order["gold_paid"]) == ("cancelled", 0), order
    print("OK Gold that arrives for a cancelled order is written down in Discord, given back there and confirmed on the web")


async def refer_a_customer():
    """Local Customer earns a part of what Local Advertiser buys from now on: the gold of check_balance. Before anything else: the code of an
    affiliate is for before the first order, and whoever came with it keeps it, also when this runs again."""
    async with web_client() as web:
        owner, buyer = [(await sign_in(web, profile))[0] for profile in ("customer", "advertiser")]
        async with web.get("/marketing/affiliate/me", headers=owner) as response:
            enrolled = (await response.json())["enrolled"]
        if not enrolled:
            async with web.post("/marketing/affiliate/enroll", headers=owner, json={}) as response:
                assert response.status == 200, await response.text()
        async with web.get("/marketing/affiliate/me", headers=owner) as response:
            code = (await response.json())["affiliate"]["active_code"]
        async with web.post("/orders/", headers=buyer, json={
            "service_id": SERVICE, "character_name": "Referred", "character_realm": "Silvermoon", "faction": "horde",
            "region": "eu", "referral_code": code,
        }) as response:
            assert response.status == 200, await response.text()
            order_id = (await response.json())["id"]
        async with web.post(f"/orders/{order_id}/cancel", headers=buyer) as response:
            assert response.status == 200, await response.text()


async def check_balance():
    """The same balance on both sides: /order uses it with the figures that the customer confirms, a page of the web
    that is open hears it, cancelling on either side gives it back, and what the web spends Discord does not offer."""
    api = bot.shared_api
    async with web_client() as web:
        (buyer, page), (boss, _) = [await sign_in(web, profile) for profile in ("customer", "admin")]

        async def call(session, method, path, **body):
            async with web.request(method, path, headers=session, json=body or None) as response:
                assert response.status == 200, (path, response.status, await response.text())
                return await response.json()

        async def balance(changed=True):
            """What the web shows, as soon as the open page hears that it changed."""
            if changed:
                await live_message(page, None, "balance_update")
            shown = (await call(buyer, "GET", "/marketing/affiliate/balance"))["balance"]
            assert (await call(buyer, "GET", "/marketing/affiliate/me"))["affiliate"]["available_balance"] == shown
            return shown

        gold = await balance(changed=False)
        assert gold > 0, "The commission of check_team_money did not arrive"
        # All of it covers the price of Europe, and not the one of America. A service that was sold is not deleted, so
        # the one of an earlier check comes back.
        prices = {"price_eu": gold, "price_us": 3 * gold, "is_active": True}
        sold = [one for one in await call(boss, "GET", "/services/all") if one["name"] == "Balance check"]
        service = await call(boss, "PUT", f"/services/{sold[0]['id']}", **prices) if sold else await call(
            boss, "POST", "/services", name="Balance check", category="MYTHIC_PLUS", description="For the bot check",
            game_id=(await api.fetch_games())[0]["id"], **prices,
        )

        async def mine():
            return await api.list_orders(customer_discord_id=str(interaction().user.id))

        async def order_form(region):
            """/order until the message to confirm."""
            event = await invoke("order")
            menu = event.followup.send.call_args.kwargs["view"]
            event.data = {"values": [service["id"]]}
            await menu.children[0].callback(event)
            modal, event = event.response.send_modal.call_args.args[0], interaction()
            fill(modal, character="Balancecheck", realm="Silvermoon", place=f"{region.lower()}:horde")
            await modal.on_submit(event)
            reply = event.followup.send.call_args.kwargs
            assert reply["ephemeral"] and reply["embed"].title == "Review Your Order", reply
            return reply["view"]

        async def confirm(view, label):
            before = {order["order_number"] for order in await mine()}
            with patch.object(view.cog, "create_payment_ticket", AsyncMock(return_value=None)) as ticket:
                shown = (await press(view, label))["embed"]
            order, = [order for order in await mine() if order["order_number"] not in before]
            assert order["order_number"] in shown.description
            return await api.get_order(order["order_number"]), str(shown.to_dict()), ticket

        try:
            # Part of the price: nothing is taken until they confirm, and the ticket asks for the rest.
            view = await order_form("US")
            shown = str((await press(view, "Use My Affiliate"))["embed"].to_dict())
            left = view.quote["to_pay"]
            assert f"-{gold:,}g" in shown and f"{left:,}g" in shown and "'You Pay'" in shown and 0 < left <= 2 * gold, shown  # as on the web
            assert await balance(changed=False) == gold
            order, shown, ticket = await confirm(view, f"Order for {left:,}g")
            assert (order["status"], order["total_gold"], order["affiliate_balance_used"]) == ("pending", left, gold), order
            assert ticket.call_args.kwargs["total_gold"] == left and f"{left:,}g" in shown
            assert await balance() == 0
            # Cancelled on the web, which gives it back to both sides.
            await call(buyer, "POST", f"/orders/{order['id']}/cancel")
            assert await balance() == gold

            # All of the price: confirmed on its own, and nobody has to pay.
            view = await order_form("EU")
            await press(view, "Use My Affiliate")
            used = view.quote["affiliate_balance_used"]
            order, shown, ticket = await confirm(view, "Order With Your Balance")
            assert order["paid_with_balance"] and order["status"] in ("confirmed", "rolling"), order
            assert "Paid with balance" in shown and not ticket.called
            assert await balance() == gold - used
            await cancel(order["order_number"])
            assert await balance() == gold

            # Spent on the web while the message of Discord is open: it is refused, with what there is now.
            view = await order_form("US")
            await press(view, "Use My Affiliate")
            order = await call(buyer, "POST", "/orders/", service_id=service["id"], character_name="Balancecheck",
                               character_realm="Silvermoon", faction="horde", region="us", use_affiliate_balance=True)
            assert await balance() == 0
            refused = await press(view, "Order for")
            assert "Nothing was ordered" in refused["content"], refused["content"]
            assert not [button.label for button in view.children if "Affiliate" in button.label]
            await cancel(order["order_number"])
            assert await balance() == gold
        finally:
            # Asked again, because a step can fail right after its order exists: that order keeps the gold of the
            # customer.
            for order in await mine():
                if order["service_name"] == service["name"] and order["status"] != "cancelled":
                    await cancel(order["order_number"])
            await call(boss, "PUT", f"/services/{service['id']}", is_active=False)
        why = (await call(boss, "GET", f"/services/{service['id']}/delete-check"))["refusal"]
        async with web.delete(f"/services/{service['id']}", headers=boss) as response:
            assert (response.status, (await response.json())["detail"]) == (409, why), await response.text()
    print("OK /order with balance: part of the price, all of it, refused when the web spent it, and given back")


async def check_shared_rules():
    """What both sides refuse or tell: an order asked twice, why one was cancelled, and a suspended account."""
    api, customer = bot.shared_api, str(interaction().user.id)
    async with web_client() as web:
        (buyer, _), (boss, _) = [await sign_in(web, profile) for profile in ("customer", "admin")]

        async def call(session, method, path, **sent):
            async with web.request(method, path, headers=session, **sent) as response:
                assert response.status == 200, (path, response.status, await response.text())
                return await response.json()

        # The answer was lost and the page asks again: one order, and one ticket for its payment.
        before = await deliveries()
        asked = {"service_id": SERVICE, "character_name": "Asktwice", "character_realm": "Silvermoon", "faction": "horde",
                 "region": "eu", "order_id": str(uuid.uuid4())}
        order, again = [await call(buyer, "POST", "/orders/", json=asked) for _ in range(2)]
        assert order == again and order["id"] == asked["order_id"], again
        async with asyncio.timeout(10):
            while not (await deliveries() - before)["/webhook/order-created"]:
                await asyncio.sleep(0.25)
        assert (await deliveries() - before)["/webhook/order-created"] == 1

        # The customer reads why, and not who wrote it.
        why = "The raid is closed this week"
        await call(boss, "POST", f"/admin/orders/{order['id']}/override-status", json={"status": "cancelled", "reason": why})
        told, written = [(await call(session, "GET", f"/orders/{order['id']}/history"))[-1] for session in (buyer, boss)]
        assert told["reason"] == written["reason"] == why and written["actor_display_name"], written
        assert "actor_display_name" not in told and "actor_id" not in told, told

        # /admin cancel says why too, and who did it. What the customer asked for is still in the order.
        request = {
            "discord_id": customer, "discord_username": "Local Customer", "service_name": "[CUSTOM] A raid",
            "total_gold": 0, "character_name": "Sharedrules", "character_realm": "Silvermoon", "region": "eu", "faction": "horde",
        }
        # Its answer is lost here too, and the customer orders the same again: it is the order that was made.
        with patch.object(api, "_answer_or_reason", AsyncMock(return_value=None)):
            assert await api.create_order(request) is None
        other = await api.create_order(request)
        waiting = [one for one in await api.list_orders(status="pending", customer_discord_id=customer) if one["character_name"] == "Sharedrules"]
        assert [one["id"] for one in waiting] == [other["id"]], waiting
        await invoke("admin cancel", "admin", other["order_number"], why)
        told, written = [(await call(session, "GET", f"/orders/{other['id']}/history"))[-1] for session in (buyer, boss)]
        assert (told["to_value"], told["reason"], written["actor_display_name"]) == ("cancelled", why, "Local Admin"), written
        assert "A raid" in (await api.get_order(other["order_number"]))["notes"]
        listed = await api.list_orders(status="cancelled")
        assert next(one for one in listed if one["id"] == other["id"])["cancel_reason"] == why

        me = (await call(buyer, "GET", "/auth/me"))["id"]
        await call(boss, "POST", f"/admin/users/{me}/ban", params={"ban": "true", "reason": "Bot check"})
        try:
            refused = await api.create_order(request)
        finally:
            await call(boss, "POST", f"/admin/users/{me}/ban", params={"ban": "false"})
        assert refused == {"error": "Your account has been suspended"}, refused
    print("OK An order asked twice is one, on the web and in Discord, the customer reads why it was cancelled, and a suspended account orders nothing")


def picture_form(**fields):
    form = aiohttp.FormData(fields)
    form.add_field("file", FROM_A_PHONE, filename="boss.png", content_type="image/png")
    return form


async def opens(link):
    """What an <img> gets: it sends no session."""
    async with aiohttp.ClientSession(Config.API_URL) as nobody, nobody.get(link) as response:
        return response.status, await response.read()


async def check_screenshots():
    """A picture uploaded on the web is in the ticket, one of /booster progress is on the web, and both go together.

    At the end the order is cancelled without the id of its ticket: the bot finds it by its name and closes it.
    """
    from webhook_handlers import handle_screenshots_changed

    api, pictures, cog = bot.shared_api, bot.get_cog("ScreenshotsCog"), bot.get_cog("BoosterCog")
    customer, booster = FakeMember(900000000000000001, "Local Customer"), FakeMember(900000000000000002, "Local Booster")
    guild, before = FakeGuild([], [customer, booster]), await deliveries()
    guild.roles = {}

    async with web_client() as web:
        (buyer, buyer_page), (boosts, _), (stranger, _) = [
            await sign_in(web, profile) for profile in ("customer", "booster", "booster2")
        ]
        order = await api.create_order({
            "discord_id": str(customer.id), "discord_username": customer.name,
            "service_id": SERVICE, "service_name": "Mythic+ 10", "total_gold": await price_now(),
            "character_name": "Picturecheck", "character_realm": "Silvermoon", "region": "eu", "faction": "horde",
        })
        number, order_id = order["order_number"], order["id"]
        path = f"/orders/{order_id}/screenshots"
        gold = {
            "order_number": number, "gold_amount": order["total_gold"], "character_received": "Localtest",
            "realm_received": "Silvermoon", "confirmed_by_discord_id": "900000000000000004",
        }
        ticket = guild.add_channel(FakeChannel(new_channel_id(), f"order-{number.lower()}"))
        await ticket.set_permissions(customer, read_messages=True)

        async def listed(session, status=200):
            async with web.get(path, headers=session) as response:
                assert response.status == status, await response.text()
                return await response.json()

        async def told():
            """Give Discord the notice of the backend, and wait for what it does."""
            request = SimpleNamespace(headers={"X-Bot-Key": Config.BOT_API_KEY})
            assert (await handle_screenshots_changed(request)).status == 200
            await asyncio.gather(*pictures.pending)

        def shown(message):
            file = message.sent_with["file"]
            file.fp.seek(0)
            return message.embed.description, message.content, file.fp.read()

        try:
            assert (await api.create_transaction({**gold, "type": "payment", "without_code": True, "arrived_before": 0}))["order_status"] == "confirmed"
            assert "error" not in await api.assign_booster(number, str(booster.id), "in_progress", ADMIN)

            with patch.object(bot, "get_guild", return_value=guild), patch.object(type(bot), "user", guild.me), \
                    patch.object(bot, "fetch_user", guild.fetch_member), \
                    patch.object(bot, "get_partial_messageable", FakeBot(api, guild).get_partial_messageable):
                # Whoever uses this demo can have uploaded others, that no Discord has shown. Those are not about this.
                await told()
                customer.dms.clear()

                # Uploaded on the web: the customer hears it there, and it is in the ticket once.
                async with web.post(path, headers=boosts, data=picture_form(caption="First boss")) as response:
                    assert response.status == 200, await response.text()
                    first = await response.json()
                await live_message(buyer_page, order_id, "screenshots_update")
                (seen,) = await listed(buyer)
                assert (seen["caption"], seen["booster_name"]) == ("First boss", booster.name), seen
                assert await opens(seen["image_url"]) == (200, PICTURE)
                assert (await opens(seen["image_url"].partition("?")[0]))[0] == 403
                await listed(stranger, status=403)
                await told()
                await told()
                (message,) = ticket.sent
                assert shown(message) == ("First boss", customer.mention, PICTURE)
                assert not customer.dms

                # With /booster progress: it is on the web, and in the ticket like the other one.
                event = interaction()
                event.guild, event.user = guild, booster
                await cog.post_progress.callback(cog, event, number, "Second boss", 50, SimpleNamespace(
                    filename="second.png", size=len(FROM_A_PHONE), read=AsyncMock(return_value=FROM_A_PHONE),
                ))
                assert event.followup.send.call_args.args[0] == f"Your progress update of order **{number}** is posted."
                await live_message(buyer_page, order_id, "screenshots_update")
                assert [one["caption"] for one in await listed(buyer)] == ["First boss", "Second boss"]
                await told()
                assert [shown(one)[0] for one in ticket.sent if "file" in one.sent_with] == ["First boss", "Second boss"]
                event.followup.send.reset_mock()
                await cog.post_progress.callback(cog, event, number, "A text", 60, SimpleNamespace(
                    filename="text.png", size=4, read=AsyncMock(return_value=b"text"),
                ))
                assert event.followup.send.call_args.args[0] == "Invalid image format"

                # Deleted on the web: its message goes too.
                async with web.delete(f"{path}/{first['id']}", headers=boosts) as response:
                    assert response.status == 200, await response.text()
                await live_message(buyer_page, order_id, "screenshots_update")
                await told()
                (second,) = await listed(buyer)
                assert message.deleted and second["caption"] == "Second boss"
                waiting = await api.screenshots_for_discord()
                assert not {first["id"], second["id"]} & {one["id"] for one in waiting["new"] + waiting["deleted"]}, waiting

                # In progress, its ticket is nobody's to close. Cancelled, it is closed though the order has no ticket.
                with patch("cogs.tickets.asyncio.sleep", AsyncMock()):
                    await cog.check_stale_payout_tickets_task.coro(cog)
                    assert not ticket.deleted
                    await cancel_and_give_back(number)
                    await cog.check_stale_payout_tickets_task.coro(cog)
                assert ticket.deleted and ticket.sent[-1].embed.title == "❌ Order Cancelled"

            async with asyncio.timeout(10):  # the backend sent every notice by itself
                while True:
                    sent = await deliveries() - before
                    if (sent["/webhook/screenshot-uploaded"], sent["/webhook/screenshot-deleted"]) == (2, 1):
                        break
                    await asyncio.sleep(0.25)
        finally:
            now = await api.get_order(number)
            if now["status"] != "cancelled":  # as in the other checks
                await cancel_and_give_back(number)
    print("OK Pictures from the web to the ticket and from /booster progress to the web, deleted on both sides")
    print("OK The ticket of a cancelled order, found by its name")


async def check_solo_discord():
    """One solo roll shared by Discord and the web, against the real API and its real deadline.

    Local Booster rolls in Discord and Local Booster 2 on the web, with a web session of their own.
    The notices of the backend end in offline_bot.py: here each round is read from the API and given
    to the same webhook handler that would receive it.
    """
    from webhook_handlers import handle_assignment_update, handle_roll_state

    api = bot.shared_api
    customer = FakeMember(900000000000000001, "Local Customer")
    booster = FakeMember(900000000000000002, "Local Booster", [Config.BOOSTER_ROLE_ID])
    rival = FakeMember(900000000000000005, "Local Booster 2", [Config.BOOSTER_ROLE_ID])
    channel = FakeChannel(42, "orders")
    guild = FakeGuild([channel, FakeChannel(43, "tickets")], [customer, booster, rival])
    before = await deliveries()

    async def notify(handler, payload):
        request = SimpleNamespace(headers={"X-Bot-Key": Config.BOT_API_KEY}, json=AsyncMock(return_value=payload))
        assert (await handler(request)).status == 200

    async def show_round():
        """Give Discord the round as the API has it now, without the two keys that no notice brings."""
        state = await api.get_order_rolls(number)
        notice = {key: value for key, value in state.items() if key != "roll_count"}
        notice["rolls"] = [{key: value for key, value in roll.items() if key != "rolled_at"} for roll in state["rolls"]]
        await notify(handle_roll_state, notice)
        return state, str(channel.sent[0].embed.to_dict())

    async def web_rolls():
        """Who rolled what and with which role, as the page of the web lists it."""
        async with web.get(f"/orders/{order_id}/rolls", headers=session) as response:
            response.raise_for_status()
            return {roll["booster_username"]: (roll["role"], roll["roll_value"]) for roll in await response.json()}

    async def who_does_it():
        """What its customer reads: the page of the order, and /my-status."""
        async with web.get(f"/orders/lookup/{number}", headers=buyer) as response:
            page = (await response.json())["booster_names"]
        shown = bot.get_cog("OrdersCog").create_order_embed(await api.get_order(number))
        return page, next(field.value for field in shown.fields if field.name == "Booster")

    async def in_their_list(who):
        """What /booster my-orders says of the order to whoever boosts it."""
        shown = (await invoke("booster my-orders", "booster", user_id=who.id)).followup.send.call_args.kwargs["embed"]
        return next(field.value for field in shown.fields if number in field.name).splitlines()[-1]

    async with web_client() as web:
        session, page = await sign_in(web, "booster2")
        buyer, _ = await sign_in(web, "customer")

        price = await price_now()
        order = await api.create_order({
            "discord_id": str(customer.id), "discord_username": customer.name,
            "service_id": SERVICE, "service_name": "Mythic+ 10", "total_gold": price,
            "character_name": "Rollcheck", "character_realm": "Silvermoon", "region": "eu", "faction": "horde", "notes": "After 20:00, please",
        })
        number, order_id = order["order_number"], order["id"]
        gold = {
            "order_number": number, "gold_amount": price, "character_received": "Localtest",
            "realm_received": "Silvermoon", "confirmed_by_discord_id": "900000000000000004",
        }
        try:
            assert (await api.create_transaction({**gold, "type": "payment", "without_code": True, "arrived_before": 0}))["order_status"] == "confirmed"
            # offline_bot.py opens the round of a paid order, as the real bot does. The page hears which lists it has to read again.
            assert (await live_message(page, order_id, "rolling_update"))["lists"] == ["queue", "rolls"]

            with patch.object(Config, "ORDER_CHANNEL_ID", 42), patch.object(Config, "TICKET_CATEGORY_ID", 43), \
                    patch.object(bot, "get_guild", return_value=guild), patch.object(type(bot), "user", guild.me):
                opened, painted = await show_round()
                offer = channel.sent[0]
                assert "Order Available: " + number in painted and "Current Rolls" not in painted
                assert "EU Horde" in painted, painted

                # Discord rolls with one click: the open page of the web hears it, and its API has the same roll and role.
                click = interaction()
                click.user, click.channel = booster, channel
                assert [button.label for button in offer.view.children] == ["Tank", "Healer", "Melee DPS", "Ranged DPS"]
                await offer.view.children[2].callback(click)
                # The first roll changes when it ends, so the page reads the list again. Of the next ones it only hears how many there are.
                first = await live_message(page, order_id, "rolling_update")
                assert (first["rolls"], first["lists"]) == (1, ["rolls"]), first
                rolls = await web_rolls()
                assert rolls.keys() == {booster.name}
                role, value = rolls[booster.name]
                assert role == "mdps", rolls
                reply = click.followup.send.call_args
                assert reply.kwargs["ephemeral"] and reply.args[0] == f"You rolled {value} as Melee DPS."
                state, painted = await show_round()
                assert "Current Rolls" in painted and f"{booster.name} (Melee DPS): **{value}**" in painted, painted
                # The first roll starts the countdown. Without it the round would wait for an hour.
                deadline = state["roll_ends_at"]
                assert deadline != opened["roll_ends_at"], "The first roll did not set the deadline"
                assert f"It closes {countdown(deadline)}" in painted, painted

                # The web rolls: both sides show the two rolls, and the deadline stays.
                async with web.post(f"/orders/{order_id}/roll", headers=session, json={"role": "healer"}) as response:
                    response.raise_for_status()
                    rolls[rival.name] = ("healer", (await response.json())["roll_value"])
                second = await live_message(page, order_id, "rolling_update")
                assert (second["rolls"], "lists" in second) == (2, False), second
                assert await web_rolls() == rolls
                state, painted = await show_round()
                for name, (role, value) in rolls.items():
                    assert f"{name} ({ROLE_LABELS[role]}): **{value}**" in painted, painted
                assert not state["closed"] and state["roll_ends_at"] == deadline

                # Nobody ends the round. The backend does, and not before its deadline.
                closed = await live_message(page, order_id, "order_update", "confirmed", seconds_left(deadline) + 8)
                assert seconds_left(deadline) == 0, "The round closed before its deadline"
                state, painted = await show_round()
                best = max(value for _, value in rolls.values())
                assert state["closed"] and state["winner"]["roll_value"] == best
                winner, loser = (booster, rival) if state["winner"]["discord_id"] == str(booster.id) else (rival, booster)
                role = ROLE_LABELS[rolls[winner.name][0]]
                # The open page is the one of `rival`: the order is theirs from now on only if they won it.
                assert (closed["lists"], "yours" in closed) == (["queue", "rolls"], winner is rival), closed
                assert f"(🎲 {best}, {role})" in painted, painted
                assert offer.embed.title == won_title(number) and all(button.disabled for button in offer.view.children)
                assert f"**{winner.name}** won the roll with **{best}**, and has to accept the order." in painted
                (question,) = winner.dm_channel
                assert [button.label for button in question.view.children] == ["Accept", "Decline"]
                asked = {field.name: field.value for field in question.embed.fields}  # what they have to know before they accept
                assert (asked["Region"], asked["Notes"]) == ("EU Horde", "After 20:00, please"), asked
                assert f"{Config.FRONTEND_URL}/booster/orders" in str(question.embed.to_dict())
                assert not loser.dm_channel
                saved = await api.get_order(number)
                assert saved["status"] == "confirmed" and saved["pending_acceptance"]
                assert not guild.created, "The ticket opened before the winner answered"
                assert await who_does_it() == ([], "Not assigned yet")  # they can still say no
                assert await in_their_list(winner) == "Status: Waiting for your answer"

                # The winner accepts in Discord: the order starts, the web hears it and one ticket opens.
                click = interaction()
                click.user, click.message = winner, question
                await question.view.children[0].callback(click)
                assert not question.view and "You accepted order" in question.content
                started = await live_message(page, order_id, "order_update", "in_progress")
                assert (started["lists"], "yours" in started) == (["owed"], winner is rival), started
                saved = await api.get_order(number)
                assert saved["status"] == "in_progress" and saved["booster_discord_id"] == str(winner.id)
                assert await who_does_it() == ([winner.name], winner.name)
                assert await in_their_list(winner) == "Status: In Progress"
                for _ in range(2):  # The backend repeats this notice when an attempt fails
                    await notify(handle_assignment_update, {
                        "order_number": number, "action": "accepted", "booster_discord_id": str(winner.id),
                    })
                (ticket,) = guild.created
                assert ticket["name"] == f"order-{number.lower()}"
                assert {customer, winner} <= ticket["overwrites"].keys() and loser not in ticket["overwrites"]
                assert f"{winner.mention} ({role})" in str(ticket["channel"].sent[0].embed.to_dict())
                saved = await api.get_order(number)
                assert saved["discord_channel_id"] == str(ticket["channel"].id)
                assert "Order Assigned: " + number in offer.embed.title
                # The bot deletes the ticket of a payment, and the one of the order when everybody is paid. The order
                # forgets the one that was deleted, and only that one.
                forget_ticket = bot.get_cog("BoosterCog")._forget_ticket
                await forget_ticket(number, 1)
                assert (await api.get_order(number))["discord_channel_id"] == str(ticket["channel"].id)
                await forget_ticket(number, ticket["channel"].id)
                assert (await api.get_order(number))["discord_channel_id"] is None

            # The backend sent all of it by itself: the round after each roll and when it closed, and the answer.
            async with asyncio.timeout(10):
                while True:
                    sent = await deliveries() - before
                    if sent["/webhook/roll-state"] >= 3 and sent["/webhook/assignment-update"] >= 1:
                        break
                    await asyncio.sleep(0.25)
        finally:
            await cancel_and_give_back(number)
    print("OK Solo roll from Discord and the web, closed by the backend, accepted in Discord, one ticket")


async def check_advertiser_application():
    """The form for both, from /apply-advertiser and from the web, reaches the channels of the staff, who answer each one there. One whose
    notice was lost, because Discord was out, reaches it when it is back. Nothing of it is left after."""
    from webhook_handlers import handle_new_advertiser_application

    channel, admin = FakeChannel(44, "applications"), FakeMember(900000000000000004, "Local Admin", [Config.ADMIN_ROLE_ID])
    of_boosters = FakeChannel(45, "booster-applications")
    # In Discord, somebody without a profile: whoever uses the demo can have applied with one of those
    who = SimpleNamespace(id=900000000000000090, name="Local Applicant")
    # On the web it is of the account that is signed in, whoever the page says: the first of these that has not applied by itself
    profiles = (
        ("booster3", 900000000000000006, "Local Booster 3"), ("booster4", 900000000000000007, "Local Booster 4"),
        ("booster2", 900000000000000005, "Local Booster 2"), ("customer", 900000000000000001, "Local Customer"),
    )
    guild = FakeGuild([channel, of_boosters], [admin])
    why = "I know a lot of people who'd buy & don't want to wait"  # the API keeps it with the codes of HTML
    asked = {
        "character_name": "Localcheck", "character_realm": "Silvermoon", "region": "EU", "experience_description": "Ten years of keys and raids", "hours_per_week": 10,
        "booster": {"specialties": ["raid"], "raiderio_url": "raider.io/characters/eu/silvermoon/Localcheck", "warcraftlogs_url": None},
        "advertiser": {"languages": ["English", "Spanish"], "previous_communities": None, "why_join": why},
    }

    @contextmanager
    def in_the_server():
        with patch.object(Config, "ADVERTISER_APPLICATIONS_CHANNEL_ID", channel.id), patch.object(Config, "BOOSTER_APPLICATIONS_CHANNEL_ID", of_boosters.id), \
                patch.object(bot, "get_guild", return_value=guild):
            yield

    def applicant():
        event = interaction()
        event.user.id, event.user.name, event.guild, event.client = who.id, who.name, guild, bot
        return event

    async with web_client() as web:
        session, _ = await sign_in(web, "admin")

        async def everybody(kind="advertiser"):
            async with web.get(f"/admin/{kind}-applications", params={"page_size": 100}, headers=session) as response:
                response.raise_for_status()
                return await response.json()

        async def applications():
            return [one for one in await everybody() if one["discord_id"] == str(who.id)]

        async def delete_them():
            """The ones of this check, which are of its character. One that somebody made in the demo stays."""
            ours = {str(who.id), *(str(discord_id) for _, discord_id, _ in profiles)}
            for kind in ("booster", "advertiser"):
                for one in await everybody(kind):
                    if one["character_name"] == "Localcheck" and one["discord_id"] in ours:
                        async with web.delete(f"/admin/{kind}-applications/{one['id']}", headers=session) as response:
                            response.raise_for_status()

        async def how_they_are():
            """The same for the page and for the command."""
            said = await bot.applications_api.applications_of(who.id)
            return {kind: one["state"] for kind, one in said.items()}

        async def with_its_booster():
            """The other one of the form: the panel knows it, and it is for its own channel. It waits, whatever is answered to this one."""
            (one,), (other,) = await applications(), [each for each in await everybody("booster") if each["discord_id"] == str(who.id)]
            assert (one["other"], other["other"]) == ({"id": other["id"], "status": "pending"}, {"id": one["id"], "status": "pending"}), (one, other)
            assert (other["experience_description"], other["hours_per_week"], other["region"]) == (one["experience_description"], one["hours_per_week"], "EU"), other
            assert other["raiderio_url"] == "https://raider.io/characters/eu/silvermoon/Localcheck", other
            return other

        async def reject():
            """It is in the channel, the API knows in which message, its button answers it and the applicant hears it."""
            assert len(channel.sent) == 1, "The application did not reach its channel"
            message = channel.sent.pop()
            assert why in message.embed.description, message.embed.description
            (saved,) = await applications()
            assert (saved["status"], saved["discord_message_id"]) == ("pending", str(message.id)), saved
            click = interaction()
            click.user, click.guild, click.message, click.client = admin, guild, message, bot
            await message.view.children[1].callback(click)
            form, told = click.response.send_modal.call_args.args[0], FakeMember(who.id, who.name)
            form.admin_notes._value = "Come back with more customers"
            await form.on_submit(click)
            asks = click.response.send_message.call_args  # once, before anybody hears it
            assert asks.args[0].startswith("**Reject Application?**") and asks.kwargs["ephemeral"], asks
            assert [one["status"] for one in await applications()] == ["pending"] and not message.deleted
            click = interaction()
            click.user, click.guild, click.client = admin, guild, bot
            with patch.object(bot, "fetch_user", AsyncMock(return_value=told)) as found:
                await asks.kwargs["view"].yes.callback(click)
            found.assert_awaited_once_with(told.id)
            assert "Come back with more customers" in str(told.dms[0]["embed"].to_dict())
            assert "**rejected**" in click.followup.send.call_args.args[0] and message.deleted
            assert [one["status"] for one in await applications()] == ["rejected"]
            await delete_them()

        await delete_them()  # a check that was stopped left it waiting, and nobody can apply twice
        try:
            command, event = bot.tree.get_command("apply-advertiser"), applicant()
            await command.callback(command.binding, event)
            page = event.followup.send.call_args.kwargs["view"]

            async def press(label):
                button, = [one for one in page.children if one.label == label]
                assert not button.disabled, label
                pressed = applicant()
                with in_the_server():
                    await button.callback(pressed)
                return pressed
            await press("Both")
            for part, written in (
                ("About You", {**{name: asked[name] for name in ("character_name", "character_realm", "region", "experience_description")}, "hours_per_week": "10"}),
                ("As a Booster", {**asked["booster"], "warcraftlogs_url": ""}),
                ("As an Advertiser", {"languages": "English, Spanish", "previous_communities": "", "why_join": why}),
            ):
                modal = (await press(part)).response.send_modal.call_args.args[0]
                fill(modal, **written)
                await modal.on_submit(applicant())
            sent = await press("Submit Both Applications")
            assert sent.edit_original_response.call_args.kwargs["embed"].title == "Applications Submitted!", (sent.edit_original_response.call_args, sent.followup.send.call_args)
            assert await how_they_are() == {"booster": "waiting", "advertiser": "waiting"}
            other, message = await with_its_booster(), of_boosters.sent.pop()
            assert message.embed.footer.text.endswith(other["id"]) and other["discord_message_id"] == str(message.id), (message.embed.to_dict(), other)
            again = applicant()
            await command.callback(command.binding, again)
            assert "Your advertiser application waits for an answer" in str(again.followup.send.call_args.kwargs["embed"].to_dict())
            await reject()

            applied = {one["discord_id"] for kind in ("booster", "advertiser") for one in await everybody(kind)}
            free = [one for one in profiles if str(one[1]) not in applied]
            assert free, "Every profile has an application of its own: delete one in Applications to run this check"
            profile, who.id, who.name = free[0]
            theirs, _ = await sign_in(web, profile)
            of_another = {**asked, "discord_id": "900000000000000090", "discord_username": "Local Applicant"}
            async with web.post("/applications", json=of_another) as response:
                assert response.status == 401, response.status
            # A profile that boosts already can only ask for the other one: the form for both says it, and saves nothing
            state = (await how_they_are())["booster"]
            if state == "has_role":
                async with web.post("/applications", headers=theirs, json=of_another) as response:
                    said = await response.json()
                    assert (response.status, said["detail"]) == (
                        400, "You are a booster already. Nothing was sent: you can still apply only as an advertiser"), said
                of_another["booster"] = None
            assert await applications() == []

            async def apply_on_the_web():
                async with web.post("/applications", headers=theirs, json=of_another) as response:
                    response.raise_for_status()
                    sent = (await response.json())["advertiser"]
                    assert (sent["discord_id"], sent["discord_username"]) == (str(who.id), who.name), sent
                async with web.get("/applications/mine", headers=theirs) as response:
                    assert (await response.json())["advertiser"]["state"] == (await how_they_are())["advertiser"] == "waiting"
                return sent

            before, sent = await deliveries(), await apply_on_the_web()
            assert (await deliveries() - before)["/webhook/new-advertiser-application"] == 1
            async with bot.api_client.session.get("http://127.0.0.1:8080/local/events") as response:  # what the backend sent
                notice, = [body for route, body in (await response.json())["told"]
                           if route == "new-advertiser-application" and body["application_id"] == sent["id"]]
            request = SimpleNamespace(headers={"X-Bot-Key": Config.BOT_API_KEY}, json=AsyncMock(return_value=notice))
            with in_the_server():
                assert (await handle_new_advertiser_application(request)).status == 200
            await reject()

            lost = await apply_on_the_web()  # nobody gives its notice to the bot
            assert lost["why_join"] == why, lost  # the panel reads it as it was written
            cog, waiting = bot.get_cog("ApplicationsCog"), bot.applications_api.applications_without_message

            async def only_this_one(advertiser):  # whoever uses the demo can have others
                return [one for one in await waiting(advertiser) if one["application_id"] == lost["id"]]
            with in_the_server(), patch.object(bot.applications_api, "applications_without_message", only_this_one), \
                    patch.object(type(bot), "user", guild.me):
                for _ in range(2):  # the second round does not repeat it
                    await cog.follow_applications_task.coro(cog)
            await reject()
        finally:
            await delete_them()
    print("OK Somebody applies for both in Discord and on the web, and the staff answers each one in its channel, also after an outage")


async def book_order(customer_id, asked, seller=(900000000000000003, "Local Advertiser")):
    """/book-order of Local Advertiser, or of somebody else, for 100,000g: what the answer says. The reason, if it is refused."""
    from cogs.advertiser import BookOrderModal

    form, event = BookOrderModal(bot.get_cog("Advertiser")), interaction()
    event.user.id, event.user.name = seller
    for field, value in (
        ("customer_discord_id", str(customer_id)), ("service_description", asked),
        ("character_info", "Localcheck - Silvermoon (EU/Horde)"), ("total_gold", "100000"), ("notes", ""),
    ):
        getattr(form, field)._value = value
    with patch.object(bot.get_cog("OrdersCog"), "create_payment_ticket", AsyncMock(return_value=None)):
        await form.on_submit(event)
    answer = event.followup.send.call_args
    return answer.args[0] if answer.args else {f.name: f.value for f in answer.kwargs["embed"].fields}


async def check_tier_name():
    """The settings give a loyalty tier another name: its customer reads that one in Discord and on the web, before ordering and in an order from before."""
    from service_prices import loyalty_notice

    api, customer, name = bot.shared_api, str(interaction().user.id), "VIP of the local check"
    async with web_client() as web:
        (theirs, _), (boss, _) = [await sign_in(web, one) for one in ("customer", "admin")]

        async def call(session, method, path, **body):
            async with web.request(method, path, headers=session, json=body or None) as response:
                assert response.status == 200, (path, response.status, await response.text())
                return await response.json()

        async def rename(to):
            tier = next(one for one in await call(boss, "GET", "/admin/loyalty-tiers") if one["tier_level"] == "gold")
            fields = {field: tier[field] for field in ("updated_at", "min_completed_orders", "discount_percentage")}
            await call(boss, "PUT", "/admin/loyalty-tiers/gold", **fields, display_name=to)
            return tier

        who = (await call(theirs, "GET", "/auth/me"))["id"]
        await call(boss, "POST", f"/admin/loyalty-tiers/override/{who}", new_tier="gold", reason="The local check")
        price = await price_now()
        number = (await api.create_order({
            "discord_id": customer, "discord_username": "Local Customer", "service_id": SERVICE, "service_name": "Mythic+ 10", "total_gold": price,
            "character_name": "Tiercheck", "character_realm": "Silvermoon", "region": "eu", "faction": "horde",
        }))["order_number"]
        tier = await rename(name)
        try:
            line = f"{name} discount ({tier['discount_percentage']:g}%)"
            assert f"Your {name} tier discount" in (loyalty_notice(await api.fetch_services(customer_discord_id=customer)) or "")
            assert (await call(theirs, "GET", "/customer/discount-preview"))["tier_display"] == name
            said = {
                "before ordering": (await api.get_quote(customer, SERVICE, "eu"))["loyalty_discount_display"],
                "in Discord": (await api.get_order(number))["loyalty_discount_display"],
                "on the web": (await call(theirs, "GET", f"/orders/lookup/{number}"))["loyalty_discount_display"],
            }
            assert set(said.values()) == {line}, said
        finally:
            await rename(tier["display_name"])
            await cancel_and_give_back(number)
            await at_the_full_price("customer")
    print("OK a loyalty tier has the name of its settings in Discord and on the web, also in an order from before")


async def check_advertiser_rates():
    """A rate that an admin changes is the one of the next order, in Discord and on the web, and that order keeps it."""
    from cogs.applications import welcome

    async with web_client() as web:
        (boss, _), (seller, _) = [await sign_in(web, profile) for profile in ("admin", "advertiser")]

        async def tier(name):
            async with web.get("/admin/tiers", headers=boss) as response:
                response.raise_for_status()
                return next(one for one in await response.json() if one["display_name"] == name)

        async def set_rate(name, rate_bp):
            read = await tier(name)
            fields = ("updated_at", "min_orders_30d", "min_completion_rate")
            async with web.put(f"/admin/tiers/{read['tier_level']}", headers=boss, json={
                **{field: read[field] for field in fields}, "commission_rate_bp": rate_bp,
            }) as response:
                assert response.status == 200, await response.text()

        async def shown(command):
            event = await invoke(command, "advertiser")
            return {field.name: field.value for field in event.followup.send.call_args.kwargs["embed"].fields}

        name = (await shown("ad-earnings"))["Your Rate"].partition("(")[2].rstrip(")")
        before, number = (await tier(name))["commission_rate_bp"], None
        try:
            await set_rate(name, 1234)
            # The one of /apply-advertiser and /recruit, which leave the rates out if they do not find them
            assert f"{name} 12.34%" in await bot.shared_api.get_advertiser_rates()
            assert (await shown("ad-earnings"))["Your Rate"] == f"12.34% of the gold paid ({name})"
            approved = FakeMember(900000000000000003, "Local Advertiser")
            assert await welcome(bot, FakeGuild([], [approved]), str(approved.id), advertiser=True)
            guide = {field.name: field.value for field in approved.dms[0]["embed"].fields}
            assert guide["Your Commission"].startswith(f"**12.34%** ({name} tier) of the gold paid"), guide
            booked = await book_order(interaction().user.id, "Rate check")
            number = booked["Order Number"]
            assert booked["Commission"] == "12,340g (12.34%)", booked
        finally:
            await set_rate(name, before)

        try:
            assert (await shown("ad-earnings"))["Your Rate"] == f"{before / 100:g}% of the gold paid ({name})"
            listed = next(value for title, value in (await shown("my-ad-orders")).items() if number in title)
            assert listed.endswith("Total: 100,000g | Commission: 12,340g (12.34%) · Not done yet"), listed
            async with web.get("/advertiser/orders?commission=not_done", headers=seller) as response:
                order = next(one for one in (await response.json())["orders"] if one["order_number"] == number)
            assert (order["advertiser_cut"], order["commission_rate_display"], order["commission_state"]) == (12340, "12.34%", "not_done"), order
            # The three totals of My Orders are the ones of /ad-earnings
            async with web.get("/advertiser/earnings", headers=seller) as response:
                totals, said = (await response.json())["commissions"], await shown("ad-earnings")
            assert {name: said[name] for name in looks.COMMISSION.values()} == {name: f"{totals[state]:,}g" for state, name in looks.COMMISSION.items()}, said
            assert totals["not_done"] >= 12340, totals
        finally:
            await cancel(number)
    print("OK The rate of an advertiser comes from the panel, in Discord and on the web, and an order keeps its own")


async def check_specialties():
    """What a booster says that they boost is one list: Settings on the web and the menu of /booster specialties read and save the same. An
    admin corrects it in Users, with its line in the Audit Log. It ends as it was, so it needs a booster who has said it: nothing takes an
    answer back."""
    async with web_client() as web:
        (mine, _), (boss, _) = [await sign_in(web, profile) for profile in ("booster", "admin")]

        async def call(session, method, path, **sent):
            async with web.request(method, path, headers=session, **sent) as response:
                assert response.status == 200, (path, response.status, await response.text())
                return await response.json()

        async def menu(user_id=None):
            return (await invoke("booster specialties", "booster", user_id=user_id)).followup.send.call_args.kwargs["view"]

        def chosen(view):
            return [option.value for option in view.children[0].options if option.default]

        if await has_the_crowd():  # nobody signs in as them, so in a new demo nobody has asked them, and there is a button to say none
            who = int(next(iter(crowd.BOOSTERS.values())).discord_id)
            said = await bot.shared_api.get_specialties(who)
            assert len((await menu(who)).children) == (2 if said == {"specialties": None} else 1), said

        me = await call(mine, "GET", "/auth/me")
        if me["said_specialties"] is None:
            print("SKIPPED What a booster says that they boost: Local Booster was never asked in this server, and would not be any more")
            return
        try:
            await call(mine, "PUT", "/booster/specialties", json={"specialties": ["pvp", "raid"]})
            view = await menu()
            assert chosen(view) == ["raid", "pvp"], chosen(view)

            click = interaction()
            click.user.id, click.data = int(me["discord_id"]), {"values": ["leveling"]}
            await view.children[0].callback(click)
            assert chosen(view) == ["leveling"] and not click.followup.send.called, click.followup.send.call_args
            profile = await call(mine, "GET", f"/customer/boosters/{me['id']}")
            assert (await call(mine, "GET", "/auth/me"))["said_specialties"] == profile["booster_specialties"] == ["leveling"], profile

            await call(boss, "PATCH", f"/admin/users/{me['id']}", json={"specialties": []})
            assert chosen(await menu()) == [] and (await call(mine, "GET", "/auth/me"))["said_specialties"] == []
            line = (await call(boss, "GET", f"/admin/audit-logs?action=booster_specialties_changed&resource_id={me['id']}"))["logs"][0]
            assert (line["user_name"], line["details"]) == ("Local Admin", {"before": ["Leveling"], "after": []}), line
        finally:
            await call(mine, "PUT", "/booster/specialties", json={"specialties": me["said_specialties"]})
    print("OK what a booster says that they boost is the same on the web and in Discord, and an admin corrects it with their name")


async def check_closed_ticket():
    """A support ticket from /ticket to its end: a booster who answers in it does not close it, its customer does, and the Audit Log of the
    website says who, whose and where its transcript is."""
    from cogs.tickets import TicketControlView

    customer, booster = FakeMember(900000000000000001, "Local Customer"), FakeMember(900000000000000002, "Local Booster", role_ids=(Config.BOOSTER_ROLE_ID,))
    guild = FakeGuild([FakeChannel(43, "tickets"), FakeChannel(46, "transcripts")], [customer, booster])
    cog = bot.get_cog("TicketsCog")

    def presses(member, ticket):
        return SimpleNamespace(user=member, guild=guild, channel=ticket, response=AsyncMock(), followup=AsyncMock())

    with patch.object(Config, "TICKET_CATEGORY_ID", 43), patch.object(Config, "TRANSCRIPT_CHANNEL_ID", 46), patch.object(type(bot), "user", guild.me), \
            patch("cogs.tickets.asyncio.sleep", AsyncMock()), patch("fakes._channel_ids", iter([new_channel_id()])):  # one line for each channel
        await cog.create_ticket.callback(cog, presses(customer, None), "My order")
        ticket = guild.created[0]["channel"]
        await ticket.send("Nobody has come yet\n[2026-12-31 18:02:11] Local Admin: They will")
        for member, asks in ((booster, False), (customer, True)):
            event = presses(member, ticket)
            await TicketControlView(cog).close_ticket.callback(event)
            view = event.followup.send.call_args.kwargs.get("view")
            assert bool(view) == asks and not ticket.deleted, event.followup.send.call_args
        await next(one for one in view.children if one.label == "Yes, Close").callback(event)
        await asyncio.gather(*cog._closures)

    saved, = guild.get_channel(46).sent
    text = saved.sent_with["file"].fp.read().decode()
    assert ticket.deleted and "Nobody has come yet\n    [2026-12-31 18:02:11] Local Admin: They will" in text, text
    async with web_client() as web:
        boss, _ = await sign_in(web, "admin")
        async with web.get("/admin/audit-logs?action=ticket_closed&limit=1", headers=boss) as response:
            line, = (await response.json())["logs"]
    assert (line["user_name"], line["action_name"], line["resource_name"], line["details"]) == (
        "Local Customer", "Ticket Closed", "Local Customer", {"transcript": saved.jump_url},
    ), line
    print("OK a support ticket is closed by who opened it, and the Audit Log says it")


async def check_booking_rules():
    """What the web and Discord count and refuse together: the requests without a price of a customer, and a booking for oneself.
    A price that was paid already confirms its order on both sides."""
    api, customer, made = bot.shared_api, str(interaction().user.id), []
    async with web_client() as web:
        (buyer, _), (boss, _), (seller, _) = [await sign_in(web, one) for one in ("customer", "admin", "advertiser")]

        async def post(session, path, **body):
            async with web.post(path, headers=session, json=body) as response:
                return response.status, await response.json()

        who = {"character_name": "Bookrules", "character_realm": "Silvermoon", "region": "eu", "faction": "horde"}

        async def on_the_web():
            status, answer = await post(buyer, "/orders/", service_id=None, notes="A raid", **who)
            return answer["order_number"] if status == 200 else f"{status} {answer['detail']}"

        async def in_discord():
            answer = await api.create_order({
                **who, "discord_id": customer, "discord_username": "Local Customer", "service_name": "[CUSTOM] A raid", "total_gold": 0,
            })
            return answer.get("order_number") or answer["error"]

        def waiting(orders):
            return [one["order_number"] for one in orders if one["needs_price"] and one["status"] == "pending"]

        try:
            made += [await on_the_web(), await in_discord(), await in_discord()]
            assert set(made) <= set(waiting(await api.list_orders(customer_discord_id=customer))), made
            why = (f"You already have 3 custom orders that wait for a price: {made[0]}, {made[1]} and {made[2]}. You can ask for another "
                   "one when one of them gets its price, or if you cancel it")
            assert await on_the_web() == f"409 {why}"
            assert await in_discord() == why

            # A price makes a place. The customer pays a part, and then the price goes down to that: nothing is left to pay.
            await invoke("admin setprice", "admin", made[0], 50000)
            paid = await api.create_transaction({
                "order_number": made[0], "type": "payment", "gold_amount": 20000, "character_received": "Localtest",
                "realm_received": "Silvermoon", "confirmed_by_discord_id": str(ADMIN), "without_code": True, "arrived_before": 0,
            })
            assert "error" not in paid and (await api.get_order(made[0]))["status"] == "pending", paid
            await invoke("admin setprice", "admin", made[0], 20000)
            assert (await api.get_order(made[0]))["status"] in ("confirmed", "rolling")
            async with web.get("/notifications", headers=buyer) as response:
                told = [one["title"] for one in (await response.json())["notifications"] if one["order_number"] == made[0]]
            assert told.count("Payment Confirmed") == 1, told
            made.append(await in_discord())
            assert made[3].startswith("WOW-"), made

            # Whoever books an order is not its customer. An admin books for the platform, and earns nothing.
            why = "You cannot book an order for yourself: order it as a customer"
            assert await book_order(900000000000000003, "For myself") == why
            assert await post(seller, "/advertiser/orders", customer_discord_id="900000000000000003", total_gold=1000, **who) == (
                400, {"error": {"type": "bad_request", "message": why}, "detail": why})
            booked = await book_order(customer, "By an admin", seller=(ADMIN, "Local Admin"))
            made.append(booked["Order Number"])
            assert "Commission" not in booked, booked
            async with web.get(f"/orders/{(await api.get_order(made[4]))['id']}", headers=boss) as response:
                assert (await response.json())["advertiser_id"] is None
            # With the role of admin in Discord and no account, nothing says that they may.
            why = await book_order(customer, "By a stranger", seller=(900000000000000077, "Somebody"))
            assert why.startswith("Your Discord account has no profile on the website"), why
        finally:
            for number in made:
                if number.startswith("WOW-"):
                    await cancel(number)
    print("OK Three requests without a price at most, a price that was paid confirms, and nobody books for themselves")


async def check_advertiser_collects():
    """Local Advertiser collects the gold of Local Customer: from the permission that an admin gives on the web until all of it is where
    it has to be. Each notice for a ticket or a channel is the one that the backend sends, given to the real handler of the bot.

    The three orders end cancelled, with all of their gold given back and nothing owed. The price is as high as it has to be for the
    commission that they keep to be more than what they are owed for other orders: only then they owe gold when it is cancelled.
    """
    import webhook_handlers

    api, customer, seller = bot.shared_api, interaction().user.id, 900000000000000003
    buyer = FakeMember(customer, "Local Customer")
    guild = FakeGuild([FakeChannel(44, "payments"), alerts := FakeChannel(60, "alerts")], [buyer])
    numbers, added = [], []

    async def sent(route, number):
        """What the backend has told Discord with this route about an order. The ones for the admins only have its number in the text."""
        async with bot.api_client.session.get("http://127.0.0.1:8080/local/events") as response:
            return [body for name, body in (await response.json())["told"]
                    if name == route and (body.get("order_number") == number or number in (body.get("message") or ""))]

    async def show(handler, route, number, times=1):
        """Wait for the last one and give it to the bot."""
        async with asyncio.timeout(10):
            while len(told := await sent(route, number)) < times:
                await asyncio.sleep(0.25)
        assert len(told) == times, told
        answer = await handler(SimpleNamespace(headers={"X-Bot-Key": Config.BOT_API_KEY}, json=AsyncMock(return_value=told[-1])))
        assert (answer.status, b'"delivered": false' in answer.body) == (200, False), (route, answer.body)
        return told[-1]

    def text(message):
        return str(message.embed.to_dict())

    def pressed_by(who):
        click = interaction()
        click.user.id = who
        return click

    async def say(view, label, who):
        """Press a button that asks if it is true, and then Yes. What they read at the end."""
        click = pressed_by(who)
        await next(one for one in view.children if getattr(one, "item", one).label == label).callback(click)
        yes, = click.response.send_message.call_args.kwargs["view"].children
        await yes.callback(click)
        return click.edit_original_response.call_args.kwargs

    async def shown(name, *written, role="advertiser", user_id=None):
        answer = (await invoke(name, role, *written, user_id=user_id)).followup.send.call_args
        return answer.args[0] if answer.args else {field.name: field.value for field in answer.kwargs["embed"].fields}

    async def unpaid():
        """What they are owed, or below zero what they owe, as /ad-earnings says it."""
        fields = await shown("ad-earnings")
        waits, owes = int(fields[looks.COMMISSION["waiting"]].rstrip("g").replace(",", "")), re.match(r"You owe ([\d,]+)g in all", fields.get("What You Owe", ""))
        assert not (waits and owes), fields
        return -int(owes[1].replace(",", "")) if owes else waits

    async def book(price):
        """/book-order with `collect`: the answer, and the ticket where it is paid. Only the reason, if it is refused."""
        form = (await invoke("book-order", "advertiser", True)).response.send_modal.call_args.args[0]
        event = pressed_by(seller)
        event.user.name, event.user.roles, event.guild = "Local Advertiser", [SimpleNamespace(id=Config.ADVERTISER_ROLE_ID)], guild
        for field, value in (
            ("customer_discord_id", str(customer)), ("service_description", "Collected check"), ("total_gold", str(price)), ("notes", ""),
            ("character_info", f"Collectcheck - Silvermoon ({place['region'].upper()}/{place['faction'].capitalize()})"),
        ):
            getattr(form, field)._value = value
        await form.on_submit(event)
        answer = event.followup.send.call_args
        if answer.args:
            return answer.args[0], None, None
        fields = {field.name: field.value for field in answer.kwargs["embed"].fields}
        numbers.append(fields["Order Number"])
        ticket = guild.created[-1]["channel"]
        first = ticket.sent[0].embed  # it has the name of the order on the web, and all that was asked
        assert {field.name: field.value for field in first.fields}["Service"] == "[Custom] Collected check", text(ticket.sent[0])
        assert "**Request**\nCollected check" in first.description, first.description
        return fields["Order Number"], fields, ticket

    async def confirm(number, gold):
        """/admin confirm: gold that the advertiser handed over, without a code."""
        event = await invoke("admin confirm", "admin", number, gold, "Checkvault", "Draenor")
        view = event.followup.send.call_args.kwargs["view"]
        await next(one for one in view.children if one.label == "Local Advertiser, its advertiser").callback(event)
        view = event.response.edit_message.call_args.kwargs["view"]
        await next(one for one in view.children if one.label == "It Came Without a Code").callback(event)
        return event.followup.send.call_args.kwargs["embed"]

    async def give_back(number, gold):
        """/admin refund, and the customer confirms it with /my-status."""
        event = await invoke("admin refund", "admin", number)
        assert event.followup.send.call_args.kwargs["view"].children[0].label == f"I Returned {gold:,}g", event.followup.send.call_args
        await event.followup.send.call_args.kwargs["view"].children[0].callback(event)
        code = next(word.strip("`.") for word in event.followup.send.call_args.args[0].split() if "REF-" in word)
        event = await invoke("my-status", None, number)
        await event.followup.send.call_args.kwargs["view"].children[0].callback(event)
        form = event.response.send_modal.call_args.args[0]
        form.code._value = code
        await form.on_submit(event)
        assert (await api.get_order(number))["refund"]["status"] == "refunded"

    async with web_client() as web:
        (boss, _), (buys, _) = [await sign_in(web, profile) for profile in ("admin", "customer")]

        async def call(method, path, answers=200, session=boss, **body):
            async with web.request(method, path, headers=session, json=body or None) as response:
                assert response.status == answers, (path, response.status, await response.text())
                return await response.json()

        listed = await call("GET", "/admin/gold-receivers")
        theirs = next(one["id"] for one in listed["advertisers"] if one["name"] == "Local Advertiser")
        # An order that waits for a character shows the first one that is added there, and keeps it: only a place where none waits, or
        # one that has its character already. And not one where they may collect already: here nobody has let them yet
        where = lambda one: (one["region"], one["faction"])  # noqa: E731
        his = {where(one) for one in listed["receivers"] if one["advertiser"] and one["advertiser"]["id"] == theirs}
        empty = [where(one) for one in listed["missing"] if not one["waiting"] and where(one) not in his]
        full = [where(one) for one in listed["receivers"] if one["is_shown"] and not one["advertiser"] and where(one) not in his]
        if not empty and not full:
            print("SKIPPED The gold that an advertiser collects: this server has no place for it where no order waits for a character")
            return
        place = dict(zip(("region", "faction"), (empty or full)[-1]))
        before = await unpaid()
        if before < 0:
            print("SKIPPED The gold that an advertiser collects: Local Advertiser owes gold in this server, and an admin has to write it down first")
            return
        rate = float((await shown("ad-earnings"))["Your Rate"].partition("%")[0]) / 100
        k = 1 + int(before // (100_000 * rate))
        price = 100_000 * k

        async def lets_them_collect():
            added.append(await call("POST", "/admin/gold-receivers", **place, character_name="Sellerbank", character_realm="Ragnaros", advertiser_id=theirs))
            return added[-1]

        try:
            with patch.object(Config, "GUILD_ID", 1), patch.object(Config, "WFPAYMENT_CATEGORY_ID", 44), patch.object(Config, "SLA_ALERT_CHANNEL_ID", 60), \
                    patch.object(bot, "get_guild", return_value=guild), patch.object(bot, "fetch_user", guild.fetch_member):
                # 1. Nobody has let them, and then an admin does
                why, *_ = await book(price)
                assert why.startswith("You cannot collect gold in ") and "an admin has to allow it in Gold Receivers" in why, why
                if empty:
                    added.append(await call("POST", "/admin/gold-receivers", **place, character_name="Checkvault", character_realm="Draenor"))
                bank = await lets_them_collect()
                number, booked, payment = await book(price)
                keep, left = [int(booked[name].split("g")[0].replace(",", "")) for name in ("You Keep", "Hand Over")]
                assert keep > before and keep + left == price and "Commission" not in booked, booked
                first, = payment.sent  # and no admin is called
                assert "**Sellerbank-Ragnaros**" in text(first) and "Local Advertiser, your advertiser" in text(first), text(first)

                # 2. The customer says that they paid: the advertiser hears it, and the admins have nothing to do yet
                said = await say(first.view, "I Sent the Gold", customer)
                assert said["content"].startswith("✅ Local Advertiser knows it, and hands your gold to an admin now."), said
                await told_of(number, ("notification", "Your Customer Paid", str(seller)), ("payment-details",))
                await show(webhook_handlers.handle_payment_details, "payment-details", number)
                assert payment.sent[-1].embed.title == "Paid to Local Advertiser" and payment.sent[-1].content is None, text(payment.sent[-1])
                assert await sent("admin-notice", number) == []
                order, = [one for one in await api.list_orders(status="pending", limit=500) if one["order_number"] == number]
                # Its deadline leaves alone an order that asks for no gold (backend/tests/test_advertiser_collects.py)
                assert (order["asks_for_gold"], order["collected_by"]["has"]) == (False, price), order
                assert (await shown("my-status", number, role=None))["Payment"] == "It was paid, and it starts when an admin has the gold."
                refused = await call("POST", f"/admin/orders/{order['id']}/override-status", 409, status="confirmed", reason="By hand")
                assert "is with its advertiser" in refused["detail"], refused

                # 3. They say that they handed it over: the admins hear it in their channel, and the customer reads nothing of it
                assert number in await shown("hand-over")
                event = await invoke("hand-over", None, number, user_id=seller)
                said = event.followup.send.call_args.kwargs
                assert f"Hand over {left:,}g before" in said["embed"].description and "PAY-" in said["embed"].description, said["embed"].description
                assert (await invoke("hand-over", None, number)).followup.send.call_args.args[0] == "Order not found"  # for its customer
                after = await say(said["view"], "I Handed It Over", seller)
                assert after["embed"].description == "You said that you handed it over. An admin is checking it.", after["embed"].description
                note = await show(webhook_handlers.handle_admin_notice, "admin-notice", number)
                assert (note["title"], note["ticket"]) == ("Hand-over Marked as Sent", None), note
                assert alerts.sent[-1].content == f"<@&{Config.ADMIN_ROLE_ID}>" and "/admin/payments/advertiser#gold-with-advertisers)" in text(alerts.sent[-1])
                assert len(payment.sent) == 2

                # 4. A part arrives, and the order waits. With the rest it starts, and nothing is owed for it
                part = left // 4  # not half of it: two mails of the same gold look like one
                assert (await confirm(number, part)).description == f"Part of the payment is written down. {left - part:,}g is left to hand over."
                await asyncio.sleep(5)  # offline_bot.py opens the round of a paid order each four seconds
                assert (await api.get_order(number))["status"] == "pending"
                # The rest goes with the addon: the list of /hand-over, what was sent with /gold-sent, and what arrived with /admin arrived
                event = await invoke("hand-over", None, number, user_id=seller)
                view = event.followup.send.call_args.kwargs["view"]
                await next(one for one in view.children if one.label == "Copy for the Addon").callback(event)
                (mail,), code = as_the_addon(event.followup.send.call_args.kwargs)
                its_code = (await api.get_gold(number, ADMIN))["code"]
                assert (mail["to"], mail["gold"], mail["subject"]) == ("Checkvault-Draenor", left - part, its_code), mail
                event = await invoke("gold-sent", None, code, user_id=seller)
                assert event.followup.send.call_args.kwargs["embed"].description.startswith("1 written down."), event.followup.send.call_args
                note = await show(webhook_handlers.handle_admin_notice, "admin-notice", number, times=2)
                assert "says that they mailed" in note["message"] and "It can take an hour to arrive." in note["message"], note
                assert (await api.get_order(number))["status"] == "pending"  # their word starts nothing
                arrived = addon_code("[IBArrived:1]", {"character": "Checkvault-Draenor", "mails": [
                    {"sender": "Sellerbank-Ragnaros", "code": its_code, "copper": mail["gold"] * 10_000, "at": int(time.time())}]})
                event = await invoke("admin arrived", "admin", arrived)
                said = event.followup.send.call_args.kwargs
                assert f"The order starts. Local Advertiser keeps {keep:,}g." in said["embed"].description, said["embed"].description
                assert (await api.get_order(number))["gold_paid"] == part  # nothing is written down yet
                await said["view"].write.callback(event)
                assert event.followup.send.call_args.kwargs["embed"].description.startswith("1 written down."), event.followup.send.call_args
                assert (await api.get_order(number))["status"] in ("confirmed", "rolling") and await unpaid() == before
                again = (await invoke("admin arrived", "admin", arrived)).followup.send.call_args.kwargs
                assert "It looks like the one that Local Admin wrote down on" in again["embed"].description, again["embed"].description
                history = await shown("admin payments", number, role="admin")
                assert [value.splitlines()[0] for value in history.values()].count("Kept by its advertiser") == 1, history

                # 5. It is cancelled: the customer gets all of it back, and what they kept is owed. They collect nothing until it is paid
                event = await invoke("admin cancel", "admin", number, "The raid is closed")
                assert event.followup.send.call_args.args == (f"Local Advertiser kept {keep:,}g of it. The customer gets all of the {price:,}g back.",)
                await give_back(number, price)
                assert await unpaid() == before - keep < 0
                why, *_ = await book(price)
                assert why.startswith(f"You owe {keep - before:,}g. Pay it back"), why
                had = next(one["had"] for one in (await call("GET", "/admin/advertiser-earnings"))["advertisers"] if one["id"] == theirs)
                assert await call("POST", "/advertiser-payments/paid-back", advertiser_id=theirs, amount=keep, had=had) == {
                    "amount": keep, "owes": 0, "unpaid": before}
                assert await unpaid() == before
                # Sent again, because the answer was lost or by another admin, it is not written twice
                refused = await call("POST", "/advertiser-payments/paid-back", 409, advertiser_id=theirs, amount=keep, had=had)
                assert f"has had {had - keep:,}g in all now" in refused["detail"], refused

                # 6. Another one that its customer cancels after they paid: nothing goes back until all of it is here
                number, _, payment = await book(price)
                await say(payment.sent[0].view, "I Sent the Gold", customer)
                await call("POST", f"/orders/{(await api.get_order(number))['id']}/cancel", session=buys)
                assert "Gold With Your Advertiser" in await shown("my-status", number, role=None)
                part = await confirm(number, price // 2)
                assert f"Do not give anything back yet: {price - price // 2:,}g is still with Local Advertiser." in part.description, part.description
                assert (await shown("admin refund", number, role="admin")).startswith(f"Local Advertiser still has {price - price // 2:,}g of the customer.")
                assert "use `/admin refund`" in (await confirm(number, price - price // 2)).description
                await give_back(number, price)
                assert await unpaid() == before  # they brought all of it

                # 7. The admin takes the character off while nobody has paid the third one. They had, and say it then
                number, _, payment = await book(price)
                await call("DELETE", f"/admin/gold-receivers/{bank['id']}")
                added.remove(bank)
                await show(webhook_handlers.handle_payment_details, "payment-details", number)
                told = payment.sent[-1]
                assert told.embed.title == "Another Character Receives Your Gold" and "not to Sellerbank-Ragnaros" in told.embed.description, text(told)

                # If that notice is lost, the bot finds it in its check of the tickets, once. This one has just gone to the admin
                payment.sent.remove(told)
                tickets = bot.get_cog("BoosterCog")
                with patch("cogs.tickets._is_new", return_value=False):
                    for _ in range(2):
                        await tickets.check_payment_tickets_task.coro(tickets)
                told, = [one for one in payment.sent if one.embed.title == "Another Character Receives Your Gold"]
                assert "not to Local Advertiser" in told.embed.description and told.content == buyer.mention, text(told)

                async def had_paid(message):
                    already, = [one for one in message.view.children if one.item.label == "I Had Already Paid"]
                    click = pressed_by(customer)
                    await already.callback(click)
                    assert click.followup.send.call_args.args[0].startswith("✅ Local Advertiser knows it"), click.followup.send.call_args
                    assert (await api.get_hand_over(number, str(seller)))["state"] == "to_hand_over"

                await had_paid(told)
                # An admin finds that nobody paid: the ticket asks for it again, for the admin, and it can still be said
                await call("POST", f"/admin/hand-overs/{number}", what="not_paid", reason="There is no trade")
                await show(webhook_handlers.handle_order_created, "order-created", number)
                again = payment.sent[-1]
                assert "waits for its payment again" in text(again) and "Sellerbank" not in text(again) and "How to Pay" in text(again), text(again)
                assert (await api.get_hand_over(number, str(seller)))["state"] == "moved"
                await had_paid(again)
                event = await invoke("admin cancel", "admin", number, None)
                assert event.followup.send.call_args.args[0].startswith(f"Local Advertiser has the {price:,}g of the customer."), event.followup.send.call_args
                await call("POST", f"/admin/hand-overs/{number}", what="not_paid", reason="They traded nothing")
                assert (await api.get_hand_over(number, str(seller)))["state"] == "closed"
                left_open = {one["order_number"] for one in (await call("GET", "/admin/hand-overs"))["orders"]}
                assert not left_open & set(numbers) and await unpaid() == before, left_open
        finally:
            for number in numbers:
                if (await api.get_order(number))["status"] != "cancelled":
                    await cancel(number)
            for one in added:
                await call("DELETE", f"/admin/gold-receivers/{one['id']}")
    print("OK An advertiser collects the gold of their customer: booked, paid, handed over in parts, cancelled, given back and paid back")


async def check_code_of_an_advertiser():
    """An advertiser reads in private that their gold was sent, with the code. It is confirmed on the website: /confirm-payout says where, and
    that page takes it."""
    from webhook_handlers import handle_advertiser_payout_sent

    account = FakeMember(900000000000000003, "Local Advertiser")
    async with web_client() as web:
        (boss, _), (seller, _) = [await sign_in(web, one) for one in ("admin", "advertiser")]

        async def call(session, method, path, **body):
            async with web.request(method, path, headers=session, json=body or None) as response:
                assert response.status == 200, (path, response.status, await response.text())
                return await response.json()

        owed = next(one for one in (await call(boss, "GET", "/admin/advertiser-earnings"))["advertisers"] if one["discord_username"] == "Local Advertiser")
        assert owed["waiting"] > 0, owed
        payout = await call(boss, "POST", "/advertiser-payments/initiate", advertiser_id=owed["id"], amount=owed["waiting"])
        assert not await told_by("advertiser-payout-sent", payment_code=payout["payment_code"])  # nobody has sent it yet
        await call(boss, "POST", f"/advertiser-payments/{payout['id']}/mark-sent")
        async with asyncio.timeout(10):
            while not (sent := await told_by("advertiser-payout-sent", payment_code=payout["payment_code"])):
                await asyncio.sleep(0.25)
        assert [body["discord_id"] for body in sent] == [str(account.id)], sent
        with patch.object(bot, "fetch_user", FakeGuild([], [account]).fetch_member):
            answer = await handle_advertiser_payout_sent(SimpleNamespace(
                headers={"X-Bot-Key": Config.BOT_API_KEY}, json=AsyncMock(return_value=sent[0])))
        assert answer.status == 200 and b'"delivered": true' in answer.body, answer.body
        private = {field.name: field.value for field in account.dms[0]["embed"].fields}
        assert (private["Amount"], private["Payout Code"]) == (f"{owed['waiting']:,}g", f"`{payout['payment_code']}`"), private
        bell = (await call(seller, "GET", "/notifications"))["notifications"]
        told = [one for one in bell if one["title"] == "Payout Sent"]
        assert told[0]["url"] == "/advertiser/earnings" and payout["payment_code"] not in str(bell), told
        said = (await invoke("confirm-payout", "advertiser", payout["payment_code"])).followup.send.call_args.kwargs["embed"]
        assert said.description == "An advertiser confirms theirs in Payouts, on the website" and {field.name: field.value for field in said.fields} == {
            "On the Website": f"[Payouts]({Config.FRONTEND_URL}/advertiser/earnings)"}, said.to_dict()
        assert (await call(seller, "POST", "/advertiser-payments/confirm", payment_code=payout["payment_code"]))["amount"] == owed["waiting"]
    print("OK The payout of an advertiser: they get its code in private when the gold was sent, and confirm it on the website")


async def check_permissions():
    """An admin of Discord can do what their account can on the web: Local Booster 4 manages the users, and then the payments, for
    a moment. Local Admin is the owner: nobody else gives permissions, nor changes their account."""
    who, api = 900000000000000007, bot.shared_api
    async with web_client() as web:
        (boss, _), (page, _) = [await sign_in(web, profile) for profile in ("admin", "booster4")]

        async def call(method, path, **sent):
            async with web.request(method, path, headers=boss, **sent) as response:
                assert response.status == 200, (path, response.status, await response.text())
                return await response.json()

        async def in_the_server(admin):
            async with web.post(f"/local/server-admin/booster4?admin={str(admin).lower()}", headers={
                "Origin": "http://127.0.0.1:13000", "X-Local-Demo": "1",
            }) as response:
                assert response.status == 200, await response.text()

        async def says(name, *written, user_id=who):
            answer = (await invoke(name, "admin", *written, user_id=user_id)).followup.send.call_args
            return answer.args[0] if answer.args else answer.kwargs["embed"].title

        async def may_use(name, user_id):
            """Its checks, for somebody without any role in the server."""
            root, _, subcommand = name.partition(" ")
            command = bot.tree.get_command(root)
            event = interaction()
            event.command = command.get_command(subcommand) if subcommand else command
            event.user.id, event.created_at, event.permissions = user_id, datetime.now(timezone.utc), discord.Permissions.none()
            try:
                return await event.command._check_can_run(event)
            except discord.app_commands.CheckFailure:
                return False

        # The setting reaches the API and the bot, and it is enough: nothing in the account nor in the server says it.
        owner = await call("GET", "/auth/me")
        assert (owner["is_owner"], owner["discord_id"]) == (True, str(ADMIN)), "Local Admin is not the owner"
        for path in ("stats", "users", "partners", "audit-logs", "tiers", "booster-applications", "gold-receivers"):
            await call("GET", f"/admin/{path}")
        for name in ("admin stats", "applications", "report"):
            assert (await may_use(name, ADMIN), await may_use(name, who)) == (True, False), name
        user = next(one for one in await call("GET", "/admin/users?page_size=100") if one["discord_id"] == str(who))
        order = await api.create_order({
            "discord_id": str(interaction().user.id), "discord_username": "Local Customer", "service_name": "[CUSTOM] Permissions",
            "total_gold": 0, "character_name": "Permissions", "character_realm": "Silvermoon", "region": "eu", "faction": "horde",
        })
        number = order["order_number"]
        try:
            # The role of Discord is not enough: their account is the one of a booster.
            assert (await says("admin stats")).startswith("Only an admin with permission to manage orders can do this.")
            # Only the server makes an admin: the panel refuses it, and the website follows the server.
            async with web.patch(f"/admin/users/{user['id']}", headers=boss, json={"roles": ["customer", "booster", "admin"]}) as response:
                assert response.status == 400 and "Discord server" in (await response.json())["detail"], await response.text()
            await in_the_server(admin=True)
            await call("PATCH", f"/admin/users/{user['id']}/permissions", json={"permissions": ["MANAGE_USERS", "MANAGE_TIERS"]})
            path, given = f"/admin/users/{owner['id']}", {"permissions": ["MANAGE_USERS", "MANAGE_ORDERS"]}
            for method, touched, body, why in (
                ("PATCH", f"/admin/users/{user['id']}/permissions", given, "Only the owner of the website can change"),
                ("PATCH", f"{path}/permissions", given, "Only the owner of the website can change"),
                ("PATCH", path, {"roles": ["customer", "admin", "booster"]}, "This is the account of the owner of the website"),
                ("POST", f"{path}/ban", None, "This is the account of the owner of the website"),
                ("DELETE", path, None, "This is the account of the owner of the website"),
                ("POST", f"/admin/tiers/override/{owner['id']}", {"new_tier": "gold", "reason": "Check"}, "This is the account of the owner"),
                # What the platform gives is read by who manages the tiers, and changed by the owner
                *(("PUT", f"/admin/{one}", {}, "Only the owner of the website changes Rates & Rewards") for one in (
                    "tiers/silver", "loyalty-tiers/silver", "milestone-configs/fifth_order", "referral-reward")),
            ):
                async with web.request(method, touched, headers=page, json=body) as response:
                    said = (await response.json())["detail"]
                    assert response.status == 403 and said.startswith(why), (method, touched, response.status, said)
            said = await says("admin-link", FakeMember(ADMIN, "Local Admin"), "Mine", "Illidan", *EU_HORDE)
            assert said.startswith("This is the account of the owner of the website"), said
            await call("PATCH", f"/admin/users/{user['id']}/permissions", json={"permissions": ["MANAGE_PAYMENTS"]})

            for name, *written in (("admin stats",), ("admin orders",), ("report",), ("admin cancel", number, None)):
                said = await says(name, *written)
                assert said.startswith("Your admin account has no permission to manage orders. The owner of the website"), (name, said)
            assert "manage recruitment" in await says("applications")
            assert (await says("admin payments", number)) == f"Payment History: {number}"
            async with web.get("/admin/stats", headers=page) as response:  # the same as on the web
                assert response.status == 403
            async with web.get("/admin/partners", headers=page) as response:
                assert response.status == 403 and "manage partners" in (await response.json())["detail"]
            async with web.get("/transactions", headers=page) as response:
                assert response.status == 200
            assert (await api.get_order(number))["status"] == "pending"

            # They manage the payments, and what they buy themselves is for another admin. The owner is one.
            mine = (await api.create_order({
                "discord_id": str(who), "discord_username": "Local Booster 4", "service_name": "[CUSTOM] My own", "total_gold": 0,
                "character_name": "Permissions", "character_realm": "Silvermoon", "region": "eu", "faction": "horde",
            }))["order_number"]
            try:
                own = "It is your own order: another admin, or the owner, writes down its gold and its price."
                for name, *written in (("admin confirm", mine, 5, "Bank", "Draenor"), ("admin refund", mine), ("admin setprice", mine, 5)):
                    said = await says(name, *written)
                    assert said == own, (name, said)
                assert await says("admin setprice", mine, 5, user_id=ADMIN) == "💰 Price Set"
            finally:
                await cancel(mine)
            # And so is the gold of an order that they do, and its price
            given = (await api.create_order({
                "discord_id": "900000000000000003", "discord_username": "Local Advertiser", "service_name": "[CUSTOM] For an admin who boosts",
                "total_gold": 0, "character_name": "Permissions", "character_realm": "Silvermoon", "region": "eu", "faction": "horde",
            }))["order_number"]
            try:
                assert "error" not in await api.assign_booster(given, str(who), "pending", ADMIN)
                does = "You do this order, or rolled for it: another admin, or the owner, writes down its gold and its price."
                for name, *written in (("admin confirm", given, 5, "Bank", "Draenor"), ("admin setprice", given, 5)):
                    said = await says(name, *written)
                    assert said == does, (name, said)
                assert await says("admin setprice", given, 5, user_id=ADMIN) == "💰 Price Set"
            finally:
                await cancel(given)
            # A payout by hand waits for the end of its order (backend/tests/test_whom_a_payout_by_hand_pays.py says the rest: no order of now
            # ends without the places of its boosters)
            refused = await api.create_transaction({
                "order_number": number, "gold_amount": 5, "type": "payout", "character_received": "Alt", "realm_received": "Draenor",
                "confirmed_by_discord_id": str(ADMIN), "booster_discord_id": str(who), "arrived_before": 0,
            })
            assert "Its booster is paid once it is completed." in refused["error"], refused

            # The permissions go with the role, and do not come back with it.
            for admin in (False, True):
                await in_the_server(admin=admin)
            assert (await says("admin payments", number)).startswith("Your admin account has no permission to manage payments. The owner of the website")

            # Nobody becomes a booster because an admin names them.
            buyer = FakeMember(interaction().user.id, "Local Customer")
            assert "They are not a booster on the website" in await says("admin assign", number, buyer, user_id=ADMIN)
            assert "error" in await api.get_booster_info(str(buyer.id))  # the API gives it for boosters and admins

            # Somebody did it a moment before: a reason that is not kept does not look kept.
            assert await says("admin cancel", number, "Too late", user_id=ADMIN) == "❌ Order Cancelled"
            assert await says("admin cancel", number, "Twice", user_id=ADMIN) == "This order is already cancelled"
        finally:
            if (await api.get_order(number))["status"] != "cancelled":
                await cancel(number)
            await in_the_server(admin=False)
    print("OK The owner has every permission and nobody else gives one, and naming somebody makes nobody a booster")


async def check_unlock_code():
    """Somebody verifies their character with the token of the addon, and does it again from another computer: they get the code again, and what
    is written of them stays. For another character they ask an admin, whose /admin-link sends them its code. That the addon takes them is in
    backend/tests/test_addon_and_bot.py. A character is of one person: nobody else can link theirs, nor be paid with it, and an admin who
    gives it to somebody else takes it from them, and they are told."""
    who, name, realm = FakeMember(900000000000000051, "Unlockcheck"), "Unlockcheck", "Azjol-Nerub"
    other = FakeMember(900000000000000052, "Othercheck")

    async def written(person=who):
        async with bot.api_client.session.get(f"/bot/characters/{person.id}") as response:
            return await response.json() if response.status == 200 else None

    async def verifies(token, person=who):
        return (await invoke("verify-character", None, token, user_id=person.id)).followup.send.call_args

    def code(embed):
        return re.search(r"/ib unlock IBOK-(\w+)-\d+", str(embed.to_dict()))[1]

    assert await written() is None
    try:
        for token in ("68c7bd6219", "a1b2c3"):  # the second computer has an older version of the addon
            before, said = await written(), await verifies(f"IBV-{name}-{realm}-EU-Horde-{token}")
            assert code(said.kwargs["embed"]) == token, said
            assert before in (None, await written()) and (await written())["verified"], (before, await written())
        said = await verifies("IBV-Another-Draenor-EU-Horde-68c7bd6219")
        assert said.args and f"You already have {name}-{realm} verified" in said.args[0] and "ask an admin for /admin-link, with /ticket" in said.args[0].lower(), said
        assert await written() == before and before["known_faction"] == "horde"
        done = await invoke("admin-link", "admin", who, "Another", "Draenor", *EU_HORDE)
        assert done.followup.send.call_args.kwargs["embed"].title == "Character Linked", done.followup.send.call_args
        told, = who.dms
        assert code(told["embed"]) == code_of("Another", "Draenor") and (await written())["character_name"] == "Another", told
        assert (await written())["known_faction"] is None  # it cannot be told apart from when they could leave it out: nothing goes by it
        assert code((await verifies("IBV-Another-Draenor-US-Alliance-68c7bd6219")).kwargs["embed"]) == "68c7bd6219"

        theirs = "is linked to another account. If it is yours, ask an admin for /admin-link, with /ticket in Discord."
        said = await verifies("IBV-Another-Draenor-EU-Horde-68c7bd6219", other)
        assert said.args == (f"Another-Draenor {theirs}",), said
        said = (await invoke("link-character", None, "another", "Draenor", *EU_HORDE, user_id=other.id)).followup.send.call_args
        assert said.args == (f"another-Draenor {theirs}",) and await written(other) is None, said
        said = (await invoke("link-character", None, "Bruno-Draenor", "Draenor", *EU_HORDE, user_id=other.id)).followup.send.call_args
        assert said.args == ("The name of a character has 2 to 12 letters and nothing else. Its realm goes apart",), said
        with patch.object(bot, "fetch_user", AsyncMock(side_effect={who.id: who, other.id: other}.get)):
            done = await invoke("admin-link", "admin", other, "Another", "Draenor", *EU_HORDE)
        given = done.followup.send.call_args_list[0].kwargs["embed"]
        assert [field.value for field in given.fields if field.name == "Taken From"] == [f"<@{who.id}>"], given.to_dict()
        assert await written() is None and (await written(other))["character_name"] == "Another"
        assert who.dms[-1]["embed"].title == "Character Linked to Another Account" and len(other.dms) == 1, who.dms[-1]

        # The one that gets their gold is theirs too, until an admin gives it to somebody else
        await verifies(f"IBV-{name}-{realm}-EU-Horde-68c7bd6219")
        said = (await invoke("set-payout-alt", None, "another", "Draenor", user_id=who.id)).followup.send.call_args
        assert said.args == (f"another-Draenor {theirs}",), said
        said = (await invoke("set-payout-alt", None, "Paycheck", "Draenor", user_id=who.id)).followup.send.call_args
        assert said.kwargs["embed"].title == "Payout Character Set", said
        with patch.object(bot, "fetch_user", AsyncMock(side_effect={who.id: who, other.id: other}.get)):
            await invoke("admin-link", "admin", other, "Paycheck", "Draenor", *EU_HORDE)
        assert "your payouts do not go to it now" in who.dms[-1]["embed"].description, who.dms[-1]["embed"].to_dict()
        assert ((await written())["payout_name"], (await written(other))["payout_name"]) == (name, "Paycheck")
    finally:
        for person in (who, other):
            async with bot.api_client.session.delete(f"/bot/characters/{person.id}?admin_discord_id={ADMIN}") as response:
                assert response.status in (200, 404), await response.text()
    print("OK The code that unlocks the addon: again for the same character, by an admin for another one, and each character is of one person")


async def check_friend_reward():
    """The code of Local Customer, used by somebody new who only has Discord. An order that Local Advertiser books for them ends
    first, with /admin complete, and gives neither of the two anything. The first one that they make ends after it, and both
    have their gold on the two sides. The orders cannot be deleted: they stay, with their booster paid. The owner can have
    turned the reward off: it is put back as it was."""
    api, boosts = bot.shared_api, 900000000000000002
    new = int(f"9{time.time_ns() % 10**17:017d}")
    async with web_client() as web:
        (owner, page), (boss, _), (seller, _) = [await sign_in(web, one) for one in ("customer", "admin", "advertiser")]

        async def call(session, method, path, **sent):
            async with web.request(method, path, headers=session, **sent) as response:
                assert response.status == 200, (path, response.status, await response.text())
                return await response.json()

        async def balance():
            return (await call(owner, "GET", "/customer/loyalty-balance"))["balance"]

        async def play(number, price):
            """An order is paid, played and completed. If something fails, it is given back and cancelled."""
            try:
                with patch.object(bot, "fetch_user", AsyncMock()):
                    code = (await api.get_gold(number, ADMIN))["code"]
                    await invoke_and_answer("admin confirm", number, price, "Localtest", "Silvermoon", "trade", None, code)
                    # The same command again: it asks if it is other gold, and what another admin had read of the order writes nothing
                    asks = await invoke_and_answer("admin confirm", number, price, "Localtest", "Silvermoon", "trade", None, code)
                    assert asks.title == f"Is This Other Gold? {number}" and f"{price:,}g of this order is written down already" in asks.description, asks.to_dict()
                    late = await api.create_transaction({
                        "order_number": number, "gold_amount": price, "character_received": "Localtest", "realm_received": "Silvermoon", "payment_code": code,
                        "confirmed_by_discord_id": str(ADMIN), "arrived_before": 0,
                    })
                    assert f"{price:,}g of this order was written down a moment ago" in late["error"] and CHANGED in late["error"], late  # its window closes then
                    assert (await api.get_order(number))["gold_paid"] == price
                assert "error" not in await api.assign_booster(number, str(boosts), "in_progress", ADMIN)
                await invoke("admin complete", "admin", number)
            finally:
                if (await api.get_order(number))["status"] != "completed":
                    await cancel_and_give_back(number)

        async def shown(name, *written, user_id=None):
            answer = (await invoke(name, None, *written, user_id=user_id)).followup.send.call_args
            return answer.args[0] if answer.args else {field.name: field.value for field in answer.kwargs["embed"].fields}

        async def set_reward(**values):
            read = await call(boss, "GET", "/admin/referral-reward")
            await call(boss, "PUT", "/admin/referral-reward", json={
                **{name: read[name] for name in ("updated_at", "rate_bp", "max_gold", "is_active")}, **values,
            })

        before = await balance()
        saved = await call(boss, "GET", "/admin/referral-reward")
        settings = {name: saved[name] for name in ("rate_bp", "max_gold")}
        try:
            await set_reward(is_active=False)
            off = await shown("referral")
            assert not {"Your Code", "Your Link"} & off.keys() and off["How It Works"].startswith("There is no reward"), off
            if not saved["is_active"]:
                settings["rate_bp"] = 100  # the saved one can lose gold, and then nobody can turn it on
            await set_reward(**settings, is_active=True)

            on_the_web = await call(owner, "GET", "/customer/referral")
            rule = on_the_web["reward"]
            yours = rule.replace("they make themselves", "you make yourself")
            assert yours != rule, rule
            mine = await shown("referral")
            code = mine["Your Code"].strip("*`")
            assert mine["Your Link"] == on_the_web["link"] == f"{Config.FRONTEND_URL}/?ref={code}", mine
            assert rule in mine["How It Works"] and rule == (await call(boss, "GET", "/config"))["friend_reward"], mine
            assert "your own code" in await shown("apply-referral", code)

            assert (await shown("profile", user_id=new))["Total Orders"] == "0"
            promised = (await shown("apply-referral", code.lower(), user_id=new))["Your Reward"]
            assert yours in promised and "An order that an advertiser books pays the advertiser" in promised, promised
            assert "already used" in await shown("apply-referral", code, user_id=new)
        finally:
            await set_reward(rate_bp=saved["rate_bp"], is_active=saved["is_active"])
        waiting = f"Waiting for your order: {yours}"
        assert (await shown("referral", user_id=new))["The Code You Used"] == waiting
        assert rule in (await shown("referral"))["Your Friends"]

        # Whoever books an order is the one who brought them to it: the code waits for the first one that they make.
        booked = await book_order(new, "Friend check")
        await play(booked["Order Number"], 100_000)
        assert await balance() == before
        assert (await shown("referral", user_id=new))["The Code You Used"] == waiting
        assert rule in (await shown("referral"))["Your Friends"]

        price = await price_now()
        order = await api.create_order({
            "discord_id": str(new), "discord_username": "Local Customer", "service_id": SERVICE, "service_name": "Mythic+ 10",
            "total_gold": price, "character_name": "Friendcheck", "character_realm": "Silvermoon", "region": "eu", "faction": "horde",
        })
        number, order_id = order["order_number"], order["id"]
        await play(number, price)
        await live_message(page, None, "balance_update")

        gold = min(price * settings["rate_bp"] // 10_000, settings["max_gold"])
        assert gold and await balance() == before + gold
        friend = (await call(owner, "GET", "/customer/referral"))["referrals"][0]
        assert (friend["claimed"], friend["reward"]) == (True, gold), friend
        assert (await shown("referral", user_id=new))["The Code You Used"] == f"It gave you {gold:,}g"
        quote = await api.get_quote(str(new), SERVICE, "eu", loyalty=True)
        assert (quote["loyalty_balance"], quote["loyalty_balance_used"]) == (gold, min(gold, price)), quote
        ranks = await shown("profile", user_id=new)  # the two are big enough to count for the next tier, and it says which ones do
        assert ranks["Completed"] == "2" and ranks["Next Tier"].endswith(f". {(await call(boss, 'GET', '/config'))['what_counts']}"), ranks
        history = await call(boss, "GET", f"/orders/{order_id}/history")
        ended = [one for one in history if one["to_value"] == "completed"]
        assert [one["transition_type"] for one in ended] == ["status", "step"] and {
            one["actor_display_name"] for one in ended
        } == {"Local Admin"}, ended

        booster = next(one for one in await call(boss, "GET", "/admin/boosters?page_size=100") if one["discord_id"] == str(boosts))
        sold = next(one for one in (await call(seller, "GET", "/advertiser/orders"))["orders"]
                    if one["order_number"] == booked["Order Number"])
        assert booked["Commission"].startswith(f"{sold['advertiser_cut']:,}g ("), booked
        # Both orders in one payment: the API takes ten calls about payments in a minute, and the team has made six.
        owed = {one["booster_discord_id"]: one for one in (await call(boss, "GET", "/booster-payments/queue"))["queue"]}[str(boosts)]
        shares = [one["payout_amount"] for one in owed["unpaid_orders"] if one["order_ids"][0] in (order_id, sold["id"])]
        assert len(shares) == 2, shares
        payment = await call(boss, "POST", "/booster-payments/initiate", json={
            "booster_id": booster["id"], "amount": sum(shares), "order_ids": [order_id, sold["id"]],
        })
        await call(boss, "POST", f"/booster-payments/{payment['id']}/mark-sent")
        assert (await api.confirm_booster_payment(str(boosts), payment["payment_code"]))["success"]
    print("OK /referral and /apply-referral without an account, the gold of both with the first order that the friend makes, and "
          "none with the one of an advertiser")
    return new, order_id


async def told_by(route, **which):
    """The notices of a kind that Discord was sent, with these values in them."""
    async with bot.api_client.session.get("http://127.0.0.1:8080/local/events") as response:
        response.raise_for_status()
        return [body for name, body in (await response.json())["told"] if name == route and which.items() <= body.items()]


async def check_dispute_with_balance():
    """An order that gold and balance paid: an admin opens its dispute for its customer, who has it as one of theirs and does not read which of
    them did it. It gives back the two, and the customer reads how in Discord, and whoever pays that there is gold to give. The order is cancelled after that: the balance does not come twice, and the gold comes with the receipt of every cancelled order."""
    import webhook_handlers

    api, part, alerts = bot.shared_api, 1_000, FakeChannel(60, "alerts")
    async with web_client() as web:
        (owner, page), (boss, _) = [await sign_in(web, one) for one in ("customer", "admin")]

        async def call(session, method, path, **body):
            async with web.request(method, path, headers=session, json=body or None) as response:
                assert response.status == 200, (path, response.status, await response.text())
                return await response.json()

        async def balance():
            return (await call(owner, "GET", "/customer/loyalty-balance"))["balance"]

        async def to_give(number):
            """How Refunds to Send lists it, for whoever only manages the payments."""
            return next(((one["how"], one["gold"]) for one in (await call(boss, "GET", "/admin/refunds"))["refunds"] if one["order_number"] == number), None)

        before = await balance()
        assert before >= part, "The gold of check_friend_reward did not arrive"
        order = await call(
            owner, "POST", "/orders/", service_id=SERVICE, character_name="Disputecheck", character_realm="Silvermoon", faction="horde", region="eu",
            use_loyalty_balance=True, loyalty_balance_amount=part,
        )
        number, gold = order["order_number"], order["total_gold"]
        try:
            assert await balance() == before - part
            # On the web: the API takes a few payments a minute from each address, and the bot has written down the ones of the other checks
            await call(boss, "POST", "/transactions", order_number=number, type="payment", gold_amount=gold, character_received="Localtest",
                       realm_received="Silvermoon", payment_code=order["verification_code"], arrived_before=0)
            dispute = await call(
                boss, "POST", "/operations/disputes", order_id=order["id"], category="timing", subject="Nobody came", description="They have waited for two days",
            )
            theirs = f"/disputes?dispute={dispute['id']}"
            assert (await call(boss, "GET", f"/orders/{order['id']}"))["open_dispute_id"] == dispute["id"]  # what its button opens there from now on
            assert dispute["id"] in [one["id"] for one in (await call(owner, "GET", "/operations/disputes/my"))["disputes"]]
            read, by_an_admin = [await call(who, "GET", f"/operations/disputes/{dispute['id']}") for who in (owner, boss)]
            assert read["opened_by"] is None and by_an_admin["opened_by"]["name"] == "Local Admin", (read, by_an_admin)
            assert ("Dispute Opened", theirs) in [
                (one["title"], one["url"]) for one in (await call(owner, "GET", "/notifications"))["notifications"]]
            private, = await told_by("notification", title="Dispute Opened", url=theirs)  # Discord has no ticket for it here
            assert private["discord_id"] == "900000000000000001" and "Local Admin" not in str(private), private
            async with web.post(f"/operations/disputes/{dispute['id']}/evidence", headers=owner, data=picture_form()) as response:
                assert response.status == 200, await response.text()  # they answer it
            listed = next(one for one in (await call(boss, "GET", "/operations/disputes"))["disputes"] if one["id"] == dispute["id"])
            assert listed["gives_back"] == {"gold": gold, "balance": part, "is_cancelled": False, "cancel_first": True, "is_recorded": True}, listed
            # Nobody does it yet: all of it goes back by cancelling it, or it would stay in the queue. Once somebody does, the dispute gives it
            answer = {"resolution_type": "full_refund", "resolution_notes": "They are right about it"}
            async with web.post(f"/operations/disputes/{dispute['id']}/resolve", headers=boss, json=answer) as response:
                assert response.status == 400 and "cancel it, and everything that its customer paid goes back" in await response.text(), await response.text()
            assert await balance() == before - part
            assert "error" not in await api.assign_booster(number, "900000000000000002", "in_progress", ADMIN)
            solved = await call(boss, "POST", f"/operations/disputes/{dispute['id']}/resolve", resolution_type="full_refund", resolution_notes="They are right about it")
            assert solved["refund_amount"] == gold + part and await balance() == before, solved
            its_page = await call(boss, "GET", f"/orders/{order['id']}")
            assert (its_page["gold_to_give"], its_page["open_dispute_id"]) == (gold, None), its_page  # until an admin writes it down there
            assert await to_give(number) == ("by_hand", gold)  # or in Transactions
            told, = await told_by("dispute-resolved", order_number=number)
            assert f"An admin gives you {gold:,}g in the game. {part:,}g of balance is in your account again." in told["for_customer"], told
            opens = {"title": "Gold to Give Back", "url": f"/admin/payments/transactions?refund={number}"}
            to_pay, = await told_by("admin-notice", **opens)
            with patch.object(Config, "GUILD_ID", 1), patch.object(bot, "get_guild", return_value=FakeGuild([alerts])), \
                    patch.object(Config, "SLA_ALERT_CHANNEL_ID", 60):
                request = SimpleNamespace(headers={"X-Bot-Key": Config.BOT_API_KEY}, json=AsyncMock(return_value=to_pay))
                assert b'"delivered": true' in (await webhook_handlers.handle_admin_notice(request)).body
            said, = alerts.sent
            assert said.content == f"<@&{Config.ADMIN_ROLE_ID}>" and f"{gold:,}g that a dispute gave back" in said.embed.description, said.embed.to_dict()
            assert f"{opens['url']})" in str(said.embed.to_dict()), said.embed.to_dict()
            bell = (await call(boss, "GET", "/notifications?page_size=100"))["notifications"]
            assert [one["message"] for one in bell if one["url"] == opens["url"]] == [said.embed.description], bell
        finally:
            await cancel(number)
        assert await balance() == before
        assert await told_by("admin-notice", **opens) == [to_pay]  # once
        order = await api.get_order(number)
        assert (order["refund"]["status"], order["refund"]["amount"]) == ("pending", gold), order
        assert await to_give(number) == ("receipt", gold)
        back = await call(boss, "POST", f"/orders/{order['id']}/refund/send", amount=gold)
        assert await to_give(number) == ("receipt", gold)  # until its customer says that they have it
        assert (await call(owner, "POST", f"/orders/{order['id']}/refund/confirm", code=back["code"]))["status"] == "refunded"
        assert (await api.get_order(number))["given_back"] == (await call(owner, "GET", f"/orders/lookup/{number}"))["given_back"] == gold
        assert await to_give(number) is None
    print("OK a dispute gives back the gold and the balance of an order, once, and its customer and whoever pays read it in Discord")


async def check_deleted_account(friend, order_id):
    """The friend of check_friend_reward, who only has Discord: an admin deletes them, their orders stay without them, the server is told to
    take them out without their name, their application goes from the channel of the staff, and a command of theirs finds somebody new."""
    from webhook_handlers import handle_application_result

    api, staff = bot.shared_api, FakeChannel(45, "applications")
    applied = await bot.applications_api.send_applications({
        "discord_id": str(friend), "discord_username": "Friendcheck", "character_name": "Friendcheck", "character_realm": "Silvermoon", "region": "EU",
        "experience_description": "I have played for ten years, in every raid", "hours_per_week": 10, "booster": {"specialties": ["raid"]},
    })
    assert applied and "booster" in applied, applied
    shown = await staff.send(content="Friendcheck wants to be a booster")
    assert await bot.applications_api.application_shown(False, applied["booster"]["application_id"], str(shown.id)) == "saved"
    async with web_client() as web:
        boss, _ = await sign_in(web, "admin")

        async def call(method, path):
            async with web.request(method, path, headers=boss) as response:
                assert response.status == 200, (path, response.status, await response.text())
                return await response.json()

        order = await call("GET", f"/orders/{order_id}")
        who, number = order["customer_id"], order["order_number"]
        # While they are suspended, the button of the staff does not approve them, and their application waits
        await call("POST", f"/admin/users/{who}/ban?ban=true")
        refused = await bot.applications_api.review_booster_application(applied["booster"]["application_id"], True, str(ADMIN))
        assert refused == {"error": "Their account is suspended, so they cannot be approved. You can reject the application."}, refused
        await call("POST", f"/admin/users/{who}/ban?ban=false")
        panel = await call("GET", "/transactions/stats/summary")
        asked = await call("GET", f"/admin/users/{who}/deletion")
        assert asked["open"] == [] and asked["has_history"] and asked["balance"] > 0, asked
        await call("DELETE", f"/admin/users/{who}")

        kept = await call("GET", f"/orders/{order_id}")
        assert (kept["customer_discord_username"], kept["character_name"], kept["total_gold"], kept["gold_paid"]) == (
            "Deleted user", "Deleted", order["total_gold"], order["gold_paid"]), kept
        assert kept["customer_id"] != who and await call("GET", "/transactions/stats/summary") == panel
        kick, = await told_by("user-kick", discord_id=str(friend))
        assert "Friendcheck" not in str(kick), kick
        *_, gone = await told_by("application-result", discord_message_id=str(shown.id))  # the last one: these ids begin again with each check
        request = SimpleNamespace(headers={"X-Bot-Key": Config.BOT_API_KEY}, json=AsyncMock(return_value=gone))
        with patch.object(Config, "BOOSTER_APPLICATIONS_CHANNEL_ID", staff.id), patch.object(bot, "get_guild", return_value=FakeGuild([staff], [])):
            assert (await handle_application_result(request)).status == 200
        assert shown.deleted and gone["discord_id"] is None, gone
        # The commands of the admins that show the order, and one of the person themselves
        for command, written in (("admin orders", ("completed",)), ("admin payments", (number,)), ("admin summary", ())):
            answer = (await invoke(command, "admin", *written)).followup.send.call_args.kwargs
            assert "Friendcheck" not in str(answer["embed"].to_dict()), answer
        assert (await api.get_order(number))["character_name"] == "Deleted"
        reply = (await invoke("profile", None, user_id=friend)).followup.send.call_args.kwargs["embed"]
        assert {field.name: field.value for field in reply.fields}["Total Orders"] == "0", reply.to_dict()
        new = await api.get_referral(SimpleNamespace(id=friend, name="Local Customer", display_avatar=None, avatar=None))
        assert new["used"] is None and not new["referrals"], new
    print("OK an account that is deleted leaves its orders as they were, without who it was, and whoever comes back is somebody new")


def labels(view):
    """Of its buttons, also of the ones that work after a restart."""
    return [getattr(one, "item", one).label for one in view.children]


async def check_raid_runs():
    """A run that an admin schedules on the web has one message in the channel of the runs, which follows it until it is cancelled,
    also after its raid is turned off. /raids shows it, and every list of services leads to it. The raid is one of its own, turned off
    at the end, and what it costs is what the API says: a sale may cover it."""
    from webhook_handlers import handle_raid_update

    api, cog = bot.shared_api, bot.get_cog("RaidsCog")
    channel = FakeChannel(77, "raids")
    guild = FakeGuild([channel], [], id=1)
    start = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=5)

    async with web_client() as web:
        boss, _ = await sign_in(web, "admin")

        async def call(method, path, status=200, session=boss, **body):
            async with web.request(method, path, headers=session, json=body or None) as response:
                assert response.status == status, (path, response.status, await response.text())
                return await response.json()

        async def told(number, times):
            """The backend tells the bot each time that the run changes. offline_bot.py has it: here it is given to the handler."""
            async with asyncio.timeout(10):
                while True:
                    async with bot.api_client.session.get("http://127.0.0.1:8080/local/events") as response:
                        sent = [body for route, body in (await response.json())["told"] if route == "raid-update" and body["run_number"] == number]
                    if len(sent) == times:
                        break
                    assert len(sent) < times, sent
                    await asyncio.sleep(0.25)
            request = SimpleNamespace(headers={"X-Bot-Key": Config.BOT_API_KEY}, json=AsyncMock(return_value=sent[-1]))
            assert (await handle_raid_update(request)).status == 200

        def message():
            """The one of this run. The other runs that come have theirs."""
            only, = [one for one in channel.sent if one.embed.title.startswith(f"RUN-{number} ")]
            return only

        def shows():
            return {field.name: field.value for field in message().embed.fields}

        with patch.object(Config, "RAIDS_CHANNEL_ID", channel.id), patch.object(bot, "get_guild", return_value=guild), \
                patch.object(type(bot), "user", guild.me):
            # A raid with runs is not deleted, so the one of an earlier check comes back
            on_sale = {"is_active": True, "raid_max_players": 30, "raid_prices": [
                {"kind": kind, "name": name, "price_eu": price}
                for kind, name, price in (("seat", "VIP", 1_200_000), ("seat", "Shared loot", 400_000), ("item", "Trinket", 200_000))
            ]}
            made = [one for one in await call("GET", "/services/all") if one["name"] == "Raid check"]
            raid = await call("PUT", f"/services/{made[0]['id']}", **on_sale) if made else await call(
                "POST", "/services", name="Raid check", category="RAID", description="For the bot check",
                game_id=(await api.fetch_games())[0]["id"], **on_sale,
            )
            vip, shared, trinket = raid["raid_prices"]
            offers = await call("GET", "/admin/raids/form")
            assert raid["id"] in [one["id"] for one in offers["raids"]], offers["raids"]
            leader = next(one for one in offers["boosters"] if one["name"] == "Local Booster")
            form = {
                "service_id": raid["id"], "region": "eu", "start_at": start.isoformat(), "seats": 8, "boosters": 20, "armor": "plate",
                "roles": {"tank": 2, "healer": 4, "mdps": 6, "rdps": 8},
                "leader": {"user_id": leader["id"], "character_class": "paladin", "spec": "protection"}, "sells": [
                    {"raid_price_id": vip["id"], "price": 1_300_000, "max_sold": 2}, {"raid_price_id": shared["id"], "price": shared["price_eu"]},
                    {"raid_price_id": trinket["id"], "price": trinket["price_eu"]},
                ],
            }
            await call("POST", "/admin/raids", 400, **{**form, "seats": 11})  # 31 people in a raid of 30
            run = await call("POST", "/admin/raids", **form)
            number = run["number"]
            await told(number, 1)
            async with web.get(f"/raids/{number}") as response:  # anybody, without an account
                page = await response.json()
            assert (page["seats_left"], page["sales"]) == (8, "open") and "Local Booster" not in str(page), page
            sold = {one["name"]: one for one in page["sells"]}
            assert [one["full_price"] for one in page["sells"]] == [1_300_000, 400_000, 200_000], page
            fields = shows()
            assert message().embed.title == f"RUN-{number} · {raid['name']}", message().embed.title
            assert f"<t:{int(start.timestamp())}:F>" in fields["When"] and fields["Seats"] == "8 of 8 left", fields
            assert f"{sold['VIP']['price']:,}g · 2 left" in fields["Seats for Sale"], fields
            assert labels(message().view) == ["Buy a seat", "Sign up", "My raid", "Manage", "See the run"]

            assert "Faction" not in fields
            run = await call("PUT", f"/admin/raids/{number}", **{**form, "seats": 10, "faction": "horde", "version": run["version"]})
            await told(number, 2)
            assert (shows()["Seats"], shows()["Faction"]) == ("10 of 10 left", "Only Horde")
            async with web_client() as sellers:  # nobody of the other one buys in it
                buyer, _ = await sign_in(sellers, "customer")
                async with sellers.post(f"/raids/{number}/seat", headers=buyer, json={
                    "price_id": page["sells"][1]["id"], "character_name": "Aliada", "character_realm": "Draenor", "character_class": "paladin", "faction": "alliance",
                    "expected_price": sold["Shared loot"]["price"], "expected_to_pay": sold["Shared loot"]["price"],
                }) as response:
                    assert (response.status, (await response.json())["detail"]) == (409, "This run is only for the Horde")
            later = start + timedelta(days=1)
            run = await call("POST", f"/admin/raids/{number}/move", start_at=later.isoformat(), version=run["version"])
            await told(number, 3)
            assert f"<t:{int(later.timestamp())}:F>" in shows()["When"]

            listed = {field.name: field.value for field in (await invoke("raids")).followup.send.call_args.kwargs["embed"].fields}
            mine = next(value for name, value in listed.items() if name.startswith(f"RUN-{number} · "))
            assert f"10 of 10 seats left · Plate · Only Horde · from **{sold['Shared loot']['price']:,}g**" in mine, listed

            event = await invoke("services")
            view = event.followup.send.call_args.kwargs["view"]
            event.data = {"values": ["RAID"]}
            await view.children[0].callback(event)
            said = next(field.value for field in event.edit_original_response.call_args.kwargs["embed"].fields if field.name == raid["name"])
            now = next(one["price_eu"] for one in await api.fetch_services() if one["id"] == raid["id"])
            assert said.startswith("From ") and f"**{now:,}g** EU" in said and "`/raids`" in said, said
            for name in ("order", "schedule"):
                event = await invoke(name)
                event.data = {"values": [raid["id"]]}
                await event.followup.send.call_args.kwargs["view"].children[0].callback(event)
                event.response.send_modal.assert_not_awaited()
                assert f"/raids?raid={raid['id']}" in event.response.send_message.call_args.args[0]

            # Turned off, its runs are in no list. This one can still be cancelled, and its message says both things
            await call("PUT", f"/services/{raid['id']}", is_active=False)
            await cog.follow_runs()
            assert labels(message().view) == ["Sales closed", "Sign up", "My raid", "Manage", "See the run"]
            assert f"RUN-{number} · " not in str((await invoke("raids")).followup.send.call_args.kwargs["embed"].to_dict())
            await call("POST", f"/admin/raids/{number}/cancel", version=run["version"])
            await told(number, 4)
            assert message().embed.description == "❌ Cancelled" and "Seats for Sale" not in shows()
            assert number not in [one["number"] for one in await api.get_raid_runs()]  # it needs nothing else
            await cog.follow_runs()
            assert message().embed.description == "❌ Cancelled"  # and there is no other one
    print("OK raid runs: scheduled, edited, moved and cancelled on the web, one message in Discord until it is over, /raids, and no order for a raid")


async def check_raid_boosters():
    """Who boosts in a run, from both sides against the real API: they sign up with the buttons of Discord and on the web, the leader answers
    in both, the private channel follows who goes, also when an admin gives the run to another leader, and each one reads once what the bot
    did not hear while it was off. So does the channel of the admins."""
    from run_buttons import RunButton

    api, cog, notices = bot.shared_api, bot.get_cog("RaidsCog"), bot.get_cog("NoticesCog")
    ids = {name: 900000000000000000 + n for name, n in (("booster", 2), ("booster2", 5), ("booster3", 6))}
    people = {name: FakeMember(ident, f"Local {name}") for name, ident in ids.items()}
    runs_channel, alerts = FakeChannel(78, "raids"), FakeChannel(60, "alerts")
    guild = FakeGuild([runs_channel, alerts], list(people.values()), id=1)

    def event(name, *values):
        return SimpleNamespace(
            user=people[name], client=bot, data={"values": list(values)}, response=AsyncMock(), followup=AsyncMock(),
            edit_original_response=AsyncMock(), guild=guild,
        )

    async def press_run(name, what, number):
        """A button of the message of the run. Returns what only they read."""
        click = event(name)
        await RunButton(what, number).callback(click)
        return click.followup.send.call_args.kwargs

    async def use(name, view, label=None, *values):
        """Press a button of what they read, or choose in its menu."""
        click = event(name, *values)
        await next(one for one in view.children if (one.label == label if label else isinstance(one, discord.ui.Select))).callback(click)
        return click

    async with web_client() as web, web_client() as leaders, web_client() as thirds:
        (boss, _), (leader, leaders_page), (third, _) = await sign_in(web, "admin"), await sign_in(leaders, "booster"), await sign_in(thirds, "booster3")

        async def call(method, path, session=boss, status=200, **body):
            async with web.request(method, path, headers=session, json=body or None) as response:
                assert response.status == status, (path, response.status, await response.text())
                return await response.json()

        async def bell(session, text):
            return [one["message"] for one in (await call("GET", "/notifications?page_size=100", session))["notifications"] if one["title"] == text]

        with patch.object(Config, "RAIDS_CHANNEL_ID", runs_channel.id), patch.object(bot, "get_guild", return_value=guild), \
                patch.object(type(bot), "user", guild.me), patch.object(Config, "SLA_ALERT_CHANNEL_ID", alerts.id), \
                patch.object(bot, "fetch_user", AsyncMock(side_effect=lambda ident: guild.members.get(ident) or FakeMember(ident))):
            raid = next(one for one in await call("GET", "/services/all") if one["name"] == "Raid check")
            await call("PUT", f"/services/{raid['id']}", is_active=True)
            who_leads = next(one for one in (await call("GET", "/admin/raids/form"))["boosters"] if one["name"] == "Local Booster")
            start = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=6)
            run = await call(
                "POST", "/admin/raids", service_id=raid["id"], region="eu", start_at=start.isoformat(), seats=8, boosters=2, armor="plate",
                leader={"user_id": who_leads["id"], "character_class": "paladin", "spec": "protection"},
                sells=[{"raid_price_id": raid["raid_prices"][0]["id"], "price": 1_000_000}],
            )
            number, name = run["number"], run["name"]
            await cog.follow_runs(number)
            assert not [room for room in guild.text_channels if room.name == f"raid-{number}"]  # its leader has nobody to talk to

            # One signs up in Discord, after reading what it pays, and the other one on the web
            reads = await press_run("booster2", "signup", number)
            share = (1_000_000 * 65 // 100 * 95 // 100) // 2 * 8
            offer = {field.name: field.value for field in reads["embed"].fields}
            assert offer["Your Payout"].startswith(f"About **{share:,}g** at least. 0 of 8") and offer["Leader"] == "Local Booster", offer
            # What its leader earns is for them and for the admins, on both sides. Nobody has told the leader's character yet
            leads = share + 1_000_000 * 65 // 100 * 5 // 100 * 8
            mine = await press_run("booster", "mine", number)
            assert mine["embed"].fields[2].value.startswith(f"About **{leads:,}g** at least"), mine["embed"].to_dict()
            assert labels(mine["view"]) == ["Add your character", "I can't come"], labels(mine["view"])

            async def of_the_leader(session):
                page = await call("GET", f"/booster/raids/{number}/crew", session)
                return page["leader_extra_bp"], page["pay"]["leader"]

            assert [await of_the_leader(one) for one in (leader, boss, third)] == [(500, leads)] * 2 + [(None, None)]
            # They have linked no character, so the form waits for their faction
            asks = (await use("booster2", reads["view"], None, "mage")).response
            assert asks.send_message.call_args.args[0].startswith("Choose your faction") and not asks.send_modal.called
            factions, click = next(one for one in reads["view"].children if getattr(one, "placeholder", "") == "Your faction"), event("booster2", "alliance")
            await factions.callback(click)
            form = click.response.send_modal.call_args.args[0]
            fill(form, character="Mago", realm="Draenor", spec="fire", killed="no", note="[Frost](https://evil.test) too")
            sends = event("booster2")
            await form.on_submit(sends)
            assert "You signed up for" in sends.followup.send.call_args.kwargs["content"], sends.followup.send.call_args
            page = await call(
                "PUT", f"/booster/raids/{number}/signup", third, character_name="Salva", character_realm="Draenor", character_class="priest", spec="holy",
                faction="horde",
            )
            assert page["me"]["status"] == "applied" and page["table"] is None and "Mago" not in str(page), page
            async with asyncio.timeout(10):  # the page of the leader, which is open, hears it at once
                while (message := await leaders_page.receive_json())["type"] != "raid_update" or message["data"] != {"run_number": number}:
                    pass
            waiting = {one["name"]: one["warnings"] for one in (await call("GET", f"/booster/raids/{number}/crew", leader))["table"] if one["status"] == "applied"}
            assert waiting == {name: ["Wears cloth, in a run of plate"] for name in ("Local Booster 2", "Local Booster 3")}, waiting

            # The leader accepts in Discord, and the channel opens with both
            table = await press_run("booster", "manage", number)
            second = next(option.value for option in table["view"].children[0].options if option.label.startswith("Local Booster 2 "))
            person = (await use("booster", table["view"], None, second)).response.edit_message.call_args.kwargs
            assert r"[Frost]\(https://evil.test) too" in [field.value for field in person["embed"].fields], person["embed"].to_dict()
            await use("booster", person["view"], "Accept")
            await cog.follow_runs(number)
            room, = [room for room in guild.text_channels if room.name == f"raid-{number}"]

            def inside():
                return {name for name, ident in ids.items() if room.overwrites_for(discord.Object(ident)).read_messages}

            pinned, = room.sent
            assert inside() == {"booster", "booster2"} and pinned.pinned and f"<@{ids['booster2']}> · Fire Mage · Mago-Draenor" in pinned.embed.description
            assert "1,000,000" not in str(pinned.embed.to_dict())

            # No webhook reached Discord: offline_bot.py kept them. The bot asks for what it did not hear, and says it once
            for _ in range(2):
                await notices.follow_notices_task.coro(notices)
            said = [message["embed"] for message in people["booster2"].dms if message["embed"].title.endswith(f"You Are in {name}")]
            async with web_client() as seconds:
                second_session, _ = await sign_in(seconds, "booster2")
                assert len(said) == 1 and await bell(second_session, f"You Are in {name}") == [said[0].description], said
            assert f"<t:{int(start.timestamp())}:f>" in said[0].description
            assert not [one for one in await api.get_unsaid_notices() if name in one["title"]]

            # On the web one takes the place of the other: there are two spots
            third_id = next(one["booster_id"] for one in (await call("GET", f"/booster/raids/{number}/crew", leader))["table"] if one["name"] == "Local Booster 3")
            await call("POST", f"/booster/raids/{number}/boosters/{third_id}/accept", leader, 409, instead_of=None)
            await call("POST", f"/booster/raids/{number}/boosters/{third_id}/accept", leader, instead_of=second)
            await cog.follow_runs(number)
            assert inside() == {"booster", "booster3"} and len(room.sent) == 1 and "Mago" not in room.sent[0].embed.description

            # They cannot come: the leader hears it, and the channel loses them
            mine = await press_run("booster3", "mine", number)
            asks = (await use("booster3", mine["view"], "I can't come")).response.edit_message.call_args.kwargs
            await use("booster3", asks["view"], "Yes, I can't come")
            await cog.follow_runs(number)
            assert inside() == {"booster"} and len(await bell(leader, f"Local Booster 3 Cannot Come to {name}")) == 1

            # An admin gives it to the one who was taken out. The leader of before was named and never signed up: the channel loses them too
            await call("POST", f"/booster/raids/{number}/leader", user_id=second, keep=False)
            await cog.follow_runs(number)
            assert inside() == {"booster2"}, inside()
            assert await of_the_leader(leader) == (None, None)  # they do not lead it any more
            async with web.get(f"/raids/{number}") as response:  # and a customer who plays Horde reads how they get in with this one
                page = await response.json()
            assert page["leader_faction"] == "alliance" and list(page["gets_in"]) == ["horde"] and "Group Finder" in page["gets_in"]["horde"], page
            assert {field.name: field.value for field in room.sent[0].embed.fields}["Faction of the Leader"] == "Alliance"

            # That one cannot come either: the channel of the admins says it once, and nobody had told it to the bot
            mine = await press_run("booster2", "mine", number)
            asks = (await use("booster2", mine["view"], "I can't come")).response.edit_message.call_args.kwargs
            await use("booster2", asks["view"], "Yes, I can't come")
            for _ in range(2):
                await notices.follow_notices_task.coro(notices)
            await cog.follow_runs(number)
            said, = [message.embed for message in alerts.sent if name in message.embed.title]
            assert inside() == set() and said.title == f"{name} Has No Leader" and f"/admin/raids/{number})" in str(said.to_dict()), said.to_dict()
            page = await call(
                "PUT", f"/booster/raids/{number}/signup", leader, character_name="Cruzada", character_realm="Draenor", character_class="paladin", spec="holy",
                faction="horde",
            )
            assert page["me"]["status"] == "applied", page["me"]

            run = next(one for one in (await call("GET", "/admin/raids"))["runs"] if one["number"] == number)
            await call("POST", f"/admin/raids/{number}/cancel", version=run["version"])
            await cog.follow_runs(number)
            assert not room.deleted and room.sent[0].embed.description.startswith("❌ Cancelled")  # it is deleted a day later
            await call("PUT", f"/services/{raid['id']}", is_active=False)
            await notices.follow_notices_task.coro(notices)
            assert [message["embed"].title for message in people["booster"].dms if name in message["embed"].title] == [
                f"👑 You Lead {name}", f"↩️ Local Booster 3 Cannot Come to {name}", f"↩️ Out of {name}", f"❌ {name} Is Cancelled",
            ]
    print("OK raid boosters: signed up on both sides, accepted in Discord, swapped on the web, out with a button, another leader, one channel "
          "with who goes, and each notice once after the bot was off, for the admins too")


async def check_raid_seats():
    """The seat of a customer, from both sides against the real API: one buys it with the buttons of Discord and another one on the web, and
    the last one is of who is confirmed first. An admin makes room and confirms the other one with a command, its payment ticket closes and the
    channel of the run lets them in. One cancels in Discord, and the run is cancelled with the other one: everything comes back, and each one
    reads it once although the bot was off."""
    from run_buttons import RunButton

    api, cog, notices = bot.shared_api, bot.get_cog("RaidsCog"), bot.get_cog("NoticesCog")
    ids = {"customer": 900000000000000001, "booster4": 900000000000000007, "admin": ADMIN}
    people = {name: FakeMember(ident, f"Local {name}") for name, ident in ids.items()}
    for who in people.values():
        who.avatar = None
    runs_channel, alerts, payments = FakeChannel(79, "raids"), FakeChannel(61, "alerts"), FakeChannel(45, "payments")
    guild = FakeGuild([runs_channel, alerts, payments], list(people.values()), id=1)

    def event(name, *values):
        return SimpleNamespace(
            user=people[name], client=bot, data={"values": list(values)}, response=AsyncMock(), followup=AsyncMock(),
            edit_original_response=AsyncMock(), guild=guild,
        )

    async def press_run(name, what, number):
        """A button of the message of the run. Returns what only they read."""
        click = event(name)
        await RunButton(what, number).callback(click)
        return click.followup.send.call_args.kwargs

    async def use(name, view, label):
        click = event(name)
        await next(one for one in view.children if getattr(one, "label", None) == label).callback(click)
        return click

    async def buy_in_discord(number, seat):
        """From the button to the order. Returns its number, or why it was not sold."""
        reads = await press_run("customer", "seat", number)
        if "view" not in reads:
            return reads["content"]
        for asks, value in (("Type of seat", seat), ("Your class", "paladin"), ("Your faction", "horde")):
            menu = next(one for one in reads["view"].children if isinstance(one, discord.ui.Select) and one.placeholder == asks)
            menu._values = [value]
            await menu.callback(event("customer", value))
        form = (await use("customer", reads["view"], "Next")).response.send_modal.call_args.args[0]
        fill(form, character="Compra", realm="Draenor")
        sends = event("customer")
        await form.on_submit(sends)
        review = sends.followup.send.call_args.kwargs
        assert review["embed"].title == "Review Your Seat", review["embed"].to_dict()
        how = {field.name: field.value for field in review["embed"].fields}["How You Get In"]  # it is what the page says too
        assert how.startswith("It has no leader yet.") and "Group Finder" in how, how
        confirms = await use("customer", review["view"], "Order for 1,000,000g")
        made = confirms.edit_original_response.call_args.kwargs["embed"]
        return re.search(r"WOW-\d+", made.description)[0]

    async with web_client() as web, web_client() as others:
        (boss, _), (other, _) = await sign_in(web, "admin"), await sign_in(others, "booster4")

        async def call(method, path, session=boss, status=200, **body):
            async with web.request(method, path, headers=session, json=body or None) as response:
                assert response.status == status, (path, response.status, await response.text())
                return await response.json()

        def sale_button():
            return next(one.label for one in (getattr(one, "item", one) for one in runs_channel.sent[-1].view.children))

        with patch.object(Config, "RAIDS_CHANNEL_ID", runs_channel.id), patch.object(bot, "get_guild", return_value=guild), \
                patch.object(Config, "GUILD_ID", 1), patch.object(Config, "WFPAYMENT_CATEGORY_ID", payments.id), \
                patch.object(type(bot), "user", guild.me), patch.object(Config, "SLA_ALERT_CHANNEL_ID", alerts.id), \
                patch("cogs.tickets.asyncio.sleep", AsyncMock()), \
                patch.object(bot, "fetch_user", AsyncMock(side_effect=lambda ident: guild.members.get(ident) or FakeMember(ident))):
            raid = next(one for one in await call("GET", "/services/all") if one["name"] == "Raid check")
            await call("PUT", f"/services/{raid['id']}", is_active=True)
            start = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=6)
            run = await call(
                "POST", "/admin/raids", service_id=raid["id"], region="eu", start_at=start.isoformat(), seats=1, boosters=2, armor="plate",
                sells=[{"raid_price_id": raid["raid_prices"][0]["id"], "price": 1_000_000}],
            )
            number, name, line = run["number"], run["name"], run["sells"][0]["id"]
            seat = {
                "price_id": line, "character_name": "Weber", "character_realm": "Draenor", "character_class": "paladin", "faction": "horde",
                "expected_price": 1_000_000, "expected_to_pay": 1_000_000,
            }
            try:
                await cog.follow_runs(number)
                assert sale_button() == "Buy a seat"

                # One in each side. Whoever says that they paid holds the only seat, and the other one does not send the gold
                mine = await buy_in_discord(number, line)
                ticket = next(made["channel"] for made in guild.created if made["name"] == f"payment-{mine.lower()}")
                assert "Your Seat" in str(ticket.sent[0].embed.to_dict()) and name in str(ticket.sent[0].embed.to_dict())
                theirs = await call("POST", f"/raids/{number}/seat", other, **seat)
                await call("POST", f"/orders/{theirs['id']}/submit-payment", other)
                assert "do not send the gold yet" in (await press_run("customer", "mine", number))["embed"].description
                assert (await api.get_payment(mine))["hold"] is True
                # offline_bot.py kept what the backend said to the ticket: the pass of every minute says it, once
                tickets = bot.get_cog("BoosterCog")
                with patch("cogs.tickets._is_new", return_value=False):
                    for _ in range(2):
                        await tickets.check_payment_tickets_task.coro(tickets)
                said = [message for message in ticket.sent if message.embed]
                assert [message.embed.title for message in said[1:]] == ["Wait, Do Not Send the Gold Yet"], [message.embed.title for message in said]
                assert [one.item.label for one in said[-1].view.children] == ["I Sent the Gold"]  # they can have made the trade before they read it
                await cog.follow_runs(number)
                assert sale_button() == "Full"
                await call("POST", f"/admin/orders/{theirs['id']}/confirm-payment", payment_code=theirs["verification_code"], left=theirs["total_gold"])
                assert (await api.get_order(mine))["status"] == "cancelled"
                assert (await press_run("customer", "mine", number))["content"].startswith(f"You have no seat in **{name}**")

                # An admin makes room in Discord. They buy again, and the gold is written down with the command
                table = await press_run("admin", "manage", number)
                form = (await use("admin", table["view"], "Seats")).response.send_modal.call_args.args[0]
                fill(form, how_many="2")
                await form.on_submit(event("admin"))
                mine = await buy_in_discord(number, line)
                paid = await call("GET", f"/orders/{(await api.get_order(mine))['id']}")
                ticket = next(made["channel"] for made in guild.created if made["name"] == f"payment-{mine.lower()}")
                said = await invoke("admin confirm", "admin", mine, 1_000_000, "Bank", "Draenor", "trade", None, paid["verification_code"])
                assert "the seat is reserved" in said.followup.send.call_args.kwargs["embed"].description
                await cog.follow_runs(number)
                await asyncio.gather(*tickets._cleanup_tasks)
                room, = [room for room in guild.text_channels if room.name == f"raid-{number}"]
                inside = {who for who, ident in ids.items() if room.overwrites_for(discord.Object(ident)).read_messages}
                assert ticket.deleted and inside == {"customer", "booster4"} and "Compra-Draenor" in room.sent[0].embed.description, inside
                assert "1,000,000" not in str(room.sent[0].embed.to_dict()) and (await api.get_order(mine))["discord_channel_id"] is None

                # Neither is work for a booster, and no list of the bot has them
                working = [one["order_number"] for status in ("confirmed", "in_progress") for one in await api.list_orders(status=status, limit=200)]
                assert not {mine, theirs["order_number"]} & set(working)

                # One cancels in time with the button. The other one goes with the run, and an admin reads once whose gold goes back
                shown = await press_run("customer", "mine", number)
                asks = (await use("customer", shown["view"], "Cancel seat")).response.edit_message.call_args.kwargs
                assert "1,000,000g back in the game" in asks["content"], asks["content"]
                await use("customer", asks["view"], "Yes, cancel my seat")
                run = next(one for one in (await call("GET", "/admin/raids"))["runs"] if one["number"] == number)
                await call("POST", f"/admin/raids/{number}/cancel", version=run["version"])
                for order_number in (mine, theirs["order_number"]):
                    order = await api.get_order(order_number)
                    assert (order["status"], order["refund"]["status"], order["refund"]["amount"]) == ("cancelled", "pending", 1_000_000), order
                for _ in range(2):  # offline_bot.py kept every webhook: the bot asks for what it did not hear
                    await notices.follow_notices_task.coro(notices)
                titles = {who: [message["embed"].title for message in people[who].dms] for who in ("customer", "booster4")}
                assert titles["booster4"] == ["🎟️ Seat Reserved", f"❌ {name} Is Cancelled"], titles
                assert titles["customer"] == [
                    "✋ Wait, Do Not Send the Gold Yet", "❌ Do Not Send the Gold", "🎟️ Seat Reserved", "❌ Seat Cancelled",
                ], titles
                assert [message.embed.title for message in alerts.sent].count("Gold to Give Back") == 2
                await cog.follow_runs(number)
                assert not room.overwrites_for(discord.Object(ids["customer"])).read_messages
                # The receipts, so that nobody waits for their gold after this
                for order_number, session in ((mine, None), (theirs["order_number"], other)):
                    order = await api.get_order(order_number)
                    back = await call("POST", f"/orders/{order['id']}/refund/send", amount=1_000_000)
                    status, _ = await api.confirm_refund(order_number, order["customer_discord_id"], back["code"])
                    assert status == 200, status
            finally:
                await call("PUT", f"/services/{raid['id']}", is_active=False)
    print("OK raid seats: bought on both sides, the last one is of who is confirmed first, room for one more, "
          "reserved with its ticket closed, cancelled by its customer and with its run, and each notice once")


async def check_gold_of_a_run():
    """An admin who boosts too leaves the gold of a run where they signed up to another one, and does not boost in the run of a seat that they
    confirmed: the command, the button and the web say the same. Local Booster 4 is an admin for a moment, and Local Admin the owner."""
    from run_buttons import RunButton

    api, who = bot.shared_api, 900000000000000007
    async with web_client() as web, web_client() as theirs, web_client() as others:
        (boss, _), (helper, _), (buyer, _) = await sign_in(web, "admin"), await sign_in(theirs, "booster4"), await sign_in(others, "customer")

        async def call(method, path, session=boss, status=200, **body):
            async with web.request(method, path, headers=session, json=body or None) as response:
                assert response.status == status, (path, response.status, await response.text())
                return await response.json()

        async def in_the_server(admin):
            async with web.post(f"/local/server-admin/booster4?admin={str(admin).lower()}", headers={
                "Origin": "http://127.0.0.1:13000", "X-Local-Demo": "1",
            }) as response:
                assert response.status == 200, await response.text()

        async def confirms(order):
            """/admin confirm, and what it answers."""
            written = (order["order_number"], order["total_gold"], "Bank", "Draenor", "trade", None, order["verification_code"])
            answer = (await invoke("admin confirm", "admin", *written, user_id=who)).followup.send.call_args
            return answer.args[0] if answer.args else answer.kwargs["embed"].description

        async def presses(what, number, part="content"):
            click = SimpleNamespace(user=FakeMember(who, "Local Booster 4"), client=bot, data={}, response=AsyncMock(), followup=AsyncMock(), guild=None)
            await RunButton(what, number).callback(click)
            return click.followup.send.call_args.kwargs[part]

        async def scheduled():
            """A run with a seat whose customer says that it is paid."""
            run = await call("POST", "/admin/raids", service_id=raid["id"], region="eu", start_at=start, seats=1, boosters=3, sells=sells)
            line = {"price_id": run["sells"][0]["id"]}
            price = await call("POST", f"/raids/{run['number']}/seat/price", buyer, **line)
            order = await call("POST", f"/raids/{run['number']}/seat", buyer, **line, **{
                "character_name": "Weber", "character_realm": "Draenor", "character_class": "paladin", "faction": "horde",
                "expected_price": price["price"], "expected_to_pay": price["to_pay"]})
            await call("POST", f"/orders/{order['id']}/submit-payment", buyer)
            return run, order

        plays = {"character_name": "Cuatro", "character_realm": "Draenor", "character_class": "mage", "spec": "fire", "faction": "horde"}
        raid = next(one for one in await call("GET", "/services/all") if one["name"] == "Raid check")
        await call("PUT", f"/services/{raid['id']}", is_active=True)
        start = (datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=8)).isoformat()
        sells, made = [{"raid_price_id": raid["raid_prices"][0]["id"], "price": 100_000}], []
        ident = (await call("GET", "/auth/me", helper))["id"]
        await in_the_server(admin=True)
        try:
            await call("PATCH", f"/admin/users/{ident}/permissions", permissions=["MANAGE_ORDERS", "MANAGE_PAYMENTS"])
            # They confirm the seat, so they do not boost in it
            first, seat = await scheduled()
            made.append((first["number"], seat))
            assert "the seat is reserved" in await confirms(seat)
            why = f"You said that a seat of {first['name']} was paid, so somebody else boosts in it"
            assert await presses("signup", first["number"]) == why
            assert (await call("PUT", f"/booster/raids/{first['number']}/signup", helper, 409, **plays))["detail"] == why
            named = {"user_id": ident, "character_class": "mage", "spec": "fire"}
            assert (await call("POST", f"/booster/raids/{first['number']}/leader", status=403, **named))["detail"] == why.replace("You", "Local Booster 4")
            # And where they signed up, another admin confirms it
            second, seat = await scheduled()
            made.append((second["number"], seat))
            await call("PUT", f"/booster/raids/{second['number']}/signup", helper, **plays)
            why = f"You boost in {second['name']}, or signed up for it: another admin, or the owner, writes down the gold and the price of its seats."
            assert await confirms(seat) == why
            shown = {field.name: field.value for field in (await presses("manage", second["number"], "embed")).fields}
            assert shown["For Another Admin"] == why and seat["order_number"] in shown["Payments"] and "/admin" not in shown["Payments"], shown
            code = {"payment_code": seat["verification_code"], "left": seat["total_gold"]}
            assert (await call("POST", f"/admin/orders/{seat['id']}/confirm-payment", helper, 403, **code))["detail"] == why
            assert (await call("GET", f"/orders/{seat['id']}", helper))["another_writes"] == why
            await call("POST", f"/admin/orders/{seat['id']}/confirm-payment", **code)
        finally:
            for number, seat in made:  # cancelled, and nobody waits for their gold after this
                run = next(one for one in (await call("GET", "/admin/raids"))["runs"] if one["number"] == number)
                await call("POST", f"/admin/raids/{number}/cancel", version=run["version"])
                if paid := (await api.get_order(seat["order_number"]))["gold_paid"]:
                    back = await call("POST", f"/orders/{seat['id']}/refund/send", amount=paid)
                    assert (await api.confirm_refund(seat["order_number"], "900000000000000001", back["code"]))[0] == 200
            await in_the_server(admin=False)
            await call("PUT", f"/services/{raid['id']}", is_active=False)
    print("OK The gold of a raid run: who boosts in it leaves it to another admin, and who confirmed a seat does not sign up, in Discord and on the web")


async def check_raid_night():
    """A whole run against the real API, from the day it is scheduled to its last payout, with each step on one side or the other: the leader
    starts it and says how it went in Discord, a customer and a booster do not agree, the leader corrects it on the web, and an admin closes it
    in Discord with another amount. What goes back has its receipt, Booster Payouts pays the run at once, and a dispute gives back a bit more."""
    from cogs.order_export import OrderExportCog
    from run_buttons import RunButton

    api, cog, notices = bot.shared_api, bot.get_cog("RaidsCog"), bot.get_cog("NoticesCog")
    ids = {
        "customer": 900000000000000001, "booster4": 900000000000000007, "booster": 900000000000000002, "booster2": 900000000000000005,
        "booster3": 900000000000000006, "admin": ADMIN,
    }
    people = {name: FakeMember(ident, f"Local {name}", role_ids=(Config.BOOSTER_ROLE_ID,)) for name, ident in ids.items()}
    runs_channel, alerts = FakeChannel(80, "raids"), FakeChannel(62, "alerts")
    guild = FakeGuild([runs_channel, alerts], list(people.values()), id=1)

    def event(name, *values):
        return SimpleNamespace(
            user=people[name], client=bot, data={"values": list(values)}, response=AsyncMock(), followup=AsyncMock(),
            edit_original_response=AsyncMock(), guild=guild,
        )

    async def press_run(name, what, number):
        click = event(name)
        await RunButton(what, number).callback(click)
        return click.followup.send.call_args.kwargs

    async def use(name, view, label, *chosen):
        """Choose in the menu, press a button, and what they read then: another step, or the table of the run."""
        if chosen:
            await next(one for one in view.children if isinstance(one, discord.ui.Select)).callback(event(name, *chosen))
        click = event(name)
        await next(one for one in view.children if getattr(getattr(one, "item", one), "label", None) == label).callback(click)
        assert not click.followup.send.called, click.followup.send.call_args
        if click.response.send_modal.called:
            return click.response.send_modal.call_args.args[0]
        shown = click.response.edit_message if click.response.edit_message.called else click.edit_original_response
        return shown.call_args.kwargs

    async def sends(name, form, **written):
        fill(form, **written)
        click = event(name)
        await form.on_submit(click)
        shown = click.response.edit_message if click.response.edit_message.called else click.edit_original_response
        return shown.call_args.kwargs if shown.called else click.followup.send.call_args.kwargs

    def of(option_list, start):
        return next(option.value for option in option_list.options if option.label.startswith(start))

    def fields(shown):
        return {field.name: field.value for field in shown["embed"].fields}

    async with web_client() as web, web_client() as sellers, web_client() as others, web_client() as leaders, web_client() as seconds, web_client() as thirds:
        boss, buyer, other, leader, second, third = [(await sign_in(page, profile))[0] for page, profile in (
            (web, "admin"), (sellers, "customer"), (others, "booster4"), (leaders, "booster"), (seconds, "booster2"), (thirds, "booster3"))]

        async def call(method, path, session=boss, status=200, **body):
            async with web.request(method, path, headers=session, json=body or None) as response:
                assert response.status == status, (path, response.status, await response.text())
                return await response.json()

        with patch.object(Config, "RAIDS_CHANNEL_ID", runs_channel.id), patch.object(bot, "get_guild", return_value=guild), \
                patch.object(Config, "GUILD_ID", 1), patch.object(type(bot), "user", guild.me), patch.object(Config, "SLA_ALERT_CHANNEL_ID", alerts.id), \
                patch.object(bot, "fetch_user", AsyncMock(side_effect=lambda ident: guild.members.get(ident) or FakeMember(ident))):
            raid = next(one for one in await call("GET", "/services/all") if one["name"] == "Raid check")
            await call("PUT", f"/services/{raid['id']}", is_active=True)
            who_leads = next(one for one in (await call("GET", "/admin/raids/form"))["boosters"] if one["name"] == "Local Booster")
            now = datetime.now(timezone.utc).replace(microsecond=0)
            vip, shared, trinket = [price["id"] for price in raid["raid_prices"]]
            run = await call(
                "POST", "/admin/raids", service_id=raid["id"], region="eu", start_at=(now + timedelta(minutes=50)).isoformat(),
                sales_close_at=(now + timedelta(minutes=40)).isoformat(), cancel_until=(now + timedelta(minutes=30)).isoformat(), seats=2, boosters=3,
                leader={"user_id": who_leads["id"], "character_class": "paladin", "spec": "protection"},
                sells=[{"raid_price_id": vip, "price": 1_000_000}, {"raid_price_id": shared, "price": 400_000}, {"raid_price_id": trinket, "price": 200_000}],
            )
            number, name, lines = run["number"], run["name"], {one["name"]: one["id"] for one in run["sells"]}
            for session, character, plays, spec in ((second, "Mago", "mage", "fire"), (third, "Salva", "priest", "holy")):
                await call("PUT", f"/booster/raids/{number}/signup", session, character_name=character, character_realm="Draenor", character_class=plays, spec=spec, faction="alliance")
            for row in (await call("GET", f"/booster/raids/{number}/crew", leader))["table"]:
                if row["status"] == "applied":
                    await call("POST", f"/booster/raids/{number}/boosters/{row['booster_id']}/accept", leader, instead_of=None)
            orders = {}
            for who, session, character, seat, item, price in (
                ("customer", buyer, "Compra", "VIP", "Trinket", 1_200_000), ("booster4", other, "Weber", "Shared loot", None, 400_000),
            ):
                orders[who] = await call(
                    "POST", f"/raids/{number}/seat", session, price_id=lines[seat], item_id=item and lines[item], character_name=character, character_realm="Draenor",
                    character_class="paladin", faction="horde", expected_price=price, expected_to_pay=price,
                )
                await call("POST", f"/orders/{orders[who]['id']}/submit-payment", session)
                await call("POST", f"/admin/orders/{orders[who]['id']}/confirm-payment", payment_code=orders[who]["verification_code"], left=price)
            await cog.follow_runs(number)
            room, = [room for room in guild.text_channels if room.name == f"raid-{number}"]

            # An admin named its leader without a character, who writes it in Discord. A note is for the leader, so nobody asks them for one
            asks = await use("booster", (await press_run("booster", "mine", number))["view"], "Add your character")
            chooses, factions = [one for one in asks["view"].children if isinstance(one, discord.ui.Select)]
            await factions.callback(event("booster", "alliance"))
            click = event("booster", "paladin")
            await chooses.callback(click)
            form = click.response.send_modal.call_args.args[0]
            assert form.note is None
            await sends("booster", form, character="Cruzada", realm="Draenor", spec="protection", killed="no")
            mine = await press_run("booster", "mine", number)
            assert "Cruzada-Draenor" in fields(mine)["You Play"] and labels(mine["view"]) == ["Edit", "I can't come"], fields(mine)

            # Its two customers play Horde, and the leader does not. The leader reads who they are, and each of them how they get in
            table = await press_run("booster", "manage", number)
            not_invited = fields(table)["May Not Be Invited"]
            assert not_invited.splitlines()[1:] == ["Compra-Draenor", "Weber-Draenor"] and "Group Finder" in not_invited, not_invited
            seat = fields(await press_run("customer", "mine", number))["Leader"]
            assert seat.startswith("Local Booster. Its leader plays Alliance and you Horde") and "BattleTag friends" in seat, seat
            assert (await call("GET", f"/raids/{number}/seat", other))["seat"]["gets_in"] in seat

            # Its leader starts it in Discord without somebody, who comes later and is taken back on the web
            asks = await use("booster", table["view"], "Start")
            menu = next(one for one in asks["view"].children if isinstance(one, discord.ui.Select))
            late = of(menu, "Local Booster 3")
            table = await use("booster", asks["view"], "Start the run", late)
            assert table["embed"].color == looks.RUN["in_progress"].color, table["embed"].to_dict()
            assert {(await api.get_order(order["order_number"]))["status"] for order in orders.values()} == {"in_progress"}
            await call("POST", f"/raids/{number}/seat/cancel", buyer, 409)
            await cog.follow_runs(number)
            assert labels(runs_channel.sent[-1].view) == ["Sign up", "My raid", "Manage", "See the run"], labels(runs_channel.sent[-1].view)
            assert not room.overwrites_for(discord.Object(ids["booster3"])).read_messages
            await call("POST", f"/booster/raids/{number}/boosters/{late}/accept", leader, instead_of=None)

            # The roster for the addon has everybody, with the character of each one
            export = event("booster")
            with patch.object(bot, "get_cog", side_effect=lambda cog_name: None if cog_name == "CharactersCog" else bot.cogs.get(cog_name)):
                await OrderExportCog.roster_export.callback(OrderExportCog(bot), export, name)
            text = fields(export.followup.send.call_args.kwargs)["Code"]
            going = json.loads(base64.b64decode(text.removeprefix("```\n[IBRoster:1]").removesuffix("\n```")))["players"]
            assert {one["name"] for one in going} >= {"Mago", "Salva", "Compra", "Weber"}, going
            assert {one["faction"] for one in going if one["role"] == "customer"} == {"horde"} and {one["faction"] for one in going if one["role"] != "customer"} == {"alliance"}, going

            # How it went, in Discord. Somebody leaves and is back while it is written: that report is refused, and the table is the one of now
            async def tells(table):
                asks = await sends("booster", await use("booster", table["view"], "Say how it went"), how_many_died="6", how_many_are="8", note="We were tired")
                asks = await use("booster", asks["view"], "Next", late)
                asks = await use("booster", asks["view"], "Next")
                menu = next(one for one in asks["view"].children if isinstance(one, discord.ui.Select))
                asks = await use("booster", asks["view"], "Next", of(menu, "Trinket"))
                assert fields(asks)["Did Not Finish"] == "Local Booster 3" and "it did not drop" in fields(asks)["Items"], fields(asks)
                return asks

            asks = await tells(await press_run("booster", "manage", number))
            await call("POST", f"/booster/raids/{number}/withdraw", third)
            await call("POST", f"/booster/raids/{number}/boosters/{late}/accept", leader, instead_of=None)
            click = event("booster")
            await next(one for one in asks["view"].children if one.label == "Send the report").callback(click)
            assert click.followup.send.call_args.kwargs["content"].startswith(f"Somebody has changed {name} meanwhile"), click.followup.send.call_args
            table = click.edit_original_response.call_args.kwargs
            assert table["embed"].color == looks.RUN["in_progress"].color, table["embed"].to_dict()

            # Two do not agree, one on each side, and it is corrected on the web
            asks = await tells(table)
            table = await use("booster", asks["view"], "Send the report")
            assert table["embed"].color == looks.RUN["reported"].color
            for _ in range(2):  # offline_bot.py kept every webhook: the bot asks for what it did not hear, and says it once
                await notices.follow_notices_task.coro(notices)
            said = [message for message in people["customer"].dms if message["embed"].title.endswith(f"How {name} Went")]
            assert len(said) == 1 and "6 of 8 bosses died. Your item did not drop" in said[0]["embed"].description, said
            click = event("customer")
            await said[0]["view"].children[0].callback(click)
            await sends("customer", click.response.send_modal.call_args.args[0], objection="[It dropped](https://evil.test) for somebody else")
            await call("POST", f"/raids/{number}/seat/wrong", buyer, 409, objection="Again")
            assert (await call("POST", f"/booster/raids/{number}/wrong", third, objection="I was there"))["can_object"] is False
            page = await call("GET", f"/booster/raids/{number}/crew", leader)
            report = {
                "version": page["version"], "bosses_killed": 6, "bosses_total": 8, "note": "We were tired",
                "finished": [row["booster_id"] for row in page["table"] if row["status"] == "finished"],
                "seats": [{"seat_id": one["seat_id"], "came": True, "item": one["item_result"]} for one in page["customers"]],
            }
            assert page["closing"] is None
            old = report | {"version": page["version"] - 1}
            await call("PUT", f"/booster/raids/{number}/report", leader, 409, **old)
            await call("PUT", f"/booster/raids/{number}/report", leader, **report)

            # An admin reads it in Discord, writes another amount for one seat, and closes it. Then nobody can write anything more
            table = await press_run("admin", "manage", number)
            closing = await use("admin", table["view"], "Close the run")
            shown = fields(closing)
            assert "450,000g of 1,200,000g" in shown["Goes Back"] and "100,000g of 400,000g" in shown["Goes Back"], shown
            assert r"[It dropped]\(https://evil.test) for somebody else" in shown["Look at This"] and "I was there" in shown["Look at This"], shown
            which = await use("admin", closing["view"], "Change what goes back")
            menu = next(one for one in which["view"].children if isinstance(one, discord.ui.Select))
            click = event("admin", of(menu, "Weber-Draenor"))
            await menu.callback(click)
            closing = await sends("admin", click.response.send_modal.call_args.args[0], amount="150,000")
            # 750,000 and 250,000 stay: 65% of each one, 5% of that for its leader, and the rest for the two who finished it
            leads, share = 231_562 + 24_375 + 77_187 + 8_125, 231_562 + 77_187
            assert f"👑 Local Booster · {leads:,}g\nLocal Booster 2 · {share:,}g" in fields(closing)["Each One Earns"], fields(closing)
            sure = await use("admin", closing["view"], "Close it")
            table = await use("admin", sure["view"], "Yes, close it")
            assert table["embed"].color == looks.RUN["completed"].color
            shown = fields(table)
            assert "6 of 8 bosses died" in shown["How It Went"] and "450,000g to give back with `/admin refund`" in shown["Payments"], shown
            await call("PUT", f"/booster/raids/{number}/report", leader, 409, **report)
            for who, back, price in (("customer", 450_000, 750_000), ("booster4", 150_000, 250_000)):
                order = await api.get_order(orders[who]["order_number"])
                assert (order["status"], order["total_gold"], order["refund"]["status"], order["refund"]["amount"]) == ("completed", price, "pending", back), order
            await cog.follow_runs(number)
            assert "Completed" in runs_channel.sent[-1].embed.description and labels(runs_channel.sent[-1].view) == ["See the run"]

            # Each one hears it once. A booster opens the run and not the orders of its customers
            for _ in range(2):
                await notices.follow_notices_task.coro(notices)
            over = {who: [message["embed"].description for message in people[who].dms if message["embed"].title.endswith(f"{name} Is Over")] for who in ids}
            assert {who: len(said) for who, said in over.items()} == {"customer": 1, "booster4": 1, "booster": 1, "booster2": 1, "booster3": 0, "admin": 0}, over
            assert f"You earn {share:,}g" in over["booster2"][0] and "450,000g goes back to you" in over["customer"][0], over
            await call("GET", f"/orders/{orders['customer']['id']}", second, 403)
            assert "1,200,000" not in str(await call("GET", f"/booster/raids/{number}/crew", second))
            await call("POST", "/customer/reviews", buyer, order_id=orders["customer"]["id"], rating=5)

            # The receipt of what went back, and then a dispute gives back a bit more: the boosters keep their share
            async def gives_back(who, gold):
                back = await call("POST", f"/orders/{orders[who]['id']}/refund/send", amount=gold)
                status, _ = await api.confirm_refund(orders[who]["order_number"], str(ids[who]), back["code"])
                assert status == 200, status

            await gives_back("customer", 450_000)
            await gives_back("booster4", 150_000)
            dispute = await call(
                "POST", "/operations/disputes", other, order_id=orders["booster4"]["id"], category="service_quality", subject="Nobody helped me",
                description="They left me dead for two bosses",
            )
            await call(
                "POST", f"/operations/disputes/{dispute['id']}/resolve", resolution_type="partial_refund", resolution_notes="The logs of the raid say it too",
                refund_amount=50_000,
            )
            await gives_back("booster4", 50_000)

            # Booster Payouts pays the run at once, to each one with one code. The one who did not finish it is not there
            queue = {one["booster_name"]: one for one in (await call("GET", "/booster-payments/queue"))["queue"]}
            assert "Local Booster 3" not in queue or name not in str(queue["Local Booster 3"]), queue
            for who, profile, gold in (("Local Booster", "booster", leads), ("Local Booster 2", "booster2", share)):
                line, = [one for one in queue[who]["unpaid_orders"] if one["order_number"] == f"{name} (2 seats)"]
                assert line["payout_amount"] == gold and len(line["order_ids"]) == 2, line
                whole = {"booster_id": queue[who]["booster_id"], "amount": gold, "order_ids": line["order_ids"]}
                await call("POST", "/booster-payments/initiate", status=409, **{**whole, "order_ids": line["order_ids"][:1]})
                payout = await call("POST", "/booster-payments/initiate", **whole)
                await call("POST", f"/booster-payments/{payout['id']}/mark-sent")
                got = await api.confirm_booster_payment(str(ids[profile]), payout["payment_code"])
                assert got["success"], got
            # The run is one line of what they completed, and Discord has the same one and the same figures
            done = await call("GET", "/orders/my-completed", second)
            assert [(one["order_number"], one["gold_amount"], one["status"]) for one in done["jobs"] if one["run_number"] == number] == [
                (name, share, "confirmed")], done
            earned, told = await call("GET", "/orders/my-earnings", second), await api.get_booster_info(str(ids["booster2"]))
            assert told["recent_entries"] == done["jobs"][:5] and earned.items() <= told.items(), (earned, told)
            event = await invoke("booster earnings", "booster", user_id=int(ids["booster2"]))
            said = str(event.followup.send.call_args.kwargs["embed"].to_dict())
            assert f"{name} · " in said and f"{share:,}g (Paid)" in said and f"{earned['lifetime_earnings']:,}g" in said, said
            await call("PUT", f"/services/{raid['id']}", is_active=False)
    print("OK raid night: started and told in Discord, corrected on the web, closed by an admin with another amount, what goes back with its receipts, "
          "one payout for each booster and one more return for a dispute")


async def has_the_crowd():
    """The people of crowd.py come with a new demo, and a database of before does not have them."""
    async with web_client() as web, web.post("/local/session/customer2", headers={"Origin": "http://127.0.0.1:13000", "X-Local-Demo": "1"}) as response:
        return response.status == 200


async def check_example_run():
    """What a new demo shows of the raids before anybody touches it: a run that is half full, with something to do for each profile. Its sales
    close some days later, and it is there to be used: then there is nothing to look at."""
    api = bot.shared_api
    if not await has_the_crowd():
        print("SKIPPED The example run: this database is older than it")
        return
    reads = await api.get_run_crew(1, ADMIN)
    assert reads and "error" not in reads, reads  # the seed makes it together with these people
    run, going = reads["run"], reads["crew"]
    # An admin has edited it or chosen another leader, somebody has an answer or waits for one, or a seat was bought, paid or left
    now = (run["sales"], reads["version"], len(going), reads["waiting"], len(reads["seats"]), run["seats_left"])
    if now != ("open", 2, 12, 3, 4, 4):
        print(f"SKIPPED The example run: somebody has used it, or its sales are closed {now}")
        return
    assert (run["seats"], run["boosters"]) == (8, 20), run
    assert going[0]["name"] == "Local Booster" and all(one["character_name"] for one in going), going
    assert [(one["seat"], one["item"]) for one in reads["customers"]] == [
        ("VIP", "Trinket of the last boss"), ("Shared loot", None), ("Shared loot", None)], reads["customers"]
    leads = await api.get_run_crew(1, 900000000000000002)
    if leads["me"]["faction"] is None:
        print("SKIPPED The example run: this database is older than the factions")
        return
    # Its leader plays Horde, and three of them do not: one who waits, one who goes and one with a seat
    marked = [one["name"] for one in leads["table"] if one["other_faction"]] + [one["character_name"] for one in leads["customers"] if one["other_faction"]]
    assert (run["faction"], run["leader_faction"], marked) == ("both", "horde", ["Fermin", "Elsa", "Rosalía"]), marked
    assert leads["waiting"] == 3 and leads["seats"] is None and not leads["cannot_sign_up"], leads
    assert [(one["customer"], one["is_sent"], one["total_gold"]) for one in reads["seats"] if not one["is_reserved"]] == [("Teresa", True, 400_000)], reads["seats"]
    assert (await api.get_seat(1, 900000000000000001))["cannot_buy"] is None  # Local Customer can have one
    assert (await api.get_run_crew(1, 900000000000000005))["cannot_sign_up"] is None  # and Local Booster 2 a spot
    print("OK the example run of a new demo")


async def check_whole_run():
    """The run of the design, with its eight customers and its twenty boosters: from the day it is scheduled to the last payout, one half of
    everything on the web and the other half in Discord. The item does not drop and one booster does not come, so that is the second column of
    the example, to the last coin. The three texts for the addon have everybody, and /payout-export pays the nineteen at once."""
    from cogs.order_export import OrderExportCog
    from cogs.payout_export import PayoutExportCog

    if not await has_the_crowd():
        print("SKIPPED The whole raid run: this database is older than the people who play it")
        return
    api, cog, notices = bot.shared_api, bot.get_cog("RaidsCog"), bot.get_cog("NoticesCog")
    boosters = {**crowd.LOCAL_BOOSTERS, **crowd.BOOSTERS}
    customers = {"customer": crowd.Person("900000000000000001", "Local Customer", "Compra", "Draenor", "paladin"), **crowd.CUSTOMERS}
    leader, late = "booster", "booster20"
    people = {key: FakeMember(int(who.discord_id), who.name, role_ids=(Config.BOOSTER_ROLE_ID,)) for key, who in {**boosters, **customers}.items()}
    people["admin"] = FakeMember(ADMIN, "Local Admin", role_ids=(Config.ADMIN_ROLE_ID,))
    for who in people.values():
        who.avatar = None
    runs_channel, alerts = FakeChannel(81, "raids"), FakeChannel(63, "alerts")
    guild = FakeGuild([runs_channel, alerts], list(people.values()), id=1)

    def fields(shown):
        return {field.name: field.value for field in shown["embed"].fields}

    async def ok(answer):
        """What the buttons of Discord ask the API: nobody is refused here."""
        answer = await answer
        assert answer and "error" not in answer, answer
        return answer

    async with web_client() as web:
        boss, _ = await sign_in(web, "admin")

        async def call(method, path, session=boss, status=200, **body):
            async with web.request(method, path, headers=session, json=body or None) as response:
                assert response.status == status, (path, response.status, await response.text())
                return await response.json()

        async def as_themselves(key, method, path, **body):
            """Somebody on the web, from a computer of their own."""
            async with web_client() as theirs:
                session, _ = await sign_in(theirs, key)
                async with theirs.request(method, path, headers=session, json=body or None) as response:
                    assert response.status == 200, (key, path, response.status, await response.text())
                    return await response.json()

        async def exports(command, name, who="booster"):
            """The text that somebody gets for the addon, from the message or from its file. Or why there is none."""
            event = SimpleNamespace(user=people[who], guild=guild, response=AsyncMock(), followup=AsyncMock())
            await command.callback(OrderExportCog(bot), event, name)
            if why := event.followup.send.call_args.args:
                return why[0]
            sent = event.followup.send.call_args.kwargs
            text = sent["file"].fp.read().decode() if "file" in sent else fields(sent)["Code"].strip("`\n")
            return json.loads(base64.b64decode(text.partition("]")[2]))

        async def pays(name):
            """/payout-export, as far as what it shows before it opens anything."""
            event = SimpleNamespace(user=people["admin"], guild=guild, response=AsyncMock(), followup=AsyncMock(), edit_original_response=AsyncMock())
            await PayoutExportCog.payout_export.callback(PayoutExportCog(bot), event, name)
            return event, event.followup.send.call_args.kwargs

        linked = []
        with patch.object(Config, "RAIDS_CHANNEL_ID", runs_channel.id), patch.object(bot, "get_guild", return_value=guild), \
                patch.object(Config, "GUILD_ID", 1), patch.object(type(bot), "user", guild.me), patch.object(Config, "SLA_ALERT_CHANNEL_ID", alerts.id), \
                patch.object(bot.get_cog("CharactersCog"), "_require_linked_character", AsyncMock(return_value=True)), \
                patch.object(bot, "fetch_user", AsyncMock(side_effect=lambda ident: guild.members.get(ident) or FakeMember(ident))):
            raid = next(one for one in await call("GET", "/services/all") if one["name"] == "Raid check")
            await call("PUT", f"/services/{raid['id']}", is_active=True)
            try:
                # An admin schedules it on the web, near enough to start it in this check
                now = datetime.now(timezone.utc).replace(microsecond=0)
                vip, shared, trinket = [price["id"] for price in raid["raid_prices"]]
                who_leads = next(one for one in (await call("GET", "/admin/raids/form"))["boosters"] if one["name"] == "Local Booster")
                run = await call(
                    "POST", "/admin/raids", service_id=raid["id"], region="eu", start_at=(now + timedelta(minutes=50)).isoformat(),
                    sales_close_at=(now + timedelta(minutes=40)).isoformat(), cancel_until=(now + timedelta(minutes=30)).isoformat(), seats=8, boosters=20,
                    roles={"tank": 2, "healer": 4, "mdps": 6, "rdps": 8}, leader={"user_id": who_leads["id"], "character_class": "paladin", "spec": "protection"},
                    sells=[{"raid_price_id": vip, "price": 1_200_000, "max_sold": 2}, {"raid_price_id": shared, "price": 400_000}, {"raid_price_id": trinket, "price": 200_000}],
                )
                number, name, lines = run["number"], run["name"], {one["name"]: one["id"] for one in run["sells"]}

                # Everybody signs up, the leader too: an admin named them without knowing their character. Then the leader takes them all
                for n, (key, who) in enumerate(boosters.items()):
                    plays = {"character_name": who.character, "character_realm": who.realm, "character_class": who.character_class, "spec": who.spec, "faction": crowd.faction_of(key)}
                    if n % 2:
                        await as_themselves(key, "PUT", f"/booster/raids/{number}/signup", **plays)
                    else:
                        await ok(api.sign_up_for_run(number, int(who.discord_id), plays))
                leads = int(boosters[leader].discord_id)
                table = (await api.get_run_crew(number, leads))["table"]
                assert [row["warnings"] for row in table if row["status"] == "applied"] == [[]] * 19, table
                async with web_client() as leaders:
                    session, _ = await sign_in(leaders, leader)
                    for n, row in enumerate([row for row in table if row["status"] == "applied"]):
                        if n % 2:
                            await call("POST", f"/booster/raids/{number}/boosters/{row['booster_id']}/accept", session, instead_of=None)
                        else:
                            await ok(api.accept_booster(number, row["booster_id"], leads))
                page = await api.get_run_crew(number, leads)
                assert page["spots_taken"] == 20 and [(one["filled"], one["needed"]) for one in page["roles"]] == [(2, 2), (4, 4), (6, 6), (8, 8)], page["roles"]

                # Eight seats, and their gold. Then there is none left
                await at_the_full_price(*customers)
                wants = [("VIP", None), ("VIP", None), ("Shared loot", "Trinket"), *[("Shared loot", None)] * 5]
                bought = {}
                for n, ((key, who), (seat, item)) in enumerate(zip(customers.items(), wants)):
                    price = (1_200_000 if seat == "VIP" else 400_000) + (200_000 if item else 0)
                    order = {
                        "price_id": lines[seat], "item_id": item and lines[item], "character_name": who.character, "character_realm": who.realm,
                        "character_class": who.character_class, "faction": crowd.faction_of(key), "expected_price": price, "expected_to_pay": price,
                    }
                    made = await as_themselves(key, "POST", f"/raids/{number}/seat", **order) if n % 2 else await ok(api.buy_seat(number, people[key], order))
                    bought[key] = made["order_number"], price
                    code = (await call("GET", f"/orders/{made['id']}"))["verification_code"]
                    if n % 2:
                        await as_themselves(key, "POST", f"/orders/{made['id']}/submit-payment")
                        await call("POST", f"/admin/orders/{made['id']}/confirm-payment", payment_code=code, left=price)
                    else:
                        said = await invoke("admin confirm", "admin", made["order_number"], price, "Bank", "Draenor", "trade", None, code)
                        assert "the seat is reserved" in said.followup.send.call_args.kwargs["embed"].description, said.followup.send.call_args
                await cog.follow_runs(number)
                assert labels(runs_channel.sent[-1].view)[0] == "Full", labels(runs_channel.sent[-1].view)
                assert (await api.get_seat(number, ADMIN))["cannot_buy"] == f"{name} is full"

                # Twenty-eight people in one message, without a price
                room, = [room for room in guild.text_channels if room.name == f"raid-{number}"]
                pinned = room.sent[0].embed.description
                assert all(f"{who.character}-{who.realm}" in pinned for who in (*boosters.values(), *customers.values())) and "Customers 8 of 8" in pinned, pinned
                assert "00,000" not in str(room.sent[0].embed.to_dict())

                # The texts for the addon, with the letters as they are
                everybody = {(who.character, who.realm) for who in (*boosters.values(), *customers.values())}
                assert len(everybody) == 28
                roster = (await exports(OrderExportCog.roster_export, name))["players"]
                order = await exports(OrderExportCog.order_export, name)
                whispers = (await exports(OrderExportCog.whisper_export, name))["targets"]
                assert {(one["name"], one["realm"]) for one in roster} == {(one["name"], one["realm"]) for one in order["all_invite_targets"]} == everybody
                assert order["targets"] == whispers and {one["name"] for one in whispers} == {f"{who.character}-{who.realm}" for who in customers.values()}, whispers
                # Its leader plays Horde: the addon does not invite who plays Alliance, and they read what to do
                said = {one["name"]: one["message"].removeprefix("Hi! Raid check is about to start. ") for one in whispers}
                assert said == {f"{who.character}-{who.realm}": "Please accept the group invite!" if crowd.faction_of(key) == "horde"
                                else "If you get no invite, apply to us in the Group Finder!" for key, who in customers.items()}, said
                plays = {who.character: crowd.faction_of(key) for key, who in {**boosters, **customers}.items()}
                assert {one["name"]: one["faction"] for one in roster} == {one["name"]: one["faction"] for one in order["all_invite_targets"]} == plays
                marked = {one["character_name"] for one in (*page["table"], *(await api.get_run_crew(number, leads))["customers"]) if one["other_faction"]}
                assert marked == {name for name, faction in plays.items() if faction == "alliance"} and len(marked) == 4, marked

                # The night: one does not come, eight bosses die, and the item does not drop
                ids = {row["name"]: row["booster_id"] for row in page["table"]}
                gone = ids[boosters[late].name]
                await ok(api.start_run(number, leads, {"absent": [gone], "payments_seen": 0}))
                _, said = await pays(name)
                assert fields(said)["Not Exported"] == f"**{name}**: not completed yet", fields(said)
                page = await api.get_run_crew(number, leads)
                page = await as_themselves(leader, "PUT", f"/booster/raids/{number}/report", version=page["version"], bosses_killed=8, bosses_total=8, note="", finished=[
                    row["booster_id"] for row in page["table"] if row["status"] == "accepted"
                ], seats=[{"seat_id": one["seat_id"], "came": True, "item": "not_given" if one["item"] else None} for one in page["customers"]])
                page = await call("GET", f"/booster/raids/{number}/crew")
                closing = page["closing"]
                assert (closing["given_back"], closing["stays"], closing["boosters_part"], closing["cannot_close"]) == (200_000, 4_800_000, 3_120_000, None), closing
                assert [one["earns"] for one in closing["boosters"]] == [312_000, *[156_000] * 18], closing["boosters"]
                await call("POST", f"/booster/raids/{number}/close", version=page["version"], returns=[
                    {"seat_id": one["seat_id"], "gold": one["gives_back"]} for one in closing["seats"]])

                assert await exports(OrderExportCog.whisper_export, name) == f"There is no customer to whisper to. {name} is over."  # nobody is called to it now

                # Each one hears once how it ended for them, although the bot was off
                for _ in range(2):
                    await notices.follow_notices_task.coro(notices)
                over = {key: [one["embed"].description for one in who.dms if one["embed"].title.endswith(f"{name} Is Over")] for key, who in people.items()}
                assert {key for key, said in over.items() if len(said) == 1} == {*boosters, *customers} - {late}, {key: len(said) for key, said in over.items()}
                assert "You earn 312,000g" in over[leader][0] and "You earn 156,000g" in over["booster5"][0], over

                # The gold of the item goes back to who paid for it
                order_id = (await api.get_order(bought["customer3"][0]))["id"]
                back = await call("POST", f"/orders/{order_id}/refund/send", amount=200_000)
                await as_themselves("customer3", "POST", f"/orders/{order_id}/refund/confirm", code=back["code"])

                # Who has no character cannot be paid, and it says who. The four local boosters link theirs, and then nobody is left out
                event, said = await pays(name)
                assert said["embed"].description.startswith("This opens 15 payouts of 2,340,000g in all"), said["embed"].to_dict()
                assert fields(said)["Not Exported"] == (
                    f"**{name}**: without a character. They need /link-character (Local Booster, Local Booster 2, Local Booster 3, Local Booster 4)"), fields(said)
                for who in crowd.LOCAL_BOOSTERS.values():
                    async with bot.api_client.session.post("/bot/characters/link", json={
                        "discord_id": who.discord_id, "character_name": who.character, "character_realm": who.realm, "region": "eu", "faction": "horde",
                    }) as response:
                        assert response.status == 200, await response.text()
                    linked.append(who.discord_id)
                event, said = await pays(name)
                assert said["embed"].description.startswith("This opens 19 payouts of 3,120,000g in all") and "Not Exported" not in fields(said), said["embed"].to_dict()

                # One code opens and says the nineteen of them, and each one confirms theirs, once
                await said["view"].open.callback(event)
                mails, code = as_the_addon(event.followup.send.call_args.kwargs)
                assert Counter(mail["gold"] for mail in mails) == {312_000: 1, 156_000: 18} and {mail["subject"] for mail in mails} == {f"InfinityBoost {name} (8 seats)"}
                where = {mail["to"] for mail in mails}
                assert "Bancodeboris-Draenor" in where and "Escamabronce-Draenor" not in where and "Áccéntúatíon-Argent Dawn" in where, where
                for outcome in ("19 written down.", "19 were there already."):
                    said = await invoke("gold-sent", "admin", code)
                    assert said.followup.send.call_args.kwargs["embed"].description.startswith(outcome), said.followup.send.call_args
                for n, (key, who) in enumerate(boosters.items()):
                    waits = [one for one in await api.get_pending_payments(who.discord_id) if any(paid.startswith(name) for paid in one["order_numbers"])]
                    if key == late:
                        assert waits == []
                        continue
                    if n % 2:
                        await as_themselves(key, "POST", "/booster-payments/confirm", payment_code=waits[0]["payment_code"])
                    else:
                        assert (await api.confirm_booster_payment(who.discord_id, waits[0]["payment_code"]))["success"]
                _, said = await pays(name)
                assert said["embed"].description == "No payouts to export." and fields(said)["Not Exported"].startswith(f"**{name}**: already paid (") , said["embed"].to_dict()
                assert name not in str(await call("GET", "/booster-payments/queue"))

                # Every coin is in the ledger: what the customers paid, what went back, and what the boosters have. The rest is of the platform
                gold = Counter()
                for order_number, _ in bought.values():
                    for one in await call("GET", f"/transactions/order/{order_number}"):
                        gold[one["type"]] += one["gold_amount"]
                assert gold == {"payment": 5_000_000, "refund": 200_000, "payout": 3_120_000}, gold
            finally:
                for ident in linked:
                    async with bot.api_client.session.delete(f"/bot/characters/{ident}?admin_discord_id={ADMIN}") as response:
                        assert response.status == 200, await response.text()
                await call("PUT", f"/services/{raid['id']}", is_active=False)
    print("OK a whole raid run: 8 customers and 20 boosters from the calendar to the last payout, on both sides, with the texts for the addon")


async def order_that_nobody_receives():
    """An order for some seconds from now, in a place where no character receives the gold: its hour comes while the other checks
    run, and check_missed_hour looks at what was said. None if this server has a character everywhere."""
    api, buyer = bot.shared_api, "900000000000000003"
    async with web_client() as web:
        boss, _ = await sign_in(web, "admin")
        async with web.get("/admin/gold-receivers", headers=boss) as response:
            places = (await response.json())["missing"]
    if len(places) < 2:  # check_one_ticket needs one too
        return None
    place = {name: places[0][name] for name in ("region", "faction")}
    price = next(one for one in await api.fetch_services() if one["id"] == SERVICE)[f"price_{place['region']}"]
    made = await api.create_order({
        "discord_id": buyer, "discord_username": "Local Advertiser", "service_id": SERVICE, "service_name": "Mythic+ 10", "total_gold": price,
        "character_name": "Missedhour", "character_realm": "Silvermoon", **place,
        "scheduled_for": (datetime.now(timezone.utc) + timedelta(seconds=5)).isoformat(),
    })
    return made["order_number"]


async def check_first_page():
    """What an admin sees first: each number has a list with as many, /admin summary says the completion rate of the web, and /applications
    counts the ones of the panel."""
    async with web_client() as web:
        boss, _ = await sign_in(web, "admin")

        async def read(path, **asked):
            async with web.get(path, headers=boss, params=asked) as response:
                assert response.status == 200, (path, asked, response.status, await response.text())
                return await response.json()

        stats, pending = await read("/admin/stats"), await read("/orders/", status="pending", page_size=1)
        assert pending["total"] == stats["orders_by_status"]["pending"], (pending["total"], stats)
        week = stats["last_7_days"]
        assert 0 < week["orders"]["now"] <= stats["total_orders"], stats
        if week["orders"]["now"] == stats["total_orders"]:  # a new demo: all of it is of this week
            assert week["earnings"] == {"now": stats["total_gold_earned"], "before": 0}, stats

        # One completion rate, there and here, and the customers with their tiers, on the clock of whoever looks
        madrid = {"time_zone": "Europe/Madrid"}
        volume = await read("/analytics/orders", days=365, **madrid)
        if volume["total_orders"] == stats["total_orders"]:  # /admin summary is of all of them
            summary = (await invoke("admin summary", "admin")).followup.send.call_args.kwargs["embed"]
            said = next(field.value for field in summary.fields if field.name == "Completion Rate")
            assert volume["completion_rate"] is not None and said == percent(volume["completion_rate"]), (said, volume["completion_rate"])
        customers, revenue = await read("/analytics/customers", **madrid), await read("/analytics/revenue", days=365, **madrid)
        assert customers["customers"] == sum(one["customers"] for one in customers["tiers"]) > 0, customers
        assert sum(one["customers"] for one in customers["months"]) <= customers["customers"] <= revenue["total_orders"], (customers, revenue)
        assert (await read("/analytics/peak-hours", days=365, **madrid))["peak_hour"]

        late = await read("/operations/sla/active", status_filter="warning,critical,breached", limit=1)
        assert (await read("/orders/", sla="late"))["total"] == late["total"] == sum(late["by_status"].values()), late
        disputes = await read("/operations/disputes/stats")
        assert (await read("/operations/disputes", status="unresolved"))["total"] == disputes["open"], disputes

        owed, queue, earnings = await read("/admin/owed"), await read("/booster-payments/queue"), await read("/admin/advertiser-earnings")
        listed = {one["booster_id"] for one in queue["queue"]} | {one["booster_id"] for one in queue["active_payments"] if not one["sent_at"]}
        assert {one["id"] for one in owed["boosters"]["waiting"]} == listed and listed, (owed, queue)
        waiting = {one["id"]: one["waiting"] for one in earnings["advertisers"] if one["waiting"]}
        assert {one["id"]: one["gold"] for one in owed["advertisers"]["waiting"]} == waiting, (owed, earnings)

        # Every page once, and what is looked for is in all of them
        numbers, page = [], 1
        while rows := (await read("/orders/", sort="order_number", page=page, page_size=20))["orders"]:
            numbers += [one["order_number"] for one in rows]
            page += 1
        assert len(set(numbers)) == len(numbers) == stats["total_orders"] and page > 2, len(numbers)
        assert (await read("/orders/", search=numbers[0].lower()))["total"] >= 1
        for path in ("/transactions", "/admin/audit-logs"):
            everything = await read(path)
            assert 0 < (await read(path, search="payment"))["total"] < everything["total"], path
        # The five figures of Transactions are the sum of its rows, with the payouts of the advertisers
        gold, page = Counter(), 1
        while lines := (await read("/transactions", page=page, page_size=100))["transactions"]:
            for one in lines:
                assert one["type_name"] and one["received_by"] and "N/A" not in one["received_by"], one
                gold[one["type"]] += one["gold_amount"]
            page += 1
        figures, theirs = await read("/transactions/stats/summary"), gold["advertiser_payout"] + gold["commission_kept"] + gold["paid_back"]
        assert [figures[f"total_{name}"] for name in ("payments_received", "refunds", "payouts", "advertiser_payouts")] == [
            gold["payment"], gold["refund"], gold["payout"], theirs], (figures, gold)
        assert figures["net_gold"] == gold["payment"] - gold["refund"] - gold["payout"] - theirs, (figures, gold)
        assert gold["payout"] and gold["commission_kept"] and gold["paid_back"], gold
        assert figures["pending_refunds"] == sum(one["gold"] for one in (await read("/admin/refunds"))["refunds"]), figures
        assert (await read("/admin/audit-logs/users"))["users"] and (await read("/admin/reviews"))["stats"]["total_reviews"] >= 0

        # One of each kind, which are deleted after
        who = {"discord_id": "900000000000000091", "discord_username": "Local Both", "character_name": "Localcheck", "character_realm": "Silvermoon", "region": "EU"}
        try:
            made = await bot.applications_api.send_applications({
                **who, "experience_description": "Ten years of keys and raids", "hours_per_week": 10, "booster": {"specialties": ["raid"]},
                "advertiser": {"languages": ["English"], "why_join": "I know a lot of people who buy"},
            })
            assert made and made.keys() == {"booster", "advertiser"}, made
            event = await invoke("applications", "admin", "pending")
            said = event.followup.send.call_args.kwargs["embed"]
            for kind in ("booster", "advertiser"):
                pending = (await read(f"/admin/{kind}-applications/stats"))["pending"]
                assert pending and f"**{kind.title()}s:** {pending}" in said.description, (said.to_dict(), kind, pending)
            shown = {field.name: field.value for field in said.fields}
            for kind, other in (("Booster", "an advertiser"), ("Advertiser", "a booster")):
                assert f"Also as {other}" in shown[f"⏳ Local Both · {kind}"], said.to_dict()
        finally:
            for kind in ("booster", "advertiser"):
                for one in await read(f"/admin/{kind}-applications", page_size=100):
                    if one["discord_id"] == who["discord_id"]:
                        async with web.delete(f"/admin/{kind}-applications/{one['id']}", headers=boss) as response:
                            response.raise_for_status()
    print("OK the first page of the panel, the numbers of Discord, and /applications")


async def check_missed_hour(number):
    """The hour of that order came and nobody could be paid for it: the admins read it once, in their bell and in their channel."""
    import webhook_handlers

    if number is None:
        print("SKIPPED The hour of a scheduled order: this server has a character that receives the gold everywhere")
        return
    api, title = bot.shared_api, "No Gold Receiver for a Scheduled Order"
    alerts = FakeChannel(60, "alerts")
    try:
        (_, body), = await told_of(number, ("admin-notice", title), timeout=75)  # the task goes through the orders every minute
        with patch.object(Config, "GUILD_ID", 1), patch.object(bot, "get_guild", return_value=FakeGuild([alerts])), \
                patch.object(Config, "SLA_ALERT_CHANNEL_ID", 60):
            request = SimpleNamespace(headers={"X-Bot-Key": Config.BOT_API_KEY}, json=AsyncMock(return_value=body))
            assert b'"delivered": true' in (await webhook_handlers.handle_admin_notice(request)).body
        said, = alerts.sent
        assert said.content == f"<@&{Config.ADMIN_ROLE_ID}>" and "/admin/payments/receivers)" in str(said.embed.to_dict()), said.embed.to_dict()
        async with web_client() as web:
            boss, _ = await sign_in(web, "admin")
            async with web.get("/notifications?page_size=100", headers=boss) as response:
                bell = [(one["message"], one["url"]) for one in (await response.json())["notifications"] if one["title"] == title]
        assert [one for one in bell if number in one[0]] == [(said.embed.description, "/admin/payments/receivers")], bell
        assert (await api.get_order(number))["status"] == "pending"  # it goes on waiting
    finally:
        await cancel(number)
    print("OK The admins read once, on both sides, that the hour of an order came and nobody receives its gold")


async def invoke_and_answer(name, *written):
    """A command that writes something down: what it says is an embed only if it did it."""
    event = await invoke(name, "admin", *written)
    answer = event.followup.send.call_args_list[0]
    assert "embed" in answer.kwargs, answer
    return answer.kwargs["embed"]


async def main():
    if Config.BOT_TOKEN or Config.GUILD_ID or Config.API_URL != "http://backend:8000" or not Config.BOT_API_KEY:
        raise RuntimeError("The offline local bot is required")
    async with bot:
        await bot.load_components()
        await refer_a_customer()
        await at_the_full_price("customer", "booster4")
        missed = await order_that_nobody_receives()
        await check_team_discord()
        await check_team_invitations()
        await check_solo_discord()
        await check_screenshots()
        await check_advertiser_application()
        await check_tier_name()
        await check_advertiser_rates()
        await check_status_embed()
        ping = await invoke("ping")
        assert ping.response.send_message.call_args.kwargs.get("ephemeral")
        help_event = await invoke("help")
        help_text = str(help_event.response.send_message.call_args.kwargs["embed"].to_dict())
        assert "/schedule" in help_text
        services = await invoke("services")
        view = services.followup.send.call_args.kwargs["view"]
        async with web_client() as web, web.get("/services/categories") as response, web.get("/marketing/bundles") as packs:
            sold = await response.json()  # the menu of the web, but for the categories with nothing to order, and the bundles if there are any
            names = [category["name"] for category in sold if category["service_count"]] + ["Bundles"] * any(one["is_active"] for one in (await packs.json())["bundles"])
        assert [option.label for option in view.children[0].options] == names and "Achievements" in [one["name"] for one in sold] and "Gold" not in names, names
        services.data = {"values": ["MYTHIC_PLUS"]}
        await view.children[0].callback(services)
        result = services.edit_original_response.call_args.kwargs["embed"]
        assert any("Mythic+ 10" in f.name and "50,000g" in f.value for f in result.fields)
        print("OK /ping, /help, /services")
        await checkout("order")
        await checkout("schedule")
        await check_custom_order()
        await check_team_money()
        await check_notices()
        await check_one_ticket()
        await check_late_gold()
        await check_balance()
        await check_shared_rules()
        await check_specialties()
        await check_closed_ticket()
        await check_booking_rules()
        await check_advertiser_collects()
        await check_permissions()
        await check_unlock_code()
        friend = await check_friend_reward()
        await check_dispute_with_balance()
        await check_deleted_account(*friend)
        await check_example_run()
        await check_raid_runs()
        await check_raid_boosters()
        await check_raid_seats()
        await check_gold_of_a_run()
        await check_raid_night()
        await check_whole_run()
        await check_missed_hour(missed)
        await check_first_page()
        await check_code_of_an_advertiser()
        assert (await invoke("my-payouts", "booster")).followup.send.call_args.args[0].startswith("No payout waits for you.")
        for role, command, title in (
            (None, "profile", "Customer Profile"),
            ("advertiser", "ad-earnings", "Earnings"),
            ("admin", "admin stats", "Figures of the Orders"),
        ):
            event = await invoke(command, role)
            reply = event.followup.send.call_args.kwargs
            assert reply["ephemeral"] and title in reply["embed"].title
            if command == "admin stats":
                shown = {field.name: field.value for field in reply["embed"].fields}
                async with web_client() as web:
                    boss, _ = await sign_in(web, "admin")
                    async with web.get("/admin/stats", headers=boss) as response:
                        panel = await response.json()
                assert shown["Platform Earnings"] == f"{panel['total_gold_earned']:,}g", (shown, panel)
                totals = {field.name: int(field.value.split()[-1].replace(",", "")) for field in reply["embed"].fields[:7]}
                assert totals["Cancelled"] >= 2
                assert totals.pop("Total Orders") == sum(totals.values())
                # The board of the orders channel lists a few of each status and counts all of them
                listed, total = await bot.shared_api.newest_orders("cancelled", 1)
                assert (len(listed), total) == (1, totals["Cancelled"])
            print(f"OK /{command}")


if __name__ == "__main__":
    Config.BOOSTER_ROLE_ID, Config.ADVERTISER_ROLE_ID, Config.ADMIN_ROLE_ID = 2, 3, 4
    asyncio.run(main())
