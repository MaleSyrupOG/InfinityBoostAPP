import asyncio
from datetime import datetime, timezone
import logging
import random

import aiohttp
import discord
from discord.ext import commands, tasks
from discord import app_commands
from cogs.base import BaseCog
from config import Config
from validation import validate_order_number

logger = logging.getLogger(__name__)


def build_pending_dm_embed(order: dict) -> discord.Embed:
    """DM for the winner of a solo roll, who still has to accept the order."""
    number = order["order_number"]
    embed = discord.Embed(
        title="🎉 You won the roll!",
        description=(
            f"You won the roll for order **{number}**. "
            "Accept it within 30 minutes or it goes back to the queue."
        ),
        color=discord.Color.green()
    )
    embed.add_field(name="Service", value=order["service_name"], inline=True)
    embed.add_field(name="Your Earnings", value=f"{order['booster_earnings']:,}g", inline=True)
    embed.add_field(name="Character", value=f"{order['character_name']}-{order['character_realm']}", inline=False)
    embed.add_field(
        name="Accept or decline",
        value=f"[Open your assigned orders]({Config.FRONTEND_URL}/booster/assigned)",
        inline=False,
    )
    embed.set_footer(text=f"Order {number}")
    return embed


def build_roll_won_embed(order: dict, winner: dict, rolls: list[dict]) -> discord.Embed:
    """Channel embed of a closed solo round while the winner has not accepted."""
    winner_id, username, roll_value = winner.get("discord_id"), winner["username"], winner["roll_value"]
    embed = discord.Embed(
        title=f"🎲 Roll Won: {order['order_number']}",
        description=f"**{username}** won the roll with **{roll_value}**. Pending acceptance.",
        color=discord.Color.blue()
    )
    embed.add_field(name="Service", value=order["service_name"], inline=True)
    embed.add_field(name="Region", value=order["region"].upper(), inline=True)
    embed.add_field(name="Winner", value=f"{f'<@{winner_id}>' if winner_id else username} (🎲 {roll_value})", inline=True)
    # The API sends the rolls with the winner first.
    embed.add_field(
        name="All Rolls",
        value="\n".join(
            f"{'🏆' if i == 0 else '🎲'} {r['username']}: **{r['roll_value']}**" for i, r in enumerate(rolls)
        ),
        inline=False,
    )
    embed.set_footer(text="The winner has 30 minutes to accept.")
    return embed


def build_order_assigned_embed(
    order_number: str, username: str, ticket_mention: str | None = None
) -> discord.Embed:
    """Channel embed once the winner of a solo roll accepted the order."""
    embed = discord.Embed(
        title=f"🎉 Order Assigned: {order_number}",
        description=f"**{username}** accepted the order.",
        color=discord.Color.green()
    )
    if ticket_mention:
        embed.add_field(name="Ticket", value=ticket_mention, inline=False)
    return embed


def build_roll_closed_embed(order_number: str) -> discord.Embed:
    """Channel embed of a solo roll whose order went on without its winner's answer."""
    return discord.Embed(
        title=f"🎲 Roll Closed: {order_number}",
        description="The winner no longer has to accept this order.",
        color=discord.Color.light_grey()
    )


def is_booster_or_admin():
    """Check if user is a booster or admin."""
    async def predicate(interaction: discord.Interaction) -> bool:
        if not interaction.guild:
            return False
        member = interaction.guild.get_member(interaction.user.id)
        if not member:
            return False
        # Admins can always use booster commands
        if member.guild_permissions.administrator:
            return True
        if Config.ADMIN_ROLE_ID:
            if any(role.id == Config.ADMIN_ROLE_ID for role in member.roles):
                return True
        # Check for booster role
        if Config.BOOSTER_ROLE_ID:
            if any(role.id == Config.BOOSTER_ROLE_ID for role in member.roles):
                return True
        return False
    return app_commands.check(predicate)


class TicketsCog(BaseCog):
    def __init__(self, bot):
        self.bot = bot
        self.active_tickets = {}

    async def cog_load(self):
        """Register persistent views and schedule ticket reconstruction."""
        # Register TicketControlView as persistent (survives restarts)
        self.bot.add_view(TicketControlView(self))
        # Stub view so old order-roll buttons stop showing "interaction failed"
        # after a restart (live roll state is per-process and not recoverable).
        self.bot.add_view(StaleOrderRollView())
        # Schedule reconstruction after bot is ready (can't block cog_load)
        asyncio.create_task(self._reconstruct_tickets())

    async def _reconstruct_tickets(self):
        """Reconstruct active_tickets from existing ticket channels after restart."""
        await self.bot.wait_until_ready()
        guild = self.bot.get_guild(Config.GUILD_ID)
        if not guild or not Config.TICKET_CATEGORY_ID:
            return

        category = guild.get_channel(Config.TICKET_CATEGORY_ID)
        if not category:
            return

        recovered = 0
        for channel in category.text_channels:
            if not channel.name.startswith("ticket-"):
                continue
            # Find the ticket owner by checking member overwrites with read_messages=True
            for target, overwrite in channel.overwrites.items():
                if (
                    isinstance(target, discord.Member)
                    and target.id != guild.me.id
                    and overwrite.read_messages is True
                ):
                    self.active_tickets[target.id] = channel.id
                    recovered += 1
                    break

        if recovered:
            logger.info("[Tickets] Recovered %d active ticket(s) from channel scan", recovered)

    @app_commands.command(name="ticket", description="Create a support ticket")
    @app_commands.checks.cooldown(1, 30.0)
    @app_commands.describe(reason="Reason for creating the ticket")
    async def create_ticket(self, interaction: discord.Interaction, reason: str = "General Support"):
        await interaction.response.defer(ephemeral=True)

        # Check if user already has an open ticket
        if interaction.user.id in self.active_tickets:
            channel_id = self.active_tickets[interaction.user.id]
            channel = interaction.guild.get_channel(channel_id)
            if channel:
                await interaction.followup.send(
                    f"You already have an open ticket: {channel.mention}",
                    ephemeral=True
                )
                return

        # Get ticket category
        category = None
        if Config.TICKET_CATEGORY_ID:
            category = interaction.guild.get_channel(Config.TICKET_CATEGORY_ID)

        # Create ticket channel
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

        channel_name = f"ticket-{interaction.user.name}"[:100]

        try:
            channel = await interaction.guild.create_text_channel(
                name=channel_name,
                category=category,
                overwrites=overwrites,
                reason=f"Support ticket by {interaction.user}"
            )
        except discord.Forbidden:
            await interaction.followup.send(
                "I don't have permission to create channels.",
                ephemeral=True
            )
            return

        self.active_tickets[interaction.user.id] = channel.id

        # Send welcome message in ticket
        embed = discord.Embed(
            title="Support Ticket",
            description=f"Welcome {interaction.user.mention}!\n\nA staff member will be with you shortly.",
            color=discord.Color.blue()
        )
        embed.add_field(name="Reason", value=reason, inline=False)
        embed.add_field(
            name="Information",
            value=(
                "Please provide as much detail as possible:\n"
                "- If this is about an order, include your order number\n"
                "- Your character name and realm\n"
                "- Any relevant screenshots"
            ),
            inline=False
        )
        embed.set_footer(text="Use the button below to close this ticket when resolved.")

        view = TicketControlView(self)
        await channel.send(embed=embed, view=view)

        # Ping staff
        staff_ping = ""
        if Config.ADMIN_ROLE_ID:
            staff_ping = f"<@&{Config.ADMIN_ROLE_ID}>"
        await channel.send(f"{staff_ping} New ticket from {interaction.user.mention}")

        await interaction.followup.send(
            f"Ticket created! Please continue in {channel.mention}",
            ephemeral=True
        )

    @app_commands.command(name="close-ticket", description="Close the current ticket (Staff only)")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_messages=True)
    @app_commands.checks.cooldown(2, 15.0)
    async def close_ticket(self, interaction: discord.Interaction):
        # Check if user is staff (admin or booster)
        member = interaction.guild.get_member(interaction.user.id)
        is_staff = member.guild_permissions.administrator
        if Config.ADMIN_ROLE_ID:
            is_staff = is_staff or any(role.id == Config.ADMIN_ROLE_ID for role in member.roles)
        if Config.BOOSTER_ROLE_ID:
            is_staff = is_staff or any(role.id == Config.BOOSTER_ROLE_ID for role in member.roles)

        if not is_staff:
            await interaction.response.send_message(
                "Only staff members can close tickets.",
                ephemeral=True
            )
            return

        # Check if this is a ticket channel
        user_id = None
        for uid, channel_id in self.active_tickets.items():
            if channel_id == interaction.channel.id:
                user_id = uid
                break

        if user_id is None:
            await interaction.response.send_message(
                "This is not a ticket channel.",
                ephemeral=True
            )
            return

        await interaction.response.send_message("Closing ticket...", ephemeral=True)
        asyncio.create_task(self.close_ticket_channel(interaction.channel, interaction.user))

    async def close_ticket_channel(self, channel: discord.TextChannel, closed_by: discord.User):
        # Remove from active tickets
        for uid, channel_id in list(self.active_tickets.items()):
            if channel_id == channel.id:
                del self.active_tickets[uid]
                break

        # Save transcript before closing
        try:
            if hasattr(self.bot, 'audit_logger') and hasattr(self.bot.audit_logger, 'save_transcript'):
                utilities_cog = self.bot.get_cog('UtilitiesCog')
                if utilities_cog:
                    await utilities_cog.save_transcript(channel, closed_by)
        except discord.HTTPException as e:
            logger.error("[Tickets] Discord error saving transcript: %s", e)
        except Exception as e:
            logger.error("[Tickets] Error saving transcript: %s", e)

        # Send closing message
        embed = discord.Embed(
            title="Ticket Closed",
            description=f"This ticket was closed by {closed_by.mention}",
            color=discord.Color.red()
        )
        embed.add_field(name="Transcript", value="A transcript has been saved.", inline=False)
        embed.set_footer(text="This channel will be deleted in 5 seconds.")
        await channel.send(embed=embed)

        # Wait and delete
        await asyncio.sleep(5)

        try:
            await channel.delete(reason=f"Ticket closed by {closed_by}")
        except discord.Forbidden:
            pass


