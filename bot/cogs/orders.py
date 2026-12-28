import asyncio
import logging
import uuid
from datetime import datetime, timezone
from functools import partial

import aiohttp
import discord
from discord.ext import commands
from cogs.base import BaseCog
from discord import app_commands
from config import Config
from roll_embed import order_price
from service_prices import add_team, add_total, balance_used, loyalty_notice, menu_price, options_notice, with_team
from validation import validate_order_number

logger = logging.getLogger(__name__)

TRY_LATER = "Failed to create order. Please try again later."

STATUS_ICONS = {
    "pending": "⏳", "confirmed": "✅", "rolling": "🎲",
    "in_progress": "⚙️", "completed": "🏁", "cancelled": "❌",
}

BOOST_STAGES = {
    "waiting": "Waiting to Start",
    "preparing": "Preparing",
    "in_progress": "In Progress",
    "final_stage": "Final Stage",
    "wrapping_up": "Wrapping Up",
    "waiting_completion": "Waiting for Completion",
}


REFUND_LABELS = {
    "pending": "Pending Refund",
    "awaiting_confirmation": "Awaiting your confirmation",
    "expired": "Code expired · ask for a replacement",
    "refunded": "Refunded",
}


class RefundModal(discord.ui.Modal, title="Confirm refund"):
    code = discord.ui.TextInput(label="Refund code", placeholder="REF-…", max_length=64)

    def __init__(self, view):
        super().__init__(timeout=300)
        self.receipt = view
        self.title = f"Received {view.amount:,}g? Confirm"

    async def on_submit(self, interaction: discord.Interaction):
        view = self.receipt
        if interaction.user.id != view.owner_id:
            await interaction.response.send_message("Only the customer can confirm.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        try:
            status, data = await view.api.confirm_refund(
                view.number, str(interaction.user.id), self.code.value.strip()
            )
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
            await interaction.followup.send("Check /my-status before trying again.", ephemeral=True)
            return
        if status == 200:
            message = f"Refunded · {view.number} · {data['amount']:,}g. Receipt confirmed."
        else:
            message = {
                400: "Invalid refund code.",
                403: "Only the customer can confirm.",
                409: "No refund awaiting confirmation. Check /my-status.",
                410: "Code expired. Ask the administrator for a replacement.",
                429: "Too many attempts. Please wait a minute.",
            }.get(status, "Check /my-status before trying again.")
        await interaction.followup.send(message, ephemeral=True)


class RefundView(discord.ui.View):
    def __init__(self, api, owner_id, number, amount):
        super().__init__(timeout=600)
        self.api = api
        self.owner_id = owner_id
        self.number = number
        self.amount = amount

    @discord.ui.button(label="Confirm refund", style=discord.ButtonStyle.success)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("Only the customer can confirm.", ephemeral=True)
            return
        await interaction.response.send_modal(RefundModal(self))


def customer_status(order: dict) -> str:
    """Show the booster's current step only while the order is active."""
    status = order["status"]
    if status == "cancelled" and order.get("refund"):
        return "Cancelled · " + REFUND_LABELS[order["refund"]["status"]]
    if status == "in_progress":
        return BOOST_STAGES.get(order.get("current_step") or "waiting", "In Progress")
    return {"pending": "Pending Payment", "confirmed": "Payment Confirmed"}.get(
        status, status.replace("_", " ").title()
    )


def add_payment_deadline(embed: discord.Embed, order: dict | None) -> None:
    """Say until when the order can be paid, if the backend cancels it at the time saved in it.

    Nothing edits the message later, so it also says what stops the deadline and where to see a new one.
    """
    if not order or not order.get("payment_due_at") or order["status"] != "pending" or order.get("gold_paid"):
        return
    due = datetime.fromisoformat(order["payment_due_at"]).replace(tzinfo=timezone.utc)
    embed.add_field(
        name="Pay Before",
        value=(
            f"{discord.utils.format_dt(due, 'f')} ({discord.utils.format_dt(due, 'R')})\n"
            "If no payment has arrived or been marked as sent by then, the order is cancelled automatically.\n"
            f"Already paid? Mark it on [your order page]({Config.FRONTEND_URL}/lookup?order={order['order_number']}), "
            "which always shows the current deadline."
        ),
        inline=False,
    )


def add_custom_request(embed: discord.Embed, order: dict) -> None:
    """Show the whole request of a custom order: its name is only the beginning, and there is no other description."""
    notes = order.get("notes") or ""
    if notes.startswith("Custom Request: "):
        # In the description because a field takes 1024 characters, and the form can send that many.
        embed.description += f"\n\n**Request**\n{notes.removeprefix('Custom Request: ')[:1900]}"


class OrdersCog(BaseCog):
    def __init__(self, bot):
        self.bot = bot
        self.api = bot.shared_api
        self.schedule_max_days = None  # the limit of the API, for the form of /schedule
        # Register persistent view
        self.bot.add_view(CreateOrderView(self))

    def cog_unload(self) -> None:
        logger.info("[Orders] OrdersCog unloading")

    async def create_payment_ticket(
        self,
        guild: discord.Guild,
        order_number: str,
        customer: discord.Member,
        service_name: str,
        total_gold: int,
        character_name: str,
        character_realm: str,
        region: str
    ) -> discord.TextChannel | None:
        """Create a payment ticket for a pending order in WFPayment category."""
        if not Config.WFPAYMENT_CATEGORY_ID:
            return None

        category = guild.get_channel(Config.WFPAYMENT_CATEGORY_ID)
        if not category:
            logger.warning("[PaymentTicket] WFPayment category not found: %s", Config.WFPAYMENT_CATEGORY_ID)
            return None

        # Create channel permissions - only customer and admin
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            customer: discord.PermissionOverwrite(
                read_messages=True,
                send_messages=True,
                attach_files=True
            ),
            guild.me: discord.PermissionOverwrite(
                read_messages=True,
                send_messages=True,
                manage_channels=True
            )
        }

        # Add admin role permissions
        if Config.ADMIN_ROLE_ID:
            admin_role = guild.get_role(Config.ADMIN_ROLE_ID)
            if admin_role:
                overwrites[admin_role] = discord.PermissionOverwrite(
                    read_messages=True,
                    send_messages=True,
                    manage_channels=True
                )

        channel_name = f"payment-{order_number.lower()}"

        try:
            channel = await guild.create_text_channel(
                name=channel_name,
                category=category,
                overwrites=overwrites,
                reason=f"Payment ticket for {order_number}"
            )

            # A total of 0 is not always a price to set: a sale can take the whole price off. The API knows.
            # If it does not answer, the name says it: the form gives one of these and the web the other.
            order = await self.api.get_order(order_number)
            needs_price = (
                order.get("needs_price") if order else service_name.startswith(("[CUSTOM]", "[Custom Order]"))
            )

            if needs_price:
                # Custom order - price needs to be discussed
                embed = discord.Embed(
                    title=f"✨ Custom Order: {order_number}",
                    description=f"Hello {customer.mention}!\n\nYour custom order request has been submitted!",
                    color=discord.Color.purple()
                )
                embed.add_field(name="Request", value=service_name.removeprefix("[CUSTOM] "), inline=False)
                embed.add_field(name="Character", value=f"{character_name}-{character_realm}", inline=True)
                embed.add_field(name="Region", value=region.upper(), inline=True)
                embed.add_field(name="Price", value="**To Be Discussed**", inline=True)
                embed.add_field(
                    name="📋 What Happens Next",
                    value=(
                        "1. An admin will review your request\n"
                        "2. We'll discuss the details here and set the price\n"
                        "3. You trade the gold and an admin confirms your payment\n"
                        "4. Boosters roll for your order, and a new ticket opens when one is assigned"
                    ),
                    inline=False
                )
                embed.set_footer(text="There is nothing to pay until the price is set.")
            else:
                # Standard order with fixed price
                embed = discord.Embed(
                    title=f"💰 Payment Required: {order_number}" if total_gold else f"📦 Order Created: {order_number}",
                    description=(
                        f"Hello {customer.mention}!\n\nYour order has been created and is awaiting "
                        + ("payment." if total_gold else "review.")
                    ),
                    color=discord.Color.gold()
                )
                embed.add_field(name="Service", value=service_name, inline=True)
                # With balance, the staff has to know why less gold than the price arrives.
                add_total(embed, order if balance_used(order) else {"total_gold": total_gold})
                embed.add_field(name="Region", value=region.upper(), inline=True)
                embed.add_field(name="Character", value=f"{character_name}-{character_realm}", inline=False)
                add_team(embed, order)
                if total_gold:
                    embed.add_field(
                        name="📋 Payment Instructions",
                        value=(
                            "1. Trade gold to our designated character\n"
                            "2. Take a screenshot of the trade\n"
                            "3. Post it in this channel\n"
                            "4. An admin will confirm your payment"
                        ),
                        inline=False
                    )
                    add_payment_deadline(embed, order)
                else:
                    embed.add_field(
                        name="📋 What Happens Next",
                        value="The total is 0g: there is no gold to trade now. An admin will review your order.",
                        inline=False
                    )

            await channel.send(embed=embed)

            # Ping admin
            if Config.ADMIN_ROLE_ID:
                if needs_price:
                    task = "New custom order! Set its price with `/admin setprice`."
                elif total_gold:
                    task = "New order awaiting payment!"
                else:
                    task = "New order with a total of 0g! Review it in the admin panel."
                await channel.send(f"<@&{Config.ADMIN_ROLE_ID}> {task}")

            # Update order with payment channel ID
            await self.api.update_order(order_number, {"discord_channel_id": str(channel.id)})

            logger.info("[PaymentTicket] Created payment ticket for %s: %s", order_number, channel.id)
            return channel

        except discord.Forbidden:
            logger.warning("[PaymentTicket] Permission denied creating channel")
            return None
        except discord.HTTPException as e:
            logger.error("[PaymentTicket] Error creating ticket: %s", e)
            return None

    @commands.Cog.listener()
    async def on_ready(self):
        """Send or update the Create Order embed on bot startup."""
        await self.setup_create_order_embed()

    async def setup_create_order_embed(self):
        """Setup the Create Order embed in the designated channel."""
        if not Config.CREATE_ORDER_CHANNEL_ID:
            return

        for guild in self.bot.guilds:
            channel = guild.get_channel(Config.CREATE_ORDER_CHANNEL_ID)
            if channel:
                # Check if we already have a create order message in this channel
                # Look for our existing message to avoid duplicates
                existing_message = None
                try:
                    async for message in channel.history(limit=50):
                        if message.author == self.bot.user and message.embeds:
                            for embed in message.embeds:
                                if embed.title and "Create Your Order" in embed.title:
                                    existing_message = message
                                    break
                        if existing_message:
                            break
                except Exception:
                    pass

                # Create the embed
                embed = discord.Embed(
                    title="📦 Create Your Order",
                    description=(
                        "Welcome to **Infinity Boost**!\n\n"
                        "**📦 Browse Services** - Choose from our catalog of preset services with fixed prices.\n\n"
                        "**✨ Custom Order** - Need something specific? Describe what you want and we'll provide a personalized quote!\n\n"
                        "Most customers use Custom Order to discuss their exact needs with our team."
                    ),
                    color=discord.Color.gold()
                )
                embed.add_field(
                    name="Popular Services",
                    value="• Mythic+ Dungeons\n• Raid Carries\n• PvP Rating\n• Leveling\n• And more!",
                    inline=False
                )
                embed.set_footer(text="Click a button below to get started!")

                view = CreateOrderView(self)

                # Always delete old message and create fresh one to ensure buttons work
                if existing_message:
                    try:
                        await existing_message.delete()
                        logger.info("[Orders] Deleted old Create Order message")
                    except discord.HTTPException as e:
                        logger.warning("[Orders] Error deleting old message: %s", e)

                # Send new message with fresh view
                try:
                    await channel.send(embed=embed, view=view)
                    logger.info("[Orders] Sent Create Order embed to %s", channel.name)
                except discord.HTTPException as e:
                    logger.error("[Orders] Error sending embed: %s", e)
                break

    async def create_ticket_for_order(self, interaction: discord.Interaction, order_number: str, service: str) -> discord.TextChannel | None:
        """Create a ticket channel for the order."""
        if not Config.TICKET_CATEGORY_ID:
            return None

        category = interaction.guild.get_channel(Config.TICKET_CATEGORY_ID)
        if not category:
            return None

        # Create channel permissions
        overwrites = {
            interaction.guild.default_role: discord.PermissionOverwrite(read_messages=False),
            interaction.user: discord.PermissionOverwrite(
                read_messages=True,
                send_messages=True,
                attach_files=True
            ),
            interaction.guild.me: discord.PermissionOverwrite(
                read_messages=True,
                send_messages=True,
                manage_channels=True
            )
        }

        # Add admin role permissions
        if Config.ADMIN_ROLE_ID:
            admin_role = interaction.guild.get_role(Config.ADMIN_ROLE_ID)
            if admin_role:
                overwrites[admin_role] = discord.PermissionOverwrite(
                    read_messages=True,
                    send_messages=True,
                    manage_channels=True
                )

        # Add booster role permissions
        if Config.BOOSTER_ROLE_ID:
            booster_role = interaction.guild.get_role(Config.BOOSTER_ROLE_ID)
            if booster_role:
                overwrites[booster_role] = discord.PermissionOverwrite(
                    read_messages=True,
                    send_messages=True
                )

        channel_name = f"order-{order_number.lower()}"

        try:
            channel = await interaction.guild.create_text_channel(
                name=channel_name,
                category=category,
                overwrites=overwrites,
                reason=f"Order ticket for {order_number}"
            )
            return channel
        except discord.Forbidden:
            return None

    @app_commands.command(name="order", description="Create a new boost order")
    @app_commands.checks.cooldown(1, 30.0)
    async def create_order(self, interaction: discord.Interaction):
        await self.show_catalog(interaction, scheduled=False)

    async def show_catalog(self, interaction: discord.Interaction, *, scheduled: bool):
        await interaction.response.defer(ephemeral=True)
        if scheduled:
            # Asked here because the form cannot wait for it: Discord wants it within three seconds.
            # The last number stays if the API fails: somebody else may have the menu open.
            self.schedule_max_days = await self.api.get_schedule_max_days() or self.schedule_max_days
        games = await self.api.fetch_games()

        if not games or len(games) <= 1:
            # No games or single game: go straight to service selection
            game_id = games[0]["id"] if games else None
            services = await self.api.fetch_services(
                game_id=game_id, customer_discord_id=str(interaction.user.id)
            )

            if not services:
                await interaction.followup.send(
                    "No services available at the moment. Please try again later.",
                    ephemeral=True
                )
                return

            await interaction.followup.send(**service_menu(self, services, scheduled=scheduled), ephemeral=True)
            return

        # Multiple games: show game selection first
        view = GameSelectForOrderView(self, games, scheduled=scheduled)
        embed = discord.Embed(
            title="🎮 Select a Game",
            description="Choose the game you want to order a boost for:",
            color=discord.Color.gold()
        )
        await interaction.followup.send(embed=embed, view=view, ephemeral=True)

    @app_commands.command(name="my-status", description="Check status of your order")
    @app_commands.checks.cooldown(2, 15.0)
    @app_commands.describe(order_number="Your order number (e.g., WOW-0001)")
    async def check_status(self, interaction: discord.Interaction, order_number: str = None):
        await interaction.response.defer(ephemeral=True)

        if order_number:
            order_number = validate_order_number(order_number)
            if not order_number:
                await interaction.followup.send(
                    "Invalid order number format. Expected e.g. WOW-0001.", ephemeral=True,
                )
                return
            order = await self.api.get_order(order_number)
            if not order:
                await interaction.followup.send("Order not found.", ephemeral=True)
                return

        else:
            orders = await self.api.list_orders(customer_discord_id=str(interaction.user.id))
            if not orders:
                await interaction.followup.send("You have no orders.", ephemeral=True)
                return
            order = orders[0]

        if order["customer_discord_id"] != str(interaction.user.id):
            await interaction.followup.send("This is not your order.", ephemeral=True)
            return
        if order.get("required_boosters", 1) > 1 and order.get("assembly_status"):
            group = await self.api.get_group(order["order_number"])
            if group:
                order = {**order, "filled_slots": group["filled_slots"], "assembly_status": group["assembly_status"]}
        embed = self.create_order_embed(order)
        refund = order.get("refund")
        if refund and refund["status"] == "awaiting_confirmation":
            view = RefundView(self.api, interaction.user.id, order["order_number"], refund["amount"])
            await interaction.followup.send(embed=embed, view=view, ephemeral=True)
        else:
            await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="my-orders", description="View your order history")
    @app_commands.checks.cooldown(2, 15.0)
    async def my_orders(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        orders = await self.api.list_orders(customer_discord_id=str(interaction.user.id))

        if not orders:
            await interaction.followup.send("You have no orders yet. Use `/order` to create one!", ephemeral=True)
            return

        embed = discord.Embed(
            title="Your Orders",
            color=discord.Color.blue()
        )

        for order in orders[:10]:
            status_emoji = STATUS_ICONS.get(order["status"], "•")
            embed.add_field(
                name=f"{status_emoji} {order['order_number']}",
                value=f"**{order['service_name']}**\n{order_price(order)} | {customer_status(order)}",
                inline=True
            )

        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="profile", description="View your customer profile and loyalty status")
    @app_commands.checks.cooldown(2, 15.0)
    async def view_profile(self, interaction: discord.Interaction):
        """View customer profile with loyalty information."""
        await interaction.response.defer(ephemeral=True)

        orders = await self.api.list_orders(customer_discord_id=str(interaction.user.id))

        # Calculate statistics
        total_orders = len(orders)
        completed_orders = [o for o in orders if o["status"] == "completed"]
        total_spent = sum(o["total_gold"] for o in completed_orders)

        # Determine loyalty tier
        if total_spent >= 10000000:  # 10M gold
            tier = "Diamond"
            tier_emoji = "💎"
            tier_color = discord.Color.from_rgb(185, 242, 255)
            discount = "15%"
            next_tier = None
        elif total_spent >= 5000000:  # 5M gold
            tier = "Platinum"
            tier_emoji = "🏆"
            tier_color = discord.Color.from_rgb(229, 228, 226)
            discount = "10%"
            next_tier = f"{10000000 - total_spent:,}g to Diamond"
        elif total_spent >= 1000000:  # 1M gold
            tier = "Gold"
            tier_emoji = "🥇"
            tier_color = discord.Color.gold()
            discount = "7%"
            next_tier = f"{5000000 - total_spent:,}g to Platinum"
        elif total_spent >= 500000:  # 500K gold
            tier = "Silver"
            tier_emoji = "🥈"
            tier_color = discord.Color.light_grey()
            discount = "5%"
            next_tier = f"{1000000 - total_spent:,}g to Gold"
        elif total_spent >= 100000:  # 100K gold
            tier = "Bronze"
            tier_emoji = "🥉"
            tier_color = discord.Color.from_rgb(205, 127, 50)
            discount = "3%"
            next_tier = f"{500000 - total_spent:,}g to Silver"
        else:
            tier = "New Customer"
            tier_emoji = "🌟"
            tier_color = discord.Color.green()
            discount = "0%"
            next_tier = f"{100000 - total_spent:,}g to Bronze"

        embed = discord.Embed(
            title=f"{tier_emoji} Customer Profile",
            description=f"Welcome back, **{interaction.user.display_name}**!",
            color=tier_color
        )

        embed.add_field(name="Loyalty Tier", value=f"{tier_emoji} {tier}", inline=True)
        embed.add_field(name="Current Discount", value=discount, inline=True)
        embed.add_field(name="\u200b", value="\u200b", inline=True)

        embed.add_field(name="Total Orders", value=str(total_orders), inline=True)
        embed.add_field(name="Completed", value=str(len(completed_orders)), inline=True)
        embed.add_field(name="Total Spent", value=f"{total_spent:,}g", inline=True)

        if next_tier:
            embed.add_field(name="Next Tier", value=next_tier, inline=False)

        # Loyalty tier progress bar
        tiers = [0, 100000, 500000, 1000000, 5000000, 10000000]
        current_tier_idx = 0
        for i, threshold in enumerate(tiers):
            if total_spent >= threshold:
                current_tier_idx = i

        if current_tier_idx < len(tiers) - 1:
            current_threshold = tiers[current_tier_idx]
            next_threshold = tiers[current_tier_idx + 1]
            progress = (total_spent - current_threshold) / (next_threshold - current_threshold)
            progress_bar = "█" * int(progress * 10) + "░" * (10 - int(progress * 10))
            embed.add_field(name="Progress", value=f"`{progress_bar}` {int(progress * 100)}%", inline=False)

        embed.set_thumbnail(url=interaction.user.display_avatar.url)
        embed.set_footer(text="Thank you for being a valued customer!")

        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="referral", description="Get your referral code to share with friends")
    @app_commands.checks.cooldown(2, 15.0)
    async def get_referral_code(self, interaction: discord.Interaction):
        """Get user's referral code."""
        await interaction.response.defer(ephemeral=True)

        try:
            async with self.bot.api_client.session.get(
                f"/bot/users/{interaction.user.id}/referral",
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    referral_code = data.get("referral_code")

                    embed = discord.Embed(
                        title="🎁 Your Referral Code",
                        description="Share this code with friends to earn rewards!",
                        color=discord.Color.gold()
                    )
                    embed.add_field(name="Your Code", value=f"**`{referral_code}`**", inline=False)
                    embed.add_field(
                        name="How It Works",
                        value=(
                            "1. Share your code with a friend\n"
                            "2. They use `/apply-referral <code>` before their first order\n"
                            "3. You both get **50,000g** bonus when they complete their first order!"
                        ),
                        inline=False
                    )
                    embed.set_footer(text="Thank you for spreading the word!")
                    await interaction.followup.send(embed=embed, ephemeral=True)
                else:
                    await interaction.followup.send("Could not get your referral code. Please try again.", ephemeral=True)
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("Referral code API connection error: %s", e)
            await interaction.followup.send("An error occurred. Please try again.", ephemeral=True)
        except Exception as e:
            logger.error("Error getting referral code: %s", e)
            await interaction.followup.send("An error occurred. Please try again.", ephemeral=True)

    @app_commands.command(name="apply-referral", description="Apply a referral code from a friend")
    @app_commands.checks.cooldown(1, 60.0)
    @app_commands.describe(code="The referral code you received")
    async def apply_referral_code(self, interaction: discord.Interaction, code: str):
        """Apply a referral code."""
        await interaction.response.defer(ephemeral=True)

        try:
            async with self.bot.api_client.session.post(
                f"/bot/users/{interaction.user.id}/referral/apply",
                params={"code": code.upper()},
            ) as resp:
                if resp.status == 200:
                    embed = discord.Embed(
                        title="✅ Referral Code Applied!",
                        description="The referral code has been applied to your account.",
                        color=discord.Color.green()
                    )
                    embed.add_field(
                        name="Bonus",
                        value="You and the referrer will both receive **50,000g** when you complete your first order!",
                        inline=False
                    )
                    await interaction.followup.send(embed=embed, ephemeral=True)
                elif resp.status == 400:
                    error_data = await resp.json()
                    await interaction.followup.send(f"Could not apply code: {error_data.get('detail', 'Unknown error')}", ephemeral=True)
                elif resp.status == 404:
                    await interaction.followup.send("Invalid referral code. Please check and try again.", ephemeral=True)
                else:
                    await interaction.followup.send("Could not apply referral code. Please try again.", ephemeral=True)
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("Referral apply API connection error: %s", e)
            await interaction.followup.send("An error occurred. Please try again.", ephemeral=True)
        except Exception as e:
            logger.error("Error applying referral code: %s", e)
            await interaction.followup.send("An error occurred. Please try again.", ephemeral=True)

    # /confirm-payout REMOVED — duplicate of /confirm-payout in payments.py (same endpoint)

    @app_commands.command(name="my-earnings", description="View your pending and confirmed payments")
    @app_commands.checks.cooldown(2, 15.0)
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_messages=True)
    async def my_earnings(self, interaction: discord.Interaction):
        """View booster's pending and confirmed payments (Booster only)."""
        # Check if user has booster role
        if Config.BOOSTER_ROLE_ID:
            member = interaction.guild.get_member(interaction.user.id)
            if member is None:
                await interaction.response.send_message(
                    "Could not verify your roles. Please try again.",
                    ephemeral=True
                )
                return
            if not any(role.id == Config.BOOSTER_ROLE_ID for role in member.roles):
                if not any(role.id == Config.ADMIN_ROLE_ID for role in member.roles):
                    await interaction.response.send_message(
                        "You need the Booster role to use this command.",
                        ephemeral=True
                    )
                    return

        await interaction.response.defer(ephemeral=True)

        pending = await self.api.get_pending_payments(str(interaction.user.id))
        if pending is None:
            await interaction.followup.send("Your payments could not be read. Please try again later.", ephemeral=True)
            return

        embed = discord.Embed(
            title="Your Earnings",
            description="View your pending payments below. Use `/confirm-payout <code>` to confirm received payments.",
            color=discord.Color.gold()
        )

        if pending:
            pending_total = sum(p.get("amount", 0) for p in pending)
            embed.add_field(
                name=f"Pending Payments ({len(pending)})",
                value=f"**Total Awaiting Confirmation: {pending_total:,}g**",
                inline=False
            )

            for p in pending[:5]:  # Show max 5 pending
                status_emoji = {
                    "awaiting_confirmation": "Enter Code", "expired": "Code expired. Ask an admin for a new one",
                }.get(p.get("status"), "Pending")
                created = p.get("created_at", "")[:10]
                embed.add_field(
                    name=f"{p.get('amount', 0):,}g",
                    value=f"Status: {status_emoji}\nCreated: {created}",
                    inline=True
                )

            if len(pending) > 5:
                embed.add_field(
                    name="\u200b",
                    value=f"*...and {len(pending) - 5} more pending*",
                    inline=False
                )
        else:
            embed.add_field(
                name="No Pending Payments",
                value="You have no pending payments. Keep boosting!",
                inline=False
            )

        embed.add_field(
            name="How to Confirm Payments",
            value=(
                "1. Admin initiates payment and receives a code\n"
                "2. Admin sends you gold in-game\n"
                "3. Admin shares the payment code with you\n"
                "4. Use `/confirm-payout <code>` to verify receipt"
            ),
            inline=False
        )

        embed.set_footer(text="Check your full earnings history on the website!")
        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="schedule", description="Schedule a boost for a specific time")
    @app_commands.checks.cooldown(2, 15.0)
    async def schedule_boost(self, interaction: discord.Interaction):
        await self.show_catalog(interaction, scheduled=True)

    def create_order_embed(self, order: dict) -> discord.Embed:
        status_colors = {
            "pending": discord.Color.yellow(),
            "confirmed": discord.Color.green(),
            "in_progress": discord.Color.blue(),
            "completed": discord.Color.gold(),
            "cancelled": discord.Color.red()
        }

        status = order["status"]
        label = customer_status(order)
        embed = discord.Embed(
            title=f"Order {order['order_number']}",
            color=status_colors.get(order["status"], discord.Color.greyple())
        )

        embed.add_field(name="Service", value=order["service_name"], inline=True)
        embed.add_field(name="Status", value=f"{STATUS_ICONS.get(status, '•')} {label}", inline=True)
        embed.add_field(name="Total", value=order_price(order), inline=True)
        if status == "pending" and order.get("needs_price"):
            embed.add_field(
                name="Awaiting Quote",
                value="An admin will review your request and set the price. There is nothing to pay yet.",
                inline=False,
            )
        if order.get("refund"):
            refund = order["refund"]
            detail = f"{refund['amount']:,}g"
            if refund["status"] == "awaiting_confirmation":
                detail += " · Only confirm after you receive the gold in-game. Use the private code."
            embed.add_field(name="Refund", value=detail, inline=False)

        embed.add_field(name="Character", value=order["character_name"], inline=True)
        embed.add_field(name="Realm", value=order["character_realm"], inline=True)
        embed.add_field(name="Region", value=order["region"].upper(), inline=True)

        if order.get("scheduled_for"):
            embed.add_field(name="Requested time (UTC)", value=order["scheduled_for"][:16].replace("T", " "))
        if order.get("booster_id") or order.get("booster_discord_id"):
            embed.add_field(name="Booster", value="Assigned", inline=True)

        required = order.get("required_boosters", 1)
        if required > 1:
            assembly = order.get("assembly_status")
            filled = order.get("filled_slots")
            summary = f"{filled}/{required} boosters" if filled is not None else f"{required} boosters required"
            if status == "rolling":
                summary += " · Finding a leader"
            elif assembly and status != "cancelled":
                summary += " · " + assembly.replace("_", " ").title()
            embed.add_field(
                name="Group",
                value=summary,
                inline=True,
            )

        created_at = order.get("created_at", "")
        if created_at:
            embed.set_footer(text=f"Created {created_at[:19].replace('T', ' ')} UTC")

        return embed


