from contextlib import nullcontext
import logging

import discord
from discord.ext import commands
from cogs.base import BaseCog, refused
from cogs.orders import add_how_to_pay, add_payment_deadline
from service_prices import add_team
from discord import app_commands
from config import Config
from roll_embed import order_price
from ticket_access import kind_of_ticket
from validation import validate_order_number

logger = logging.getLogger(__name__)

NOT_READ = "The API does not answer. Please try again later."


def is_admin():
    """Who can open the commands of the admins. What each one can do is in their account on the web: the API looks at it
    every time, and says what is missing."""
    async def predicate(interaction: discord.Interaction) -> bool:
        if not interaction.guild:
            return False
        member = interaction.guild.get_member(interaction.user.id)
        if not member:
            return False
        # Check for admin role or administrator permission
        if member.guild_permissions.administrator:
            return True
        if Config.ADMIN_ROLE_ID:
            return any(role.id == Config.ADMIN_ROLE_ID for role in member.roles)
        return False
    return app_commands.check(predicate)


def is_staff():
    async def predicate(interaction: discord.Interaction) -> bool:
        if not interaction.guild:
            return False
        member = interaction.guild.get_member(interaction.user.id)
        if not member:
            return False
        if member.guild_permissions.administrator:
            return True
        staff_roles = [Config.ADMIN_ROLE_ID, Config.BOOSTER_ROLE_ID]
        return any(role.id in staff_roles for role in member.roles)
    return app_commands.check(predicate)