class TicketControlView(discord.ui.View):
    def __init__(self, cog):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(label="Close Ticket", style=discord.ButtonStyle.danger, emoji="🔒", custom_id="close_ticket_btn")
    async def close_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        # Only staff can close tickets
        member = interaction.guild.get_member(interaction.user.id)
        is_staff = member and member.guild_permissions.administrator
        if Config.ADMIN_ROLE_ID and member:
            is_staff = is_staff or any(role.id == Config.ADMIN_ROLE_ID for role in member.roles)
        if Config.BOOSTER_ROLE_ID and member:
            is_staff = is_staff or any(role.id == Config.BOOSTER_ROLE_ID for role in member.roles)
        if not is_staff:
            await interaction.response.send_message("Only staff members can close tickets.", ephemeral=True)
            return

        embed = discord.Embed(
            title="Close Ticket?",
            description="Are you sure you want to close this ticket?",
            color=discord.Color.orange()
        )
        view = ConfirmCloseView(self.cog, interaction.channel)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

    @discord.ui.button(label="Add User", style=discord.ButtonStyle.secondary, emoji="➕", custom_id="add_user_btn")
    async def add_user(self, interaction: discord.Interaction, button: discord.ui.Button):
        # Only staff can add users to tickets
        member = interaction.guild.get_member(interaction.user.id)
        is_staff = member and member.guild_permissions.administrator
        if Config.ADMIN_ROLE_ID and member:
            is_staff = is_staff or any(role.id == Config.ADMIN_ROLE_ID for role in member.roles)
        if Config.BOOSTER_ROLE_ID and member:
            is_staff = is_staff or any(role.id == Config.BOOSTER_ROLE_ID for role in member.roles)
        if not is_staff:
            await interaction.response.send_message("Only staff members can add users to tickets.", ephemeral=True)
            return
        modal = AddUserModal(interaction.channel)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Quick Replies", style=discord.ButtonStyle.primary, emoji="💬", custom_id="canned_responses_btn")
    async def canned_responses(self, interaction: discord.Interaction, button: discord.ui.Button):
        # Check if user is staff
        is_staff = False
        if Config.ADMIN_ROLE_ID or Config.BOOSTER_ROLE_ID:
            member = interaction.guild.get_member(interaction.user.id)
            if member:
                staff_roles = [Config.ADMIN_ROLE_ID, Config.BOOSTER_ROLE_ID]
                is_staff = any(role.id in staff_roles for role in member.roles)

        if not is_staff and not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("Only staff can use quick replies.", ephemeral=True)
            return

        view = CannedResponsesView(interaction.channel)
        await interaction.response.send_message("Select a quick reply:", view=view, ephemeral=True)


class CannedResponsesView(discord.ui.View):
    """View with canned response options."""

    RESPONSES = {
        "payment_info": {
            "label": "Payment Info",
            "emoji": "💰",
            "message": "**Payment Information**\n\n"
                       "Please trade gold to our designated character:\n"
                       "• **Character:** [Character Name]\n"
                       "• **Realm:** [Realm]\n"
                       "• **Faction:** [Faction]\n\n"
                       "Once you've sent the gold, please let us know and an admin will confirm your payment."
        },
        "eta": {
            "label": "ETA Info",
            "emoji": "⏱️",
            "message": "**Estimated Time**\n\n"
                       "Your boost will typically be completed within:\n"
                       "• **M+ Dungeons:** 30-60 minutes per run\n"
                       "• **Raid Clears:** 2-4 hours depending on difficulty\n"
                       "• **PvP Rating:** Varies based on current rating\n\n"
                       "Your booster will give you a more precise ETA once they start."
        },
        "requirements": {
            "label": "Requirements",
            "emoji": "📋",
            "message": "**Boost Requirements**\n\n"
                       "Please ensure:\n"
                       "• Your character meets the minimum item level\n"
                       "• You have completed any required attunements\n"
                       "• You're available at the scheduled time\n"
                       "• You have Discord notifications enabled\n\n"
                       "Let us know if you have any questions!"
        },
        "starting_soon": {
            "label": "Starting Soon",
            "emoji": "🚀",
            "message": "**Your boost is starting soon!**\n\n"
                       "Please:\n"
                       "• Log into your character\n"
                       "• Be ready to accept a group invite\n"
                       "• Stay in this ticket for communication\n\n"
                       "Your booster will contact you shortly!"
        },
        "completed": {
            "label": "Completed",
            "emoji": "✅",
            "message": "**Your boost has been completed!**\n\n"
                       "Thank you for using our services!\n\n"
                       "If you're satisfied, we'd appreciate:\n"
                       "• Leaving a review in our reviews channel\n"
                       "• Recommending us to friends\n\n"
                       "This ticket will be closed shortly. Feel free to create a new one if you need anything else!"
        },
        "need_info": {
            "label": "Need More Info",
            "emoji": "❓",
            "message": "**Additional Information Needed**\n\n"
                       "To proceed with your order, please provide:\n"
                       "• Your character name and realm\n"
                       "• Your preferred time for the boost\n"
                       "• Any specific requirements or preferences\n\n"
                       "Thank you!"
        }
    }

    def __init__(self, channel):
        super().__init__(timeout=60)
        self.channel = channel

        # Add buttons for each response
        for key, data in self.RESPONSES.items():
            button = discord.ui.Button(
                label=data["label"],
                emoji=data["emoji"],
                style=discord.ButtonStyle.secondary,
                custom_id=f"canned_{key}"
            )
            button.callback = self.make_callback(key)
            self.add_item(button)

    def make_callback(self, key: str):
        async def callback(interaction: discord.Interaction):
            response = self.RESPONSES[key]
            await self.channel.send(response["message"])
            await interaction.response.send_message(f"Sent: {response['label']}", ephemeral=True)
        return callback


class ConfirmCloseView(discord.ui.View):
    def __init__(self, cog, channel):
        super().__init__(timeout=60)
        self.cog = cog
        self.channel = channel

    @discord.ui.button(label="Yes, Close", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message("Closing...", ephemeral=True)
        asyncio.create_task(self.cog.close_ticket_channel(self.channel, interaction.user))

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message("Cancelled.", ephemeral=True)


class AddUserModal(discord.ui.Modal, title="Add User to Ticket"):
    def __init__(self, channel):
        super().__init__()
        self.channel = channel

    user_id = discord.ui.TextInput(
        label="User ID or @mention",
        placeholder="Enter user ID or @username",
        required=True
    )

    async def on_submit(self, interaction: discord.Interaction):
        try:
            user_input = self.user_id.value.strip()
            if user_input.startswith("<@") and user_input.endswith(">"):
                user_input = user_input[2:-1].replace("!", "")

            user_id = int(user_input)
            member = interaction.guild.get_member(user_id)

            if not member:
                await interaction.response.send_message(
                    "User not found in this server.",
                    ephemeral=True
                )
                return

            await self.channel.set_permissions(
                member,
                read_messages=True,
                send_messages=True,
                attach_files=True
            )

            await interaction.response.send_message(
                f"Added {member.mention} to this ticket.",
                ephemeral=False
            )

        except ValueError:
            await interaction.response.send_message(
                "Invalid user ID format.",
                ephemeral=True
            )


# Order Roll System
class BoosterRollModal(discord.ui.Modal, title="Select Your Role"):
    def __init__(self, view):
        super().__init__()
        self.view = view

    role = discord.ui.TextInput(
        label="Role (Tank/Healer/DPS)",
        placeholder="e.g. Tank, Resto Druid, Mage...",
        required=True,
        max_length=50
    )

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        await self.view.handle_roll(interaction, self.role.value)


class StaleOrderRollView(discord.ui.View):
    """Persistent stub registered on bot startup so existing roll buttons in
    Discord don't show "interaction failed" after a restart. Live rolls live
    in OrderRollView (per-order, in-memory); after restart that state is gone,
    so the stub handles clicks gracefully instead of silently dropping them.
    Same custom_id as OrderRollView's button so it intercepts old messages.
    """

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="🎲 Roll for Order", style=discord.ButtonStyle.success, custom_id="order_roll")
    async def roll_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message(
            "This roll is no longer active (the bot restarted). Wait for the order to be re-posted, "
            "or contact an admin if it's still listed as pending.",
            ephemeral=True,
        )


