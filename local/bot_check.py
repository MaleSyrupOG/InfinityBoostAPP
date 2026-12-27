"""Exercise the actual slash command callbacks against the isolated API."""
import asyncio
from collections import Counter
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import aiohttp

from config import Config
from fakes import FakeChannel, FakeGuild, FakeMember
from main import bot
from roll_embed import ROLE_LABELS, countdown, seconds_left, won_title

SERVICE = "11111111-2222-4333-8444-000000000001"


class TestCustomer(SimpleNamespace):
    def __str__(self):
        return "Local Customer"


def interaction():
    customer = TestCustomer(
        id=900000000000000001, avatar=None, display_name="Local Customer",
        display_avatar=SimpleNamespace(url="http://127.0.0.1:13000/favicon.ico"),
        guild_permissions=SimpleNamespace(administrator=False), roles=[],
    )
    return SimpleNamespace(
        guild=SimpleNamespace(get_member=lambda _: customer), user=customer,
        response=AsyncMock(), followup=AsyncMock(), data={},
    )


async def invoke(name, role=None):
    root, _, subcommand = name.partition(" ")
    command = bot.tree.get_command(root)
    if subcommand:
        command = command.get_command(subcommand)
    event = interaction()
    if role:
        event.user.id = {"booster": 900000000000000002, "advertiser": 900000000000000003,
                         "admin": 900000000000000004}[role]
        event.user.roles = [SimpleNamespace(id=getattr(Config, role.upper() + "_ROLE_ID"))]
        event.user.guild_permissions.administrator = role == "admin"
    args = [command.binding] if command.binding else []
    await command.callback(*args, event)
    return event


async def check_status_embed():
    command = bot.tree.get_command("my-status")
    order = {
        "order_number": "WOW-0001", "status": "in_progress", "current_step": "preparing",
        "character_name": "Test", "character_realm": "Silvermoon", "region": "eu",
        "service_name": "Mythic+ 10", "total_gold": 50000, "customer_discord_id": str(interaction().user.id),
    }
    with patch.object(bot.shared_api, "list_orders", AsyncMock(return_value=[order])), \
            patch.object(bot.shared_api, "get_order", AsyncMock(return_value=order)):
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
            ("in_progress", "in_progress", "In Progress"),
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
        assert button.label == "Confirm refund"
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


async def price_now():
    """The catalog price is not enough: a sale may cover this service."""
    return next(item for item in await bot.shared_api.fetch_services() if item["id"] == SERVICE)["price_eu"]


async def checkout(name):
    price = await price_now()
    event = await invoke(name)
    view = event.followup.send.call_args.kwargs["view"]
    assert SERVICE in [o.value for o in view.children[0].options]
    event.data = {"values": [SERVICE]}
    await view.children[0].callback(event)
    modal = event.response.send_modal.call_args.args[0]
    modal.character._value = "Localcheck"
    modal.realm._value = "Silvermoon"
    modal.region._value = "EU"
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
        assert len(created) == 1, f"/{name} did not create an order"
        assert event.followup.send.call_args.kwargs.get("ephemeral")
        embed = event.followup.send.call_args.kwargs["embed"]
        assert "ticket has been created" not in str(embed.to_dict())
        item = await api.get_order(created[0])
        assert item["total_gold"] == price and item["status"] == "pending"
        assert item["customer_discord_id"] == str(event.user.id)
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
            assert await api.update_order(number, {"status": "cancelled"})


async def check_custom_order():
    """The Custom Order form against the real API: it waits for its price, then for its payment, then for a roll."""
    from cogs.orders import CustomOrderModal

    api, request = bot.shared_api, "Heroic raid with loot. " * 21
    modal, event = CustomOrderModal(bot.get_cog("OrdersCog")), interaction()
    for name, value in {
        "service_description": request, "character": "Customcheck", "realm": "Silvermoon", "region": "EU",
        "additional_info": "Evenings",
    }.items():
        getattr(modal, name)._value = value
    await modal.on_submit(event)
    embed = event.followup.send.call_args.kwargs["embed"]
    assert embed.title == "Custom Order Created!", embed.title
    number = (await api.list_orders(customer_discord_id=str(event.user.id), limit=1))[0]["order_number"]
    assert number in embed.description
    gold = {
        "order_number": number, "gold_amount": 50000, "character_received": "Localtest",
        "realm_received": "Silvermoon", "confirmed_by_discord_id": "900000000000000004",
    }
    try:
        order = await api.get_order(number)
        assert request in order["notes"] and order["needs_price"] and order["payment_due_at"] is None
        status = (await invoke("my-status")).followup.send.call_args.kwargs["embed"]
        assert "Price TBD" in [field.value for field in status.fields]
        assert "no price yet" in (await api.create_transaction({**gold, "type": "payment"}))["error"]
        assert (await api.get_transactions(number))["transactions"] == []

        setprice = bot.tree.get_command("admin").get_command("setprice")
        with patch.object(bot, "fetch_user", AsyncMock()) as customer:
            await setprice.callback(setprice.binding, interaction(), number, 50000)
        customer.return_value.send.assert_awaited_once()
        order = await api.get_order(number)
        assert order["total_gold"] == 50000 and order["payment_due_at"] and order["status"] == "pending"

        assert (await api.create_transaction({**gold, "type": "payment"}))["order_status"] == "confirmed"
        async with asyncio.timeout(15):  # offline_bot.py opens the round of a paid order, as the real bot does
            while (await api.get_order(number))["status"] != "rolling":
                await asyncio.sleep(0.5)
    finally:
        # Cancelled like the orders of the commands, and without gold that somebody has to give back.
        if (await api.get_order(number))["gold_paid"]:
            assert (await api.create_transaction({**gold, "type": "refund"}))["success"]
        assert await api.update_order(number, {"status": "cancelled"})
    print("OK Custom Order without a price, first price, payment and roll")


