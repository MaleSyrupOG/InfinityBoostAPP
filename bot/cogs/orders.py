import logging

import discord
from discord.ext import commands
from discord import app_commands
from datetime import datetime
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

    async def create_order(self, order_data: dict) -> dict | None:
        try:
            async with self._session.post(
                "/bot/orders",
                json=order_data,
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                else:
                    logger.error("API Error: %s - %s", resp.status, await resp.text())
                    return None
        except Exception as e:
            logger.error("API connection error: %s", e)
            return None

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

    async def fetch_games(self) -> list:
        """Fetch active games from the API."""
        try:
            async with self._session.get("/games") as resp:
                if resp.status == 200:
                    return await resp.json()
                return []
        except Exception as e:
            logger.error("API connection error: %s", e)
            return []

    async def fetch_services(self, game_id: str = None) -> list:
        """Fetch all active services from the API, optionally filtered by game."""
        try:
            params = {"active_only": "true"}
            if game_id:
                params["game_id"] = game_id

            async with self._session.get(
                "/services",
                params=params,
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                return []
        except Exception as e:
            logger.error("API connection error: %s", e)
            return []

    async def list_orders(self, customer_discord_id: str = None, status: str = None) -> list:
        try:
            params = {}
            if customer_discord_id:
                params["customer_discord_id"] = customer_discord_id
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

    async def confirm_booster_payment(self, discord_id: str, payment_code: str) -> dict:
        """Confirm a booster payment using the payment code."""
        try:
            async with self._session.post(
                "/booster-payments/bot/confirm",
                params={"discord_id": discord_id, "payment_code": payment_code},
            ) as resp:
                return await resp.json()
        except Exception as e:
            logger.error("API connection error: %s", e)
            return {"success": False, "error": str(e)}

    async def get_pending_payments(self, discord_id: str) -> dict:
        """Get pending payments for a booster."""
        try:
            async with self._session.get(
                f"/booster-payments/bot/pending/{discord_id}",
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                return {"pending": []}
        except Exception as e:
            logger.error("API connection error: %s", e)
            return {"pending": []}


class OrdersCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.api = APIClient(bot)
        # Local cache for quick lookups (synced with API)
        self.orders_cache = {}
        # Register persistent view
        self.bot.add_view(CreateOrderView(self))

    async def cog_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.CommandOnCooldown):
            await interaction.response.send_message(
                f"Please wait {error.retry_after:.0f}s before using this command again.",
                ephemeral=True
            )
        else:
            raise error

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

            # Check if this is a custom order (price TBD)
            is_custom_order = total_gold == 0 or service_name.startswith("[CUSTOM]")

            if is_custom_order:
                # Custom order - price needs to be discussed
                embed = discord.Embed(
                    title=f"✨ Custom Order: {order_number}",
                    description=f"Hello {customer.mention}!\n\nYour custom order request has been submitted!",
                    color=discord.Color.purple()
                )
                embed.add_field(name="Request", value=service_name.replace("[CUSTOM] ", ""), inline=False)
                embed.add_field(name="Character", value=f"{character_name}-{character_realm}", inline=True)
                embed.add_field(name="Region", value=region.upper(), inline=True)
                embed.add_field(name="Price", value="**To Be Discussed**", inline=True)
                embed.add_field(
                    name="📋 What Happens Next",
                    value=(
                        "1. An admin will review your request\n"
                        "2. We'll discuss the details and provide a quote\n"
                        "3. Once agreed, you'll trade gold to complete the order\n"
                        "4. Your boost begins!"
                    ),
                    inline=False
                )
                embed.set_footer(text="An admin will be with you shortly!")
            else:
                # Standard order with fixed price
                embed = discord.Embed(
                    title=f"💰 Payment Required: {order_number}",
                    description=f"Hello {customer.mention}!\n\nYour order has been created and is awaiting payment.",
                    color=discord.Color.gold()
                )
                embed.add_field(name="Service", value=service_name, inline=True)
                embed.add_field(name="Total", value=f"{total_gold:,}g", inline=True)
                embed.add_field(name="Region", value=region.upper(), inline=True)
                embed.add_field(name="Character", value=f"{character_name}-{character_realm}", inline=False)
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
                embed.set_footer(text=f"Order will be cancelled if payment is not received within {Config.PAYMENT_DEADLINE_HOURS} hours")

            await channel.send(embed=embed)

            # Ping admin
            if Config.ADMIN_ROLE_ID:
                await channel.send(f"<@&{Config.ADMIN_ROLE_ID}> New order awaiting payment!")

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
        """Opens game selection → service selection → order modal"""
        await interaction.response.defer(ephemeral=True)
        games = await self.api.fetch_games()

        if not games or len(games) <= 1:
            # No games or single game: go straight to service selection
            game_id = games[0]["id"] if games else None
            services = await self.api.fetch_services(game_id=game_id)

            if not services:
                await interaction.followup.send(
                    "No services available at the moment. Please try again later.",
                    ephemeral=True
                )
                return

            view = ServiceSelectView(self, services)
            embed = discord.Embed(
                title="Select a Service",
                description="Choose the service you want to order:",
                color=discord.Color.gold()
            )
            await interaction.followup.send(embed=embed, view=view, ephemeral=True)
            return

        # Multiple games: show game selection first
        view = GameSelectForOrderView(self, games)
        embed = discord.Embed(
            title="🎮 Select a Game",
            description="Choose the game you want to order a boost for:",
            color=discord.Color.gold()
        )
        await interaction.followup.send(embed=embed, view=view, ephemeral=True)

    @app_commands.command(name="mystatus", description="Check status of your order")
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

            if order["customer_discord_id"] != str(interaction.user.id):
                await interaction.followup.send("This is not your order.", ephemeral=True)
                return

            embed = self.create_order_embed(order)
            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            # Get user's orders from API
            orders = await self.api.list_orders(customer_discord_id=str(interaction.user.id))

            if orders:
                # Show latest order
                latest = orders[0]  # Already sorted by created_at desc
                embed = self.create_order_embed(latest)
                await interaction.followup.send(embed=embed, ephemeral=True)
            else:
                await interaction.followup.send("You have no orders.", ephemeral=True)

    @app_commands.command(name="myorders", description="View your order history")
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
            status_emoji = {
                "pending": "???",
                "confirmed": "???",
                "in_progress": "????",
                "completed": "???",
                "cancelled": "???"
            }.get(order["status"], "???")

            embed.add_field(
                name=f"{status_emoji} {order['order_number']}",
                value=f"**{order['service_name']}**\n{order['total_gold']:,}g | {order['status'].replace('_', ' ').title()}",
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
                            "2. They use `/referral apply <code>` before their first order\n"
                            "3. You both get **50,000g** bonus when they complete their first order!"
                        ),
                        inline=False
                    )
                    embed.set_footer(text="Thank you for spreading the word!")
                    await interaction.followup.send(embed=embed, ephemeral=True)
                else:
                    await interaction.followup.send("Could not get your referral code. Please try again.", ephemeral=True)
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
                "/customer/referral/apply",
                params={"code": code.upper()},
                headers={"Authorization": f"Bearer discord:{interaction.user.id}"},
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
        except Exception as e:
            logger.error("Error applying referral code: %s", e)
            await interaction.followup.send("An error occurred. Please try again.", ephemeral=True)

    @app_commands.command(name="confirm-payment", description="Confirm a booster payment with your payment code")
    @app_commands.checks.cooldown(1, 60.0)
    @app_commands.describe(code="The payment code you received from the admin")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_messages=True)
    async def confirm_payment(self, interaction: discord.Interaction, code: str):
        """Confirm booster payment using the payment code (Booster only)."""
        # Check if user has booster role
        if Config.BOOSTER_ROLE_ID:
            member = interaction.guild.get_member(interaction.user.id)
            if not any(role.id == Config.BOOSTER_ROLE_ID for role in member.roles):
                if not any(role.id == Config.ADMIN_ROLE_ID for role in member.roles):
                    await interaction.response.send_message(
                        "You need the Booster role to use this command.",
                        ephemeral=True
                    )
                    return

        await interaction.response.defer(ephemeral=True)

        # Normalize code
        payment_code = code.strip().upper()

        result = await self.api.confirm_booster_payment(
            discord_id=str(interaction.user.id),
            payment_code=payment_code
        )

        if result.get("success"):
            embed = discord.Embed(
                title="Payment Confirmed!",
                description="Your payment has been successfully confirmed.",
                color=discord.Color.green()
            )
            embed.add_field(name="Amount", value=f"{result.get('amount', 0):,}g", inline=True)
            embed.set_footer(text="Thank you for boosting with Infinity Boost!")
            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            error = result.get("error", "Unknown error")
            embed = discord.Embed(
                title="Confirmation Failed",
                description=f"Could not confirm payment: {error}",
                color=discord.Color.red()
            )
            embed.set_footer(text="Please check your code and try again.")
            await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="my-earnings", description="View your pending and confirmed payments")
    @app_commands.checks.cooldown(2, 15.0)
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_messages=True)
    async def my_earnings(self, interaction: discord.Interaction):
        """View booster's pending and confirmed payments (Booster only)."""
        # Check if user has booster role
        if Config.BOOSTER_ROLE_ID:
            member = interaction.guild.get_member(interaction.user.id)
            if not any(role.id == Config.BOOSTER_ROLE_ID for role in member.roles):
                if not any(role.id == Config.ADMIN_ROLE_ID for role in member.roles):
                    await interaction.response.send_message(
                        "You need the Booster role to use this command.",
                        ephemeral=True
                    )
                    return

        await interaction.response.defer(ephemeral=True)

        result = await self.api.get_pending_payments(str(interaction.user.id))
        pending = result.get("pending", [])

        embed = discord.Embed(
            title="Your Earnings",
            description="View your pending payments below. Use `/confirm-payment <code>` to confirm received payments.",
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
                status_emoji = "Enter Code" if p.get("status") == "awaiting_confirmation" else "Pending"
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
                "4. Use `/confirm-payment <code>` to verify receipt"
            ),
            inline=False
        )

        embed.set_footer(text="Check your full earnings history on the website!")
        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="schedule", description="Schedule a boost for a specific time")
    @app_commands.checks.cooldown(2, 15.0)
    async def schedule_boost(self, interaction: discord.Interaction):
        """Show schedule boost options."""
        embed = discord.Embed(
            title="Schedule a Boost",
            description=(
                "Plan your boost ahead of time! Select a service below and specify when you want it.\n\n"
                "**Benefits:**\n"
                "- Lock in your preferred time slot\n"
                "- Get a booster assigned in advance\n"
                "- No waiting when boost time comes"
            ),
            color=discord.Color.blue()
        )

        view = ScheduleBoostView(self)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

    def create_order_embed(self, order: dict) -> discord.Embed:
        status_colors = {
            "pending": discord.Color.yellow(),
            "confirmed": discord.Color.green(),
            "in_progress": discord.Color.blue(),
            "completed": discord.Color.gold(),
            "cancelled": discord.Color.red()
        }

        status_emoji = {
            "pending": "??? Pending Payment",
            "confirmed": "??? Payment Confirmed",
            "in_progress": "???? In Progress",
            "completed": "??? Completed",
            "cancelled": "??? Cancelled"
        }

        embed = discord.Embed(
            title=f"Order {order['order_number']}",
            color=status_colors.get(order["status"], discord.Color.greyple())
        )

        embed.add_field(name="Service", value=order["service_name"], inline=True)
        embed.add_field(name="Status", value=status_emoji.get(order["status"], order["status"]), inline=True)
        embed.add_field(name="Total", value=f"{order['total_gold']:,}g", inline=True)

        embed.add_field(name="Character", value=order["character_name"], inline=True)
        embed.add_field(name="Realm", value=order["character_realm"], inline=True)
        embed.add_field(name="Region", value=order["region"].upper(), inline=True)

        if order.get("booster_id"):
            embed.add_field(name="Booster", value="Assigned", inline=True)

        required = order.get("required_boosters", 1)
        if required > 1:
            assembly = order.get("assembly_status", "ASSEMBLING")
            assembly_display = assembly.replace("_", " ").title() if assembly else "Assembling"
            embed.add_field(
                name="Group",
                value=f"{required} boosters required ({assembly_display})",
                inline=True,
            )

        created_at = order.get("created_at", "")
        if created_at:
            embed.set_footer(text=f"Created: {created_at[:19]}")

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
            services = await self.cog.api.fetch_services(game_id=game_id)

            if not services:
                await interaction.followup.send(
                    "No services available at the moment. Use the Custom Order button instead!",
                    ephemeral=True
                )
                return

            view = ServiceSelectView(self.cog, services)
            embed = discord.Embed(
                title="Select a Service",
                description="Choose the service you want to order:",
                color=discord.Color.gold()
            )
            await interaction.followup.send(embed=embed, view=view, ephemeral=True)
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
            "service_name": f"[CUSTOM] {self.service_description.value[:80]}",
            "character_name": self.character.value,
            "character_realm": self.realm.value,
            "region": region.lower(),
            "faction": "horde",  # Default
            "notes": self.additional_info.value if self.additional_info.value else None,
            "total_gold": total_gold
        }

        # Create order via API
        result = await self.cog.api.create_order(order_data)

        if not result:
            await interaction.followup.send(
                "Failed to create order. Please try again later.",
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

        embed.add_field(name="Request", value=self.service_description.value[:200], inline=False)
        embed.add_field(name="Character", value=f"{self.character.value}-{self.realm.value}", inline=True)
        embed.add_field(name="Region", value=region.upper(), inline=True)
        embed.add_field(name="Price", value="**To Be Discussed**", inline=True)

        next_steps = (
            "1. A payment ticket has been created for you\n"
            "2. An admin will review your request and provide a quote\n"
            "3. Once you agree on the price, you can proceed with payment\n\n"
            f"Use `/mystatus {order_number}` to check your order."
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
                service_name=f"[CUSTOM] {self.service_description.value[:60]}",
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
        except Exception as e:
            logger.error("[CustomOrderModal] Error creating payment ticket: %s", e)


class GameSelectForOrderView(discord.ui.View):
    """Dropdown to select a game before browsing services for ordering."""

    def __init__(self, cog, games: list):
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
        services = await self.cog.api.fetch_services(game_id=game_id)

        if not services:
            embed = discord.Embed(
                title="No Services Available",
                description="No services are available for this game at the moment.",
                color=discord.Color.red(),
            )
            await interaction.response.edit_message(embed=embed, view=None)
            return

        view = ServiceSelectView(self.cog, services)
        embed = discord.Embed(
            title="Select a Service",
            description="Choose the service you want to order:",
            color=discord.Color.gold(),
        )
        await interaction.response.edit_message(embed=embed, view=view)


class ServiceSelectView(discord.ui.View):
    """View with service selection dropdown."""

    def __init__(self, cog, services: list):
        super().__init__(timeout=300)
        self.cog = cog
        self.services = {s["id"]: s for s in services}

        # Create select options (max 25)
        options = []
        for service in services[:25]:
            price_eu = service.get("price_eu", 0)
            price_str = f"{price_eu:,}g" if price_eu < 1000000 else f"{price_eu/1000000:.1f}M"
            options.append(
                discord.SelectOption(
                    label=service["name"][:100],
                    value=service["id"],
                    description=f"{price_str} EU | {service.get('category', 'other').replace('_', ' ').title()}"[:100]
                )
            )

        select = discord.ui.Select(
            placeholder="Choose a service...",
            options=options,
            custom_id="service_select"
        )
        select.callback = self.service_selected
        self.add_item(select)

    async def service_selected(self, interaction: discord.Interaction):
        service_id = interaction.data["values"][0]
        service = self.services.get(service_id)

        if not service:
            await interaction.response.send_message("Service not found.", ephemeral=True)
            return

        modal = OrderModalWithService(self.cog, service)
        await interaction.response.send_modal(modal)


class OrderModalWithService(discord.ui.Modal):
    """Order modal with pre-selected service."""

    def __init__(self, cog, service: dict):
        super().__init__(title=f"Order: {service['name'][:40]}")
        self.cog = cog
        self.service = service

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

        # Get price based on region
        price_key = f"price_{region.lower()}"
        total_gold = self.service.get(price_key, self.service.get("price_eu", 100000))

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
            "total_gold": total_gold
        }

        # Create order via API
        result = await self.cog.api.create_order(order_data)

        if not result:
            await interaction.followup.send(
                "Failed to create order. Please try again later.",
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

        embed.add_field(name="Service", value=self.service["name"], inline=True)
        embed.add_field(name="Total", value=f"{total_gold:,}g", inline=True)
        embed.add_field(name="Status", value="⏳ Pending Payment", inline=True)

        next_steps = (
            "1. A payment ticket has been created for you\n"
            "2. Trade gold to our designated character\n"
            "3. Once payment is confirmed, your order will be posted for boosters\n\n"
            f"Use `/mystatus {order_number}` to check your order."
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
                service_name=self.service["name"],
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
        except Exception as e:
            logger.error("[OrderModalWithService] Error creating payment ticket: %s", e)


class ScheduleBoostView(discord.ui.View):
    """View with buttons to schedule boosts."""

    SERVICES = {
        "m15": {"name": "Mythic+15 Key", "price": 150000},
        "m20": {"name": "Mythic+20 Key", "price": 400000},
        "heroic_raid": {"name": "Heroic Raid Clear", "price": 300000},
        "pvp_1800": {"name": "1800 PvP Rating", "price": 200000},
    }

    def __init__(self, cog):
        super().__init__(timeout=120)
        self.cog = cog

        # Add service buttons
        self.add_item(ScheduleBoostButton("M+15 Key", "m15", discord.ButtonStyle.primary, "🔑", 0))
        self.add_item(ScheduleBoostButton("M+20 Key", "m20", discord.ButtonStyle.primary, "🔑", 0))
        self.add_item(ScheduleBoostButton("Heroic Raid", "heroic_raid", discord.ButtonStyle.success, "⚔️", 1))
        self.add_item(ScheduleBoostButton("1800 Rating", "pvp_1800", discord.ButtonStyle.danger, "🏆", 1))


class ScheduleBoostButton(discord.ui.Button):
    def __init__(self, label: str, service_key: str, style: discord.ButtonStyle, emoji: str, row: int):
        super().__init__(label=label, style=style, emoji=emoji, row=row)
        self.service_key = service_key

    async def callback(self, interaction: discord.Interaction):
        service = ScheduleBoostView.SERVICES[self.service_key]
        modal = ScheduleBoostModal(self.view.cog, service["name"], service["price"])
        await interaction.response.send_modal(modal)


class ScheduleBoostModal(discord.ui.Modal, title="Schedule Your Boost"):
    """Modal for scheduling a boost at a specific time."""

    def __init__(self, cog, service_name: str, price: int):
        super().__init__()
        self.cog = cog
        self.service_name = service_name
        self.price = price

    character = discord.ui.TextInput(
        label="Character Name",
        placeholder="Your character name",
        required=True,
        max_length=50
    )

    realm = discord.ui.TextInput(
        label="Realm",
        placeholder="Your realm (e.g., Illidan)",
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

    schedule_time = discord.ui.TextInput(
        label="Preferred Date & Time (UTC)",
        placeholder="e.g., 2025-01-15 18:00 or 'Tomorrow 8pm UTC'",
        required=True,
        max_length=100
    )

    notes = discord.ui.TextInput(
        label="Notes (Optional)",
        placeholder="Any special requests",
        required=False,
        style=discord.TextStyle.paragraph,
        max_length=300
    )

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        region = self.region.value.upper().strip()
        if region not in ["EU", "US", "KR", "TW"]:
            await interaction.followup.send("Invalid region. Please use EU, US, KR, or TW.", ephemeral=True)
            return

        # Create order with scheduling info
        order_data = {
            "discord_id": str(interaction.user.id),
            "discord_username": str(interaction.user),
            "discord_avatar": str(interaction.user.display_avatar.url) if interaction.user.display_avatar else None,
            "service_name": f"[SCHEDULED] {self.service_name}",
            "character_name": self.character.value,
            "character_realm": self.realm.value,
            "region": region.lower(),
            "faction": "horde",
            "notes": f"Scheduled for: {self.schedule_time.value}" + (f"\n{self.notes.value}" if self.notes.value else ""),
            "total_gold": self.price
        }

        result = await self.cog.api.create_order(order_data)

        if result:
            embed = discord.Embed(
                title="Boost Scheduled!",
                description=f"Your scheduled boost **{result['order_number']}** has been created.",
                color=discord.Color.blue()
            )
            embed.add_field(name="Service", value=self.service_name, inline=True)
            embed.add_field(name="Total", value=f"{self.price:,}g", inline=True)
            embed.add_field(name="Scheduled For", value=self.schedule_time.value, inline=True)
            embed.add_field(name="Character", value=f"{self.character.value}-{self.realm.value}", inline=True)
            embed.add_field(
                name="Next Steps",
                value="We'll notify you before your scheduled boost. Please ensure you're available at the scheduled time.",
                inline=False
            )
            await interaction.followup.send(embed=embed, ephemeral=True)

            # Create payment ticket for the order
            try:
                payment_channel = await self.cog.create_payment_ticket(
                    guild=interaction.guild,
                    order_number=result['order_number'],
                    customer=interaction.user,
                    service_name=f"[SCHEDULED] {self.service_name}",
                    total_gold=self.price,
                    character_name=self.character.value,
                    character_realm=self.realm.value,
                    region=region
                )
                if payment_channel:
                    await interaction.followup.send(
                        f"A payment ticket has been created for you: {payment_channel.mention}",
                        ephemeral=True
                    )
            except Exception as e:
                logger.error("[ScheduleBoostModal] Error creating payment ticket: %s", e)
        else:
            await interaction.followup.send("Failed to create scheduled boost. Please try again.", ephemeral=True)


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

        if not result:
            await interaction.followup.send(
                "Failed to create order. Please try again later.",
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
        embed.add_field(name="Status", value="??? Pending Payment", inline=True)

        next_steps = (
            "1. A staff member will contact you shortly\n"
            "2. Trade gold to our designated character\n"
            "3. Once payment is confirmed and a booster is assigned, a ticket will be created\n\n"
            f"Use `/mystatus {order_number}` to check your order."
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
        except Exception as e:
            logger.error("[OrderModal] Error creating payment ticket: %s", e)


async def setup(bot):
    await bot.add_cog(OrdersCog(bot))