class OrderRollView(discord.ui.View):
    """View with Roll button for boosters to claim orders. Uses backend API for synchronized rolls."""

    def __init__(self, bot, order: dict, cog):
        super().__init__(timeout=None)  # Persistent view
        self.bot = bot
        self.order = order
        self.cog = cog
        self.api = bot.shared_api
        self.rolls: list[dict] = []  # Stores roll data from API {discord_id, username, roll_value}
        self.rolled_discord_ids: set[str] = set()  # Track who has rolled locally for quick checks
        self.roll_started = False
        self.roll_task = None
        self.message = None
        self.roll_messages: list[discord.Message] = []  # Track roll announcement messages

    async def on_timeout(self) -> None:
        """Cancel any pending finish_roll task to avoid leaked background tasks."""
        if self.roll_task and not self.roll_task.done():
            self.roll_task.cancel()

    @discord.ui.button(label="🎲 Roll for Order", style=discord.ButtonStyle.success, custom_id="order_roll")
    async def roll_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        # Check if user has booster or admin role
        if Config.BOOSTER_ROLE_ID:
            member = interaction.user  # interaction.user is a Member in guild context with fresh roles
            allowed_roles = {Config.BOOSTER_ROLE_ID}
            if Config.ADMIN_ROLE_ID and self.order.get("required_boosters", 1) == 1:
                allowed_roles.add(Config.ADMIN_ROLE_ID)
            if not any(role.id in allowed_roles for role in member.roles):
                await interaction.response.send_message(
                    "Only boosters can roll for orders.",
                    ephemeral=True
                )
                return

        # Quick local check if already rolled
        if str(interaction.user.id) in self.rolled_discord_ids:
            await interaction.response.send_message(
                "You have already rolled for this order!",
                ephemeral=True
            )
            return

        # Show role selection modal
        modal = BoosterRollModal(self)
        await interaction.response.send_modal(modal)

    async def handle_roll(self, interaction: discord.Interaction, role: str):
        """Handle the actual roll after role selection."""
        # Call backend API to register roll (generates random 1-100 value)
        # Passing role as metadata
        result = await self.api.roll_on_order(
            self.order["order_number"], 
            str(interaction.user.id),
            metadata={"role": role}
        )

        if not result:
            await interaction.followup.send(
                "Failed to register roll. Please try again.",
                ephemeral=True
            )
            return

        if "error" in result:
            await interaction.followup.send(
                result["error"],
                ephemeral=True
            )
            return

        self.order["roll_ends_at"] = result.get("roll_ends_at")
        # Get the roll value from API response
        roll_value = result.get("your_roll", 0)
        all_rolls = result.get("all_rolls", [])

        # Update local tracking
        self.rolled_discord_ids.add(str(interaction.user.id))
        self.rolls = all_rolls

        # The first roll starts the countdown to the deadline the API just stored
        if not self.roll_started:
            self.arm_timer(interaction.guild)

            # Send ephemeral confirmation
            await interaction.followup.send(f"You rolled {roll_value} as {role}!", ephemeral=True)
            
            # Send public announcement. The role is free text: it must not ping anyone.
            msg = await interaction.channel.send(
                f"🎲 **{interaction.user.display_name}** ({role}) rolled **{roll_value}**! "
                f"Timer started - {round(self.seconds_left())} seconds remaining!",
                allowed_mentions=discord.AllowedMentions.none(),
            )
            self.roll_messages.append(msg)
        else:
            # Send ephemeral confirmation
            await interaction.followup.send(f"You rolled {roll_value} as {role}!", ephemeral=True)
            
            # Send public announcement
            msg = await interaction.channel.send(
                f"🎲 **{interaction.user.display_name}** ({role}) rolled **{roll_value}**! ({len(self.rolls)} boosters in the roll)",
                allowed_mentions=discord.AllowedMentions.none(),
            )
            self.roll_messages.append(msg)

        # Update the embed to show who rolled
        await self.update_embed()

    async def update_embed(self):
        """Update the embed to show current rollers with their roll values."""
        if not self.message:
            return

        # Sort rolls by value descending to show leader at top
        sorted_rolls = sorted(self.rolls, key=lambda x: x.get("roll_value", 0), reverse=True)
        rollers_text = "\n".join([
            f"{'🥇' if i == 0 else '🎲'} {r.get('username', 'Unknown')}: **{r.get('roll_value', 0)}**"
            for i, r in enumerate(sorted_rolls)
        ]) or "No one yet"

        embed = discord.Embed(
            title=f"Order Available: {self.order['order_number']}",
            description="A new order is ready for boosters! Click the button to roll. **Highest roll wins!**",
            color=discord.Color.gold()
        )
        embed.add_field(name="Service", value=self.order["service_name"], inline=True)
        embed.add_field(name="Region", value=self.order["region"].upper(), inline=True)
        embed.add_field(name="Total", value=f"{self.order['total_gold']:,}g", inline=True)
        embed.add_field(name="Character", value=f"{self.order['character_name']}-{self.order['character_realm']}", inline=True)

        if self.order.get("required_boosters", 1) > 1:
            embed.add_field(name="Leader roll", value=f"{self.order['required_boosters']} boosters · {self.order['booster_earnings']:,}g each")
        if self.roll_started:
            embed.add_field(name="🎲 Current Rolls", value=rollers_text, inline=False)
            embed.set_footer(text="⏱️ Roll ends in 10 seconds from first roll! Highest roll wins!")
        else:
            embed.set_footer(text="Click the button below to roll for this order!")

        try:
            await self.message.edit(embed=embed, view=self)
        except Exception:
            pass

    def seconds_left(self) -> float:
        """Seconds until the deadline stored on the order. 10 when the API sent none."""
        ends_at = self.order.get("roll_ends_at")
        if not ends_at:
            return 10
        end = datetime.fromisoformat(ends_at).replace(tzinfo=timezone.utc)
        return max(0, (end - datetime.now(timezone.utc)).total_seconds())

    def arm_timer(self, guild):
        if self.roll_started:
            return
        self.roll_started = True
        self.roll_task = asyncio.create_task(self.finish_roll(guild, self.seconds_left()))

    async def finish_roll(self, guild: discord.Guild, delay: float = 10):
        """Close the shared web/Discord round at the API's deadline."""
        await asyncio.sleep(delay)
        self.cog._active_roll_views.pop(self.order["order_number"], None)

        # Disable the button
        for child in self.children:
            child.disabled = True

        # Call backend API to end roll and get winner
        result = await self.api.end_roll(self.order["order_number"])
        self.stop()

        if not result:
            # Fallback: No winner
            try:
                embed = discord.Embed(
                    title=f"❌ Roll Failed: {self.order['order_number']}",
                    description="Failed to determine winner. Please contact an admin.",
                    color=discord.Color.red()
                )
                await self.message.edit(embed=embed, view=self)
            except Exception:
                pass
            return

        winner_data = result.get("winner")
        all_rolls = result.get("all_rolls", [])

        if not winner_data:
            # No one rolled
            try:
                embed = discord.Embed(
                    title=f"⏰ Roll Expired: {self.order['order_number']}",
                    description="No boosters rolled for this order.",
                    color=discord.Color.orange()
                )
                await self.message.edit(embed=embed, view=self)
            except Exception:
                pass
            return

        # Get winner Discord member
        winner_discord_id = winner_data.get("discord_id")
        winner_roll_value = winner_data.get("roll_value", 0)
        winner_username = winner_data.get("username", "Unknown")

        try:
            winner = await guild.fetch_member(int(winner_discord_id))
        except Exception:
            winner = None

        if result.get("pending_acceptance"):
            # The winner of a solo roll is invited, not assigned: the ticket opens
            # when the backend announces the acceptance (on_assignment_update).
            self.cog._pending_winners[self.order["order_number"]] = winner_discord_id
            try:
                await self.message.edit(
                    embed=build_roll_won_embed(self.order, winner_data, all_rolls), view=self
                )
            except Exception:
                pass
            if winner:
                await self.cog.send_pending_acceptance_dm(winner, self.order)
            # The roll message stays: it says that the answer is missing.
            self.cog._delete_later(self.roll_messages)
            return

        # Create ticket channel if we have the winner member
        ticket_channel = None
        if winner:
            ticket_channel = await self.cog.create_order_ticket(
                guild,
                self.order,
                winner,
                int(self.order["customer_discord_id"])
            )

            # Update order with ticket channel ID
            if ticket_channel:
                await self.api.update_order(self.order["order_number"], {
                    "discord_channel_id": str(ticket_channel.id)
                })

        # For multi-booster orders, post the initial group assembly embed
        required_boosters = self.order.get("required_boosters", 1)
        if required_boosters > 1 and ticket_channel and winner:
            recruitment_cog = self.bot.get_cog("RecruitmentCog")
            if recruitment_cog:
                await recruitment_cog.update_group_embed(
                    self.order["order_number"], ticket_channel
                )
                await ticket_channel.send(
                    f"{winner.mention} You are the lead booster for this group order. "
                    f"This order requires **{required_boosters}** boosters. "
                    f"Use `/invite @user1 @user2` to invite boosters to fill the remaining slots."
                )

        # Update embed with winner - show all rolls sorted by value
        embed = discord.Embed(
            title=f"🎉 Order Assigned: {self.order['order_number']}",
            description=f"**{winner_username}** won with a roll of **{winner_roll_value}**!",
            color=discord.Color.green()
        )
        embed.add_field(name="Service", value=self.order["service_name"], inline=True)
        embed.add_field(name="Region", value=self.order["region"].upper(), inline=True)
        embed.add_field(name="Winner", value=f"{winner.mention if winner else winner_username} (🎲 {winner_roll_value})", inline=True)

        # Show all rollers with their values
        sorted_rolls = sorted(all_rolls, key=lambda x: x.get("roll_value", 0), reverse=True)
        rollers_text = "\n".join([
            f"{'🏆' if r.get('discord_id') == winner_discord_id else '🎲'} {r.get('username', 'Unknown')}: **{r.get('roll_value', 0)}**"
            for r in sorted_rolls
        ])
        embed.add_field(name="All Rolls", value=rollers_text or "No rolls", inline=False)

        if ticket_channel:
            embed.add_field(name="Ticket", value=ticket_channel.mention, inline=False)

        try:
            await self.message.edit(embed=embed, view=self)
        except Exception:
            pass

        # Notify winner via DM
        if not winner:
            return
        try:
            booster_earnings = self.order["booster_earnings"]

            winner_embed = discord.Embed(
                title="🎉 You won the roll!",
                description=f"You have been assigned to order **{self.order['order_number']}**",
                color=discord.Color.green()
            )
            winner_embed.add_field(name="Service", value=self.order["service_name"], inline=True)
            winner_embed.add_field(name="Your Earnings", value=f"{booster_earnings:,}g", inline=True)
            winner_embed.add_field(name="Character", value=f"{self.order['character_name']}-{self.order['character_realm']}", inline=False)
            if required_boosters > 1:
                winner_embed.add_field(
                    name="Group Order",
                    value=(
                        f"This order requires **{required_boosters}** boosters. "
                        f"You are the lead. Use `/invite` in the ticket channel to recruit your team."
                    ),
                    inline=False,
                )
            if ticket_channel:
                winner_embed.add_field(name="Ticket", value=f"Go to {ticket_channel.mention}", inline=False)
            await winner.send(embed=winner_embed)
        except discord.Forbidden:
            logger.warning("[OrderRoll] Cannot DM winner %s - DMs disabled", winner.id)
        except discord.HTTPException as e:
            logger.error("[OrderRoll] Failed to DM winner: %s", e)

        # Notify customer via DM
        try:
            customer = await self.bot.fetch_user(int(self.order["customer_discord_id"]))
            if customer:
                customer_embed = discord.Embed(
                    title="Booster Assigned!",
                    description=f"**{winner.display_name}** has been assigned to your order **{self.order['order_number']}**",
                    color=discord.Color.green()
                )
                customer_embed.add_field(
                    name="Track Your Order",
                    value=f"[View on website]({Config.FRONTEND_URL}/lookup?order={self.order['order_number']})",
                    inline=False,
                )
                if ticket_channel:
                    customer_embed.add_field(name="Ticket", value=f"Go to {ticket_channel.mention}", inline=False)
                await customer.send(embed=customer_embed)
        except discord.Forbidden:
            logger.warning("[OrderRoll] Cannot DM customer %s - DMs disabled", self.order.get("customer_discord_id"))
        except discord.HTTPException as e:
            logger.warning("[OrderRoll] Failed to DM customer: %s", e)

        # Clean up: Delete all roll-related messages after 20 seconds to keep channel clean
        await asyncio.sleep(20)
        deleted_count = 0

        # Delete the main roll form message
        try:
            if self.message:
                await self.message.delete()
                deleted_count += 1
        except (discord.NotFound, discord.Forbidden):
            pass
        except discord.HTTPException as e:
            logger.warning("[OrderRoll] Error deleting main message: %s", e)

        # Delete all "X rolled!" announcement messages
        for msg in self.roll_messages:
            try:
                await msg.delete()
                deleted_count += 1
            except (discord.NotFound, discord.Forbidden):
                pass
            except discord.HTTPException as e:
                logger.warning("[OrderRoll] Error deleting roll message: %s", e)

        logger.info("[OrderRoll] Cleaned up %s messages for order %s", deleted_count, self.order["order_number"])