class AdminCog(BaseCog):
    def __init__(self, bot):
        self.bot = bot
        self.api = bot.shared_api

    admin_group = app_commands.Group(
        name="admin",
        description="Admin commands",
        default_permissions=discord.Permissions(administrator=True),
        guild_only=True
    )

    @admin_group.command(name="orders", description="View all orders")
    @is_admin()
    @app_commands.checks.cooldown(3, 30.0)
    @app_commands.describe(status="Filter by status")
    @app_commands.choices(status=[
        app_commands.Choice(name="Pending", value="pending"),
        app_commands.Choice(name="Confirmed", value="confirmed"),
        app_commands.Choice(name="In Progress", value="in_progress"),
        app_commands.Choice(name="Completed", value="completed"),
        app_commands.Choice(name="Cancelled", value="cancelled"),
    ])
    async def view_orders(self, interaction: discord.Interaction, status: str = None):
        await interaction.response.defer(ephemeral=True)

        answer = await self.api.staff_orders(interaction.user.id, status)
        if await refused(interaction, answer, NOT_READ):
            return
        orders = answer["orders"]

        if not orders:
            await interaction.followup.send("No orders found.", ephemeral=True)
            return

        embed = discord.Embed(
            title="Orders" + (f" ({status})" if status else ""),
            color=discord.Color.blue()
        )

        status_emoji = {
            "pending": "\u23f3",
            "confirmed": "\u2705",
            "in_progress": "\U0001f504",
            "completed": "\U0001f389",
            "cancelled": "\u274c"
        }

        for order in orders[:15]:
            emoji = status_emoji.get(order["status"], "\u2753")
            booster = "Unassigned" if not order.get("booster_id") else "Assigned"
            embed.add_field(
                name=f"{emoji} {order['order_number']}",
                value=(
                    f"**{order['service_name']}**\n"
                    f"Customer: {order['customer_name']}\n"
                    f"Total: {order_price(order)}\n"
                    f"Booster: {booster}"
                ),
                inline=True
            )

        await interaction.followup.send(embed=embed, ephemeral=True)

    @admin_group.command(name="assign", description="Assign a booster to an order")
    @is_admin()
    @app_commands.checks.cooldown(3, 30.0)
    @app_commands.describe(
        order_number="Order number (e.g., WOW-0001)",
        booster="The booster to assign"
    )
    async def assign_booster(
        self,
        interaction: discord.Interaction,
        order_number: str,
        booster: discord.Member
    ):
        await interaction.response.defer()

        order_number = validate_order_number(order_number)
        if not order_number:
            await interaction.followup.send("Invalid order number format. Expected e.g. WOW-0001.", ephemeral=True)
            return

        booster_cog, ticket_channel = self.bot.get_cog("BoosterCog"), None
        async with booster_cog.opening_ticket(order_number) if booster_cog else nullcontext():
            # Read now: whoever was opening its ticket can have started it
            order = await self.api.get_order(order_number)
            if not order:
                await interaction.followup.send("Order not found.", ephemeral=True)
                return

            # Update order with booster
            result = await self.api.assign_booster(
                order_number, str(booster.id),
                "in_progress" if order["status"] == "confirmed" else order["status"], interaction.user.id,
            )

            if await refused(interaction, result, "Failed to assign booster.", public=True):
                return

            # Its ticket, as from the web: opened, or with the booster who had the order out of it
            now = await self.api.get_order(order_number)
            if booster_cog and now:
                try:
                    ticket_channel = await booster_cog.match_ticket(
                        interaction.guild, now, booster, former_id=order.get("booster_discord_id"),
                    )
                except discord.HTTPException as e:  # the check of the orders tries it again
                    logger.warning("[Admin] Could not match the ticket of %s: %s", order_number, e)

        embed = discord.Embed(
            title="Booster Assigned",
            description=f"**{booster.display_name}** has been assigned to order **{order_number}**",
            color=discord.Color.green()
        )
        if ticket_channel:
            embed.add_field(name="Ticket Channel", value=ticket_channel.mention, inline=False)
        elif now and now["status"] == "pending":
            embed.add_field(name="Ticket Channel", value="It opens when the order is paid, and then it starts.", inline=False)

        await interaction.followup.send(embed=embed)

        # The backend tells the booster, the customer and whoever had the order. The ticket calls the two of them.

    @admin_group.command(name="confirm", description="Confirm payment received for an order")
    @is_admin()
    @app_commands.checks.cooldown(3, 30.0)
    @app_commands.describe(
        order_number="Order number (e.g., WOW-0001)",
        gold_amount="Amount of gold received",
        character_received="Character that received the gold",
        realm_received="Realm of the receiving character",
        payment_method="How the gold was received",
        total_gold="Override total gold for this order (for price negotiations)"
    )
    @app_commands.choices(payment_method=[
        app_commands.Choice(name="Trade", value="trade"),
        app_commands.Choice(name="Mail", value="mail"),
        app_commands.Choice(name="Auction House", value="auction"),
        app_commands.Choice(name="Other", value="other")
    ])
    async def confirm_payment(
        self,
        interaction: discord.Interaction,
        order_number: str,
        gold_amount: int,
        character_received: str,
        realm_received: str,
        payment_method: str = "trade",
        total_gold: int = None
    ):
        order_number = validate_order_number(order_number)
        if not order_number:
            await interaction.response.send_message("Invalid order number format. Expected e.g. WOW-0001.", ephemeral=True)
            return
        order = await self.api.get_order(order_number)
        if not order:
            await interaction.response.send_message("Order not found.", ephemeral=True)
            return

        # Create transaction record
        transaction_data = {
            "order_number": order_number,
            "gold_amount": gold_amount,
            "paid_by_discord_id": order.get("customer_discord_id"),
            "character_received": character_received,
            "realm_received": realm_received,
            "payment_method": payment_method,
            "confirmed_by_discord_id": str(interaction.user.id),
            "notes": f"Confirmed by {interaction.user.display_name}"
        }

        # Include total_gold override if provided
        if total_gold is not None:
            transaction_data["total_gold"] = total_gold

        result = await self.api.create_transaction(transaction_data)
        if not result or "error" in result:
            reason = result["error"] if result else "Failed to record transaction."
            await interaction.response.send_message(reason, ephemeral=True)
            return

        if result.get("fully_paid"):
            status_msg = "Payment fully confirmed! Order is ready for boosting."
        else:
            remaining = result["total_gold"] - result["gold_paid"]
            status_msg = f"Partial payment recorded. {remaining:,}g remaining."

        embed = discord.Embed(
            title="Payment Recorded",
            description=status_msg,
            color=discord.Color.green()
        )
        embed.add_field(name="Order", value=order_number, inline=True)
        embed.add_field(name="Received", value=f"{gold_amount:,}g", inline=True)
        embed.add_field(name="Total Paid", value=f"{result['gold_paid']:,}g / {result['total_gold']:,}g", inline=True)
        embed.add_field(name="Received By", value=f"{character_received}-{realm_received}", inline=True)
        embed.add_field(name="Method", value=payment_method.title(), inline=True)
        embed.add_field(name="Transaction ID", value=result["transaction_id"][:8], inline=True)

        # Show if total gold was overridden
        if total_gold is not None:
            embed.add_field(name="Price Override", value=f"Total changed to {total_gold:,}g", inline=False)

        await interaction.response.send_message(embed=embed, ephemeral=True)

        # The backend tells the customer, also when it is only a part

    @admin_group.command(name="payments", description="View payment history for an order")
    @is_admin()
    @app_commands.checks.cooldown(3, 30.0)
    @app_commands.describe(order_number="Order number (e.g., WOW-0001)")
    async def view_payments(
        self,
        interaction: discord.Interaction,
        order_number: str
    ):
        order_number = validate_order_number(order_number)
        if not order_number:
            await interaction.response.send_message("Invalid order number format. Expected e.g. WOW-0001.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        result = await self.api.get_transactions(order_number, interaction.user.id)
        if await refused(interaction, result, NOT_READ):
            return

        embed = discord.Embed(
            title=f"Payment History: {order_number}",
            description=f"Total: {result['gold_paid']:,}g / {result['total_gold']:,}g",
            color=discord.Color.gold()
        )

        if not result["transactions"]:
            embed.add_field(name="No Payments", value="No payments recorded yet.", inline=False)
        else:
            for i, t in enumerate(result["transactions"][:10], 1):
                method = t.get("payment_method", "unknown").title()
                confirmed_at = t.get("confirmed_at", "Unknown")[:10] if t.get("confirmed_at") else "Unknown"
                embed.add_field(
                    name=f"#{i} - {t['gold_amount']:,}g ({t['type']})",
                    value=f"To: {t['character_received']}-{t['realm_received']}\n"
                          f"Method: {method} | Date: {confirmed_at}",
                    inline=False
                )

        await interaction.followup.send(embed=embed, ephemeral=True)

    @admin_group.command(name="stats", description="View order statistics")
    @is_admin()
    @app_commands.checks.cooldown(3, 30.0)
    async def view_stats(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        stats = await self.api.order_stats(interaction.user.id)
        if await refused(interaction, stats, NOT_READ):
            return
        counts = stats["counts"]
        total_gold = stats["completed_gold"]
        total_revenue = stats["gold_received"]

        embed = discord.Embed(
            title="Order Statistics",
            color=discord.Color.gold()
        )

        embed.add_field(name="Total Orders", value=str(sum(counts.values())), inline=True)
        for state, icon in (
            ("pending", "⏳"), ("confirmed", "✅"), ("rolling", "🎲"),
            ("in_progress", "🔄"), ("completed", "🎉"), ("cancelled", "❌"),
        ):
            embed.add_field(
                name=state.replace("_", " ").title(), value=f"{icon} {counts[state]}", inline=True,
            )

        embed.add_field(
            name="Total Gold Earned",
            value=f"\U0001f4b0 {total_gold:,}g",
            inline=True
        )
        embed.add_field(
            name="Gold Received",
            value=f"\U0001f4b0 {total_revenue:,}g",
            inline=True
        )

        await interaction.followup.send(embed=embed, ephemeral=True)

    @admin_group.command(name="cancel", description="Cancel an order")
    @is_admin()
    @app_commands.checks.cooldown(3, 30.0)
    @app_commands.describe(order_number="Order number to cancel", reason="Reason for cancellation")
    async def cancel_order(
        self,
        interaction: discord.Interaction,
        order_number: str,
        reason: app_commands.Range[str, 1, 1000] = None
    ):
        await interaction.response.defer()

        order_number = validate_order_number(order_number)
        if not order_number:
            await interaction.followup.send("Invalid order number format. Expected e.g. WOW-0001.", ephemeral=True)
            return

        order = await self.api.get_order(order_number)
        if not order:
            await interaction.followup.send("Order not found.", ephemeral=True)
            return

        # The history of the order keeps the reason and who wrote it. Its notes are what the customer asked for.
        result = await self.api.change_order(order_number, {"status": "cancelled", "reason": reason}, interaction.user.id)
        if await refused(interaction, result, "Failed to cancel order. Please try again.", public=True):
            return

        embed = discord.Embed(
            title="Order Cancelled",
            description=f"Order **{order_number}** has been cancelled.",
            color=discord.Color.red()
        )
        if reason:
            embed.add_field(name="Reason", value=reason, inline=False)

        await interaction.followup.send(embed=embed)

        # The check of the cancelled orders (tickets.py) closes the ticket and tells the customer and the boosters

    @admin_group.command(name="complete", description="Mark an order as completed")
    @is_admin()
    @app_commands.checks.cooldown(3, 30.0)
    @app_commands.describe(order_number="Order number to complete")
    async def complete_order(
        self,
        interaction: discord.Interaction,
        order_number: str
    ):
        await interaction.response.defer()

        order_number = validate_order_number(order_number)
        if not order_number:
            await interaction.followup.send("Invalid order number format. Expected e.g. WOW-0001.", ephemeral=True)
            return

        order = await self.api.get_order(order_number)
        if not order:
            await interaction.followup.send("Order not found.", ephemeral=True)
            return

        if order["status"] != "in_progress":
            await interaction.followup.send(
                "This order is not in progress. Only in-progress orders can be completed.",
                ephemeral=True
            )
            return

        result = await self.api.change_order(order_number, {"status": "completed"}, interaction.user.id)
        if await refused(interaction, result, "Failed to complete order. Please try again.", public=True):
            return

        embed = discord.Embed(
            title="Order Completed!",
            description=f"Order **{order_number}** has been marked as completed.",
            color=discord.Color.gold()
        )
        embed.add_field(name="Service", value=order["service_name"], inline=True)
        if order.get("booster_discord_id"):
            embed.add_field(name="Booster", value=f"<@{order['booster_discord_id']}>", inline=True)

        await interaction.followup.send(embed=embed)

        # The backend tells the customer, and the ticket stays open for the payouts (webhook_handlers.py)

    @admin_group.command(name="setprice", description="Set the price for a custom order")
    @is_admin()
    @app_commands.checks.cooldown(3, 30.0)
    @app_commands.describe(
        order_number="Order number (e.g., WOW-0001)",
        gold_amount="Total gold price for this order"
    )
    async def set_price(
        self,
        interaction: discord.Interaction,
        order_number: str,
        gold_amount: int
    ):
        """Set the price for a custom order after negotiation."""
        # Discord waits three seconds for an answer, and the API can take longer.
        await interaction.response.defer(ephemeral=True)
        order_number = validate_order_number(order_number)
        if not order_number:
            await interaction.followup.send("Invalid order number format. Expected e.g. WOW-0001.", ephemeral=True)
            return
        order = await self.api.get_order(order_number)
        if not order:
            await interaction.followup.send("Order not found.", ephemeral=True)
            return

        if order["status"] not in ["pending", "confirmed"]:
            await interaction.followup.send(
                "Can only set price for pending or confirmed orders.",
                ephemeral=True
            )
            return

        # Update order with new price
        result = await self.api.change_order(order_number, {"total_gold": gold_amount}, interaction.user.id)
        if await refused(interaction, result, "Failed to update price."):
            return

        embed = discord.Embed(
            title="Price Set",
            description=f"Price for order **{order_number}** has been set.",
            color=discord.Color.green()
        )
        embed.add_field(name="Service", value=order["service_name"], inline=True)
        embed.add_field(name="New Price", value=f"{gold_amount:,}g", inline=True)
        embed.add_field(name="Previous Price", value=f"{order['total_gold']:,}g", inline=True)

        await interaction.followup.send(embed=embed, ephemeral=True)

        # Update the payment ticket channel if it exists
        if order.get("discord_channel_id"):
            try:
                ticket_channel = interaction.guild.get_channel(int(order["discord_channel_id"]))
                if ticket_channel:
                    price_embed = discord.Embed(
                        title="Price Confirmed!",
                        description=f"The price for this order has been set to **{gold_amount:,}g**",
                        color=discord.Color.gold()
                    )
                    price_embed.add_field(name="Service", value=order["service_name"], inline=False)
                    add_team(price_embed, order)
                    payment = await self.api.get_payment(order_number)
                    # An order that is paid already, or whose payment was marked as sent, can get another price
                    to_pay = not payment or payment["left"] > 0
                    if to_pay and kind_of_ticket(ticket_channel, order_number) == "payment":
                        add_how_to_pay(price_embed, order_number, payment)
                    elif to_pay:  # its booster reads this ticket, and the code is not for them
                        price_embed.add_field(
                            name="📋 How to Pay", inline=False,
                            value=f"The steps are on [your order page]({Config.FRONTEND_URL}/lookup?order={order_number})",
                        )
                    # Read again: the first price is what starts the deadline.
                    add_payment_deadline(price_embed, await self.api.get_order(order_number))
                    await ticket_channel.send(embed=price_embed)

                    # Ping the customer
                    customer_id = order.get("customer_discord_id")
                    if customer_id:
                        await ticket_channel.send(
                            f"<@{customer_id}> The price has been set!" + (" Please proceed with payment." if to_pay else "")
                        )
            except discord.Forbidden:
                logger.warning("No permission to update ticket channel for price set")
            except discord.HTTPException as e:
                logger.error("Discord error updating ticket channel: %s", e)
            except Exception as e:
                logger.error("Error updating ticket channel: %s", e)
        # The backend tells the customer in private, also when a price changes

    @admin_group.command(name="payout", description="Record a payout to a booster for an order")
    @is_admin()
    @app_commands.checks.cooldown(3, 30.0)
    @app_commands.describe(
        order_number="Order number (e.g., WOW-0001)",
        gold_amount="Amount of gold paid to booster",
        booster_character="Booster's character that received the gold",
        booster_realm="Realm of the booster's character"
    )
    async def record_payout(
        self,
        interaction: discord.Interaction,
        order_number: str,
        gold_amount: int,
        booster_character: str,
        booster_realm: str
    ):
        order_number = validate_order_number(order_number)
        if not order_number:
            await interaction.response.send_message("Invalid order number format. Expected e.g. WOW-0001.", ephemeral=True)
            return
        order = await self.api.get_order(order_number)
        if not order:
            await interaction.response.send_message("Order not found.", ephemeral=True)
            return

        if not order.get("booster_discord_id"):
            await interaction.response.send_message("This order has no booster assigned.", ephemeral=True)
            return

        if order.get("required_boosters", 1) > 1 or (await self.api.get_group(order_number) or {}).get("boosters"):
            await interaction.response.send_message(
                "Use Booster Pays in the admin panel. Each booster confirms their own payment code.",
                ephemeral=True,
            )
            return
        booster_earnings = order["booster_earnings"]

        # Create payout transaction record
        transaction_data = {
            "order_number": order_number,
            "gold_amount": gold_amount,
            "type": "payout",
            "character_received": booster_character,
            "realm_received": booster_realm,
            "confirmed_by_discord_id": str(interaction.user.id),
            "notes": f"Payout to booster for order {order_number}"
        }

        result = await self.api.create_transaction(transaction_data)
        if not result or "error" in result:
            reason = result["error"] if result else "Failed to record payout."
            await interaction.response.send_message(reason, ephemeral=True)
            return

        embed = discord.Embed(
            title="Booster Payout Recorded",
            description=f"Payout recorded for order **{order_number}**",
            color=discord.Color.green()
        )
        embed.add_field(name="Amount Paid", value=f"{gold_amount:,}g", inline=True)
        embed.add_field(name="Booster Earnings", value=f"{booster_earnings:,}g", inline=True)
        embed.add_field(name="Sent To", value=f"{booster_character}-{booster_realm}", inline=True)
        embed.add_field(name="Booster", value=f"<@{order['booster_discord_id']}>", inline=True)

        await interaction.response.send_message(embed=embed, ephemeral=True)

        # The backend tells the booster

    @admin_group.command(name="summary", description="View weekly performance summary")
    @is_admin()
    @app_commands.checks.cooldown(3, 30.0)
    async def view_summary(self, interaction: discord.Interaction):
        """Generate a performance summary with top boosters."""
        await interaction.response.defer(ephemeral=True)

        answer = await self.api.staff_orders(interaction.user.id, limit=500)
        if await refused(interaction, answer, NOT_READ):
            return
        orders = answer["orders"]

        # Calculate stats
        total_orders = len(orders)
        pending = [o for o in orders if o["status"] == "pending"]
        confirmed = [o for o in orders if o["status"] == "confirmed"]
        in_progress = [o for o in orders if o["status"] == "in_progress"]
        completed = [o for o in orders if o["status"] == "completed"]
        cancelled = [o for o in orders if o["status"] == "cancelled"]
        total_gold = sum(o["total_gold"] for o in completed)
        gold_received = sum(o.get("gold_paid", 0) for o in orders)

        # An order names only the leader of its team, with the gold of all of it: the API knows who earned what
        top_boosters = await self.api.top_boosters(interaction.user.id)

        # Create embed
        from datetime import datetime, timezone
        embed = discord.Embed(
            title="Performance Summary",
            description=f"Summary as of {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
            color=discord.Color.gold()
        )

        # Order counts
        embed.add_field(name="Total Orders", value=str(total_orders), inline=True)
        embed.add_field(name="Pending", value=f"⏳ {len(pending)}", inline=True)
        embed.add_field(name="Confirmed", value=f"✅ {len(confirmed)}", inline=True)
        embed.add_field(name="In Progress", value=f"🔄 {len(in_progress)}", inline=True)
        embed.add_field(name="Completed", value=f"✨ {len(completed)}", inline=True)
        embed.add_field(name="Cancelled", value=f"❌ {len(cancelled)}", inline=True)

        # Financial stats
        embed.add_field(name="Total Gold Earned", value=f"💰 {total_gold:,}g", inline=True)
        embed.add_field(name="Gold Received", value=f"💵 {gold_received:,}g", inline=True)

        completion_rate = (len(completed) / total_orders * 100) if total_orders > 0 else 0
        embed.add_field(name="Completion Rate", value=f"📊 {completion_rate:.1f}%", inline=True)

        # Top boosters leaderboard
        if top_boosters:
            leaderboard = []
            medals = ["🥇", "🥈", "🥉"]
            for i, row in enumerate(top_boosters):
                medal = medals[i] if i < 3 else "▫️"
                name = discord.utils.escape_markdown(row["discord_username"])
                count = f"{row['orders']} order{'s' if row['orders'] != 1 else ''}"
                leaderboard.append(f"{medal} **{name}** - {count} ({row['gold']:,}g)")

            embed.add_field(name="Top Boosters", value="\n".join(leaderboard), inline=False)
        else:
            nobody = "*No completed orders yet*" if top_boosters is not None else "*Could not read it. Try again later*"
            embed.add_field(name="Top Boosters", value=nobody, inline=False)

        await interaction.followup.send(embed=embed, ephemeral=True)


async def setup(bot):
    await bot.add_cog(AdminCog(bot))
