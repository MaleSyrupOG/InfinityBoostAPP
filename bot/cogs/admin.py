import logging

import discord
from discord.ext import commands
from discord import app_commands
from config import Config
from validation import validate_order_number

logger = logging.getLogger(__name__)


class APIClient:
    """Thin wrapper delegating HTTP to the shared bot session."""

    def __init__(self, bot):
        self._bot = bot

    @property
    def _session(self):
        return self._bot.api_client.session

    async def list_orders(self, status: str = None, limit: int = 50) -> list:
        try:
            params = {"limit": limit}
            if status:
                params["status"] = status

            async with self._session.get(
                "/bot/orders",
                params=params,
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data.get("orders", [])
                return []
        except Exception as e:
            logger.error("API connection error: %s", e)
            return []

    async def get_order(self, order_number: str) -> dict | None:
        try:
            async with self._session.get(
                f"/bot/orders/{order_number}",
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except Exception as e:
            logger.error("API connection error: %s", e)
            return None

    async def update_order(self, order_number: str, update_data: dict) -> bool:
        try:
            async with self._session.patch(
                f"/bot/orders/{order_number}",
                json=update_data,
            ) as resp:
                return resp.status == 200
        except Exception as e:
            logger.error("API connection error: %s", e)
            return False

    async def create_transaction(self, data: dict) -> dict | None:
        """Create a payment transaction record."""
        try:
            async with self._session.post(
                "/bot/transactions",
                json=data,
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                else:
                    error = await resp.text()
                    logger.error("Transaction API Error: %s", error)
                    return None
        except Exception as e:
            logger.error("API connection error: %s", e)
            return None

    async def get_transactions(self, order_number: str) -> dict | None:
        """Get transactions for an order."""
        try:
            async with self._session.get(
                f"/bot/transactions/{order_number}",
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except Exception as e:
            logger.error("API connection error: %s", e)
            return None

    async def toggle_booster_availability(self, discord_id: str) -> dict | None:
        """Toggle booster availability status."""
        try:
            async with self._session.post(
                f"/bot/boosters/{discord_id}/toggle-availability",
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except Exception as e:
            logger.error("API connection error: %s", e)
            return None

    async def get_booster_info(self, discord_id: str) -> dict | None:
        """Get booster information."""
        try:
            async with self._session.get(
                f"/bot/boosters/{discord_id}",
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except Exception as e:
            logger.error("API connection error: %s", e)
            return None

    async def get_booster_orders(self, discord_id: str, status: str = None) -> dict | None:
        """Get orders assigned to a booster."""
        try:
            params = {}
            if status:
                params["status"] = status
            async with self._session.get(
                f"/bot/boosters/{discord_id}/orders",
                params=params,
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except Exception as e:
            logger.error("API connection error: %s", e)
            return None


def is_admin():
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


class AdminCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.api = APIClient(bot)

    async def cog_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.CommandOnCooldown):
            await interaction.response.send_message(
                f"Please wait {error.retry_after:.0f}s before using this command again.",
                ephemeral=True
            )
        else:
            raise error

    admin_group = app_commands.Group(
        name="admin",
        description="Admin commands",
        default_permissions=discord.Permissions(administrator=True),
        guild_only=True
    )

    async def create_order_ticket(
        self,
        guild: discord.Guild,
        order: dict,
        booster: discord.Member,
        customer_id: int
    ) -> discord.TextChannel | None:
        """Create a ticket channel for an order with booster assigned."""
        if not Config.TICKET_CATEGORY_ID:
            return None

        category = guild.get_channel(Config.TICKET_CATEGORY_ID)
        if not category:
            return None

        # Get customer member
        customer = guild.get_member(customer_id)

        # Create channel permissions - only booster, admins, and customer can see
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            guild.me: discord.PermissionOverwrite(
                read_messages=True,
                send_messages=True,
                manage_channels=True
            ),
            booster: discord.PermissionOverwrite(
                read_messages=True,
                send_messages=True,
                attach_files=True
            )
        }

        # Add customer permissions if they're in the server
        if customer:
            overwrites[customer] = discord.PermissionOverwrite(
                read_messages=True,
                send_messages=True,
                attach_files=True
            )

        # Add admin role permissions
        if Config.ADMIN_ROLE_ID:
            admin_role = guild.get_role(Config.ADMIN_ROLE_ID)
            if admin_role:
                overwrites[admin_role] = discord.PermissionOverwrite(
                    read_messages=True,
                    send_messages=True,
                    manage_channels=True
                )

        channel_name = f"order-{order['order_number'].lower()}"

        try:
            channel = await guild.create_text_channel(
                name=channel_name,
                category=category,
                overwrites=overwrites,
                reason=f"Order ticket for {order['order_number']} - Booster: {booster.display_name}"
            )

            # Send welcome message
            customer_mention = customer.mention if customer else f"Customer (ID: {customer_id})"
            embed = discord.Embed(
                title=f"Order {order['order_number']}",
                description=f"Booster {booster.mention} has been assigned to this order.",
                color=discord.Color.green()
            )
            embed.add_field(name="Customer", value=customer_mention, inline=True)
            embed.add_field(name="Booster", value=booster.mention, inline=True)
            embed.add_field(name="Service", value=order["service_name"], inline=True)
            embed.add_field(name="Character", value=f"{order['character_name']}-{order['character_realm']}", inline=True)
            embed.add_field(name="Region", value=order["region"].upper(), inline=True)
            embed.add_field(name="Total", value=f"{order['total_gold']:,}g", inline=True)

            await channel.send(embed=embed)
            await channel.send(f"{booster.mention} {customer_mention} - Your order ticket is ready! Use this channel to communicate about the boost.")

            return channel
        except discord.Forbidden:
            return None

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

        orders = await self.api.list_orders(status=status)

        if not orders:
            await interaction.followup.send("No orders found.", ephemeral=True)
            return

        embed = discord.Embed(
            title="Orders" + (f" ({status})" if status else ""),
            color=discord.Color.blue()
        )

        status_emoji = {
            "pending": "???",
            "confirmed": "???",
            "in_progress": "????",
            "completed": "???",
            "cancelled": "???"
        }

        for order in orders[:15]:
            emoji = status_emoji.get(order["status"], "???")
            booster = "Unassigned" if not order.get("booster_id") else "Assigned"
            embed.add_field(
                name=f"{emoji} {order['order_number']}",
                value=(
                    f"**{order['service_name']}**\n"
                    f"Customer: {order['customer_name']}\n"
                    f"Total: {order['total_gold']:,}g\n"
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

        order = await self.api.get_order(order_number)
        if not order:
            await interaction.followup.send("Order not found.", ephemeral=True)
            return

        # Update order with booster
        success = await self.api.update_order(order_number, {
            "booster_discord_id": str(booster.id),
            "status": "in_progress" if order["status"] == "confirmed" else order["status"]
        })

        if not success:
            await interaction.followup.send("Failed to assign booster.", ephemeral=True)
            return

        # Create ticket channel for booster, customer, and admins
        ticket_channel = await self.create_order_ticket(
            interaction.guild,
            order,
            booster,
            int(order["customer_discord_id"])
        )

        # Update order with ticket channel ID
        if ticket_channel:
            await self.api.update_order(order_number, {
                "discord_channel_id": str(ticket_channel.id)
            })

        embed = discord.Embed(
            title="Booster Assigned",
            description=f"**{booster.display_name}** has been assigned to order **{order_number}**",
            color=discord.Color.green()
        )
        if ticket_channel:
            embed.add_field(name="Ticket Channel", value=ticket_channel.mention, inline=False)

        await interaction.followup.send(embed=embed)

        # Notify booster via DM
        try:
            booster_embed = discord.Embed(
                title="New Assignment!",
                description=f"You have been assigned to order **{order_number}**",
                color=discord.Color.blue()
            )
            booster_embed.add_field(name="Service", value=order["service_name"], inline=True)
            booster_embed.add_field(name="Character", value=f"{order['character_name']}-{order['character_realm']}", inline=True)
            booster_embed.add_field(name="Region", value=order["region"].upper(), inline=True)
            if ticket_channel:
                booster_embed.add_field(name="Ticket", value=f"Check {ticket_channel.mention} to communicate with the customer.", inline=False)

            await booster.send(embed=booster_embed)
        except discord.Forbidden:
            pass

        # Notify customer via DM
        try:
            customer = await self.bot.fetch_user(int(order["customer_discord_id"]))
            if customer:
                customer_embed = discord.Embed(
                    title="Booster Assigned!",
                    description=f"**{booster.display_name}** has been assigned to your order **{order_number}**",
                    color=discord.Color.green()
                )
                customer_embed.add_field(name="Service", value=order["service_name"], inline=True)
                if ticket_channel:
                    customer_embed.add_field(name="Ticket", value=f"Check {ticket_channel.mention} to communicate with your booster.", inline=False)
                await customer.send(embed=customer_embed)
        except (ValueError, discord.Forbidden):
            pass
        except discord.HTTPException as e:
            logger.warning("Failed to DM customer for assignment %s: %s", order_number, e)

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
        if not result:
            await interaction.response.send_message("Failed to record transaction.", ephemeral=True)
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

        await interaction.response.send_message(embed=embed)

        # Notify customer
        try:
            customer = await self.bot.fetch_user(int(order["customer_discord_id"]))
            if customer:
                customer_embed = discord.Embed(
                    title="Payment Confirmed!",
                    description=f"Your payment for order **{order_number}** has been confirmed.",
                    color=discord.Color.green()
                )
                customer_embed.add_field(name="Amount", value=f"{gold_amount:,}g", inline=True)
                customer_embed.add_field(name="Status", value=result["order_status"].replace("_", " ").title(), inline=True)
                await customer.send(embed=customer_embed)
        except (ValueError, discord.Forbidden):
            pass
        except discord.HTTPException as e:
            logger.warning("Failed to DM customer for payment confirmation %s: %s", order_number, e)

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
        result = await self.api.get_transactions(order_number)
        if not result:
            await interaction.response.send_message("Order not found or no transactions.", ephemeral=True)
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

        await interaction.response.send_message(embed=embed, ephemeral=True)

    @admin_group.command(name="stats", description="View order statistics")
    @is_admin()
    @app_commands.checks.cooldown(3, 30.0)
    async def view_stats(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        orders = await self.api.list_orders(limit=1000)

        # Calculate stats
        total_orders = len(orders)
        pending = sum(1 for o in orders if o["status"] == "pending")
        confirmed = sum(1 for o in orders if o["status"] == "confirmed")
        in_progress = sum(1 for o in orders if o["status"] == "in_progress")
        completed = sum(1 for o in orders if o["status"] == "completed")

        total_gold = sum(o["total_gold"] for o in orders if o["status"] == "completed")
        total_revenue = sum(o.get("gold_paid", 0) for o in orders)

        embed = discord.Embed(
            title="Order Statistics",
            color=discord.Color.gold()
        )

        embed.add_field(name="Total Orders", value=str(total_orders), inline=True)
        embed.add_field(name="Pending", value=f"??? {pending}", inline=True)
        embed.add_field(name="Confirmed", value=f"??? {confirmed}", inline=True)
        embed.add_field(name="In Progress", value=f"???? {in_progress}", inline=True)
        embed.add_field(name="Completed", value=f"??? {completed}", inline=True)
        embed.add_field(name="\u200b", value="\u200b", inline=True)

        embed.add_field(
            name="Total Gold Earned",
            value=f"???? {total_gold:,}g",
            inline=True
        )
        embed.add_field(
            name="Gold Received",
            value=f"???? {total_revenue:,}g",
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
        reason: str = None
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

        success = await self.api.update_order(order_number, {
            "status": "cancelled",
            "notes": f"Cancelled: {reason}" if reason else "Cancelled"
        })

        if not success:
            await interaction.followup.send("Failed to cancel order.", ephemeral=True)
            return

        embed = discord.Embed(
            title="Order Cancelled",
            description=f"Order **{order_number}** has been cancelled.",
            color=discord.Color.red()
        )
        if reason:
            embed.add_field(name="Reason", value=reason, inline=False)

        await interaction.followup.send(embed=embed)

        # Delete the ticket channel if it exists
        if order.get("discord_channel_id"):
            try:
                ticket_channel = interaction.guild.get_channel(int(order["discord_channel_id"]))
                if ticket_channel:
                    # Send cancellation message to the ticket
                    cancel_embed = discord.Embed(
                        title="Order Cancelled",
                        description=f"Order **{order_number}** has been cancelled.\n\nThis ticket will be deleted in 60 seconds.",
                        color=discord.Color.red()
                    )
                    if reason:
                        cancel_embed.add_field(name="Reason", value=reason, inline=False)
                    await ticket_channel.send(embed=cancel_embed)

                    # Schedule channel deletion after 60 seconds
                    import asyncio
                    await asyncio.sleep(60)
                    try:
                        await ticket_channel.delete(reason=f"Order {order_number} cancelled")
                    except (discord.NotFound, discord.Forbidden):
                        pass
            except Exception as e:
                logger.error("Error deleting ticket channel: %s", e)

        # Notify customer via DM
        try:
            customer = await self.bot.fetch_user(int(order["customer_discord_id"]))
            if customer:
                customer_embed = discord.Embed(
                    title="Order Cancelled",
                    description=f"Your order **{order_number}** has been cancelled.",
                    color=discord.Color.red()
                )
                customer_embed.add_field(name="Service", value=order["service_name"], inline=True)
                if reason:
                    customer_embed.add_field(name="Reason", value=reason, inline=False)
                customer_embed.set_footer(text="If you have any questions, please contact support.")
                await customer.send(embed=customer_embed)
        except (ValueError, discord.Forbidden):
            pass
        except discord.HTTPException as e:
            logger.warning("Failed to DM customer for cancellation %s: %s", order_number, e)

        # Notify booster via DM (if one was assigned)
        if order.get("booster_discord_id"):
            try:
                booster = await self.bot.fetch_user(int(order["booster_discord_id"]))
                if booster:
                    booster_embed = discord.Embed(
                        title="Order Cancelled",
                        description=f"Order **{order_number}** that you were assigned to has been cancelled.",
                        color=discord.Color.red()
                    )
                    booster_embed.add_field(name="Service", value=order["service_name"], inline=True)
                    if reason:
                        booster_embed.add_field(name="Reason", value=reason, inline=False)
                    await booster.send(embed=booster_embed)
            except (ValueError, discord.Forbidden):
                pass
            except discord.HTTPException as e:
                logger.warning("Failed to DM booster for cancellation %s: %s", order_number, e)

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

        success = await self.api.update_order(order_number, {
            "status": "completed"
        })

        if not success:
            await interaction.followup.send("Failed to complete order.", ephemeral=True)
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

        # Notify customer via DM
        try:
            customer = await self.bot.fetch_user(int(order["customer_discord_id"]))
            if customer:
                customer_embed = discord.Embed(
                    title="Order Completed!",
                    description=f"Your order **{order_number}** has been completed!",
                    color=discord.Color.gold()
                )
                customer_embed.add_field(name="Service", value=order["service_name"], inline=True)
                customer_embed.add_field(
                    name="Thank You",
                    value="Thank you for using Infinity Boost!",
                    inline=False
                )
                await customer.send(embed=customer_embed)
        except (ValueError, discord.Forbidden):
            pass
        except discord.HTTPException as e:
            logger.warning("Failed to DM customer for completion %s: %s", order_number, e)

        # Delete the ticket channel after 60 seconds
        if order.get("discord_channel_id"):
            try:
                ticket_channel = interaction.guild.get_channel(int(order["discord_channel_id"]))
                if ticket_channel:
                    completion_embed = discord.Embed(
                        title="Order Completed!",
                        description=f"Order **{order_number}** has been completed successfully.\n\nThis ticket will be deleted in 60 seconds.",
                        color=discord.Color.gold()
                    )
                    completion_embed.set_footer(text="Thank you for using Infinity Boost!")
                    await ticket_channel.send(embed=completion_embed)

                    import asyncio
                    await asyncio.sleep(60)
                    try:
                        await ticket_channel.delete(reason=f"Order {order_number} completed")
                    except (discord.NotFound, discord.Forbidden):
                        pass
            except Exception as e:
                logger.error("Error deleting ticket channel: %s", e)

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
        order_number = validate_order_number(order_number)
        if not order_number:
            await interaction.response.send_message("Invalid order number format. Expected e.g. WOW-0001.", ephemeral=True)
            return
        order = await self.api.get_order(order_number)
        if not order:
            await interaction.response.send_message("Order not found.", ephemeral=True)
            return

        if order["status"] not in ["pending", "confirmed"]:
            await interaction.response.send_message(
                "Can only set price for pending or confirmed orders.",
                ephemeral=True
            )
            return

        # Update order with new price
        success = await self.api.update_order(order_number, {
            "total_gold": gold_amount
        })

        if not success:
            await interaction.response.send_message("Failed to update price.", ephemeral=True)
            return

        embed = discord.Embed(
            title="Price Set",
            description=f"Price for order **{order_number}** has been set.",
            color=discord.Color.green()
        )
        embed.add_field(name="Service", value=order["service_name"], inline=True)
        embed.add_field(name="New Price", value=f"{gold_amount:,}g", inline=True)
        embed.add_field(name="Previous Price", value=f"{order['total_gold']:,}g", inline=True)

        await interaction.response.send_message(embed=embed)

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
                    price_embed.add_field(
                        name="Payment Instructions",
                        value=(
                            "1. Trade gold to our designated character\n"
                            "2. Take a screenshot of the trade\n"
                            "3. Post it in this channel\n"
                            "4. An admin will confirm your payment"
                        ),
                        inline=False
                    )
                    await ticket_channel.send(embed=price_embed)

                    # Ping the customer
                    customer_id = order.get("customer_discord_id")
                    if customer_id:
                        await ticket_channel.send(f"<@{customer_id}> The price has been set! Please proceed with payment.")
            except Exception as e:
                logger.error("Error updating ticket channel: %s", e)

        # Notify customer via DM
        try:
            customer = await self.bot.fetch_user(int(order["customer_discord_id"]))
            if customer:
                customer_embed = discord.Embed(
                    title="Price Set for Your Order!",
                    description=f"The price for order **{order_number}** has been confirmed.",
                    color=discord.Color.gold()
                )
                customer_embed.add_field(name="Service", value=order["service_name"], inline=True)
                customer_embed.add_field(name="Total", value=f"{gold_amount:,}g", inline=True)
                customer_embed.add_field(
                    name="Next Steps",
                    value="Please proceed with payment in your ticket channel.",
                    inline=False
                )
                await customer.send(embed=customer_embed)
        except (ValueError, discord.Forbidden):
            pass
        except discord.HTTPException as e:
            logger.warning("Failed to DM customer for price set %s: %s", order_number, e)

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

        # Calculate booster earnings (65% of gold_paid)
        booster_earnings = int(order.get("gold_paid", 0) * 0.65)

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
        if not result:
            await interaction.response.send_message("Failed to record payout.", ephemeral=True)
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

        await interaction.response.send_message(embed=embed)

        # Notify booster via DM
        try:
            booster = await self.bot.fetch_user(int(order["booster_discord_id"]))
            if booster:
                booster_embed = discord.Embed(
                    title="Payout Received!",
                    description=f"You've been paid for order **{order_number}**",
                    color=discord.Color.gold()
                )
                booster_embed.add_field(name="Amount", value=f"{gold_amount:,}g", inline=True)
                booster_embed.add_field(name="Sent To", value=f"{booster_character}-{booster_realm}", inline=True)
                booster_embed.add_field(name="Service", value=order["service_name"], inline=True)
                await booster.send(embed=booster_embed)
        except (ValueError, discord.Forbidden):
            pass
        except discord.HTTPException as e:
            logger.warning("Failed to DM booster for payout %s: %s", order_number, e)

    @admin_group.command(name="summary", description="View weekly performance summary")
    @is_admin()
    @app_commands.checks.cooldown(3, 30.0)
    async def view_summary(self, interaction: discord.Interaction):
        """Generate a performance summary with top boosters."""
        await interaction.response.defer(ephemeral=True)

        orders = await self.api.list_orders(limit=500)

        # Calculate stats
        total_orders = len(orders)
        pending = [o for o in orders if o["status"] == "pending"]
        confirmed = [o for o in orders if o["status"] == "confirmed"]
        in_progress = [o for o in orders if o["status"] == "in_progress"]
        completed = [o for o in orders if o["status"] == "completed"]
        cancelled = [o for o in orders if o["status"] == "cancelled"]
        total_gold = sum(o["total_gold"] for o in completed)
        gold_received = sum(o.get("gold_paid", 0) for o in orders)

        # Get top boosters
        booster_counts = {}
        booster_gold = {}
        for order in completed:
            if order.get("booster_discord_id"):
                bid = order["booster_discord_id"]
                booster_counts[bid] = booster_counts.get(bid, 0) + 1
                booster_gold[bid] = booster_gold.get(bid, 0) + order["total_gold"]

        top_boosters = sorted(booster_counts.items(), key=lambda x: x[1], reverse=True)[:5]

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
            for i, (booster_id, count) in enumerate(top_boosters):
                medal = medals[i] if i < 3 else "▫️"
                gold = booster_gold.get(booster_id, 0)
                try:
                    user = await self.bot.fetch_user(int(booster_id))
                    leaderboard.append(f"{medal} **{user.display_name}** - {count} orders ({gold:,}g)")
                except (ValueError, discord.NotFound, discord.HTTPException):
                    leaderboard.append(f"{medal} Unknown - {count} orders ({gold:,}g)")

            embed.add_field(name="Top Boosters", value="\n".join(leaderboard), inline=False)
        else:
            embed.add_field(name="Top Boosters", value="*No completed orders yet*", inline=False)

        await interaction.followup.send(embed=embed, ephemeral=True)


async def setup(bot):
    await bot.add_cog(AdminCog(bot))