class CreateOrderView(discord.ui.View):
    """Persistent view with Create Order button."""

    def __init__(self, cog):
        super().__init__(timeout=None)  # Persistent view
        self.cog = cog

    @discord.ui.button(
        label="Browse Services",
        style=discord.ButtonStyle.success,
        emoji="📦",
        custom_id="create_order_button"
    )
    async def create_order_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer(ephemeral=True)
        games = await self.cog.api.fetch_games()

        if not games or len(games) <= 1:
            # No games or single game: go straight to service selection
            game_id = games[0]["id"] if games else None
            services = await self.cog.api.fetch_services(
                game_id=game_id, customer_discord_id=str(interaction.user.id)
            )

            if not services:
                await interaction.followup.send(
                    "No services available at the moment. Use the Custom Order button instead!",
                    ephemeral=True
                )
                return

            await interaction.followup.send(**service_menu(self.cog, services), ephemeral=True)
            return

        # Multiple games: show game selection first
        view = GameSelectForOrderView(self.cog, games)
        embed = discord.Embed(
            title="🎮 Select a Game",
            description="Choose the game you want to order a boost for:",
            color=discord.Color.gold()
        )
        await interaction.followup.send(embed=embed, view=view, ephemeral=True)

    @discord.ui.button(
        label="Custom Order",
        style=discord.ButtonStyle.primary,
        emoji="✨",
        custom_id="custom_order_button"
    )
    async def custom_order_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        """Open custom order modal for services not in the list."""
        try:
            logger.info("[CustomOrder] Button clicked by %s", interaction.user.id)
            modal = CustomOrderModal(self.cog)
            await interaction.response.send_modal(modal)
            logger.info("[CustomOrder] Modal sent to %s", interaction.user.id)
        except discord.HTTPException as e:
            logger.error("[CustomOrder] Discord error: %s", e, exc_info=True)
        except Exception as e:
            logger.error("[CustomOrder] Error: %s", e, exc_info=True)
            try:
                await interaction.response.send_message(
                    "An error occurred. Please try again.",
                    ephemeral=True
                )
            except discord.HTTPException:
                pass


