import asyncio
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
import random
import re

import discord
from discord.ext import commands, tasks
from discord import app_commands
from cogs.base import BaseCog
from cogs.orders import add_custom_request
from config import Config
from roll_embed import (
    ROLE_LABELS, build_order_assigned_embed, build_released_embed, build_roll_closed_embed, build_roll_embed,
    countdown, empty_roll_state, offer_title, order_price, seconds_left, winner_in, with_role, won_title,
)
from validation import validate_order_number

logger = logging.getLogger(__name__)

# What the API takes: a bigger one is not even read
MAX_PICTURE_BYTES = 10 * 1024 * 1024


def accept_in_time(expires_at: str | None) -> str:
    """Ask a winner to accept. With the time left: the bot can write this well after the round closed."""
    return "Accept it before it goes back to the queue" + (f" {countdown(expires_at)}" if expires_at else "")


async def call_in_orders_channel(
    guild: discord.Guild, member: discord.Member, text: str, expires_at: str | None
) -> bool | None:
    """Mention somebody whose private messages are closed, for as long as they can answer.

    False if the bot cannot write there, and None if Discord failed: another try can work.
    """
    channel = guild.get_channel(Config.ORDER_CHANNEL_ID) if Config.ORDER_CHANNEL_ID else None
    if not channel:
        return False
    try:
        await channel.send(
            f"{member.mention} {text}: {Config.FRONTEND_URL}/booster/assigned",
            allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=[member]),
            delete_after=seconds_left(expires_at),
        )
        return True
    except discord.HTTPException as e:
        logger.warning("Could not call %s in the orders channel: %s", member.id, e)
        return False if isinstance(e, discord.Forbidden) else None