# Booster commands (without claim)
class BoosterCog(BaseCog):
    def __init__(self, bot):
        self.bot = bot
        self.api = bot.shared_api
        self._active_roll_views: dict[str, OrderRollView] = {}
        self._publish_lock = asyncio.Lock()
        self.posted_orders: set[str] = set()  # Track orders already posted for roll
        self.processed_cancellations: set[str] = set()  # Track processed cancellation cleanups
        # Order number -> Discord id of the solo winner who has not answered yet
        self._pending_winners: dict[str, str] = {}
        self.accepted_orders: set[str] = set()  # Orders whose acceptance was already announced
        self._accepting: set[str] = set()  # Orders whose acceptance is being announced now
        self._cleanup_tasks: set[asyncio.Task] = set()  # Delayed deletions of roll messages
        self.check_orders_task.start()
        self.check_cancellations_task.start()
        self.check_stale_payout_tickets_task.start()

    def cog_unload(self):
        for view in self._active_roll_views.values():
            if view.roll_task:
                view.roll_task.cancel()
            view.stop()
        for task in self._cleanup_tasks:
            task.cancel()
        self.check_stale_payout_tickets_task.cancel()
        self.check_orders_task.cancel()
        self.check_cancellations_task.cancel()

    @tasks.loop(seconds=15)
    async def check_orders_task(self):
        """Background task to check for confirmed orders and post them for roll or start pre-assigned orders."""
        try:
            # Reattach any round, solo or team, if the gateway restarted or the web opened it.
            for current in await self.api.list_orders(status="rolling"):
                number = current["order_number"]
                view = self._active_roll_views.get(number)
                if not view or not view.roll_started:
                    await self.sync_roll(number, current)
            # Get all confirmed orders
            orders = await self.api.list_orders(status="confirmed")
            logger.info("[OrderCheck] Found %s confirmed orders", len(orders))
            await self.follow_pending_winners(orders)

            for order in orders:
                guild = self.bot.get_guild(Config.GUILD_ID)
                if not guild:
                    logger.warning("[OrderCheck] Guild not found! GUILD_ID: %s", Config.GUILD_ID)
                    continue

                # Check if booster is pre-assigned
                if order.get("booster_id"):
                    # A roll winner on a group is recruiting, even after a bot restart.
                    if order.get("required_boosters", 1) > 1:
                        continue
                    # A solo winner has to accept first: follow_pending_winners waits for it.
                    if order.get("pending_acceptance"):
                        continue
                    # Skip if already processed
                    if order["order_number"] in self.posted_orders:
                        continue

                    logger.info("[OrderCheck] Order %s has pre-assigned booster - starting order...", order["order_number"])

                    # Delete payment ticket if exists
                    if order.get("discord_channel_id"):
                        try:
                            payment_channel = guild.get_channel(int(order["discord_channel_id"]))
                            if payment_channel and Config.WFPAYMENT_CATEGORY_ID and payment_channel.category_id == Config.WFPAYMENT_CATEGORY_ID:
                                confirm_embed = discord.Embed(
                                    title="✅ Payment Confirmed!",
                                    description=f"Payment for order **{order['order_number']}** has been confirmed!\n\nYour booster has been notified and will start shortly.",
                                    color=discord.Color.green()
                                )
                                await payment_channel.send(embed=confirm_embed)
                                await asyncio.sleep(30)
                                await payment_channel.delete(reason=f"Payment confirmed for {order['order_number']}")
                                await self.api.update_order(order["order_number"], {"discord_channel_id": None})
                        except (discord.NotFound, discord.Forbidden) as e:
                            logger.warning("[OrderCheck] Cannot delete payment ticket for pre-assigned order: %s", e)
                        except discord.HTTPException as e:
                            logger.error("[OrderCheck] Discord error deleting payment ticket: %s", e)
                        except Exception as e:
                            logger.error("[OrderCheck] Error deleting payment ticket: %s", e)

                    # Get booster member
                    booster = None
                    if order.get("booster_discord_id"):
                        try:
                            booster = guild.get_member(int(order["booster_discord_id"]))
                            if not booster:
                                booster = await guild.fetch_member(int(order["booster_discord_id"]))
                        except discord.HTTPException:
                            pass

                    if booster:
                        # Create ticket for pre-assigned booster
                        ticket_channel = await self.create_order_ticket(
                            guild, order, booster, int(order["customer_discord_id"])
                        )

                        # Update order to in_progress and set ticket channel
                        update_data = {"status": "in_progress"}
                        if ticket_channel:
                            update_data["discord_channel_id"] = str(ticket_channel.id)
                        await self.api.update_order(order["order_number"], update_data)

                        # Notify booster via DM
                        try:
                            gold_paid = order.get("gold_paid", order.get("total_gold", 0))
                            booster_earnings = int(gold_paid * 0.65)

                            booster_embed = discord.Embed(
                                title="🎯 Order Ready to Start!",
                                description=f"Order **{order['order_number']}** payment is confirmed and ready!",
                                color=discord.Color.green()
                            )
                            booster_embed.add_field(name="Service", value=order["service_name"], inline=True)
                            booster_embed.add_field(name="Your Earnings", value=f"{booster_earnings:,}g", inline=True)
                            booster_embed.add_field(name="Character", value=f"{order['character_name']}-{order['character_realm']}", inline=False)
                            booster_embed.add_field(
                                name="Dashboard",
                                value=f"[View on website]({Config.FRONTEND_URL}/booster/assigned)",
                                inline=False,
                            )
                            if ticket_channel:
                                booster_embed.add_field(name="Ticket", value=f"Go to {ticket_channel.mention}", inline=False)
                            await booster.send(embed=booster_embed)
                        except discord.Forbidden:
                            logger.warning("[OrderCheck] Cannot DM booster for %s - DMs disabled", order["order_number"])
                        except discord.HTTPException as e:
                            logger.error("[OrderCheck] Failed to DM booster for %s: %s", order["order_number"], e)

                        # Notify customer
                        try:
                            customer = await self.bot.fetch_user(int(order["customer_discord_id"]))
                            if customer:
                                customer_embed = discord.Embed(
                                    title="🚀 Your Boost is Starting!",
                                    description=f"Your order **{order['order_number']}** is now in progress!",
                                    color=discord.Color.green()
                                )
                                customer_embed.add_field(name="Service", value=order["service_name"], inline=True)
                                customer_embed.add_field(name="Booster", value=booster.display_name, inline=True)
                                customer_embed.add_field(
                                    name="Track Your Order",
                                    value=f"[View on website]({Config.FRONTEND_URL}/lookup?order={order['order_number']})",
                                    inline=False,
                                )
                                if ticket_channel:
                                    customer_embed.add_field(name="Ticket", value=f"Check {ticket_channel.mention} to communicate with your booster.", inline=False)
                                og_url = f"{Config.OG_BASE_URL}/og/order-lookup"
                                await customer.send(content=og_url, embed=customer_embed)
                        except discord.Forbidden:
                            logger.warning("[OrderCheck] Cannot DM customer for %s - DMs disabled", order["order_number"])
                        except discord.HTTPException as e:
                            logger.warning("[OrderCheck] Failed to DM customer for %s: %s", order["order_number"], e)

                        logger.info("[OrderCheck] Started pre-assigned order %s with booster %s", order["order_number"], booster.display_name)
                    else:
                        logger.warning("[OrderCheck] Could not find booster for pre-assigned order %s", order["order_number"])

                    self.posted_orders.add(order["order_number"])
                    continue

                # No booster assigned - post for roll
                if order["order_number"] in self.posted_orders:
                    logger.debug("[OrderCheck] Skipping %s - already posted", order["order_number"])
                    continue

                logger.info("[OrderCheck] Posting order %s for roll...", order["order_number"])
                logger.debug("[OrderCheck] Guild found: %s, Channel ID: %s", guild.name, Config.ORDER_CHANNEL_ID)

                # Delete payment ticket if exists (payment is now confirmed)
                if order.get("discord_channel_id"):
                    try:
                        payment_channel = guild.get_channel(int(order["discord_channel_id"]))
                        if payment_channel:
                            # Check if it's a payment ticket (in WFPayment category)
                            if Config.WFPAYMENT_CATEGORY_ID and payment_channel.category_id == Config.WFPAYMENT_CATEGORY_ID:
                                # Send confirmation message before deleting
                                confirm_embed = discord.Embed(
                                    title="✅ Payment Confirmed!",
                                    description=f"Payment for order **{order['order_number']}** has been confirmed!\n\nYour order is now being posted for boosters. A new ticket will be created when a booster is assigned.",
                                    color=discord.Color.green()
                                )
                                await payment_channel.send(embed=confirm_embed)
                                await asyncio.sleep(30)
                                await payment_channel.delete(reason=f"Payment confirmed for {order['order_number']}")
                                logger.info("[OrderCheck] Deleted payment ticket for %s", order["order_number"])

                                # Clear the channel ID so the new ticket can be set
                                await self.api.update_order(order["order_number"], {"discord_channel_id": None})
                    except (discord.NotFound, discord.Forbidden) as e:
                        logger.warning("[OrderCheck] Cannot delete payment ticket for roll: %s", e)
                    except discord.HTTPException as e:
                        logger.error("[OrderCheck] Discord error deleting payment ticket for roll: %s", e)
                    except Exception as e:
                        logger.error("[OrderCheck] Error deleting payment ticket: %s", e)

                async with self._publish_lock:
                    if await self.post_order_for_roll(guild, order):
                        self.posted_orders.add(order["order_number"])
                logger.info("[OrderCheck] Successfully posted order %s for roll", order["order_number"])
        except discord.HTTPException as e:
            logger.error("[OrderCheck] Discord error: %s", e, exc_info=True)
        except Exception as e:
            logger.error("[OrderCheck] Error: %s", e, exc_info=True)

    @check_orders_task.before_loop
    async def before_check_orders(self):
        await self.bot.wait_until_ready()

    @tasks.loop(seconds=20)
    async def check_cancellations_task(self):
        """Background task to check for cancelled orders and clean up tickets."""
        try:
            # Get all cancelled orders
            orders = await self.api.list_orders(status="cancelled")
            logger.info("[CancellationCheck] Found %s cancelled orders", len(orders))

            for order in orders:
                order_number = order["order_number"]
                order_id = order.get("id")

                # Skip if DM was already sent (persisted in database)
                if order.get("cancellation_dm_sent"):
                    continue

                # Skip if already processed in this session (local cache)
                if order_number in self.processed_cancellations:
                    continue

                logger.info("[CancellationCheck] Processing cancellation for %s", order_number)

                guild = self.bot.get_guild(Config.GUILD_ID)
                if not guild:
                    continue

                # Mark as processed immediately to prevent double processing in this session
                self.processed_cancellations.add(order_number)

                # Process ticket channel cleanup if exists
                if order.get("discord_channel_id"):
                    try:
                        ticket_channel = guild.get_channel(int(order["discord_channel_id"]))
                        if ticket_channel:
                            # Get cancellation reason from notes
                            reason = None
                            if order.get("notes") and order["notes"].startswith("Cancelled:"):
                                reason = order["notes"].replace("Cancelled:", "").strip()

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
                            await asyncio.sleep(60)
                            try:
                                await ticket_channel.delete(reason=f"Order {order_number} cancelled")
                                logger.info("[CancellationCheck] Deleted ticket channel for %s", order_number)
                            except (discord.NotFound, discord.Forbidden):
                                pass
                    except discord.HTTPException as e:
                        logger.error("[CancellationCheck] Discord error processing channel for %s: %s", order_number, e)
                    except Exception as e:
                        logger.error("[CancellationCheck] Error processing channel for %s: %s", order_number, e)

                # Notify customer via DM
                try:
                    customer = await self.bot.fetch_user(int(order["customer_discord_id"]))
                    if customer:
                        reason = None
                        if order.get("notes") and order["notes"].startswith("Cancelled:"):
                            reason = order["notes"].replace("Cancelled:", "").strip()

                        customer_embed = discord.Embed(
                            title="Order Cancelled",
                            description=f"Your order **{order_number}** has been cancelled.",
                            color=discord.Color.red()
                        )
                        customer_embed.add_field(name="Service", value=order["service_name"], inline=True)
                        if reason:
                            customer_embed.add_field(name="Reason", value=reason, inline=False)
                        customer_embed.add_field(
                            name="Browse Services",
                            value=f"[Order again]({Config.FRONTEND_URL}/services)",
                            inline=False,
                        )
                        customer_embed.set_footer(text="If you have any questions, please contact support.")
                        await customer.send(embed=customer_embed)
                        logger.info("[CancellationCheck] Notified customer for %s", order_number)
                except discord.Forbidden:
                    logger.warning("[CancellationCheck] Cannot DM customer for %s - DMs disabled", order_number)
                except discord.HTTPException as e:
                    logger.error("[CancellationCheck] Error notifying customer for %s: %s", order_number, e)

                # Notify booster via DM (if one was assigned)
                if order.get("booster_discord_id"):
                    try:
                        booster = await self.bot.fetch_user(int(order["booster_discord_id"]))
                        if booster:
                            reason = None
                            if order.get("notes") and order["notes"].startswith("Cancelled:"):
                                reason = order["notes"].replace("Cancelled:", "").strip()

                            booster_embed = discord.Embed(
                                title="Order Cancelled",
                                description=f"Order **{order_number}** that you were assigned to has been cancelled.",
                                color=discord.Color.red()
                            )
                            booster_embed.add_field(name="Service", value=order["service_name"], inline=True)
                            if reason:
                                booster_embed.add_field(name="Reason", value=reason, inline=False)
                            await booster.send(embed=booster_embed)
                            logger.info("[CancellationCheck] Notified booster for %s", order_number)
                    except discord.Forbidden:
                        logger.warning("[CancellationCheck] Cannot DM booster for %s - DMs disabled", order_number)
                    except discord.HTTPException as e:
                        logger.error("[CancellationCheck] Error notifying booster for %s: %s", order_number, e)

                # Mark in database that cancellation DM has been sent (persists across restarts)
                if order_id:
                    await self.api.mark_cancellation_dm_sent(order_id)
                    logger.info("[CancellationCheck] Marked cancellation DM as sent for %s", order_number)

        except discord.HTTPException as e:
            logger.error("[CancellationCheck] Discord error: %s", e, exc_info=True)
        except Exception as e:
            logger.error("[CancellationCheck] Error: %s", e, exc_info=True)

    @check_cancellations_task.before_loop
    async def before_check_cancellations(self):
        await self.bot.wait_until_ready()

    @tasks.loop(seconds=60)
    async def check_stale_payout_tickets_task(self):
        """Check for completed order tickets where all payouts are confirmed and auto-delete them."""
        try:
            orders = await self.api.list_orders(status="completed")
            guild = self.bot.get_guild(Config.GUILD_ID)
            if not guild:
                logger.warning("[PayoutCleanup] Guild not found")
                return

            checked = 0
            for order in orders:
                channel_id = order.get("discord_channel_id")
                if not channel_id:
                    continue

                channel = guild.get_channel(int(channel_id))
                if not channel:
                    # Channel already deleted — clear the ID
                    await self.api.update_order(order["order_number"], {"discord_channel_id": None})
                    continue

                checked += 1
                # Check if all payouts for this order are confirmed
                all_paid = await self.api.check_all_paid(order["order_number"])
                logger.info("[PayoutCleanup] %s: all_paid=%s, channel=%s", order["order_number"], all_paid, channel_id)
                if all_paid:
                    try:
                        close_embed = discord.Embed(
                            title="\U0001f512 All Payouts Confirmed",
                            description=f"All payouts for **{order['order_number']}** are confirmed. This ticket will be deleted in 30 seconds.",
                            color=discord.Color.blue(),
                        )
                        await channel.send(embed=close_embed)
                        await asyncio.sleep(30)
                        await channel.delete(reason=f"All payouts confirmed for {order['order_number']}")
                        # Clear channel ID on the order
                        await self.api.update_order(order["order_number"], {"discord_channel_id": None})
                        logger.info("[PayoutCleanup] Auto-deleted ticket for %s — all payouts confirmed", order["order_number"])
                    except (discord.NotFound, discord.Forbidden) as e:
                        logger.warning("[PayoutCleanup] Cannot delete ticket for %s: %s", order["order_number"], e)
                    except discord.HTTPException as e:
                        logger.warning("[PayoutCleanup] Discord error deleting ticket for %s: %s", order["order_number"], e)
                    except Exception as e:
                        logger.warning("[PayoutCleanup] Failed to delete ticket for %s: %s", order["order_number"], e)
        except Exception as e:
            logger.error("[PayoutCleanup] Error: %s", e, exc_info=True)

    @check_stale_payout_tickets_task.before_loop
    async def before_check_stale_payout_tickets(self):
        await self.bot.wait_until_ready()

    booster_group = app_commands.Group(
        name="booster",
        description="Booster commands",
        default_permissions=discord.Permissions(manage_messages=True),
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

        customer = guild.get_member(customer_id)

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

        if customer:
            overwrites[customer] = discord.PermissionOverwrite(
                read_messages=True,
                send_messages=True,
                attach_files=True
            )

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
            await self.introduce_order_ticket(guild, channel, order, booster, customer_id)
            return channel
        except discord.Forbidden:
            return None

    async def introduce_order_ticket(
        self,
        guild: discord.Guild,
        channel: discord.TextChannel,
        order: dict,
        booster: discord.Member,
        customer_id: int
    ) -> None:
        """Write what the order is in its ticket, and call the booster and the customer into it."""
        customer = guild.get_member(customer_id)
        customer_mention = customer.mention if customer else f"Customer (ID: {customer_id})"
        required = order.get("required_boosters", 1)
        is_multi = required > 1

        embed = discord.Embed(
            title=f"Order {order['order_number']}",
            description=(
                f"Booster {booster.mention} has been assigned as **Lead** for this order."
                if is_multi
                else f"Booster {booster.mention} has been assigned to this order."
            ),
            color=discord.Color.green()
        )
        embed.add_field(name="Customer", value=customer_mention, inline=True)
        embed.add_field(name="Booster", value=booster.mention, inline=True)
        embed.add_field(name="Service", value=order["service_name"], inline=True)
        embed.add_field(name="Character", value=f"{order['character_name']}-{order['character_realm']}", inline=True)
        embed.add_field(name="Region", value=order["region"].upper(), inline=True)
        embed.add_field(name="Total", value=f"{order['total_gold']:,}g", inline=True)

        if is_multi:
            embed.add_field(
                name="Group Size",
                value=f"**1/{required}** boosters in party",
                inline=False,
            )
            embed.add_field(
                name="Next Steps",
                value=(
                    f"Use `/invite @booster1 @booster2` to invite {required - 1} more booster(s).\n"
                    "Use `/invite` (no mentions) to see available boosters.\n"
                    "Use `/start` when the group is ready."
                ),
                inline=False,
            )

        await channel.send(embed=embed)
        await channel.send(f"{booster.mention} {customer_mention} - Your order ticket is ready!")

        # Post group composition embed for multi-booster orders
        if is_multi:
            recruitment_cog = self.bot.get_cog("RecruitmentCog")
            if recruitment_cog:
                await recruitment_cog.update_group_embed(order["order_number"], channel)

    async def find_roll_message(self, order_number: str) -> discord.Message | None:
        """The message of an order's roll: the live view's, else the last one in the channel."""
        view = self._active_roll_views.get(order_number)
        if view and view.message:
            return view.message
        guild = self.bot.get_guild(Config.GUILD_ID)
        channel = guild.get_channel(Config.ORDER_CHANNEL_ID) if guild and Config.ORDER_CHANNEL_ID else None
        if not channel:
            return None
        async for previous in channel.history(limit=50):
            if (
                previous.author == self.bot.user
                and previous.embeds
                and (previous.embeds[0].title or "").endswith(f": {order_number}")
            ):
                return previous
        return None

    def _delete_later(self, messages: list) -> None:
        """Delete roll messages after 20 seconds without keeping the caller waiting."""
        async def cleanup():
            await asyncio.sleep(20)
            for message in messages:
                try:
                    await message.delete()
                except (discord.NotFound, discord.Forbidden):
                    pass
                except discord.HTTPException as e:
                    logger.warning("[OrderRoll] Error deleting roll message: %s", e)

        task = asyncio.create_task(cleanup())
        self._cleanup_tasks.add(task)
        task.add_done_callback(self._cleanup_tasks.discard)

    async def _finish_roll_message(self, order_number: str, embed: discord.Embed) -> None:
        """Show on the roll message how the order went on, and delete it later."""
        try:
            message = await self.find_roll_message(order_number)
            if message:
                await message.edit(embed=embed, view=None)
                self._delete_later([message])
        except discord.HTTPException as e:
            logger.warning("[OrderRoll] Could not update the roll message of %s: %s", order_number, e)

    async def send_pending_acceptance_dm(self, member: discord.Member, order: dict) -> bool:
        """DM the winner of a solo roll that the order waits for their acceptance."""
        try:
            await member.send(embed=build_pending_dm_embed(order))
            return True
        except discord.Forbidden:
            logger.warning("[OrderRoll] Cannot DM winner %s - DMs disabled", member.id)
        except discord.HTTPException as e:
            logger.error("[OrderRoll] Failed to DM winner: %s", e)
        return False

    async def follow_pending_winners(self, confirmed: list[dict]) -> None:
        """Open the ticket of a winner who accepted when the notice did not reach the bot.

        Only for orders this process saw waiting. Any other order in progress
        without a ticket is older, or was started by hand.
        """
        waiting = {o["order_number"]: o.get("booster_discord_id") for o in confirmed if o.get("pending_acceptance")}
        for number, winner_id in list(self._pending_winners.items()):
            if number in waiting:
                continue
            order = await self.api.get_order(number)
            if not order or order.get("pending_acceptance"):
                continue
            try:
                if order["status"] == "in_progress" and order.get("booster_discord_id") == winner_id:
                    if await self.announce_assignment_accepted(number, winner_id) is False:
                        continue
                elif order["status"] not in ("confirmed", "rolling") or order.get("booster_id"):
                    # Cancelled, or given to another booster. Without a booster it is back in
                    # the queue, and a new round has its own message.
                    await self._finish_roll_message(number, build_roll_closed_embed(number))
            except Exception as e:
                logger.error("[Assignment] Could not follow the winner of %s: %s", number, e)
                continue
            self._pending_winners.pop(number, None)
        self._pending_winners.update(waiting)

    async def open_accepted_order(
        self, guild: discord.Guild, order: dict, booster: discord.Member
    ) -> discord.TextChannel | None:
        """Open the ticket of an accepted order and tell the booster. The backend tells the customer."""
        order_number = order["order_number"]
        ticket_channel = discord.utils.get(guild.text_channels, name=f"order-{order_number.lower()}")
        if ticket_channel and order.get("discord_channel_id") == str(ticket_channel.id):
            return ticket_channel  # Opened and announced before the bot restarted
        customer_id = int(order["customer_discord_id"])
        if ticket_channel:
            # A ticket the order does not know about is what a failed attempt left,
            # maybe before anybody was called into it: use it.
            await self.introduce_order_ticket(guild, ticket_channel, order, booster, customer_id)
        else:
            ticket_channel = await self.create_order_ticket(guild, order, booster, customer_id)
        if ticket_channel:
            await self.api.update_order(order_number, {"discord_channel_id": str(ticket_channel.id)})

        try:
            booster_embed = discord.Embed(
                title="🎯 Order Ready to Start!",
                description=f"You accepted order **{order_number}**. It is now in progress.",
                color=discord.Color.green()
            )
            booster_embed.add_field(name="Service", value=order["service_name"], inline=True)
            booster_embed.add_field(name="Your Earnings", value=f"{order['booster_earnings']:,}g", inline=True)
            booster_embed.add_field(name="Character", value=f"{order['character_name']}-{order['character_realm']}", inline=False)
            booster_embed.add_field(
                name="Dashboard",
                value=f"[View on website]({Config.FRONTEND_URL}/booster/assigned)",
                inline=False,
            )
            if ticket_channel:
                booster_embed.add_field(name="Ticket", value=f"Go to {ticket_channel.mention}", inline=False)
            await booster.send(embed=booster_embed)
        except discord.Forbidden:
            logger.warning("[Assignment] Cannot DM booster for %s - DMs disabled", order_number)
        except discord.HTTPException as e:
            logger.error("[Assignment] Failed to DM booster for %s: %s", order_number, e)

        return ticket_channel

    async def announce_assignment_accepted(self, order_number: str, booster_discord_id: str | None) -> bool:
        """The winner accepted: open the ticket, once, and close the roll announcement.

        False while the ticket is not open: the Discord server or the order is
        missing, or another call is opening it and may still fail.
        """
        if order_number in self.accepted_orders:
            return True
        guild = self.bot.get_guild(Config.GUILD_ID)
        if not guild or order_number in self._accepting:
            return False

        self._accepting.add(order_number)
        try:
            order = await self.api.get_order(order_number)
            if not order:
                return False

            discord_id = booster_discord_id or order.get("booster_discord_id")
            if order["status"] != "in_progress" or order.get("booster_discord_id") != discord_id:
                # A late notice: the order was cancelled, or it has another booster.
                return True

            ticket_channel = None
            try:
                booster = guild.get_member(int(discord_id)) or await guild.fetch_member(int(discord_id))
            except discord.NotFound:
                # They rolled on the web, or left. There is nobody to open a ticket for.
                logger.warning("[Assignment] Booster %s of %s is not in the server", discord_id, order_number)
                booster = None
            if booster:
                ticket_channel = await self.open_accepted_order(guild, order, booster)
            self.accepted_orders.add(order_number)
        finally:
            self._accepting.discard(order_number)

        await self._finish_roll_message(order_number, build_order_assigned_embed(
            order_number,
            booster.display_name if booster else "The winner",
            ticket_channel.mention if ticket_channel else None,
        ))
        return True

    async def on_assignment_update(self, order_number: str, action: str, booster_discord_id: str | None) -> bool:
        """React to what a solo winner answered. False asks the backend to repeat the notice."""
        if action == "accepted":
            return await self.announce_assignment_accepted(order_number, booster_discord_id)
        return True

    async def sync_roll(self, number, order=None):
        guild = self.bot.get_guild(Config.GUILD_ID)
        if not guild:
            return
        async with self._publish_lock:
            view = self._active_roll_views.get(number)
            if not view:
                order = order or await self.api.get_order(number)
                if not order or order["status"] != "rolling":
                    return
                if not await self.post_order_for_roll(guild, order):
                    return
                view = self._active_roll_views[number]
            latest = await self.api.get_order_rolls(number)
            if not latest or latest.get("status") != "rolling":
                return
            view.rolls = latest["rolls"]
            view.order["roll_ends_at"] = latest["roll_ends_at"]
            if view.rolls:
                view.arm_timer(guild)
                await view.update_embed()
            elif latest["roll_ends_at"]:
                end = datetime.fromisoformat(latest["roll_ends_at"]).replace(tzinfo=timezone.utc)
                if end <= datetime.now(timezone.utc):
                    view.arm_timer(guild)
                    self.posted_orders.discard(number)

    async def post_order_for_roll(self, guild: discord.Guild, order: dict):
        """Post an order in the orders channel for boosters to roll."""
        if not Config.ORDER_CHANNEL_ID:
            return None

        channel = guild.get_channel(Config.ORDER_CHANNEL_ID)
        if not channel:
            return None

        # Web-originated rolls are already open in the API.
        roll_result = order if order.get("status") == "rolling" else await self.api.start_roll(
            order["order_number"], duration_minutes=60
        )
        if not roll_result:
            logger.warning("[OrderRoll] Failed to start roll for %s", order["order_number"])
            return None

        booster_earnings = roll_result["booster_earnings"]
        order["booster_earnings"] = booster_earnings
        order["roll_ends_at"] = roll_result.get("roll_ends_at")

        embed = discord.Embed(
            title=f"Order Available: {order['order_number']}",
            description="A new order is ready for boosters! Click the button to roll.",
            color=discord.Color.gold()
        )
        embed.add_field(name="Service", value=order["service_name"], inline=True)
        embed.add_field(name="Region", value=order["region"].upper(), inline=True)
        embed.add_field(name="Your Earnings", value=f"{booster_earnings:,}g", inline=True)
        embed.add_field(name="Character", value=f"{order['character_name']}-{order['character_realm']}", inline=True)
        embed.set_footer(text="Click the button below to roll for this order!")

        if order.get("required_boosters", 1) > 1:
            embed.description = (
                f"Highest roll leads a team of **{order['required_boosters']}**. "
                "The leader chooses the rest of the group in My Orders or with /invite."
            )

        # Ping booster role
        booster_ping = ""
        if Config.BOOSTER_ROLE_ID:
            booster_ping = f"<@&{Config.BOOSTER_ROLE_ID}>"

        view = OrderRollView(self.bot, order, self)
        message = None
        if order.get("status") == "rolling":
            async for previous in channel.history(limit=50):
                if previous.author == self.bot.user and previous.embeds and previous.embeds[0].title == embed.title:
                    message = await previous.edit(embed=embed, view=view)
                    break
        if not message:
            message = await channel.send(booster_ping, embed=embed, view=view)
        view.message = message

        # Track active view so it survives within this bot session
        self._active_roll_views[order['order_number']] = view

        return message

    @booster_group.command(name="available", description="Toggle your availability status")
    @is_booster_or_admin()
    @app_commands.checks.cooldown(2, 15.0)
    async def toggle_available(self, interaction: discord.Interaction):
        """Toggle booster availability for orders."""
        await interaction.response.defer(ephemeral=True)

        result = await self.api.toggle_booster_availability(str(interaction.user.id))

        # Record manual override so auto-presence doesn't immediately undo this
        presence_cog = self.bot.get_cog("PresenceCog")
        if presence_cog:
            presence_cog.record_manual_toggle(str(interaction.user.id))

        if not result:
            await interaction.followup.send(
                "❌ Could not toggle availability. Make sure you have the booster role in the system.",
                ephemeral=True
            )
            return

        is_available = result["is_available"]

        if is_available:
            embed = discord.Embed(
                title="🟢 You are now AVAILABLE",
                description=(
                    "**Your status:** Available for orders\n\n"
                    "✓ You will appear in the admin's assign booster list\n"
                    "✓ You will receive order recommendations\n"
                    "✓ You can roll for orders in the orders channel"
                ),
                color=discord.Color.green()
            )
            embed.add_field(
                name="💡 What's Next?",
                value="Watch the orders channel and click **Roll** to claim orders!",
                inline=False
            )
        else:
            embed = discord.Embed(
                title="🔴 You are now UNAVAILABLE",
                description=(
                    "**Your status:** Unavailable for orders\n\n"
                    "✗ You will NOT appear in the admin's assign booster list\n"
                    "✗ You will NOT receive order recommendations\n"
                    "✗ You can still roll for orders manually"
                ),
                color=discord.Color.red()
            )
            embed.add_field(
                name="💡 To Go Available Again",
                value="Use `/booster available` again to toggle back on.",
                inline=False
            )

        embed.set_footer(text=f"Status changed for {interaction.user.display_name}")

        await interaction.followup.send(embed=embed, ephemeral=True)

    @booster_group.command(name="my-orders", description="View your assigned orders")
    @app_commands.checks.cooldown(2, 15.0)
    @is_booster_or_admin()
    async def my_assigned_orders(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        orders = await self.api.get_booster_orders(str(interaction.user.id))
        my_orders = [o for o in orders if o["status"] in ("confirmed", "in_progress", "completed")]

        if not my_orders:
            await interaction.followup.send("You have no assigned orders.", ephemeral=True)
            return

        embed = discord.Embed(
            title="Your Assigned Orders",
            color=discord.Color.blue()
        )

        status_emoji = {
            "confirmed": "🛠️",
            "in_progress": "🔄",
            "completed": "✨"
        }

        for order in my_orders[:10]:
            emoji = status_emoji.get(order["status"], "❓")
            embed.add_field(
                name=f"{emoji} {order['order_number']}",
                value=(
                    f"**{order['service_name']}**\n"
                    f"{order['character_name']}-{order['character_realm']}\n"
                    f"Your share: {order['booster_earnings']:,}g\n"
                    f"Status: {order['status'].replace('_', ' ').title()}"
                ),
                inline=True
            )

        await interaction.followup.send(embed=embed, ephemeral=True)

    @booster_group.command(name="track", description="Update the tracking step for your order")
    @app_commands.checks.cooldown(2, 15.0)
    @is_booster_or_admin()
    @app_commands.describe(
        order_number="Order number",
        step="Current boost step"
    )
    @app_commands.choices(step=[
        app_commands.Choice(name="⏳ Waiting to Start", value="waiting"),
        app_commands.Choice(name="⚙️ Preparing", value="preparing"),
        app_commands.Choice(name="🎮 In Progress", value="in_progress"),
        app_commands.Choice(name="🏁 Final Stage", value="final_stage"),
        app_commands.Choice(name="✨ Wrapping Up", value="wrapping_up"),
    ])
    async def update_track(
        self,
        interaction: discord.Interaction,
        order_number: str,
        step: app_commands.Choice[str]
    ):
        """Update the tracking step for an order."""
        await interaction.response.defer(ephemeral=True)

        order_number = validate_order_number(order_number)
        if not order_number:
            await interaction.followup.send("Invalid order number format. Expected e.g. WOW-0001.", ephemeral=True)
            return

        order = await self.api.get_order(order_number)
        if not order:
            await interaction.followup.send("Order not found.", ephemeral=True)
            return

        # Verify booster is assigned to this order
        if order.get("booster_discord_id") != str(interaction.user.id):
            # Allow admins to update any order
            member = interaction.guild.get_member(interaction.user.id)
            is_admin = member.guild_permissions.administrator or (Config.ADMIN_ROLE_ID and any(role.id == Config.ADMIN_ROLE_ID for role in member.roles))
            if not is_admin:
                await interaction.followup.send("You are not assigned to this order.", ephemeral=True)
                return

        if order["status"] != "in_progress":
            await interaction.followup.send("This order is not in progress.", ephemeral=True)
            return

        # Update tracking via API
        try:
            async with self.bot.api_client.session.patch(
                f"/bot/orders/{order_number}/tracking",
                json={"step": step.value},
            ) as resp:
                if resp.status != 200:
                    error_text = await resp.text()
                    logger.error("Tracking update failed: %s", error_text)
                    await interaction.followup.send("Failed to update tracking.", ephemeral=True)
                    return
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("Tracking API connection error: %s", e)
            await interaction.followup.send("Failed to update tracking.", ephemeral=True)
            return
        except Exception as e:
            logger.error("Error updating tracking: %s", e)
            await interaction.followup.send("Failed to update tracking.", ephemeral=True)
            return

        # Get step info for display
        step_names = {
            "waiting": "⏳ Waiting to Start",
            "preparing": "⚙️ Preparing",
            "in_progress": "🎮 In Progress",
            "final_stage": "🏁 Final Stage",
            "wrapping_up": "✨ Wrapping Up",
            "completed": "🏆 Completed"
        }

        step_display = step_names.get(step.value, step.value)

        # Send update to ticket channel
        if order.get("discord_channel_id"):
            try:
                ticket_channel = interaction.guild.get_channel(int(order["discord_channel_id"]))
                if ticket_channel:
                    track_embed = discord.Embed(
                        title="📍 Tracking Update",
                        description=f"Order status has been updated!",
                        color=discord.Color.blue()
                    )
                    track_embed.add_field(name="Order", value=order_number, inline=True)
                    track_embed.add_field(name="Current Step", value=step_display, inline=True)
                    track_embed.set_footer(text=f"Updated by {interaction.user.display_name}")
                    await ticket_channel.send(embed=track_embed)
            except discord.HTTPException as e:
                logger.error("Discord error sending tracking to ticket channel: %s", e)
            except Exception as e:
                logger.error("Error sending to ticket channel: %s", e)

        await interaction.followup.send(
            f"✅ Tracking updated for order **{order_number}**\n"
            f"Current step: **{step_display}**",
            ephemeral=True
        )

    @booster_group.command(name="progress", description="Post a progress update for your current order")
    @app_commands.checks.cooldown(2, 15.0)
    @is_booster_or_admin()
    @app_commands.describe(
        order_number="Order number",
        message="Progress update message",
        percent="Progress percentage (0-100)"
    )
    async def post_progress(
        self,
        interaction: discord.Interaction,
        order_number: str,
        message: str,
        percent: int = None
    ):
        """Post a progress update for an order."""
        await interaction.response.defer(ephemeral=True)

        order_number = validate_order_number(order_number)
        if not order_number:
            await interaction.followup.send("Invalid order number format. Expected e.g. WOW-0001.", ephemeral=True)
            return

        order = await self.api.get_order(order_number)
        if not order:
            await interaction.followup.send("Order not found.", ephemeral=True)
            return

        # Verify booster is assigned to this order
        if order.get("booster_discord_id") != str(interaction.user.id):
            await interaction.followup.send("You are not assigned to this order.", ephemeral=True)
            return

        if order["status"] != "in_progress":
            await interaction.followup.send("This order is not in progress.", ephemeral=True)
            return

        # Validate percent
        if percent is not None and (percent < 0 or percent > 100):
            await interaction.followup.send("Progress percentage must be between 0 and 100.", ephemeral=True)
            return

        # Post progress via API
        try:
            async with self.bot.api_client.session.post(
                f"/bot/orders/{order_number}/progress",
                json={
                    "booster_discord_id": str(interaction.user.id),
                    "message": message,
                    "progress_percent": percent
                },
            ) as resp:
                if resp.status != 200:
                    await interaction.followup.send("Failed to post progress update.", ephemeral=True)
                    return
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("Progress API connection error: %s", e)
            await interaction.followup.send("Failed to post progress update.", ephemeral=True)
            return
        except Exception as e:
            logger.error("Error posting progress: %s", e)
            await interaction.followup.send("Failed to post progress update.", ephemeral=True)
            return

        # Send progress update to ticket channel
        if order.get("discord_channel_id"):
            try:
                ticket_channel = interaction.guild.get_channel(int(order["discord_channel_id"]))
                if ticket_channel:
                    progress_embed = discord.Embed(
                        title="📊 Progress Update",
                        description=message,
                        color=discord.Color.blue()
                    )
                    progress_embed.add_field(name="Order", value=order_number, inline=True)
                    if percent is not None:
                        progress_bar = "█" * (percent // 10) + "░" * (10 - percent // 10)
                        progress_embed.add_field(name="Progress", value=f"{progress_bar} {percent}%", inline=True)
                    progress_embed.set_footer(text=f"Posted by {interaction.user.display_name}")
                    await ticket_channel.send(embed=progress_embed)
            except discord.HTTPException as e:
                logger.error("Discord error sending progress to ticket channel: %s", e)
            except Exception as e:
                logger.error("Error sending to ticket channel: %s", e)

        # Notify customer via DM
        try:
            customer = await self.bot.fetch_user(int(order["customer_discord_id"]))
            if customer:
                dm_embed = discord.Embed(
                    title="📊 Order Progress Update",
                    description=f"Your order **{order_number}** has a new update!",
                    color=discord.Color.blue()
                )
                dm_embed.add_field(name="Update", value=message, inline=False)
                if percent is not None:
                    progress_bar = "█" * (percent // 10) + "░" * (10 - percent // 10)
                    dm_embed.add_field(name="Progress", value=f"{progress_bar} {percent}%", inline=True)
                dm_embed.set_footer(text=f"From booster: {interaction.user.display_name}")
                await customer.send(embed=dm_embed)
        except discord.Forbidden:
            logger.warning("[Progress] Cannot DM customer for %s - DMs disabled", order_number)
        except discord.HTTPException as e:
            logger.warning("[Progress] Failed to DM customer for %s: %s", order_number, e)

        await interaction.followup.send(f"Progress update posted for order {order_number}!", ephemeral=True)

    @booster_group.command(name="earnings", description="View your earnings statistics")
    @app_commands.checks.cooldown(2, 15.0)
    @is_booster_or_admin()
    async def view_earnings(self, interaction: discord.Interaction):
        """View booster earnings and statistics."""
        await interaction.response.defer(ephemeral=True)

        # Check if user is a booster
        if Config.BOOSTER_ROLE_ID:
            member = interaction.guild.get_member(interaction.user.id)
            if not any(role.id == Config.BOOSTER_ROLE_ID for role in member.roles):
                await interaction.followup.send("You are not a booster.", ephemeral=True)
                return

        info = await self.api.get_booster_info(str(interaction.user.id))
        if not info:
            await interaction.followup.send("Earnings are currently unavailable.", ephemeral=True)
            return
        embed = discord.Embed(
            title="Your Booster Statistics",
            description=f"Earnings overview for {interaction.user.display_name}",
            color=discord.Color.gold(),
        )
        embed.add_field(name="Total Orders Completed", value=str(info["completed_orders"]))
        embed.add_field(name="Orders In Progress", value=str(info["in_progress_orders"]))
        embed.add_field(name="Confirmed", value=f"{info['confirmed_earnings']:,}g")
        embed.add_field(name="Pending", value=f"{info['pending_earnings']:,}g")
        if info["recent_entries"]:
            recent = "\n".join(
                f"{e['order_number']} · {e['service_name'][:25]} · {e['gold_amount']:,}g ({e['status']})"
                for e in info["recent_entries"]
            )
            embed.add_field(name="Recent Completions", value=recent, inline=False)
        embed.set_footer(text="Your share of completed orders")

        await interaction.followup.send(embed=embed, ephemeral=True)


async def setup(bot):
    await bot.add_cog(TicketsCog(bot))
    await bot.add_cog(BoosterCog(bot))