class CustomOrderModal(discord.ui.Modal, title="Custom Order Request"):
    """Modal for custom orders not in the service list."""

    def __init__(self, cog):
        super().__init__()
        self.cog = cog

    service_description = discord.ui.TextInput(
        label="What do you need?",
        placeholder="e.g., Heroic raid with loot, M+20 carry, PvP 2100 rating...",
        required=True,
        style=discord.TextStyle.paragraph,
        max_length=500
    )

    character = discord.ui.TextInput(
        label="Character Name",
        placeholder="Your character name",
        required=True,
        max_length=50
    )

    realm = discord.ui.TextInput(
        label="Realm",
        placeholder="e.g., Illidan, Ragnaros, Kazzak",
        required=True,
        max_length=50
    )

    region = discord.ui.TextInput(
        label="Region",
        placeholder="EU, US, KR, or TW",
        required=True,
        max_length=5,
        default="EU"
    )

    additional_info = discord.ui.TextInput(
        label="Additional Info (Optional)",
        placeholder="Faction, class, preferred times, budget, etc.",
        required=False,
        style=discord.TextStyle.paragraph,
        max_length=500
    )

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        # Validate region
        region = self.region.value.upper().strip()
        if region not in ["EU", "US", "KR", "TW"]:
            await interaction.followup.send(
                "Invalid region. Please use EU, US, KR, or TW.",
                ephemeral=True
            )
            return

        # For custom orders, use placeholder price (admin will set actual price in ticket)
        total_gold = 0  # Price TBD - will be set by admin

        # Prepare order data for API
        order_data = {
            "discord_id": str(interaction.user.id),
            "discord_username": str(interaction.user),
            "discord_avatar": str(interaction.user.display_avatar.url) if interaction.user.display_avatar else None,
            "service_name": f"[CUSTOM] {self.service_description.value}",
            "character_name": self.character.value,
            "character_realm": self.realm.value,
            "region": region.lower(),
            "faction": "horde",  # Default
            "notes": self.additional_info.value if self.additional_info.value else None,
            "total_gold": total_gold
        }

        # Create order via API
        result = await self.cog.api.create_order(order_data)

        if not result or "error" in result:
            await interaction.followup.send(
                result["error"] if result else "Failed to create order. Please try again later.",
                ephemeral=True
            )
            return

        order_number = result["order_number"]

        # Create confirmation embed
        embed = discord.Embed(
            title="Custom Order Created!",
            description=f"Your custom order **{order_number}** has been submitted.",
            color=discord.Color.purple()
        )

        embed.add_field(name="Request", value=self.service_description.value, inline=False)
        embed.add_field(name="Character", value=f"{self.character.value}-{self.realm.value}", inline=True)
        embed.add_field(name="Region", value=region.upper(), inline=True)
        embed.add_field(name="Price", value="**To Be Discussed**", inline=True)

        next_steps = (
            "1. An admin will review your request and set the price\n"
            "2. Your time to pay starts when the price is set\n"
            "3. When your payment is confirmed, we look for a booster\n\n"
            f"Use `/my-status {order_number}` to see the price and check your order."
        )

        embed.add_field(
            name="Next Steps",
            value=next_steps,
            inline=False
        )

        await interaction.followup.send(embed=embed, ephemeral=True)

        # Create payment ticket for the order (price TBD)
        try:
            payment_channel = await self.cog.create_payment_ticket(
                guild=interaction.guild,
                order_number=order_number,
                customer=interaction.user,
                service_name=f"[CUSTOM] {self.service_description.value}",
                total_gold=total_gold,
                character_name=self.character.value,
                character_realm=self.realm.value,
                region=region
            )
            if payment_channel:
                await interaction.followup.send(
                    f"A payment ticket has been created for you: {payment_channel.mention}",
                    ephemeral=True
                )
        except discord.Forbidden:
            logger.error("[CustomOrderModal] No permission to create payment ticket")
        except discord.HTTPException as e:
            logger.error("[CustomOrderModal] Discord error creating payment ticket: %s", e)
        except Exception as e:
            logger.error("[CustomOrderModal] Error creating payment ticket: %s", e)