def build_pending_dm_embed(order: dict) -> discord.Embed:
    """DM for the winner of a solo roll, who still has to accept the order."""
    number = order["order_number"]
    embed = discord.Embed(
        title="🎉 You won the roll!",
        description=f"You won the roll for order **{number}**. {accept_in_time(order['invitation_expires_at'])}.",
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
    embed.set_footer(text=f"Order {number}")  # order_number_from_dm reads it
    return embed


def order_number_from_dm(message: discord.Message) -> str | None:
    """The order a winner's DM asks about. After a restart the message is all that the bot has."""
    footer = message.embeds[0].footer.text if message.embeds else None
    return validate_order_number(footer.removeprefix("Order ")) if footer else None


# What the API answers to a button nobody was waiting for any more. After an expiry or a decline
# the order has no booster; after an acceptance, or a second click, nothing is left to answer.
NOTHING_TO_ANSWER = ("You are not the assigned booster", "No pending assignment found")


def answer_text(order_number: str, action: str | None) -> str:
    """What a winner's DM says when there is nothing left to answer. Without an action, nobody told the bot why."""
    return {
        "accepted": f"✅ You accepted order **{order_number}**. Your ticket is being created.",
        "declined": f"↩️ You declined order **{order_number}**. It goes back to the queue.",
        "expired": f"⌛ Your time to accept order **{order_number}** ran out. It goes back to the queue.",
    }.get(action, f"Order **{order_number}** is no longer waiting for your answer.")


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


# What the bot writes once in each wait of a support ticket. It reads them back: they are all that it has after a restart.
CLOSES_AT = re.compile(r"closes automatically <t:(\d+):R>")
STILL_WAITING = "This ticket is still waiting for an answer"
NOT_SAVED = "The transcript could not be saved, so this ticket stays open"
# The check runs every half an hour, so a warning can be this late when nothing went wrong.
LATE = timedelta(minutes=30)


@dataclass
class Wait:
    """How long nobody has written in a support ticket, and what the bot has said about it."""
    since: datetime  # the last message of a person, or the opening of the ticket
    for_staff: bool  # whoever asked spoke last, or nobody has
    closes_at: datetime | None = None  # as they were told
    called: bool = False  # the admins
    not_saved: bool = False


class TicketsCog(BaseCog):
    def __init__(self, bot):
        self.bot = bot
        self.active_tickets = {}
        self._closing: set[int] = set()  # channels that somebody is closing now
        self._closures: set[asyncio.Task] = set()

    def cog_unload(self):
        for task in self._closures:
            task.cancel()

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
        hours = Config.TICKET_INACTIVE_HOURS
        if hours > 0 and category:
            embed.add_field(
                name="When It Closes",
                value=(
                    f"If we have answered and nobody writes here for {hours} hours, this ticket closes by itself. "
                    f"We mention you {hours / 2:g} hours before. It does not close while you wait for our answer."
                ),
                inline=False,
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

        # After a restart, active_tickets only has the ones of whoever is still in the server
        if interaction.channel.id not in self.active_tickets.values() and not self.is_support_ticket(interaction.channel):
            await interaction.response.send_message(
                "This is not a ticket channel.",
                ephemeral=True
            )
            return

        await interaction.response.send_message("Closing ticket...", ephemeral=True)
        self.start_closing(self.close_ticket_channel(interaction.channel, interaction.user))

    def start_closing(self, closure) -> None:
        """Close a ticket on its own: it waits, and neither the check of the others nor the answer to a command does."""
        task = asyncio.create_task(closure)
        self._closures.add(task)
        task.add_done_callback(self._closures.discard)

    @contextmanager
    def _alone(self, channel: discord.TextChannel):
        """False if the ticket is being closed already: by hand, by another click or because it was quiet."""
        if channel.id in self._closing:
            yield False
            return
        self._closing.add(channel.id)
        try:
            yield True
        finally:
            self._closing.discard(channel.id)

    async def close_ticket_channel(self, channel: discord.TextChannel, closed_by: discord.User):
        """Close a ticket by hand. If its transcript should be saved and was not, the conversation stays."""
        try:
            with self._alone(channel) as alone:
                if not alone:
                    return
                saved = await self._save_transcript(channel, closed_by)
                if saved is False:
                    await channel.send(f"{NOT_SAVED}. Check the transcript channel and close it again.")
                    return
                embed = discord.Embed(
                    title="Ticket Closed",
                    description=f"This ticket was closed by {closed_by.mention}",
                    color=discord.Color.red()
                )
                embed.add_field(name="Transcript", value=self._transcript_text(saved), inline=False)
                embed.set_footer(text="This channel will be deleted in 5 seconds.")
                await channel.send(embed=embed)

                await asyncio.sleep(5)
                await self._delete_ticket(channel, f"Ticket closed by {closed_by}")
        except discord.HTTPException as e:
            logger.error("[Tickets] Could not close %s: %s", channel.name, e)

    async def _save_transcript(self, channel: discord.TextChannel, closed_by: discord.User) -> bool | None:
        """True if it was saved, False if it should have been and was not, None if this server keeps none."""
        utilities_cog = self.bot.get_cog("UtilitiesCog")
        if not utilities_cog:
            return False if Config.TRANSCRIPT_CHANNEL_ID else None
        return await utilities_cog.save_transcript(channel, closed_by)

    @staticmethod
    def _transcript_text(saved: bool | None) -> str:
        return "A transcript has been saved." if saved else "This server keeps no transcripts: this conversation is deleted."

    async def _delete_ticket(self, channel: discord.TextChannel, reason: str) -> None:
        try:
            await channel.delete(reason=reason)
        except discord.NotFound:
            pass
        except discord.HTTPException as e:
            logger.warning("[Tickets] Could not delete %s: %s", channel.name, e)
            return  # it is still theirs
        for user_id, channel_id in list(self.active_tickets.items()):
            if channel_id == channel.id:
                del self.active_tickets[user_id]

    # ---------------------------------------------------------------- nobody writes in it

    @staticmethod
    def _who_asks(channel: discord.TextChannel) -> list:
        """Whoever has a permission of their own in a ticket: who opened it, and who was added. The staff has its roles.

        Also who left the server: Discord keeps their permission, with only their id.
        """
        guild = channel.guild
        return [
            target for target in channel.overwrites
            if target.id not in (guild.id, guild.me.id) and guild.get_role(target.id) is None
            and getattr(target, "type", None) is not discord.Role  # one that the bot does not know has only its id
        ]

    def is_support_ticket(self, channel: discord.TextChannel) -> bool:
        """One that somebody opened with /ticket. The category can have other channels, with the rules for example."""
        return (
            bool(Config.TICKET_CATEGORY_ID) and channel.category_id == Config.TICKET_CATEGORY_ID
            and channel.name.startswith("ticket-") and bool(self._who_asks(channel))
        )

    async def _read_wait(self, channel: discord.TextChannel) -> Wait:
        """Look back until the last message of a person. What the bot says does not count, but for the quick replies."""
        asking = {who.id for who in self._who_asks(channel)}
        wait = Wait(since=channel.created_at, for_staff=True)
        async for message in channel.history(limit=None):
            text = message.content or ""
            if message.is_system():
                continue  # Discord wrote it, for somebody who pinned a message
            if not message.author.bot or text in QUICK_REPLIES:
                wait.since, wait.for_staff = message.created_at, message.author.id in asking
                break
            if message.author == self.bot.user:
                told = CLOSES_AT.search(text)
                if told and not wait.closes_at:
                    wait.closes_at = datetime.fromtimestamp(int(told[1]), timezone.utc)
                wait.called = wait.called or STILL_WAITING in text
                wait.not_saved = wait.not_saved or NOT_SAVED in text
        return wait

    async def attend_quiet_ticket(self, channel: discord.TextChannel) -> None:
        """Call whoever has to answer when half of the time went by, and close the ticket at the end of it.

        If whoever asked is waiting for the staff, it is never closed.
        """
        period, now = timedelta(hours=Config.TICKET_INACTIVE_HOURS), datetime.now(timezone.utc)
        if channel.id in self._closing:
            return
        wait = await self._read_wait(channel)
        if now - wait.since < period / 2:
            return
        if wait.for_staff:
            if not wait.called:
                since = int(wait.since.timestamp())
                await self._call_the_admins(channel, f"{STILL_WAITING}: we have written nothing since <t:{since}:f>.")
        elif not wait.closes_at:
            # With the bot off for days, they have the same time as always after they are told.
            closes_at = int(max(wait.since + period, now + period / 2 - LATE).timestamp())
            people = [member for who in self._who_asks(channel) if (member := channel.guild.get_member(who.id))]
            called = "".join(f"{member.mention} " for member in people)
            await channel.send(
                f"{called}We answered you here and nobody has written since. "
                f"If nobody does, this ticket closes automatically <t:{closes_at}:R>. Write here to keep it open.",
                allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=people),
            )
        elif now >= wait.closes_at:
            self.start_closing(self._close_quiet_ticket(channel, wait))

    async def _call_the_admins(self, channel: discord.TextChannel, text: str) -> None:
        role = channel.guild.get_role(Config.ADMIN_ROLE_ID) if Config.ADMIN_ROLE_ID else None
        await channel.send(
            f"{role.mention} {text}" if role else text,
            allowed_mentions=discord.AllowedMentions(everyone=False, users=False, roles=[role] if role else False),
        )

    async def _close_quiet_ticket(self, channel: discord.TextChannel, wait: Wait) -> None:
        """Save it, give a last minute and delete it. Whoever writes in that minute keeps it open."""
        try:
            with self._alone(channel) as alone:
                if not alone:
                    return
                saved = await self._save_transcript(channel, self.bot.user)
                if saved is False:
                    if not wait.not_saved:
                        await self._call_the_admins(channel, f"{NOT_SAVED}. Check the transcript channel.")
                    return
                embed = discord.Embed(
                    title="Ticket Auto-Closed",
                    description=f"Nobody has written here for {Config.TICKET_INACTIVE_HOURS} hours.",
                    color=discord.Color.orange()
                )
                embed.add_field(name="Transcript", value=self._transcript_text(saved), inline=False)
                embed.set_footer(text="This channel will be deleted in 60 seconds. Write here to keep it open.")
                await channel.send(embed=embed)

                await asyncio.sleep(60)
                if (await self._read_wait(channel)).since > wait.since:
                    await channel.send("Somebody wrote here: this ticket stays open.")
                    return
                await self._delete_ticket(channel, "Auto-closed due to inactivity")
        except discord.HTTPException as e:
            logger.warning("[InactiveTickets] Could not close %s: %s", channel.name, e)  # the next check tries again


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


QUICK_REPLIES = {reply["message"] for reply in CannedResponsesView.RESPONSES.values()}


class ConfirmCloseView(discord.ui.View):
    def __init__(self, cog, channel):
        super().__init__(timeout=60)
        self.cog = cog
        self.channel = channel

    @discord.ui.button(label="Yes, Close", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message("Closing...", ephemeral=True)
        self.cog.start_closing(self.cog.close_ticket_channel(self.channel, interaction.user))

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
class RollButton(discord.ui.Button):
    """A role to roll with: the click is the roll. The view it is on decides what happens."""

    def __init__(self, role: str):
        super().__init__(
            label=ROLE_LABELS[role], emoji="🎲", style=discord.ButtonStyle.success,
            custom_id=f"order_roll:{role}", row=0,
        )
        self.role = role

    async def callback(self, interaction: discord.Interaction):
        await self.view.roll(interaction, self.role)


class StaleOrderRollView(discord.ui.View):
    """Persistent stub registered on bot startup so existing roll buttons in
    Discord don't show "interaction failed" after a restart. Live rolls live
    in OrderRollView (per-order, in-memory); after restart that state is gone,
    so the stub handles clicks gracefully instead of silently dropping them.
    Same custom_ids as OrderRollView's buttons, and the one of the single button
    that older messages have, so it intercepts both.
    """

    def __init__(self):
        super().__init__(timeout=None)
        for role in ROLE_LABELS:
            self.add_item(RollButton(role))

    @discord.ui.button(label="🎲 Roll for Order", style=discord.ButtonStyle.success, custom_id="order_roll")
    async def roll_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.roll(interaction)

    async def roll(self, interaction: discord.Interaction, role: str | None = None):
        await interaction.response.send_message(
            "This roll is no longer active (the bot restarted). Wait for the order to be re-posted, "
            "or contact an admin if it's still listed as pending.",
            ephemeral=True,
        )


class OrderRollView(discord.ui.View):
    """Roll buttons of an order, one for each role. The round lives in the backend: this rolls and shows its state."""

    def __init__(self, bot, order: dict, state: dict | None = None):
        super().__init__(timeout=None)  # Persistent view
        self.bot = bot
        self.order = order
        self.api = bot.shared_api
        self.state: dict = state or empty_roll_state(order)  # The round as the message shows it
        self.message = None
        self.roll_messages: list[discord.Message] = []  # Track roll announcement messages
        # Whoever leads a team takes one of its places: the API refuses a role that it does not need.
        needed = order.get("role_template_override") or ROLE_LABELS
        for role in ROLE_LABELS:
            if role in needed:
                self.add_item(RollButton(role))

    @property
    def rolls(self) -> list[dict]:
        return self.state["rolls"]

    async def roll(self, interaction: discord.Interaction, role: str):
        """A click on the button of a role."""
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

        # Quick check if already rolled. The round says who did: this message may go on to the next one.
        if any(roll["discord_id"] == str(interaction.user.id) for roll in self.rolls):
            await interaction.response.send_message(
                "You have already rolled for this order!",
                ephemeral=True
            )
            return

        # Discord waits three seconds for an answer, and the API can take longer.
        await interaction.response.defer(ephemeral=True, thinking=True)
        await self.handle_roll(interaction, role)

    async def handle_roll(self, interaction: discord.Interaction, role: str):
        """Send the roll to the backend and announce it. The message follows the state of the round."""
        # Call backend API to register roll (generates random 1-100 value)
        result = await self.api.roll_on_order(self.order["order_number"], str(interaction.user.id), role)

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

        # Get the roll value from API response
        roll_value = result.get("your_roll", 0)
        all_rolls = result.get("all_rolls", [])

        # Send ephemeral confirmation
        await interaction.followup.send(f"You rolled {roll_value} as {ROLE_LABELS[role]}!", ephemeral=True)

        # Send public announcement. The first roll starts the countdown to the deadline the API stored.
        if len(all_rolls) == 1:
            note = f"Timer started - {seconds_left(result.get('roll_ends_at'))} seconds remaining!"
        else:
            note = f"({len(all_rolls)} boosters in the roll)"
        msg = await interaction.channel.send(
            f"🎲 {with_role(f'**{interaction.user.display_name}**', role)} rolled **{roll_value}**! {note}",
            # A name is free text: it must not ping anyone.
            allowed_mentions=discord.AllowedMentions.none(),
        )
        self.roll_messages.append(msg)
        # Nothing is painted here: the backend sends the state of the round for this roll too.

    async def update_embed(self):
        """Paint the state of the round on its message."""
        if not self.message:
            return
        try:
            await self.message.edit(embed=build_roll_embed(self.order, self.state), view=self)
        except Exception as e:
            logger.warning("[OrderRoll] Could not update the roll message of %s: %s", self.order["order_number"], e)


class AssignmentDecisionView(discord.ui.View):
    """Accept and Decline on the DM of the winner of a solo roll.

    Its ids are fixed and it keeps nothing, so it works after a restart: the order
    comes from the message, and the backend decides with the rules of the web.
    """

    def __init__(self, api):
        super().__init__(timeout=None)
        self.api = api

    @discord.ui.button(label="Accept", style=discord.ButtonStyle.success, custom_id="assignment:accept")
    async def accept_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.decide(interaction, "accepted")

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.danger, custom_id="assignment:decline")
    async def decline_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.decide(interaction, "declined")

    async def decide(self, interaction: discord.Interaction, action: str) -> None:
        await interaction.response.defer()
        order_number = order_number_from_dm(interaction.message)
        if not order_number:
            await interaction.followup.send("This message is no longer linked to an order.", ephemeral=True)
            return

        answer = self.api.accept_assignment if action == "accepted" else self.api.decline_assignment
        result = await answer(order_number, str(interaction.user.id))
        if not result:
            await interaction.followup.send(
                "Could not reach the server. Try again or use the website.", ephemeral=True
            )
            return
        if "error" in result:
            reason = result["error"]
            if reason in NOTHING_TO_ANSWER:
                reason = (
                    "This order is no longer waiting for your answer: you already gave it, "
                    "your time ran out, or it was given to another booster."
                )
            await interaction.followup.send(reason, ephemeral=True)
            await interaction.message.edit(view=None)
            return
        await interaction.message.edit(content=answer_text(order_number, action), view=None)


def cancellation_reason(order: dict) -> str | None:
    """Why an order was cancelled, as the customer reads it. None if nobody said it."""
    if order.get("payment_expired"):
        return "The payment did not arrive in time."
    notes = order.get("notes") or ""
    return notes.replace("Cancelled:", "").strip() if notes.startswith("Cancelled:") else None


def order_of_ticket(name: str) -> str | None:
    """The order in the name of its ticket, before or after it was paid. None for any other channel."""
    for kind in ("order-", "payment-"):
        if name.startswith(kind):
            return validate_order_number(name.removeprefix(kind))
    return None


def _ended_embed(order: dict) -> tuple[discord.Embed, int, str]:
    """What the ticket of an order that ended says, how many seconds it stays and why it is deleted."""
    number = order["order_number"]
    if order["status"] == "completed":
        return discord.Embed(
            title="\U0001f512 All Payouts Confirmed",
            description=f"All payouts for **{number}** are confirmed. This ticket will be deleted in 30 seconds.",
            color=discord.Color.blue(),
        ), 30, f"All payouts confirmed for {number}"
    embed = discord.Embed(
        title="Order Cancelled",
        description=f"Order **{number}** has been cancelled.\n\nThis ticket will be deleted in 60 seconds.",
        color=discord.Color.red()
    )
    reason = cancellation_reason(order)
    if reason:
        embed.add_field(name="Reason", value=reason, inline=False)
    return embed, 60, f"Order {number} cancelled"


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
        # The same, as the channel said when the bot started: they may have answered meanwhile
        self._left_waiting: dict[str, str | None] = {}
        self.accepted_orders: set[str] = set()  # Orders whose acceptance was already announced
        self._accepting: set[str] = set()  # Orders whose ticket is being opened now
        self._cleanup_tasks: set[asyncio.Task] = set()  # Delayed deletions of roll messages and tickets
        self._ending: set[int] = set()  # Tickets that wait to be deleted now
        self._told_end: set[int] = set()  # Tickets that say already that they will be deleted
        # (order, winner, invitation) of the rounds whose winner was already told
        self._closed_rounds: set[tuple] = set()
        # Orders the channel still offered when the bot started, and that nobody has shown again
        # or closed since. None until the channel is read.
        self._left_open: set[str] | None = None
        self.check_orders_task.start()
        self.check_cancellations_task.start()
        self.check_stale_payout_tickets_task.start()

    async def cog_load(self):
        """The buttons of the DMs sent before a restart keep working."""
        self.bot.add_view(AssignmentDecisionView(self.api))

    def cog_unload(self):
        for view in self._active_roll_views.values():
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
            # An unclaimed order goes on rolling for hours. Each one the list leaves out is read on its own.
            await self.catch_up_rounds(await self.api.list_orders(status="rolling", limit=200))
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
                    # Skip if already processed, or if /admin assign is opening its ticket
                    if order["order_number"] in self.posted_orders or order["order_number"] in self._accepting:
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
                                await self._forget_ticket(order["order_number"], payment_channel.id)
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
                            booster_embed = discord.Embed(
                                title="🎯 Order Ready to Start!",
                                description=f"Order **{order['order_number']}** payment is confirmed and ready!",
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
                if order["order_number"] in (self._left_open or ()):
                    continue  # Its last round has to end first, or the channel would offer the order twice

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

                                await self._forget_ticket(order["order_number"], payment_channel.id)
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
                reason = cancellation_reason(order)

                guild = self.bot.get_guild(Config.GUILD_ID)
                if not guild or guild.unavailable:
                    continue  # its ticket cannot be seen now: told already, the order would leave it open

                boosters = [order["booster_discord_id"]] if order.get("booster_discord_id") else []
                if order.get("required_boosters", 1) > 1:
                    team = await self.api.get_group(order_number)
                    if team is None:
                        continue  # the next pass tells everybody
                    boosters = [
                        place["discord_id"] for place in team["boosters"] if place["status"] in ("accepted", "active")
                    ]
                    recruitment_cog = self.bot.get_cog("RecruitmentCog")
                    if recruitment_cog:  # nobody has to answer an invitation to it any more
                        await recruitment_cog.sync_team(order_number, action="cancel", repost=False)

                # Mark as processed immediately to prevent double processing in this session
                self.processed_cancellations.add(order_number)

                # Process ticket channel cleanup if exists. With an open dispute it stays until that ends
                if order.get("discord_channel_id") and not order.get("open_dispute"):
                    ticket_channel = guild.get_channel(int(order["discord_channel_id"]))
                    if ticket_channel:
                        await self._end_ticket(ticket_channel, order)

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

                # Notify the booster, or the whole team, via DM
                for booster_discord_id in boosters:
                    try:
                        booster = await self.bot.fetch_user(int(booster_discord_id))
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
        """Close the tickets of the orders that ended, and take off the orders the tickets that are gone."""
        try:
            guild = self.bot.get_guild(Config.GUILD_ID)
            if not guild:
                logger.warning("[PayoutCleanup] Guild not found")
                return
            if guild.unavailable:
                return  # Discord shows none of its channels now, and their tickets are still there

            for order in await self.api.list_orders(status="completed"):
                channel_id = order.get("discord_channel_id")
                if channel_id and not guild.get_channel(int(channel_id)):
                    await self._forget_ticket(order["order_number"], channel_id)
            await self.close_ended_tickets(guild)
        except Exception as e:
            logger.error("[PayoutCleanup] Error: %s", e, exc_info=True)

    async def close_ended_tickets(self, guild: discord.Guild) -> None:
        """Close every ticket whose order was cancelled, or completed with all its payouts confirmed.

        It asks about the tickets that are open, and not about the newest orders: one can be left from when the bot
        was off or Discord failed. The API leaves out the orders with an open dispute.
        """
        tickets = {
            str(channel.id): (channel, number) for channel in guild.text_channels
            if (number := order_of_ticket(channel.name))
            # Somebody can have changed its name: the order still has its id
            or channel.category_id and channel.category_id in (Config.TICKET_CATEGORY_ID, Config.WFPAYMENT_CATEGORY_ID)
        }
        if not tickets:
            return
        ended = await self.api.ended_tickets([
            {"channel_id": channel_id, "order_number": number} for channel_id, (_, number) in tickets.items()
        ])
        # Together: each one waits before it is deleted
        await asyncio.gather(*(self._end_ticket(tickets[order["channel_id"]][0], order) for order in ended or ()))

    def close_ended_tickets_soon(self, guild: discord.Guild) -> None:
        """The same, for whoever cannot wait: a payout was confirmed in Discord, and it can be the last one."""
        task = asyncio.create_task(self.close_ended_tickets(guild))
        self._cleanup_tasks.add(task)
        task.add_done_callback(self._cleanup_tasks.discard)

    async def _end_ticket(self, channel: discord.TextChannel, order: dict) -> None:
        """Say in the ticket of an order that ended that it is over, wait and delete it. Once, whoever finds it first."""
        if channel.id in self._ending:
            return
        self._ending.add(channel.id)
        embed, seconds, reason = _ended_embed(order)
        try:
            if channel.id not in self._told_end:
                try:
                    await channel.send(embed=embed)
                except discord.Forbidden:
                    pass  # read-only since everybody was paid: that is no reason to keep it
                self._told_end.add(channel.id)
            await asyncio.sleep(seconds)
            try:
                await channel.delete(reason=reason)
            except discord.NotFound:
                pass
            self._told_end.discard(channel.id)
            await self._forget_ticket(order["order_number"], channel.id)
            logger.info("[TicketCleanup] Deleted the ticket of %s: %s", order["order_number"], order["status"])
        except discord.HTTPException as e:
            logger.warning("[TicketCleanup] Could not delete the ticket of %s: %s", order["order_number"], e)
        finally:
            self._ending.discard(channel.id)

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
        customer_id: int,
        role: str | None = None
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
            await self.introduce_order_ticket(guild, channel, order, booster, customer_id, role)
            return channel
        except discord.Forbidden:
            return None

    async def introduce_order_ticket(
        self,
        guild: discord.Guild,
        channel: discord.TextChannel,
        order: dict,
        booster: discord.Member,
        customer_id: int,
        role: str | None = None
    ) -> None:
        """Write what the order is in its ticket, and call the booster and the customer into it.

        `role` is the one the booster won the roll with. Nobody else has one.
        """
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
        add_custom_request(embed, order)
        embed.add_field(name="Customer", value=customer_mention, inline=True)
        embed.add_field(name="Booster", value=with_role(booster.mention, role), inline=True)
        embed.add_field(name="Service", value=order["service_name"], inline=True)
        embed.add_field(name="Character", value=f"{order['character_name']}-{order['character_realm']}", inline=True)
        embed.add_field(name="Region", value=order["region"].upper(), inline=True)
        embed.add_field(name="Total", value=order_price(order), inline=True)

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

    async def find_roll_message(self, order_number: str, title: str | None = None) -> discord.Message | None:
        """The message of an order's roll: the live view's, else the last one in the channel.

        With a title, the last one that has it, whichever round it belongs to.
        """
        view = self._active_roll_views.get(order_number)
        if view and view.message and not title:
            return view.message
        guild = self.bot.get_guild(Config.GUILD_ID)
        channel = guild.get_channel(Config.ORDER_CHANNEL_ID) if guild and Config.ORDER_CHANNEL_ID else None
        if not channel:
            return None
        async for previous in channel.history(limit=50):
            if previous.author == self.bot.user and previous.embeds:
                found = previous.embeds[0].title or ""
                if found == title if title else found.endswith(f": {order_number}"):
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

    async def _finish_roll_message(self, order_number: str, embed: discord.Embed, title: str | None = None) -> None:
        """Show on the roll message, or on the one with that title, how the order went on. Delete it later."""
        try:
            message = await self.find_roll_message(order_number, title)
            if message:
                await message.edit(embed=embed, view=None)
                self._delete_later([message])
        except discord.HTTPException as e:
            logger.warning("[OrderRoll] Could not update the roll message of %s: %s", order_number, e)

    async def send_pending_acceptance_dm(self, member: discord.Member, order: dict) -> bool:
        """DM the winner of a solo roll that the order waits for their answer, with the buttons to give it."""
        try:
            await member.send(embed=build_pending_dm_embed(order), view=AssignmentDecisionView(self.api))
            return True
        except discord.Forbidden:
            logger.warning("[OrderRoll] Cannot DM winner %s - DMs disabled", member.id)
        except discord.HTTPException as e:
            logger.error("[OrderRoll] Failed to DM winner: %s", e)
        return False

    async def follow_pending_winners(self, confirmed: list[dict]) -> None:
        """Attend the answer of a winner, or the end of their time, when the notice did not reach the bot.

        It opens tickets only for orders this process saw waiting. Any other order in
        progress without a ticket is older, or was started by hand.
        """
        waiting = {o["order_number"]: o.get("booster_discord_id") for o in confirmed if o.get("pending_acceptance")}
        for number, winner_id in {**self._left_waiting, **self._pending_winners}.items():
            if number in waiting:
                continue
            order = await self.api.get_order(number)
            if not order or order.get("pending_acceptance"):
                continue
            try:
                started = order["status"] == "in_progress" and order.get("booster_discord_id") == winner_id
                if started and number in self._pending_winners:
                    if await self.announce_assignment_accepted(number, winner_id) is False:
                        continue
                    # Again: if they answered while the bot was showing the closure, their DM came after.
                    await self._close_winner_dms(await self._find_winner(winner_id), number, "accepted")
                else:
                    await self._stop_waiting(order, winner_id)
            except Exception as e:
                logger.error("[Assignment] Could not follow the winner of %s: %s", number, e)
                continue
            self._pending_winners.pop(number, None)
            self._left_waiting.pop(number, None)
        self._pending_winners.update(waiting)

    async def _forget_ticket(self, order_number: str, channel_id: int | str) -> None:
        """The order no longer has this ticket. If it got another one while this one was closing, it keeps it."""
        await self.api.update_order(order_number, {"discord_channel_id": None, "deleted_channel_id": str(channel_id)})

    def _find_ticket(self, guild: discord.Guild, order_number: str) -> discord.TextChannel | None:
        return discord.utils.get(guild.text_channels, name=f"order-{order_number.lower()}")

    async def open_ticket(
        self, guild: discord.Guild, order: dict, booster: discord.Member, role: str | None = None
    ) -> tuple[discord.TextChannel | None, bool]:
        """The ticket of an order, and whether it was opened and announced before the bot restarted."""
        order_number = order["order_number"]
        ticket_channel = self._find_ticket(guild, order_number)
        if ticket_channel and order.get("discord_channel_id") == str(ticket_channel.id):
            return ticket_channel, True
        customer_id = int(order["customer_discord_id"])
        if ticket_channel:
            # A ticket the order does not know about is what a failed attempt left,
            # maybe before anybody was called into it: use it.
            await self.introduce_order_ticket(guild, ticket_channel, order, booster, customer_id, role)
        else:
            ticket_channel = await self.create_order_ticket(guild, order, booster, customer_id, role)
        if ticket_channel:
            await self.api.update_order(order_number, {"discord_channel_id": str(ticket_channel.id)})
        return ticket_channel, False

    def is_opening(self, order_number: str) -> bool:
        """Is somebody opening the ticket of this order now? A second one would not find it yet."""
        return order_number in self._accepting

    @contextmanager
    def opening_ticket(self, order_number: str):
        """While a command opens the ticket of an order, the order check must not open another."""
        self._accepting.add(order_number)
        try:
            yield
        finally:
            self._accepting.discard(order_number)

    async def open_accepted_order(
        self, guild: discord.Guild, order: dict, booster: discord.Member, role: str | None = None
    ) -> discord.TextChannel | None:
        """Open the ticket of an accepted order and tell the booster. The backend tells the customer."""
        order_number = order["order_number"]
        ticket_channel, already_open = await self.open_ticket(guild, order, booster, role)
        if already_open:
            return ticket_channel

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

            # Only the round knows the role they won with.
            winner = (await self.api.get_order_rolls(order_number) or {}).get("winner") or {}
            role = winner.get("role") if winner.get("discord_id") == discord_id else None

            ticket_channel = None
            try:
                booster = guild.get_member(int(discord_id)) or await guild.fetch_member(int(discord_id))
            except discord.NotFound:
                # They rolled on the web, or left. There is nobody to open a ticket for.
                logger.warning("[Assignment] Booster %s of %s is not in the server", discord_id, order_number)
                booster = None
            if booster:
                ticket_channel = await self.open_accepted_order(guild, order, booster, role)
            self.accepted_orders.add(order_number)
        finally:
            self._accepting.discard(order_number)

        await self._finish_roll_message(order_number, build_order_assigned_embed(
            order_number,
            booster.display_name if booster else "The winner",
            ticket_channel.mention if ticket_channel else None,
            role,
        ))
        await self._close_winner_dms(booster, order_number, "accepted")
        return True

    async def release_assignment(self, order_number: str, action: str, booster_discord_id: str | None) -> bool:
        """The winner declined, or ran out of time. False if the order or the Discord server could not be read.

        The number stays in _pending_winners: the closure of the round may still be on its
        way to the channel, and the order check then puts right what it shows.
        """
        # First, whatever happens next: the order check offers every free order that is not here.
        self.posted_orders.discard(order_number)
        self.accepted_orders.discard(order_number)
        order = await self.api.get_order(order_number)
        if not order or not self.bot.get_guild(Config.GUILD_ID):
            return False
        if not order.get("pending_acceptance"):
            await self._stop_waiting(order, booster_discord_id, action)
        return True  # If it is pending, this came late: the next round is over, and has its own winner

    async def _stop_waiting(self, order: dict, winner_id: str | None, action: str | None = None) -> None:
        """Nobody has to answer for this order any more: say so in the channel and on the winner's DM.

        Without an action the notice was lost, or an admin cancelled the order or gave it to somebody else.
        """
        number = order["order_number"]
        winner = await self._find_winner(winner_id)
        if order["status"] in ("confirmed", "rolling") and not order.get("booster_discord_id"):
            self.posted_orders.discard(number)
            embed = build_released_embed(number, winner.display_name if winner else "The winner", action)
        else:
            if order["status"] == "pending":
                # Its winner may still be on it. Confirmed again, the order check has to look at it anew.
                self.posted_orders.discard(number)
            embed = build_roll_closed_embed(number)
        # Only the message that waits for them: the next round may have its own already.
        await self._finish_roll_message(number, embed, won_title(number))
        await self._close_winner_dms(winner, number, action)

    async def _find_winner(self, winner_id: str | None) -> discord.Member | None:
        """The member behind an id. None if they are not in the server: they can roll on the web."""
        guild = self.bot.get_guild(Config.GUILD_ID)
        if not guild or not winner_id:
            return None
        try:
            return guild.get_member(int(winner_id)) or await guild.fetch_member(int(winner_id))
        except (ValueError, discord.HTTPException) as e:
            logger.warning("[Assignment] Winner %s not found: %s", winner_id, e)
            return None

    async def _close_winner_dms(self, winner: discord.Member | None, order_number: str, action: str | None) -> None:
        """Take the buttons off every DM that asks a winner about this order. A click already took its own."""
        if not winner:
            return
        try:
            async for message in winner.history(limit=50):
                if message.components and order_number_from_dm(message) == order_number:
                    await message.edit(content=answer_text(order_number, action), view=None)
        except discord.HTTPException as e:
            logger.warning("[Assignment] Could not close the DM of %s about %s: %s", winner.id, order_number, e)

    async def on_assignment_update(self, order_number: str, action: str, booster_discord_id: str | None) -> bool:
        """React to what a solo winner answered, or that they did not. False if it could not be attended."""
        if action == "accepted":
            return await self.announce_assignment_accepted(order_number, booster_discord_id)
        return await self.release_assignment(order_number, action, booster_discord_id)

    async def catch_up_rounds(self, rolling: list[dict]) -> None:
        """Bring the channel up to date with the API when a notice did not reach the bot."""
        listed = {order["order_number"]: order for order in rolling}
        if self._left_open is None:
            self._left_open = await self._read_left_open()

        behind = []
        for number, order in listed.items():
            view = self._active_roll_views.get(number)
            # Without a view, the web opened the round or the bot restarted. With another
            # deadline, the notice of the first roll did not arrive, made on the web or here.
            if not view or view.state["roll_ends_at"] != order["roll_ends_at"]:
                behind.append(number)
        # Offered in the channel and over in the API.
        behind += [number for number in self._active_roll_views if number not in listed]
        behind += self._left_open or ()

        for number in dict.fromkeys(behind):
            try:
                shown = await self.sync_roll(number, listed.get(number))
            except Exception as e:
                logger.error("[OrderRoll] Could not bring the roll of %s up to date: %s", number, e, exc_info=True)
                continue
            if shown and self._left_open:
                # Not before: without an answer of the API, this is the only trace of the round.
                self._left_open.discard(number)

    async def _read_left_open(self) -> set[str] | None:
        """Orders the channel offers. After a restart, a round that closed meanwhile has no other trace here.

        Those that wait for their winner go to _left_waiting.
        """
        guild = self.bot.get_guild(Config.GUILD_ID)
        channel = guild.get_channel(Config.ORDER_CHANNEL_ID) if guild and Config.ORDER_CHANNEL_ID else None
        if not channel:
            return None
        offered, won, left_open = offer_title(""), won_title(""), set()
        try:
            async for message in channel.history(limit=50):
                if message.author != self.bot.user or not message.embeds:
                    continue
                title = message.embeds[0].title or ""
                if title.startswith(offered):
                    left_open.add(title.removeprefix(offered))
                elif title.startswith(won):
                    self._left_waiting[title.removeprefix(won)] = winner_in(message.embeds[0])
        except discord.HTTPException as e:
            logger.warning("[OrderRoll] Could not read the orders channel: %s", e)
            return None
        return left_open

    async def sync_roll(self, number: str, order: dict | None = None) -> bool:
        """Read a round from the API and show it, open or closed. False if it has to be read again."""
        guild = self.bot.get_guild(Config.GUILD_ID)
        if not guild:
            return False
        async with self._publish_lock:
            # Read inside the lock, or an older answer could be painted over a newer one.
            state = await self.api.get_order_rolls(number)
            if not state:
                return False
            if not state["closed"]:
                return await self._show_open_round(guild, state, order)
            # Inside too, or it could take the round that the order check opens next.
            view, message = await self._retire_round(state)
        return await self._close_round(guild, state, view, message)

    async def apply_roll_state(self, state: dict) -> bool:
        """Show the state of a round the backend sent. False if it could not show how it ended."""
        guild = self.bot.get_guild(Config.GUILD_ID)
        if not guild:
            return False
        if state["closed"]:
            # If this notice comes late, the winner may have answered already, or the next round
            # may be open: only what the API says now can end the round in the channel.
            return await self.sync_roll(state["order_number"])
        async with self._publish_lock:
            await self._show_open_round(guild, state)
        return True  # The order check publishes a rolling order that is still missing

    async def _show_open_round(self, guild: discord.Guild, state: dict, order: dict | None = None) -> bool:
        """Paint an open round, or publish it. The caller holds _publish_lock."""
        number = state["order_number"]
        view = self._active_roll_views.get(number)
        if view and not view.state["closed"]:
            same_deadline = state["roll_ends_at"] == view.state["roll_ends_at"]
            if same_deadline and (len(state["rolls"]) < len(view.rolls) or state["rolls"] == view.rolls):
                return True  # An older state that arrived late, or nothing new
            view.state = state
            await view.update_embed()
            return True

        # The web opened the round, the bot restarted, or this state is late and the round is over.
        order = order or await self.api.get_order(number)
        if not order or order["status"] != "rolling":
            return False
        return await self.post_order_for_roll(guild, order, state) is not None

    async def _retire_round(self, state: dict) -> tuple[OrderRollView | None, discord.Message | None]:
        """Take a round that closed out of the open ones, with the message that offers it.

        The caller holds _publish_lock. From here on nothing paints this round as open.
        """
        number = state["order_number"]
        view = self._active_roll_views.pop(number, None)
        if view:
            view.state = state
            view.stop()
            for child in view.children:
                child.disabled = True
            return view, view.message
        message = await self.find_roll_message(number)
        if message and message.embeds[0].title != offer_title(number):
            message = None  # It shows the end of another round, or of this one
        return None, message

    async def _close_round(
        self, guild: discord.Guild, state: dict, view: OrderRollView | None, message: discord.Message | None
    ) -> bool:
        """Show how a round ended, whoever closed it, and tell the winner once. False if the order was not read."""
        number, winner, pending = state["order_number"], state.get("winner"), state.get("pending_acceptance")
        order = view.order if view else await self.api.get_order(number)
        if not order:
            return False
        try:
            ticket_channel = None
            if winner and state["status"] in ("confirmed", "in_progress"):
                if order.get("required_boosters", 1) == 1 and (pending or view):
                    # follow_pending_winners goes on from here, also if the answer is already in.
                    self._pending_winners[number] = winner["discord_id"]
                ticket_channel = await self._tell_winner(guild, order, state)
            if message:
                embed = build_roll_embed(order, state)
                if ticket_channel:
                    embed.add_field(name="Ticket", value=ticket_channel.mention, inline=False)
                try:
                    await message.edit(embed=embed, view=view)
                except discord.NotFound:
                    message = None  # Somebody deleted it
        except Exception:
            # The message still offers the order: with its view back, the order check tries again.
            if view:
                self._active_roll_views.setdefault(number, view)
            raise

        if not winner and not state.get("booster"):
            # Nobody has the order: the order check offers it again.
            self.posted_orders.discard(number)
        # The same list, not a copy: a roll may still be on its way to being announced.
        leftovers = view.roll_messages if view else []
        if message and not pending:
            leftovers.append(message)  # While a winner has to answer, the message says so
        if view or leftovers:
            self._delete_later(leftovers)
        return True

    async def _tell_winner(self, guild: discord.Guild, order: dict, state: dict) -> discord.TextChannel | None:
        """Open the ticket of a team leader, or ask a solo winner to accept. Once per round.

        Returns the leader's ticket. The one of a solo order waits until they accept.
        """
        number, winner_id = order["order_number"], state["winner"]["discord_id"]
        is_team = order.get("required_boosters", 1) > 1
        if not (state["status"] == "confirmed" if is_team else state.get("pending_acceptance")):
            # The order went on while the bot was away: nobody has just won it.
            return self._find_ticket(guild, number) if is_team else None
        told = (number, winner_id, state.get("invitation_expires_at"))
        if told in self._closed_rounds:
            return self._find_ticket(guild, number) if is_team else None
        # Before the first wait: the notice and the order check can bring the same closure at once.
        self._closed_rounds.add(told)
        try:
            try:
                winner = guild.get_member(int(winner_id)) or await guild.fetch_member(int(winner_id))
            except (ValueError, discord.NotFound):
                # They rolled on the web, or left: there is nobody to write to.
                logger.warning("[OrderRoll] Winner %s of %s is not in the server", winner_id, number)
                return None
            if is_team:
                return await self._open_lead_ticket(guild, order, winner, state["winner"].get("role"))
            invited = {**order, "invitation_expires_at": state["invitation_expires_at"]}
            if not await self.send_pending_acceptance_dm(winner, invited):
                # An embed edited in place notifies nobody.
                await call_in_orders_channel(
                    guild, winner, f"You won the roll for order **{number}**. "
                    f"{accept_in_time(state['invitation_expires_at'])}", state["invitation_expires_at"],
                )
            return None
        except Exception:
            self._closed_rounds.discard(told)
            raise

    async def _open_lead_ticket(
        self, guild: discord.Guild, order: dict, leader: discord.Member, role: str | None
    ) -> discord.TextChannel | None:
        """A team leader has nothing to accept: the ticket is where they recruit the group."""
        number = order["order_number"]
        if self.is_opening(number):  # the check of the teams, for whoever an admin chose with the bot off
            return self._find_ticket(guild, number)
        with self.opening_ticket(number):
            ticket_channel, already_open = await self.open_ticket(guild, order, leader, role)
        if already_open:
            return ticket_channel
        recruitment_cog = self.bot.get_cog("RecruitmentCog")
        if ticket_channel and recruitment_cog:
            try:
                await recruitment_cog.update_group_embed(order["order_number"], ticket_channel)
                await ticket_channel.send(
                    f"{leader.mention} You are the lead booster for this group order. "
                    f"This order requires **{order['required_boosters']}** boosters. "
                    f"Use `/invite @user1 @user2` to invite boosters to fill the remaining slots, "
                    f"and `/remove @user` to take somebody out."
                )
            except discord.HTTPException as e:
                logger.warning("[OrderRoll] Could not present the group of %s: %s", order["order_number"], e)
        await self._announce_leader(order, leader, ticket_channel)
        return ticket_channel

    async def _announce_leader(
        self, order: dict, leader: discord.Member, ticket_channel: discord.TextChannel | None
    ) -> None:
        """DM the leader and the customer of a team order that its roll has a winner."""
        order_number = order["order_number"]
        try:
            leader_embed = discord.Embed(
                title="🎉 You won the roll!",
                description=f"You have been assigned to order **{order_number}**",
                color=discord.Color.green()
            )
            leader_embed.add_field(name="Service", value=order["service_name"], inline=True)
            leader_embed.add_field(name="Your Earnings", value=f"{order['booster_earnings']:,}g", inline=True)
            leader_embed.add_field(name="Character", value=f"{order['character_name']}-{order['character_realm']}", inline=False)
            leader_embed.add_field(
                name="Group Order",
                value=(
                    f"This order requires **{order['required_boosters']}** boosters. "
                    f"You are the lead. Use `/invite` in the ticket channel to recruit your team."
                ),
                inline=False,
            )
            if ticket_channel:
                leader_embed.add_field(name="Ticket", value=f"Go to {ticket_channel.mention}", inline=False)
            await leader.send(embed=leader_embed)
        except discord.Forbidden:
            logger.warning("[OrderRoll] Cannot DM winner %s - DMs disabled", leader.id)
        except discord.HTTPException as e:
            logger.error("[OrderRoll] Failed to DM winner: %s", e)

        try:
            customer = await self.bot.fetch_user(int(order["customer_discord_id"]))
            if customer:
                customer_embed = discord.Embed(
                    title="Booster Assigned!",
                    description=f"**{leader.display_name}** has been assigned to your order **{order_number}**",
                    color=discord.Color.green()
                )
                customer_embed.add_field(
                    name="Track Your Order",
                    value=f"[View on website]({Config.FRONTEND_URL}/lookup?order={order_number})",
                    inline=False,
                )
                if ticket_channel:
                    customer_embed.add_field(name="Ticket", value=f"Go to {ticket_channel.mention}", inline=False)
                await customer.send(embed=customer_embed)
        except discord.Forbidden:
            logger.warning("[OrderRoll] Cannot DM customer %s - DMs disabled", order.get("customer_discord_id"))
        except discord.HTTPException as e:
            logger.warning("[OrderRoll] Failed to DM customer: %s", e)

    async def post_order_for_roll(self, guild: discord.Guild, order: dict, state: dict | None = None):
        """Post an order in the orders channel for boosters to roll.

        `state` is the round when it is already open and the caller has read it.
        """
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

        order["booster_earnings"] = roll_result["booster_earnings"]
        # The order was read before its payment ticket closed: an admin can have corrected its boosters since.
        order["required_boosters"] = roll_result["required_boosters"]
        order["role_template_override"] = roll_result.get("role_template_override")
        order["roll_ends_at"] = roll_result.get("roll_ends_at")

        view = OrderRollView(self.bot, order, state)
        embed = build_roll_embed(order, view.state)

        # Ping booster role
        booster_ping = ""
        if Config.BOOSTER_ROLE_ID:
            booster_ping = f"<@&{Config.BOOSTER_ROLE_ID}>"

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

        if order["status"] != "in_progress":
            await interaction.followup.send("This order is not in progress.", ephemeral=True)
            return

        # The API decides who moves it: the same people as on the web
        result = await self.api.move_stage(order_number, str(interaction.user.id), step.value)
        if not result or "error" in result:
            await interaction.followup.send(result["error"] if result else "Failed to update tracking.", ephemeral=True)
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
        percent="Progress percentage (0-100)",
        picture="A picture of the progress, up to 10 MB. The customer sees it here and on the web"
    )
    async def post_progress(
        self,
        interaction: discord.Interaction,
        order_number: str,
        message: app_commands.Range[str, 1, 500],
        percent: int = None,
        picture: discord.Attachment | None = None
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

        if order["status"] != "in_progress":
            await interaction.followup.send("This order is not in progress.", ephemeral=True)
            return

        # Validate percent
        if percent is not None and (percent < 0 or percent > 100):
            await interaction.followup.send("Progress percentage must be between 0 and 100.", ephemeral=True)
            return

        attached = None
        if picture:
            if picture.size > MAX_PICTURE_BYTES:
                await interaction.followup.send("The picture is too big: 10 MB at most.", ephemeral=True)
                return
            try:
                attached = (picture.filename, await picture.read())
            except discord.HTTPException as e:
                logger.warning("[Progress] Could not read the picture for %s: %s", order_number, e)
                await interaction.followup.send("Discord did not give me the picture. Try again.", ephemeral=True)
                return

        # The API decides who posts: the booster of the order, or anybody of its team. It takes the picture by the
        # rules of the web, and ScreenshotsCog brings it to the ticket like the ones of the web
        result = await self.api.post_progress(order_number, str(interaction.user.id), message, percent, attached)
        if not result or "error" in result:
            await interaction.followup.send(
                result["error"] if result else "Failed to post progress update.", ephemeral=True,
            )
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
