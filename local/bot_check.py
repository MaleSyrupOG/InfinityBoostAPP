"""Exercise the actual slash command callbacks against the isolated API."""
import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from config import Config
from main import bot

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


async def checkout(name):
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
        assert item["total_gold"] == 50000 and item["status"] == "pending"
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


async def main():
    if Config.BOT_TOKEN or Config.GUILD_ID or Config.API_URL != "http://backend:8000" or not Config.BOT_API_KEY:
        raise RuntimeError("The offline local bot is required")
    async with bot:
        await bot.load_components()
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
        assert any("Mythic+ 10" in f.name and "50K" in f.value for f in result.fields)
        print("OK /ping, /help, /services")
        await checkout("order")
        await checkout("schedule")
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