class GameSelectForOrderView(discord.ui.View):
    """Dropdown to select a game before browsing services for ordering."""

    def __init__(self, cog, games: list, *, scheduled: bool = False):
        self.scheduled = scheduled
        super().__init__(timeout=300)
        self.cog = cog

        options = []
        for game in games[:25]:
            label = game["name"]
            subtitle = game.get("subtitle", "")
            if subtitle:
                label = f"{label} - {subtitle}"
            desc = (game.get("description") or "")[:100]
            options.append(
                discord.SelectOption(
                    label=label[:100],
                    value=game["id"],
                    description=desc or None,
                    emoji="🎮",
                )
            )

        select = discord.ui.Select(placeholder="Choose a game...", options=options)
        select.callback = self.game_selected
        self.add_item(select)

    async def game_selected(self, interaction: discord.Interaction):
        game_id = interaction.data["values"][0]
        services = await self.cog.api.fetch_services(game_id=game_id, customer_discord_id=str(interaction.user.id))

        if not services:
            embed = discord.Embed(
                title="No Services Available",
                description="No services are available for this game at the moment.",
                color=discord.Color.red(),
            )
            await interaction.response.edit_message(embed=embed, view=None)
            return

        await interaction.response.edit_message(**service_menu(self.cog, services, scheduled=self.scheduled))