async def check_team_discord():
    """Run the actual webhook, roll view and invitation callbacks without Discord."""
    from cogs.recruitment import _find_lead_in_group
    from webhook_handlers import handle_roll_state, handle_team_update

    number, target = "WOW-9123", "900000000000000007"
    member_id = "11111111-2222-4333-8444-000000000007"
    order = {
        "order_number": number, "status": "rolling", "required_boosters": 4,
        "service_name": "Team", "region": "eu", "total_gold": 50000, "booster_earnings": 8125,
        "character_name": "Local", "character_realm": "Silvermoon",
    }
    lead = {"role": "lead", "status": "active", "discord_id": "900000000000000002"}
    guest = {"id": member_id, "role": "tank", "status": "invited",
             "discord_id": target, "invitation_expires_at": None}
    group = {"boosters": [lead, guest], "required_boosters": 4, "filled_slots": 1, "assembly_status": "assembling"}
    assert _find_lead_in_group(group) is lead
    with patch.object(bot.shared_api, "list_orders", AsyncMock(return_value=[dict(
        order, customer_discord_id=str(interaction().user.id), status="confirmed", assembly_status="assembling",
    )])), patch.object(bot.shared_api, "get_group", AsyncMock(return_value=group)):
        event = await invoke("my-status")
        status = event.followup.send.call_args.kwargs
        fields = {f.name: f.value for f in status["embed"].fields}
        assert status["ephemeral"] and "1/4" in fields["Group"]
        assert "8,125" not in str(fields)
    ticket = SimpleNamespace(name="order-wow-9123", set_permissions=AsyncMock())
    message = SimpleNamespace(edit=AsyncMock())
    channel = SimpleNamespace(send=AsyncMock(return_value=message))
    async def history(limit):
        for item in []:
            yield item
    channel.history = history
    member = SimpleNamespace(id=int(target), send=AsyncMock())
    guild = SimpleNamespace(text_channels=[ticket], get_channel=lambda i: channel if i == 42 else None,
                            get_member=lambda i: member if i == member.id else None)
    cog, recruitment = bot.get_cog("BoosterCog"), bot.get_cog("RecruitmentCog")

    async def show_round(**changes):
        """Send the whole round, as the backend does."""
        state = {
            "order_id": "11111111-2222-4333-8444-000000009123", "order_number": number, "status": "rolling",
            "closed": False, "required_boosters": 4, "roll_ends_at": None, "rolls": [], "winner": None,
            "booster": None, "pending_acceptance": False, "invitation_expires_at": None, **changes,
        }
        request = SimpleNamespace(headers={"X-Bot-Key": Config.BOT_API_KEY}, json=AsyncMock(return_value=state))
        assert (await handle_roll_state(request)).status == 200

    async def dispatch(action):
        payload = {"order_number": number, "action": action, "discord_id": target,
                   "member_id": member_id, "payout": 8125}
        request = SimpleNamespace(headers={"X-Bot-Key": Config.BOT_API_KEY}, json=AsyncMock(return_value=payload))
        assert (await handle_team_update(request)).status == 200

    with patch.object(Config, "ORDER_CHANNEL_ID", 42), patch.object(bot, "get_guild", return_value=guild), \
            patch.object(bot.shared_api, "get_order", AsyncMock(return_value=order)), \
            patch.object(bot.shared_api, "get_group", AsyncMock(return_value=group)), \
            patch.object(recruitment, "update_group_embed", AsyncMock()):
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
        await dispatch("invite")
        await dispatch("invite")
        member.send.assert_awaited_once()
        reply = member.send.call_args.kwargs
        assert "8,125 gold" in str(reply["embed"].to_dict())
        accept, decline = reply["view"].children
        assert accept.action == "accept" and decline.action == "decline"
        wrong_user = interaction()
        await accept.callback(wrong_user)
        assert "not for you" in wrong_user.followup.send.call_args.args[0]
        guest["status"] = "accepted"
        await dispatch("accept")
        ticket.set_permissions.assert_awaited_once()
        member.send.return_value.edit.assert_awaited_once()
        group["boosters"].remove(guest)
        await dispatch("remove")
        ticket.set_permissions.assert_awaited_with(member, overwrite=None)
        await dispatch("invite")  # Old webhook after the slot was revoked
        member.send.assert_awaited_once()
    stats = {
        "completed_orders": 1, "in_progress_orders": 0, "confirmed_earnings": 0, "pending_earnings": 8125,
        "recent_entries": [{"order_number": number, "service_name": "Team", "gold_amount": 8125, "status": "pending"}],
    }
    with patch.object(bot.shared_api, "get_booster_info", AsyncMock(return_value=stats)), \
            patch.object(bot.shared_api, "get_booster_orders", AsyncMock(return_value=[dict(order, status="completed")])):
        for command in ("booster earnings", "booster my-orders"):
            event = await invoke(command, "booster")
            reply = event.followup.send.call_args.kwargs
            assert reply["ephemeral"] and "8,125g" in str(reply["embed"].to_dict())
    print("OK Active Orders, shared roll, invitation, identity, ticket access, revocation and individual earnings")