def service_menu(cog, services: list, *, scheduled: bool = False) -> dict:
    """The message where a customer chooses a service. Only they see it: the prices are the ones that they pay."""
    embed = discord.Embed(
        title="Select a Service",
        description="\n".join(filter(None, ("Choose the service you want to order:", loyalty_notice(services)))),
        color=discord.Color.gold(),
    )
    return {"embed": embed, "view": ServiceSelectView(cog, services, scheduled=scheduled)}


MENU = 25  # the options that Discord takes in a menu


class ServiceSelectView(discord.ui.View):
    """View with service selection dropdown. With more services than it takes, two buttons show the rest."""

    def __init__(self, cog, services: list, *, scheduled: bool = False):
        self.scheduled = scheduled
        super().__init__(timeout=300)
        self.cog = cog
        self.services = {s["id"]: s for s in services}
        self.show_from(0)

    def show_from(self, first: int) -> None:
        self.clear_items()
        services = list(self.services.values())
        shown = services[first:first + MENU]
        options = []
        for service in shown:
            options.append(
                discord.SelectOption(
                    label=with_team(service["name"], service, limit=100),
                    value=service["id"],
                    description=f"{menu_price(service)} | {service['category'].replace('_', ' ').title()}"[:100]
                )
            )

        several = len(services) > MENU
        where = f" ({first + 1}-{first + len(shown)} of {len(services)})" if several else ""
        select = discord.ui.Select(
            placeholder=f"Choose a service...{where}",
            options=options,
            custom_id="scheduled_service_select" if self.scheduled else "service_select"
        )
        select.callback = self.service_selected
        self.add_item(select)
        if several:
            for label, start in (("Previous", first - MENU), ("Next", first + MENU)):
                button = discord.ui.Button(label=label, disabled=not 0 <= start < len(services))
                button.callback = partial(self.turn_page, start)
                self.add_item(button)

    async def turn_page(self, first: int, interaction: discord.Interaction) -> None:
        self.show_from(first)
        await interaction.response.edit_message(view=self)

    async def service_selected(self, interaction: discord.Interaction):
        service_id = interaction.data["values"][0]
        service = self.services.get(service_id)

        if not service:
            await interaction.response.send_message("Service not found.", ephemeral=True)
            return

        notice = options_notice(service)
        if notice:
            await interaction.response.send_message(notice, ephemeral=True)
            return

        modal = OrderModalWithService(self.cog, service, scheduled=self.scheduled)
        await interaction.response.send_modal(modal)


class OrderModalWithService(discord.ui.Modal):
    """Order modal with pre-selected service."""

    def __init__(self, cog, service: dict, *, scheduled: bool = False):
        prefix = "Schedule" if scheduled else "Order"
        super().__init__(title=f"{prefix}: {service['name']}"[:45])
        self.cog = cog
        self.service = service
        self.schedule_time = None
        if scheduled:
            placeholder, days = "YYYY-MM-DD HH:MM", cog.schedule_max_days
            if days:
                placeholder += f", within the next {days} day{'' if days == 1 else 's'}"
            self.schedule_time = discord.ui.TextInput(
                label="Preferred date and time (UTC)", placeholder=placeholder, max_length=16,
            )
            self.add_item(self.schedule_time)

    character = discord.ui.TextInput(
        label="Character Name",
        placeholder="Your character name",
        required=True,
        max_length=50
    )

    realm = discord.ui.TextInput(
        label="Realm",
        placeholder="e.g., Illidan, Ragnaros, Kazzak",
        required=True,
        max_length=50
    )

    region = discord.ui.TextInput(
        label="Region",
        placeholder="EU, US, KR, or TW",
        required=True,
        max_length=2
    )

    notes = discord.ui.TextInput(
        label="Additional Notes",
        placeholder="Any special requests or information...",
        required=False,
        style=discord.TextStyle.paragraph,
        max_length=500
    )

    async def refusal(self, reason: str, price: str, customer_discord_id: str) -> dict:
        """The reason and, if the service has another price now, a menu to order it again. The menu that they used
        keeps the old price, so every order from it would be refused."""
        services = await self.cog.api.fetch_services(customer_discord_id=customer_discord_id)
        now = next((service for service in services if service["id"] == self.service["id"]), None)
        if now is None or now[price] == self.service[price]:
            return {"content": reason}
        return {
            # The reason has the price without their discount, and the menu the one with it.
            "content": "\n".join(filter(None, (reason, loyalty_notice([now])))),
            "view": ServiceSelectView(self.cog, [now], scheduled=self.schedule_time is not None),
        }

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        # Validate region
        region = self.region.value.upper()
        if region not in ["EU", "US", "KR", "TW"]:
            await interaction.followup.send(
                "Invalid region. Please use EU, US, KR, or TW.",
                ephemeral=True
            )
            return

        # The price of the service when the menu was opened, which can be 0 in a sale. If it is no longer that
        # one the API refuses the order and says the new price. It takes the loyalty discount off itself.
        price = self.service[f"price_{region.lower()}"]
        if self.service[f"full_price_{region.lower()}"] <= 0:
            await interaction.followup.send("This service is unavailable in your region.", ephemeral=True)
            return

        # Prepare order data for API
        order_data = {
            "discord_id": str(interaction.user.id),
            "discord_username": str(interaction.user),
            "discord_avatar": str(interaction.user.avatar.url) if interaction.user.avatar else None,
            "service_id": self.service["id"],
            "service_name": self.service["name"],
            "character_name": self.character.value,
            "character_realm": self.realm.value,
            "region": region.lower(),
            "faction": "horde",
            "notes": self.notes.value or None,
            "total_gold": price
        }

        if self.schedule_time is not None:
            try:
                requested = datetime.strptime(self.schedule_time.value.strip(), "%Y-%m-%d %H:%M")
                requested = requested.replace(tzinfo=timezone.utc)
                if requested <= datetime.now(timezone.utc):
                    raise ValueError
            except ValueError:
                await interaction.followup.send(
                    "Use a future date in YYYY-MM-DD HH:MM format (UTC).", ephemeral=True,
                )
                return
            order_data["scheduled_for"] = requested.isoformat()

        # Whoever has balance chooses first if they use it. Without an answer nothing is ordered: they would pay the
        # whole price without knowing that they could.
        result = await self.cog.api.get_quote(order_data["discord_id"], self.service["id"], order_data["region"])
        if result and (result.get("affiliate_balance") or result.get("loyalty_balance")):
            view = BalanceView(self.cog, self.service, order_data, result)
            await interaction.followup.send(embed=view.review(), view=view, ephemeral=True)
            return
        if result and "error" not in result:
            result = await self.cog.api.create_order(order_data)

        if not result or "error" in result:
            answer = {"content": TRY_LATER}
            if result:
                answer = await self.refusal(
                    result["error"], f"price_{region.lower()}", str(interaction.user.id)
                )
            await interaction.followup.send(**answer, ephemeral=True)
            return

        async def tell(embed: discord.Embed) -> None:
            await interaction.followup.send(embed=embed, ephemeral=True)

        await order_made(self.cog, interaction, self.service["name"], order_data, result, tell)