async def deliveries():
    """How many notices of each kind the backend sent to Discord. offline_bot.py receives and counts them."""
    async with bot.api_client.session.get("http://127.0.0.1:8080/local/events") as response:
        response.raise_for_status()
        return Counter((await response.json())["events"])


async def live_message(page, order_id, kind, status=None, timeout=10):
    """Wait for a live message about an order, as an open page of the web does."""
    async with asyncio.timeout(timeout):
        while True:
            message = await page.receive_json()
            data = message.get("data") or {}
            if (message["type"] == kind and order_id in (data.get("id"), data.get("order_id"))
                    and status in (None, data.get("status"))):
                return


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

    async with aiohttp.ClientSession(Config.API_URL) as web:
        async with web.post("/local/session/booster2", headers={
            "Origin": "http://127.0.0.1:13000", "X-Local-Demo": "1",
        }) as response:
            response.raise_for_status()
            token = (await response.json())["access_token"]
        session = {"Authorization": "Bearer " + token}
        page = await web.ws_connect("/ws/orders")
        await page.send_json({"type": "auth", "token": token})

        price = await price_now()
        order = await api.create_order({
            "discord_id": str(customer.id), "discord_username": customer.name,
            "service_id": SERVICE, "service_name": "Mythic+ 10", "total_gold": price,
            "character_name": "Rollcheck", "character_realm": "Silvermoon", "region": "eu",
        })
        number, order_id = order["order_number"], order["id"]
        gold = {
            "order_number": number, "gold_amount": price, "character_received": "Localtest",
            "realm_received": "Silvermoon", "confirmed_by_discord_id": "900000000000000004",
        }
        try:
            assert (await api.create_transaction({**gold, "type": "payment"}))["order_status"] == "confirmed"
            # offline_bot.py opens the round of a paid order, as the real bot does.
            await live_message(page, order_id, "rolling_update")

            with patch.object(Config, "ORDER_CHANNEL_ID", 42), patch.object(Config, "TICKET_CATEGORY_ID", 43), \
                    patch.object(bot, "get_guild", return_value=guild), patch.object(type(bot), "user", guild.me):
                opened, painted = await show_round()
                offer = channel.sent[0]
                assert "Order Available: " + number in painted and "Current Rolls" not in painted

                # Discord rolls with one click: the open page of the web hears it, and its API has the same roll and role.
                click = interaction()
                click.user, click.channel = booster, channel
                assert [button.label for button in offer.view.children] == ["Tank", "Healer", "Melee DPS", "Ranged DPS"]
                await offer.view.children[2].callback(click)
                await live_message(page, order_id, "rolling_update")
                rolls = await web_rolls()
                assert rolls.keys() == {booster.name}
                role, value = rolls[booster.name]
                assert role == "mdps", rolls
                reply = click.followup.send.call_args
                assert reply.kwargs["ephemeral"] and reply.args[0] == f"You rolled {value} as Melee DPS!"
                state, painted = await show_round()
                assert "Current Rolls" in painted and f"{booster.name} (Melee DPS): **{value}**" in painted, painted
                # The first roll starts the countdown. Without it the round would wait for an hour.
                deadline = state["roll_ends_at"]
                assert deadline != opened["roll_ends_at"], "The first roll did not set the deadline"
                assert f"Roll closes {countdown(deadline)}" in painted, painted

                # The web rolls: both sides show the two rolls, and the deadline stays.
                async with web.post(f"/orders/{order_id}/roll", headers=session, json={"role": "healer"}) as response:
                    response.raise_for_status()
                    rolls[rival.name] = ("healer", (await response.json())["roll_value"])
                assert await web_rolls() == rolls
                state, painted = await show_round()
                for name, (role, value) in rolls.items():
                    assert f"{name} ({ROLE_LABELS[role]}): **{value}**" in painted, painted
                assert not state["closed"] and state["roll_ends_at"] == deadline

                # Nobody ends the round. The backend does, and not before its deadline.
                await live_message(page, order_id, "order_update", "confirmed", seconds_left(deadline) + 8)
                assert seconds_left(deadline) == 0, "The round closed before its deadline"
                state, painted = await show_round()
                best = max(value for _, value in rolls.values())
                assert state["closed"] and state["winner"]["roll_value"] == best
                winner, loser = (booster, rival) if state["winner"]["discord_id"] == str(booster.id) else (rival, booster)
                role = ROLE_LABELS[rolls[winner.name][0]]
                assert f"(🎲 {best}, {role})" in painted, painted
                assert offer.embed.title == won_title(number) and all(button.disabled for button in offer.view.children)
                assert f"**{winner.name}** won the roll with **{best}**. Pending acceptance." in painted
                (question,) = winner.dm_channel
                assert [button.label for button in question.view.children] == ["Accept", "Decline"]
                assert f"{Config.FRONTEND_URL}/booster/assigned" in str(question.embed.to_dict())
                assert not loser.dm_channel
                saved = await api.get_order(number)
                assert saved["status"] == "confirmed" and saved["pending_acceptance"]
                assert not guild.created, "The ticket opened before the winner answered"

                # The winner accepts in Discord: the order starts, the web hears it and one ticket opens.
                click = interaction()
                click.user, click.message = winner, question
                await question.view.children[0].callback(click)
                assert not question.view and "You accepted order" in question.content
                await live_message(page, order_id, "order_update", "in_progress")
                saved = await api.get_order(number)
                assert saved["status"] == "in_progress" and saved["booster_discord_id"] == str(winner.id)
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

            # The backend sent all of it by itself: the round after each roll and when it closed, and the answer.
            async with asyncio.timeout(10):
                while True:
                    sent = await deliveries() - before
                    if sent["/webhook/roll-state"] >= 3 and sent["/webhook/assignment-update"] >= 1:
                        break
                    await asyncio.sleep(0.25)
        finally:
            # Cancelled like the orders of the commands, and without gold that somebody has to give back.
            if (await api.get_order(number))["gold_paid"]:
                assert (await api.create_transaction({**gold, "type": "refund"}))["success"]
            assert await api.update_order(number, {"status": "cancelled"})
    print("OK Solo roll from Discord and the web, closed by the backend, accepted in Discord, one ticket")


async def main():
    if Config.BOT_TOKEN or Config.GUILD_ID or Config.API_URL != "http://backend:8000" or not Config.BOT_API_KEY:
        raise RuntimeError("The offline local bot is required")
    async with bot:
        await bot.load_components()
        await check_team_discord()
        await check_solo_discord()
        await check_status_embed()
        ping = await invoke("ping")
        assert ping.response.send_message.call_args.kwargs.get("ephemeral")
        help_event = await invoke("help")
        help_text = str(help_event.response.send_message.call_args.kwargs["embed"].to_dict())
        assert "/schedule" in help_text
        services = await invoke("services")
        view = services.followup.send.call_args.kwargs["view"]
        services.data = {"values": ["MYTHIC_PLUS"]}
        await view.children[0].callback(services)
        result = services.response.edit_message.call_args.kwargs["embed"]
        assert any("Mythic+ 10" in f.name and "50,000g" in f.value for f in result.fields)
        print("OK /ping, /help, /services")
        await checkout("order")
        await checkout("schedule")
        await check_custom_order()
        for role, command, title in (
            (None, "profile", "Customer Profile"),
            ("booster", "my-earnings", "Your Earnings"),
            ("advertiser", "ad-earnings", "Your Advertiser Earnings"),
            ("admin", "admin stats", "Order Statistics"),
        ):
            event = await invoke(command, role)
            reply = event.followup.send.call_args.kwargs
            assert reply["ephemeral"] and title in reply["embed"].title
            if command == "admin stats":
                totals = {field.name: int(field.value.split()[-1]) for field in reply["embed"].fields[:7]}
                assert totals["Cancelled"] >= 2
                assert totals.pop("Total Orders") == sum(totals.values())
            print(f"OK /{command}")


if __name__ == "__main__":
    Config.BOOSTER_ROLE_ID, Config.ADVERTISER_ROLE_ID, Config.ADMIN_ROLE_ID = 2, 3, 4
    asyncio.run(main())