class BalanceView(discord.ui.View):
    """The last step for who has balance, in a message that only they see: they choose which one to use, read what is
    left to pay and confirm it. Nothing is ordered or taken before.

    The API works out every figure when the message opens and after each choice, because the web spends the same
    balance, and checks them again in the order.
    """

    def __init__(self, cog, service: dict, order: dict, quote: dict):
        super().__init__(timeout=600)
        self.cog = cog
        self.service = service
        # The same id each time that they confirm this message: a lost answer or a double press orders once.
        self.order = {**order, "order_id": str(uuid.uuid4())}
        self.uses = {"affiliate": False, "loyalty": False}
        self.busy = False
        self.unanswered = False  # they confirmed and no answer came: the order may exist
        self.read(quote)

    def read(self, quote: dict) -> None:
        self.quote = quote
        self.uses = {name: used and quote[f"{name}_balance"] > 0 for name, used in self.uses.items()}
        self.show_buttons()

    def show_buttons(self) -> None:
        self.clear_items()
        if self.unanswered:
            self._add("Finish or see my order", discord.ButtonStyle.primary, self.confirm)
            return
        for name, called in (("affiliate", "affiliate balance"), ("loyalty", "milestone balance")):
            if self.quote[f"{name}_balance"]:
                used = self.uses[name]
                self._add(
                    f"{'Using' if used else 'Use'} {called} ({self.quote[f'{name}_balance']:,}g)",
                    discord.ButtonStyle.primary if used else discord.ButtonStyle.secondary,
                    lambda interaction, name=name: self.choose(interaction, name),
                )
        covered = not self.quote["to_pay"] and balance_used(self.quote)
        self._add(
            "Order with your balance" if covered else f"Order for {self.quote['to_pay']:,}g",
            discord.ButtonStyle.success, self.confirm, row=1,
        )
        self._add("Cancel", discord.ButtonStyle.secondary, self.leave, row=1)

    def _add(self, label: str, style: discord.ButtonStyle, action, row: int = 0) -> None:
        async def press(interaction: discord.Interaction) -> None:
            if self.busy or self.is_finished():
                await interaction.response.defer()
                return
            self.busy = True
            try:
                await action(interaction)
            finally:
                self.busy = False

        button = discord.ui.Button(label=label, style=style, row=row)
        button.callback = press
        self.add_item(button)

    def review(self) -> discord.Embed:
        embed = discord.Embed(
            title="Review Your Order",
            description=(
                "You have balance in your account, the same one as on the web. Choose if you use it and confirm the "
                "order. Nothing is ordered, and no balance is used, before that."
            ),
            color=discord.Color.gold(),
        )
        embed.add_field(name="Service", value=self.service["name"], inline=True)
        embed.add_field(
            name="Character",
            value=f"{self.order['character_name']}-{self.order['character_realm']} ({self.order['region'].upper()})",
            inline=True,
        )
        if self.order.get("scheduled_for"):
            embed.add_field(name="Requested time (UTC)", value=self.order["scheduled_for"][:16].replace("T", " "))
        add_total(embed, {**self.quote, "total_gold": self.quote["to_pay"]})
        add_team(embed, self.service)
        return embed

    async def ask(self, uses: dict) -> dict | None:
        return await self.cog.api.get_quote(self.order["discord_id"], self.service["id"], self.order["region"], **uses)

    async def show(self, interaction: discord.Interaction, content: str | None = None) -> None:
        await self._put(interaction, content, self.review(), self)

    async def end(self, interaction: discord.Interaction, content: str | None = None, embed: discord.Embed | None = None):
        self.stop()
        await self._put(interaction, content, embed, None)

    @staticmethod
    async def _put(interaction: discord.Interaction, content, embed, view) -> None:
        try:
            await interaction.edit_original_response(content=content, embed=embed, view=view)
        except discord.HTTPException:  # they dismissed the message, and an order can exist: they read it in a new one
            more = {name: part for name, part in (("embed", embed), ("view", view)) if part is not None}
            await interaction.followup.send(content, **more, ephemeral=True)

    async def choose(self, interaction: discord.Interaction, name: str) -> None:
        await interaction.response.defer()
        uses = {**self.uses, name: not self.uses[name]}
        quote = await self.ask(uses)
        if not quote:
            await interaction.followup.send("Could not reach the server. Please try again.", ephemeral=True)
        elif "error" in quote:
            await self.end(interaction, quote["error"])
        else:
            self.uses = uses
            self.read(quote)
            await self.show(interaction)

    async def confirm(self, interaction: discord.Interaction) -> None:
        for button in self.children:
            button.disabled = True
        await interaction.response.edit_message(view=self)
        result = await self.cog.api.create_order({
            **self.order, "total_gold": self.quote["price"], "affiliate_balance": self.quote["affiliate_balance_used"],
            "loyalty_balance": self.quote["loyalty_balance_used"], "expected_to_pay": self.quote["to_pay"],
        })
        self.unanswered = result is None
        if result is None:
            self.show_buttons()
            await self.show(interaction, (
                "The answer did not arrive, so your order may already exist. Press the button to see it. If it was not "
                "created, the button creates it with these figures. It is created only once, and your balance is used "
                "only once. If you do not want it any more, dismiss this message and check `/my-orders`."
            ))
        elif "error" in result:
            quote = await self.ask(self.uses)
            # With the same figures the reason is another one, such as the name or the date, which they cannot
            # change here: the same button would be refused every time.
            if not quote or "error" in quote or quote == self.quote:
                await self.end(interaction, result["error"])
                return
            self.read(quote)
            await self.show(interaction, result["error"])
        elif result.get("status") == "cancelled":
            await self.end(interaction, f"Your order **{result['order_number']}** was created, and it is cancelled now.")
        else:
            async def tell(embed: discord.Embed) -> None:
                await self.end(interaction, embed=embed)

            await order_made(self.cog, interaction, self.service["name"], self.order, result, tell)

    async def leave(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        await self.end(interaction, "Nothing was ordered, and your balance is as it was.")


async def order_made(cog, interaction: discord.Interaction, service_name: str, order: dict, result: dict, tell) -> None:
    """Tell the customer that their order exists, and open its payment ticket if something is left to pay."""
    order_number, paid = result["order_number"], result.get("paid_with_balance")
    embed = discord.Embed(
        title="Order Created!",
        description=f"Your order **{order_number}** has been created.",
        color=discord.Color.green()
    )

    embed.add_field(name="Service", value=service_name, inline=True)
    add_total(embed, result)
    embed.add_field(name="Status", value="✅ Paid with balance" if paid else "⏳ Pending Payment", inline=True)
    add_team(embed, result)

    if result.get("scheduled_for"):
        embed.add_field(name="Requested time (UTC)", value=result["scheduled_for"][:16].replace("T", " "))
    next_steps = "Wait for payment instructions from staff."
    if paid:
        next_steps = "Your balance covers this order, so there is no gold to send. It is confirmed and goes to our boosters now."
    embed.add_field(
        name="Next Steps",
        value=f"{next_steps} Check your order with `/my-status {order_number}`.",
        inline=False,
    )

    try:
        await tell(embed)
    except (discord.HTTPException, aiohttp.ClientError, OSError) as e:
        # The order exists and can have taken their balance: without its ticket nobody would ask for the rest.
        logger.warning("[Order] Could not tell the customer about %s: %s", order_number, e)
    if paid:
        return

    # Create payment ticket for the order
    try:
        payment_channel = await cog.create_payment_ticket(
            guild=interaction.guild,
            order_number=order_number,
            customer=interaction.user,
            service_name=service_name,
            total_gold=result["total_gold"],
            character_name=order["character_name"],
            character_realm=order["character_realm"],
            region=order["region"].upper()
        )
        if payment_channel:
            await interaction.followup.send(
                f"A payment ticket has been created for you: {payment_channel.mention}",
                ephemeral=True
            )
    except discord.Forbidden:
        logger.error("[Order] No permission to create payment ticket")
    except discord.HTTPException as e:
        logger.error("[Order] Discord error creating payment ticket: %s", e)
    except Exception as e:
        logger.error("[Order] Error creating payment ticket: %s", e)


class OrderModal(discord.ui.Modal, title="Create New Order"):
    def __init__(self, cog):
        super().__init__()
        self.cog = cog

    service = discord.ui.TextInput(
        label="Service",
        placeholder="e.g., M+ 15 Key, Heroic Raid, 2100 PvP Rating",
        required=True,
        max_length=100
    )

    character = discord.ui.TextInput(
        label="Character Name",
        placeholder="Your character name",
        required=True,
        max_length=50
    )

    realm = discord.ui.TextInput(
        label="Realm",
        placeholder="e.g., Illidan, Ragnaros, Kazzak",
        required=True,
        max_length=50
    )

    region = discord.ui.TextInput(
        label="Region",
        placeholder="EU or US",
        required=True,
        max_length=2
    )

    notes = discord.ui.TextInput(
        label="Additional Notes",
        placeholder="Any special requests or information...",
        required=False,
        style=discord.TextStyle.paragraph,
        max_length=500
    )

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        # Validate region
        region = self.region.value.upper()
        if region not in ["EU", "US", "KR", "TW"]:
            await interaction.followup.send(
                "Invalid region. Please use EU, US, KR, or TW.",
                ephemeral=True
            )
            return

        # Calculate price (simplified)
        service_prices = {
            "m+ 10": {"eu": 150000, "us": 120000},
            "m+ 15": {"eu": 300000, "us": 250000},
            "m+ 20": {"eu": 500000, "us": 400000},
            "heroic": {"eu": 800000, "us": 700000},
            "normal": {"eu": 200000, "us": 180000},
            "1800": {"eu": 500000, "us": 400000},
            "2100": {"eu": 1200000, "us": 1000000},
        }

        # Find matching price
        total_gold = 100000  # Default
        service_lower = self.service.value.lower()
        for key, prices in service_prices.items():
            if key in service_lower:
                total_gold = prices.get(region.lower(), prices["eu"])
                break

        # Prepare order data for API
        order_data = {
            "discord_id": str(interaction.user.id),
            "discord_username": str(interaction.user),
            "discord_avatar": str(interaction.user.avatar.url) if interaction.user.avatar else None,
            "service_name": self.service.value,
            "character_name": self.character.value,
            "character_realm": self.realm.value,
            "region": region.lower(),
            "faction": "horde",  # Default, could add to modal
            "notes": self.notes.value or None,
            "total_gold": total_gold
        }

        # Create order via API
        result = await self.cog.api.create_order(order_data)

        if not result or "error" in result:
            await interaction.followup.send(
                result["error"] if result else "Failed to create order. Please try again later.",
                ephemeral=True
            )
            return

        order_number = result["order_number"]

        # Create confirmation embed
        embed = discord.Embed(
            title="Order Created!",
            description=f"Your order **{order_number}** has been created.",
            color=discord.Color.green()
        )

        embed.add_field(name="Service", value=self.service.value, inline=True)
        embed.add_field(name="Total", value=f"{total_gold:,}g", inline=True)
        embed.add_field(name="Status", value="⏳ Pending Payment", inline=True)

        next_steps = (
            "1. A staff member will contact you shortly\n"
            "2. Trade gold to our designated character\n"
            "3. Once payment is confirmed and a booster is assigned, a ticket will be created\n\n"
            f"Use `/my-status {order_number}` to check your order."
        )

        embed.add_field(
            name="Next Steps",
            value=next_steps,
            inline=False
        )

        await interaction.followup.send(embed=embed, ephemeral=True)

        # Create payment ticket for the order
        try:
            payment_channel = await self.cog.create_payment_ticket(
                guild=interaction.guild,
                order_number=order_number,
                customer=interaction.user,
                service_name=self.service.value,
                total_gold=total_gold,
                character_name=self.character.value,
                character_realm=self.realm.value,
                region=region
            )
            if payment_channel:
                # Send follow-up with ticket link
                await interaction.followup.send(
                    f"A payment ticket has been created for you: {payment_channel.mention}",
                    ephemeral=True
                )
        except discord.Forbidden:
            logger.error("[OrderModal] No permission to create payment ticket")
        except discord.HTTPException as e:
            logger.error("[OrderModal] Discord error creating payment ticket: %s", e)
        except Exception as e:
            logger.error("[OrderModal] Error creating payment ticket: %s", e)


async def setup(bot):
    await bot.add_cog(OrdersCog(bot))
