import asyncio
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
import re
from typing import Literal
from weakref import WeakValueDictionary

import aiohttp
import discord
import looks
from addon_text import FIELD
from discord.ext import tasks
from discord import app_commands
from cogs.base import BaseCog, RoleNeeded, can_act_as, has_admin_role, is_booster_or_admin, refused, server
from cogs.orders import (
    ANOTHER_ONE, HOW_TO_PAY, NOT_YET, SEAT_IS_FREE, WAIT_WITH_THE_GOLD, add_what_was_asked, how_its_payment_is, receiver,
)
from config import Config
from gold import ask_if_sure
from pages import add_page, link
from paid_to_advertiser import IT_WAS_PAID, add_already_paid, collector, comes_back, named, who_has_it
from ticket_access import is_of, kind_of_ticket, named_channels, order_ticket, saved_channel, take_out
from roll_embed import (
    ROLE_LABELS, build_order_assigned_embed, build_released_embed, build_roll_closed_embed, build_roll_embed,
    countdown, empty_roll_state, offered_in, order_price, seconds_left, winner_in, with_role, won_title,
)
from specialties import show_specialties
from talk import NO_ANSWER, may_be_done
from validation import as_text, validate_order_number
from views import AlreadyPaidView, PaymentSentView
from wording import counted, lasted, payout_each, percent as as_percent, region_and_faction  # the command has a `percent` too

logger = logging.getLogger(__name__)

# What the API takes: a bigger one is not even read
MAX_PICTURE_BYTES = 10 * 1024 * 1024


def accept_in_time(expires_at: str | None) -> str:
    """Ask a winner to accept. With the time left: the bot can write this well after the round closed."""
    return "Accept it before it goes back to the queue" + (f" {countdown(expires_at)}" if expires_at else "")


def _is_new(at: datetime) -> bool:
    """What the backend or the bot says of it can be on its way."""
    return discord.utils.utcnow() - at < timedelta(minutes=1)


def _has_button(message: discord.Message, custom_id: str) -> bool:
    return any(
        (getattr(one, "custom_id", None) or "").startswith(custom_id)
        for row in message.components for one in getattr(row, "children", ())
    )


def _says_who_is_paid(message: discord.Message) -> bool:
    """Every message that asks for the gold since an admin took the order has the button of whoever had paid before, while they can
    say it."""
    return _has_button(message, "payment:already:") or any(embed.title == ANOTHER_ONE for embed in message.embeds)


def _says_to_wait(message: discord.Message) -> bool | None:
    """Does a message of the payment ticket of a seat say that its gold is not sent yet? None: it is about something else."""
    for embed in message.embeds:
        steps = next((field.value for field in embed.fields if field.name == HOW_TO_PAY), None)
        if embed.title in (WAIT_WITH_THE_GOLD, SEAT_IS_FREE) or steps:
            return embed.title == WAIT_WITH_THE_GOLD or (steps or "").startswith(NOT_YET)
    return None


def _paid_until_now(order: dict) -> str | None:
    """The advertiser whom the ticket of an order can still say to pay, if an admin collects it. Not if they have its gold, nor once
    its customer said that they paid the admin."""
    who = order.get("collected_by")
    if not who or not who["until"] or who["has"] or not (who["can_say_paid"] or order.get("gold_paid")):
        return None
    return None if _is_new(datetime.fromisoformat(who["until"]).replace(tzinfo=timezone.utc)) else who["name"]


def _page_of(order_number: str) -> str:
    return f"[the page of the order]({Config.FRONTEND_URL}/lookup?order={order_number})"


def my_orders() -> str:
    """The page where a booster answers for an order and follows it, and whoever leads a team invites and starts, for a message."""
    return link("/booster/orders")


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
            f"{member.mention} {text}: {Config.FRONTEND_URL}/booster/orders",
            allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=[member]),
            delete_after=seconds_left(expires_at),
        )
        return True
    except discord.HTTPException as e:
        logger.warning("Could not call %s in the orders channel: %s", member.id, e)
        return False if isinstance(e, discord.Forbidden) else None


def invite_without_ticket() -> str:
    """Where a leader builds their team while the ticket is not open. Discord can refuse it, and then the bot tries again by
    itself. A server without a category for the tickets has none."""
    if not Config.TICKET_CATEGORY_ID:
        return f"Invite your team in {my_orders()}."
    return f"Your ticket is on its way. Until then, invite your team in {my_orders()}."


def add_what_to_do(embed: discord.Embed, order: dict) -> None:
    """What an order is, for the private messages of whoever does it or leads its team."""
    embed.add_field(name="Service", value=as_text(order["service_name"]), inline=True)
    embed.add_field(name="Your Payout", value=payout_each(order["booster_earnings"], order.get("required_boosters", 1)), inline=True)
    embed.add_field(name="Region", value=region_and_faction(order["region"], order["faction"]), inline=True)
    embed.add_field(name="Character", value=as_text(f"{order['character_name']}-{order['character_realm']}"), inline=False)
    add_what_was_asked(embed, order)


def build_pending_dm_embed(order: dict) -> discord.Embed:
    """DM for the winner of a solo roll, who still has to accept the order."""
    number = order["order_number"]
    embed = discord.Embed(**looks.heading("roll_won", "You Won the Roll"), description=f"Order **{number}**. {accept_in_time(order['invitation_expires_at'])}.")
    add_what_to_do(embed, order)
    add_page(embed, "/booster/orders", "Accept or decline in {}")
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


# What the bot writes once in each wait of a support ticket. It reads them back: they are all that it has after a restart.
CLOSES_AT = re.compile(r"closes automatically <t:(\d+):R>")
STILL_WAITING = "This ticket is still waiting for an answer"
NOT_SAVED = "The transcript could not be saved, so this ticket stays open"
NOT_THEIRS = "Only whoever opened this ticket or an admin can close it."
# The first message of a ticket, to who opened it. It said Welcome until 2026-12-31, and a ticket can be open for long
GREETS = re.compile(r"(?:Hello|Welcome) <@!?(\d+)>")
# Seconds that somebody who asks for a ticket waits, if the bot is still reading the ones from before it started.
WAIT_FOR_THE_OTHERS = 30
# The check runs every half an hour, so a warning can be this late when nothing went wrong.
LATE = timedelta(minutes=30)
# Seconds between one try and the next one to write the line of a ticket that is not there any more: the website can be starting again.
TRIES_AGAIN = (10, 60, 300)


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
        self._reads_tickets: asyncio.Task | None = None  # the ones that were open before the bot started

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
        self._reads_tickets = asyncio.create_task(self._reconstruct_tickets())

    async def _reconstruct_tickets(self):
        """Reconstruct active_tickets from existing ticket channels after restart. One that does not say whose it is stays out: whoever was only
        added to it can open their own."""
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
            try:
                opened_by = await self._who_opened(channel)
            except (discord.HTTPException, aiohttp.ClientError, OSError) as e:  # also a lost connection: the other tickets do not wait for it
                logger.warning("[Tickets] Could not read who opened %s: %s", channel.mention, e)
                continue
            if opened_by:
                self.active_tickets.setdefault(opened_by, channel.id)  # they can have opened one since the bot started
                recovered += 1

        if recovered:
            logger.info("[Tickets] Recovered %d active ticket(s) from channel scan", recovered)

    @app_commands.command(name="ticket", description="Ask us anything")
    @app_commands.checks.cooldown(1, 30.0)
    @app_commands.describe(reason="Reason for creating the ticket")
    async def create_ticket(self, interaction: discord.Interaction, reason: str = "General Support"):
        await interaction.response.defer(ephemeral=True)
        if self._reads_tickets:
            await asyncio.wait([self._reads_tickets], timeout=WAIT_FOR_THE_OTHERS)  # one of them can be theirs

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
        except discord.HTTPException as e:  # its category is full, for example, or the bot has no permission
            logger.warning("[Tickets] Could not open a support ticket for %s: %s", interaction.user.id, e)
            is_told = await self._tell_no_ticket(interaction, reason)
            await interaction.followup.send(
                "Your ticket could not be opened. "
                + ("The admins know it and will write to you." if is_told else "Please write to an admin."),
                ephemeral=True
            )
            return

        self.active_tickets[interaction.user.id] = channel.id

        # Send welcome message in ticket
        embed = discord.Embed(
            title="Support Ticket",
            description=f"Hello {interaction.user.mention},\n\nAn admin or a booster will answer you here.",
            color=discord.Color.blue()
        )
        embed.add_field(name="Reason", value=as_text(reason, FIELD), inline=False)
        embed.add_field(
            name="Information",
            value=(
                "Tell us as much as you can:\n"
                "- The number of your order, if it is about one\n"
                "- Your character and its realm\n"
                "- A screenshot, if it helps"
            ),
            inline=False
        )
        # Discord shows the same buttons to everybody who reads this
        embed.add_field(name="Closing It", value="You or an admin can, with **Close Ticket** or `/close-ticket`.", inline=False)
        hours = Config.TICKET_INACTIVE_HOURS
        if hours > 0 and category:
            embed.add_field(
                name="When It Closes",
                value=(
                    f"If we have answered and nobody writes here for {counted(hours, 'hour')}, this ticket closes by itself. "
                    f"We mention you {hours / 2:g} hours before. It does not close while you wait for our answer."
                ),
                inline=False,
            )

        view = TicketControlView(self)
        await channel.send(embed=embed, view=view)

        # Ping staff
        staff_ping = ""
        if Config.ADMIN_ROLE_ID:
            staff_ping = f"<@&{Config.ADMIN_ROLE_ID}>"
        await channel.send(f"{staff_ping} New ticket from {interaction.user.mention}")

        await interaction.followup.send(
            f"Your ticket is open: {channel.mention}",
            ephemeral=True
        )

    @staticmethod
    async def _tell_no_ticket(interaction: discord.Interaction, reason: str) -> bool:
        """Somebody asked for help and has no ticket: the admins hear it where they read their alerts. False if nobody can."""
        channel = interaction.guild.get_channel(Config.alerts_channel_id())
        if not channel:
            logger.warning("[Tickets] Nowhere to call the admins about the ticket of %s", interaction.user.id)
            return False
        embed = discord.Embed(
            title="A Support Ticket Could Not Be Opened",
            description=(
                f"{interaction.user.mention} asked for one and has nowhere to write: talk to them. Its category may be full (Discord "
                "takes 50 channels in each one), or the bot may be without permission."
            ),
            color=discord.Color.red(),
        )
        embed.add_field(name="Reason", value=as_text(reason, FIELD), inline=False)
        try:
            await channel.send(
                f"<@&{Config.ADMIN_ROLE_ID}>" if Config.ADMIN_ROLE_ID else None, embed=embed,
                allowed_mentions=discord.AllowedMentions(everyone=False, roles=True, users=False),
            )
        except discord.HTTPException as e:
            logger.warning("[Tickets] Could not call the admins about the ticket of %s: %s", interaction.user.id, e)
            return False
        return True

    @app_commands.command(name="close-ticket", description="Close this support ticket, if you opened it")
    @app_commands.guild_only()
    @app_commands.checks.cooldown(2, 15.0)
    async def close_ticket(self, interaction: discord.Interaction):
        # After a restart, active_tickets only has the ones that say who opened them
        if interaction.channel.id not in self.active_tickets.values() and not self.is_support_ticket(interaction.channel):
            await interaction.response.send_message(
                "This is not a ticket channel.",
                ephemeral=True
            )
            return
        if not await self.lets_close(interaction):
            return

        await interaction.followup.send("Closing ticket...", ephemeral=True)
        self.start_closing(self.close_ticket_channel(interaction.channel, interaction.user))

    async def _who_opened(self, channel: discord.TextChannel) -> int | None:
        """Its first message greets them (create_ticket). Whoever was added later has a permission too, so that alone does not say it."""
        async for message in channel.history(limit=5, oldest_first=True):
            greeted = GREETS.match(message.embeds[0].description or "") if message.author == self.bot.user and message.embeds else None
            if greeted:
                return int(greeted[1])
        asking = self._who_asks(channel)
        return asking[0].id if len(asking) == 1 else None

    async def can_close(self, member: discord.Member, channel: discord.TextChannel) -> bool:
        """Whoever opened it, or an admin. The boosters answer in it, and what is said there can be about one of them."""
        return can_act_as(member) or member.id == await self._who_opened(channel)

    async def lets_close(self, interaction: discord.Interaction) -> bool:
        """Can whoever asks close this ticket? If not, they read why. It is answered first: Discord waits three seconds, and it can take longer
        to give the first messages."""
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            why = None if await self.can_close(interaction.user, interaction.channel) else NOT_THEIRS
        except discord.HTTPException as e:
            logger.warning("[Tickets] Could not read who opened %s: %s", interaction.channel.mention, e)
            why = "Discord does not answer. Try again in a minute."
        if why:
            await interaction.followup.send(why, ephemeral=True)
        return not why

    async def _write_down(
        self, channel: discord.TextChannel, opened_by: int | None, closed_by: discord.User | None, transcript: str | None, why: str | None = None,
    ) -> None:
        """The line of the Audit Log about a ticket that is not there any more. `why`: nobody closed it. Nothing in Discord remembers it now, so
        the website is asked again if it does not answer, and writes each channel once. The log says it from the first time, because the bot can
        stop while it waits."""
        ticket = {
            "channel_id": str(channel.id), "opened_by": str(opened_by) if opened_by else None, "closed_by": str(closed_by.id) if closed_by else None,
            "why": why, "transcript": transcript,
        }
        for tried, wait in enumerate((*TRIES_AGAIN, None)):
            answer = await self.bot.shared_api.ticket_closed(ticket)
            if answer and "error" not in answer:
                if tried:
                    logger.info("[Tickets] The Audit Log has now that %s closed", channel.mention)
                return
            if answer or wait is None:
                break
            if not tried:
                logger.warning(
                    "[Tickets] The website does not answer, so the Audit Log does not have yet that %s closed. It is asked again", channel.mention,
                )
            await asyncio.sleep(wait)
        logger.warning("[Tickets] The Audit Log does not have that %s closed", channel.mention)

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
                opened_by = await self._who_opened(channel)
                saved = await self._save_transcript(channel, closed_by)
                if saved is False:
                    await channel.send(f"{NOT_SAVED}. Check the transcript channel and close it again.")
                    return
                embed = discord.Embed(
                    title="🔒 Ticket Closed",
                    description=f"This ticket was closed by {closed_by.mention}",
                    color=discord.Color.red()
                )
                embed.add_field(name="Transcript", value=self._transcript_text(saved), inline=False)
                embed.set_footer(text="This channel will be deleted in 5 seconds.")
                await channel.send(embed=embed)

                await asyncio.sleep(5)
                if await self._delete_ticket(channel, f"Ticket closed by {closed_by}"):
                    await self._write_down(channel, opened_by, closed_by, saved)
        except discord.HTTPException as e:
            logger.error("[Tickets] Could not close %s: %s", channel.mention, e)

    async def _save_transcript(self, channel: discord.TextChannel, closed_by: discord.User) -> str | Literal[False] | None:
        """Where it was saved, False if it should have been and was not, None if this server keeps none."""
        utilities_cog = self.bot.get_cog("UtilitiesCog")
        if not utilities_cog:
            return False if Config.TRANSCRIPT_CHANNEL_ID else None
        return await utilities_cog.save_transcript(channel, closed_by)

    @staticmethod
    def _transcript_text(saved: str | None) -> str:
        return "A transcript has been saved." if saved else "This server keeps no transcripts: this conversation is deleted."

    async def _delete_ticket(self, channel: discord.TextChannel, reason: str) -> bool:
        """False if Discord does not let it: it is still theirs."""
        try:
            await channel.delete(reason=reason)
        except discord.NotFound:
            pass
        except discord.HTTPException as e:
            logger.warning("[Tickets] Could not delete %s: %s", channel.mention, e)
            return False
        for user_id, channel_id in list(self.active_tickets.items()):
            if channel_id == channel.id:
                del self.active_tickets[user_id]
        return True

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
            if not message.author.bot or text in QUICK_REPLIES or text.startswith(PAYMENT_INFO):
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
                opened_by = await self._who_opened(channel)
                saved = await self._save_transcript(channel, self.bot.user)
                if saved is False:
                    if not wait.not_saved:
                        await self._call_the_admins(channel, f"{NOT_SAVED}. Check the transcript channel.")
                    return
                embed = discord.Embed(
                    title="🔒 Ticket Closed",
                    description=f"Nobody has written here for {counted(Config.TICKET_INACTIVE_HOURS, 'hour')}.",
                    color=discord.Color.orange()
                )
                embed.add_field(name="Transcript", value=self._transcript_text(saved), inline=False)
                embed.set_footer(text="This channel will be deleted in 60 seconds. Write here to keep it open.")
                await channel.send(embed=embed)

                await asyncio.sleep(60)
                if (await self._read_wait(channel)).since > wait.since:
                    await channel.send("Somebody wrote here: this ticket stays open.")
                    return
                if await self._delete_ticket(channel, "Auto-closed due to inactivity"):
                    await self._write_down(channel, opened_by, None, saved, f"Nobody wrote in it for {counted(Config.TICKET_INACTIVE_HOURS, 'hour')}")
        except discord.HTTPException as e:
            logger.warning("[InactiveTickets] Could not close %s: %s", channel.mention, e)  # the next check tries again


class TicketControlView(discord.ui.View):
    def __init__(self, cog):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(label="Close Ticket", style=discord.ButtonStyle.danger, emoji="🔒", custom_id="close_ticket_btn")
    async def close_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self.cog.lets_close(interaction):
            return

        embed = discord.Embed(
            title="Close Ticket?",
            description="Are you sure you want to close this ticket?",
            color=discord.Color.orange()
        )
        view = ConfirmCloseView(self.cog, interaction.channel)
        await interaction.followup.send(embed=embed, view=view, ephemeral=True)

    @discord.ui.button(label="Add User", style=discord.ButtonStyle.secondary, emoji="➕", custom_id="add_user_btn")
    async def add_user(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not can_act_as(interaction.user, "BOOSTER_ROLE_ID"):
            await interaction.response.send_message(str(RoleNeeded("Booster", "add somebody to a ticket")), ephemeral=True)
            return
        modal = AddUserModal(interaction.channel)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Quick Replies", style=discord.ButtonStyle.primary, emoji="💬", custom_id="canned_responses_btn")
    async def canned_responses(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not can_act_as(interaction.user, "BOOSTER_ROLE_ID"):
            await interaction.response.send_message(str(RoleNeeded("Booster", "use the quick replies")), ephemeral=True)
            return

        view = CannedResponsesView(interaction.channel, self.cog.bot.shared_api)
        await interaction.response.send_message("Choose a quick reply:", view=view, ephemeral=True)


# How the quick reply of a payment starts. The rest is of the orders of whoever asks.
PAYMENT_INFO = "**Payment Information**"


async def payment_info(api, channel: discord.TextChannel) -> str | None:
    """Whom to pay for each order of this ticket that waits for its payment. None if there is none.

    The boosters read the support tickets too: the code of the payment is on the page of the order, and not here.
    """
    number = order_of_ticket(channel.name)
    if number and not is_of(channel, (await api.get_order(number) or {}).get("created_at")):
        number = None  # it has that name from another order
    numbers = [number] if number else [
        order["order_number"] for person in TicketsCog._who_asks(channel)
        for order in await api.list_orders(status="pending", customer_discord_id=str(person.id))
    ]
    lines = []
    for number in numbers[:5]:
        payment = await api.get_payment(number) or {}
        if who_has_it(payment):  # no admin has anything to check yet
            lines.append(f"• Order **{number}**: {IT_WAS_PAID}")
        elif payment.get("is_sent"):
            lines.append(f"• Order **{number}**: its payment was marked as sent. An admin is checking it")
        elif payment.get("left"):
            to = f"trade **{payment['left']:,}g** to {receiver(payment['pay_to'])}" if payment.get("pay_to") else \
                f"**{payment['left']:,}g**. An admin will tell you here which character receives it"
            lines.append(f"• Order **{number}**: {to}. Its code and the next steps are on {Config.FRONTEND_URL}/lookup?order={number}")
    return f"{PAYMENT_INFO}\n\n" + "\n".join(lines) if lines else None


class CannedResponsesView(discord.ui.View):
    """View with canned response options."""

    RESPONSES = {
        "payment_info": {"label": "Payment Info", "emoji": "💰"},  # payment_info writes it
        "eta": {
            "label": "Time",
            "emoji": "⏱️",
            "message": "**How Long It Takes**\n\n"
                       "It depends on the service: its page on the website says about how long it lasts, if we know it. Your booster can tell "
                       "you more once they start."
        },
        "requirements": {
            "label": "Requirements",
            "emoji": "📋",
            "message": "**Before Your Boost**\n\n"
                       "Please:\n"
                       "• Be there at the time that you asked for\n"
                       "• Keep your private messages of Discord open: we write to you there\n\n"
                       "Ask us here if you have any question."
        },
        "starting_soon": {
            "label": "Starting Soon",
            "emoji": "🚀",
            "message": "**Your boost is about to start.**\n\n"
                       "Please:\n"
                       "• Log into your character\n"
                       "• Be ready to accept a group invite\n"
                       "• Look at this ticket: your booster writes to you here"
        },
        "completed": {
            "label": "Completed",
            "emoji": looks.ORDER["completed"].icon,
            "message": "**Your boost is completed.**\n\n"
                       "Thank you for choosing us. You can leave a review on the page of your order.\n\n"
                       "If you need anything else, write here, or open another ticket later with `/ticket`."
        },
        "need_info": {
            "label": "Need More Info",
            "emoji": "❓",
            "message": "**We Need to Know More**\n\n"
                       "To go on with your order, please tell us:\n"
                       "• Your character and its realm\n"
                       "• When you can play\n"
                       "• What else you want us to know"
        }
    }

    def __init__(self, channel, api):
        super().__init__(timeout=60)
        self.channel = channel
        self.api = api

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
            await interaction.response.defer(ephemeral=True)
            text = response.get("message")
            if key == "payment_info":
                try:
                    text = await payment_info(self.api, self.channel)
                except Exception as e:
                    logger.error("[Tickets] Could not read the payments of %s: %s", self.channel.mention, e)
                    await interaction.followup.send(NO_ANSWER, ephemeral=True)
                    return
            if not text:
                await interaction.followup.send("Nobody in this ticket has an order that waits for its payment.", ephemeral=True)
                return
            await self.channel.send(text, suppress_embeds=True)
            await interaction.followup.send(f"Sent: {response['label']}", ephemeral=True)
        return callback


QUICK_REPLIES = {reply["message"] for reply in CannedResponsesView.RESPONSES.values() if "message" in reply}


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
        label="User ID or Mention",
        placeholder="123456789012345678 (right-click them, Copy User ID) or <@123456789012345678>",
        required=True
    )

    async def on_submit(self, interaction: discord.Interaction):
        # A form gives what was typed: @name is only text, and Discord finds nobody by it.
        written = re.fullmatch(r"(?:<@!?)?(\d{17,20})>?", self.user_id.value.strip(), re.ASCII)
        if not written:
            await interaction.response.send_message(
                "Write the ID of the user, or a mention like `<@123456789012345678>`. A name does not work.", ephemeral=True,
            )
            return
        # Discord waits three seconds for the answer, and it can take longer to say who they are
        await interaction.response.defer(ephemeral=True)
        try:
            # The list of members of the bot can be without them after a restart
            member = interaction.guild.get_member(int(written[1])) or await interaction.guild.fetch_member(int(written[1]))
            await self.channel.set_permissions(member, read_messages=True, send_messages=True, attach_files=True)
            await self.channel.send(f"Added {member.mention} to this ticket.")
            answer = "They can read this ticket and write in it now."
        except discord.HTTPException as e:
            logger.warning("[Tickets] Could not add %s to %s: %s", written[1], self.channel.mention, e)
            if e.status in (400, 404):  # a number that is too big for an ID is a 400
                answer = "User not found in this server."
            elif e.status == 403:
                answer = "Discord does not let me add somebody to this ticket."
            else:
                answer = "Discord does not answer. Try again in a minute."
        await interaction.followup.send(answer, ephemeral=True)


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
            "The bot started again, and this roll is not here any more. It comes back in a moment if the order is still Rolling. If it does not, "
            "tell us with `/ticket`.",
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
            is_solo = self.order.get("required_boosters", 1) == 1  # a team is only for the boosters
            if not (any(role.id == Config.BOOSTER_ROLE_ID for role in member.roles) or is_solo and has_admin_role(member)):
                await interaction.response.send_message(str(RoleNeeded("Booster", "roll for orders")), ephemeral=True)
                return

        # Quick check if already rolled. The round says who did: this message may go on to the next one.
        if any(roll["discord_id"] == str(interaction.user.id) for roll in self.rolls):
            await interaction.response.send_message(
                "You have already rolled for this order.",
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
            await interaction.followup.send(f"Your roll was not saved. {NO_ANSWER}", ephemeral=True)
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
        await interaction.followup.send(f"You rolled {roll_value} as {ROLE_LABELS[role]}.", ephemeral=True)

        # Send public announcement. The first roll starts the countdown to the deadline the API stored.
        if len(all_rolls) == 1:
            note = f"The roll closes {countdown(result['roll_ends_at'])}." if result.get("roll_ends_at") else ""
        else:
            note = f"({len(all_rolls)} boosters in the roll)"
        msg = await interaction.channel.send(
            f"🎲 {with_role(f'**{as_text(interaction.user.display_name)}**', role)} rolled **{roll_value}**. {note}".rstrip(),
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
        await interaction.response.defer()
        await self.decide(interaction, interaction.message, "accepted")

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.danger, custom_id="assignment:decline")
    async def decline_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        message = interaction.message
        await ask_if_sure(interaction, self.api, looks.QUESTIONS["declineOrder"], lambda answered: self.decide(answered, message, "declined"))

    async def decide(self, interaction: discord.Interaction, message: discord.Message, action: str) -> bool:
        """`message` is the one with the buttons. False if nobody knows the answer, and it can be pressed again."""
        order_number = order_number_from_dm(message)
        if not order_number:
            await interaction.followup.send("This message is no longer linked to an order.", ephemeral=True)
            return True

        answer = self.api.accept_assignment if action == "accepted" else self.api.decline_assignment
        result = await answer(order_number, str(interaction.user.id))
        if not result:
            await interaction.followup.send(NO_ANSWER, ephemeral=True)
            return False
        if "error" in result:
            reason = result["error"]
            if reason in NOTHING_TO_ANSWER:
                reason = (
                    "This order is no longer waiting for your answer: you already gave it, "
                    "your time ran out, or it was given to another booster."
                )
            await interaction.followup.send(reason, ephemeral=True)
            await message.edit(view=None)
            return True
        await message.edit(content=answer_text(order_number, action), view=None)
        return True


def cancellation_reason(order: dict) -> str | None:
    """Why an order was cancelled, as the customer reads it. None if nobody said it."""
    if order.get("payment_expired"):
        return "The payment did not arrive in time."
    return as_text(order.get("cancel_reason") or "", FIELD) or None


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
            **looks.heading("completed", "Order Completed"),  # everybody was paid, or the order had nothing to pay
            description=f"Order **{number}** is completed, and nothing is left to pay. This ticket will be deleted in 30 seconds.",
        ), 30, f"Order {number} completed, with nothing left to pay"
    embed = discord.Embed(
        **looks.heading("cancelled", "Order Cancelled"), description=f"Order **{number}** has been cancelled.\n\nThis ticket will be deleted in 60 seconds.",
    )
    reason = cancellation_reason(order)
    if reason:
        embed.add_field(name="Reason", value=reason, inline=False)
    return embed, 60, f"Order {number} cancelled"


# For the choices of /booster track
STAGES = {value: f"{icon} {name}" for value, (name, icon) in looks.STAGES.items()}

# How long ago an order can have started for the bot to open a ticket that it does not have. An older one comes from a file
# or from before the bot opened them, or somebody closed it.
TICKET_MISSED = timedelta(days=7)
# How long the bot waits to try a ticket again that Discord did not let it open: somebody has to give it the permission first.
TRY_AGAIN = timedelta(minutes=10)


def started_lately(order: dict) -> bool:
    started = order.get("started_at")
    return bool(started) and datetime.now(timezone.utc) - datetime.fromisoformat(started).replace(tzinfo=timezone.utc) < TICKET_MISSED


def _state_of(order: dict) -> str:
    """While its team is built, how far that is says more than the state of the order, as in My Orders on the web."""
    is_built = order["status"] == "confirmed" and order.get("required_boosters", 1) > 1
    return is_built and order.get("assembly_status") or order["status"]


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
        # Order number -> held by whoever opens its ticket now. It is gone when nobody needs it.
        self._opening: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()
        self._cleanup_tasks: set[asyncio.Task] = set()  # Delayed deletions of roll messages and tickets
        # Paid order -> its booster, who was not in the server: they start it on the web, or the bot does if they join
        self._not_here: dict[str, str] = {}
        self._seen_tickets: set[str] = set()  # Orders whose ticket was seen: if it is gone, somebody closed it
        self._missing_tickets: set[str] = set()  # Orders that had no ticket in the last check
        self._no_way: dict[str, tuple] = {}  # What Discord did not let the bot do with the ticket of an order
        self._closing_payments: set[int] = set()  # Payment tickets that say that they will be deleted
        self._ending: set[int] = set()  # Tickets that wait to be deleted now
        self._told_end: set[int] = set()  # Tickets that say already that they will be deleted
        self._with_button: set[int] = set()  # Payment tickets where the customer can say that they sent the gold
        self._says_who_is_paid: set[int] = set()  # And the ones that say that an admin is paid now, and not the advertiser
        self._waits: dict[int, bool] = {}  # Of a seat of a run: does it say to wait with the gold? As it was the last time that it was read
        self._told_no_ticket: set[str] = set()  # Orders whose ticket cannot be opened, and the admins know it
        self._refused_at: dict[str, datetime] = {}  # When Discord did not let the bot open the ticket of an order
        # (order, winner, invitation) of the rounds whose winner was already told
        self._closed_rounds: set[tuple] = set()
        # Orders the channel still offered when the bot started, and that nobody has shown again
        # or closed since. None until the channel is read.
        self._left_open: set[str] | None = None
        self.check_orders_task.start()
        self.check_cancellations_task.start()
        self.check_stale_payout_tickets_task.start()
        self.check_payment_tickets_task.start()

    async def cog_load(self):
        """The buttons of the DMs sent before a restart keep working."""
        self.bot.add_view(AssignmentDecisionView(self.api))

    def cog_unload(self):
        for view in self._active_roll_views.values():
            view.stop()
        for task in self._cleanup_tasks:
            task.cancel()
        self.check_stale_payout_tickets_task.cancel()
        self.check_payment_tickets_task.cancel()
        self.check_orders_task.cancel()
        self.check_cancellations_task.cancel()

    @tasks.loop(seconds=15)
    async def check_orders_task(self):
        """Background task to check for confirmed orders and post them for roll or start pre-assigned orders."""
        if not server(self.bot):
            return  # what this pass could not show would be taken as done: the next one that can, does it
        try:
            # An unclaimed order goes on rolling for hours. Each one the list leaves out is read on its own.
            await self.catch_up_rounds(await self.api.list_orders(status="rolling", limit=200))
            # Get all confirmed orders
            orders = await self.api.list_orders(status="confirmed")
            logger.info("[OrderCheck] Found %s confirmed orders", len(orders))
            await self.follow_pending_winners(orders)

            # Together: each payment ticket waits before it is deleted
            await asyncio.gather(*(self._attend(order) for order in orders))
            await self.follow_tickets(await self.api.list_orders(status="in_progress", limit=500))
        except discord.HTTPException as e:
            logger.error("[OrderCheck] Discord error: %s", e, exc_info=True)
        except Exception as e:
            logger.error("[OrderCheck] Error: %s", e, exc_info=True)

    async def _attend(self, order: dict) -> None:
        try:
            await self._attend_paid_order(order)
        except Exception as e:  # the next pass tries it again, and the others go on
            logger.error("[OrderCheck] Could not attend %s: %s", order["order_number"], e, exc_info=True)

    async def _attend_paid_order(self, order: dict) -> None:
        """Start a paid order that has its booster, or offer it."""
        number, guild = order["order_number"], server(self.bot)
        if not guild:
            logger.warning("[OrderCheck] Discord does not show the server now. GUILD_ID: %s", Config.GUILD_ID)
            return

        # Somebody has it already
        if order.get("booster_id"):
            # A roll winner on a group is recruiting, even after a bot restart.
            if order.get("required_boosters", 1) > 1:
                self._in_the_background(self._back_to_its_team(guild, order))
                return
            # A solo winner has to accept first: follow_pending_winners waits for it. And if an admin took the
            # order back, only its booster starts it again.
            if order.get("pending_acceptance"):
                # An admin can have sent it back to be paid meanwhile, and its ticket would go on asking for the gold.
                self._in_the_background(self._close_payment_ticket(
                    guild, order,
                    "The booster who won the roll has to accept your order. A new ticket will be created when a booster is assigned.",
                ))
                return
            if order.get("sent_back"):
                return
            booster_id = order.get("booster_discord_id")
            is_away = self._not_here.get(number) == booster_id and not self._in_server(guild, booster_id)
            if is_away or self.is_opening(number):  # /admin assign may be opening its ticket
                return
            await self.start_assigned_order(guild, order)
            return

        # No booster assigned - post for roll
        if number in self.posted_orders:
            logger.debug("[OrderCheck] Skipping %s - already posted", number)
            return
        if number in (self._left_open or ()):
            return  # Its last round has to end first, or the channel would offer the order twice

        logger.info("[OrderCheck] Posting order %s for roll...", number)
        logger.debug("[OrderCheck] Guild found: %s, Channel: <#%s>", guild.name, Config.ORDER_CHANNEL_ID)

        if await self._close_payment_ticket(
            guild, order,
            "Your order is now being posted for boosters. A new ticket will be created when a booster is assigned.",
        ):
            order = await self._read_again(order)
            if not order:
                return

        async with self._publish_lock:
            if await self.post_order_for_roll(guild, order):
                self.posted_orders.add(number)
        logger.info("[OrderCheck] Successfully posted order %s for roll", number)

    async def start_assigned_order(self, guild: discord.Guild, order: dict) -> None:
        """An order that had its booster before it was paid starts as soon as it is, with its ticket."""
        number, ticket_channel = order["order_number"], None
        async with self.opening_ticket(number):  # before the first wait: /admin assign can begin meanwhile
            booster = await self._member(guild, order.get("booster_discord_id"))
            if not booster:
                logger.warning("[OrderCheck] Could not find booster for pre-assigned order %s", number)
                self._not_here[number] = order.get("booster_discord_id")
                return
            # The API starts it only if it can: an admin can have changed it since the list was read.
            if not await self.api.update_order(number, {"status": "in_progress"}):
                return
            now = await self.api.get_order(number)
            if not now or now["status"] != "in_progress":
                return
            has_it = now.get("booster_discord_id") == order["booster_discord_id"]
            try:
                ticket_channel = await self.match_ticket(
                    guild, now, booster if has_it else await self._member(guild, now.get("booster_discord_id")),
                )
            except discord.HTTPException as e:  # it has started already: they hear it, and follow_tickets opens the ticket
                logger.warning("[OrderCheck] Could not match the ticket of %s: %s", number, e)
        self.posted_orders.add(number)
        if not has_it:
            return  # an admin gave it to them just now, and the backend tells them

        # Only the bot has the ticket of the booster. The backend tells the customer that it starts.
        await self._dm_ready(booster, now, f"Order **{number}** is paid, and you can start it.", ticket_channel)
        logger.info("[OrderCheck] Started pre-assigned order %s with booster %s", number, booster.id)

    async def _dm_ready(
        self, booster: discord.Member, order: dict, text: str, ticket_channel: discord.TextChannel | None,
    ) -> None:
        """Tell a booster that their order plays, with what it is and where its ticket is."""
        embed = discord.Embed(**looks.heading("assigned", "Order Ready to Start"), description=text)
        add_what_to_do(embed, order)
        add_page(embed, "/booster/orders")
        if ticket_channel:
            embed.add_field(name="Ticket", value=f"Go to {ticket_channel.mention}", inline=False)
        try:
            await booster.send(embed=embed)
        except discord.Forbidden:
            logger.warning("[Assignment] Cannot DM booster for %s - DMs disabled", order["order_number"])
        except discord.HTTPException as e:
            logger.error("[Assignment] Failed to DM booster for %s: %s", order["order_number"], e)

    @staticmethod
    def _payment_ticket(guild: discord.Guild, order: dict) -> discord.TextChannel | None:
        """The ticket where an order was paid, if it is still there: by its id, or by its name if the order has another."""
        if not Config.WFPAYMENT_CATEGORY_ID:
            return None
        return next((
            channel for channel in (saved_channel(guild, order), *named_channels(guild, order, "payment"))
            if channel and channel.category_id == Config.WFPAYMENT_CATEGORY_ID
            and kind_of_ticket(channel, order["order_number"]) == "payment"  # the one of the booster can be there too
        ), None)

    def open_payment_ticket(self, guild: discord.Guild, order: dict) -> discord.TextChannel | None:
        """The same, if it is not one that says already that it is paid and will be deleted."""
        channel = self._payment_ticket(guild, order)
        return channel if channel and channel.id not in self._closing_payments | self._told_end else None

    async def _back_to_its_team(self, guild: discord.Guild, order: dict) -> None:
        """An admin can have sent the order of a team back to be paid, and it is paid now. The ticket of that payment closes, and
        the order has the one of its team again: its stages and its end are told in the one that the API knows."""
        number, saved_id = order["order_number"], order.get("discord_channel_id")
        payment, ticket = self._payment_ticket(guild, order), order_ticket(guild, order)
        # Without an id, its ticket is one that is being opened now, or that nobody was called into (open_ticket)
        if ticket and saved_id and saved_id != str(ticket.id) and not self.is_opening(number):
            if not await self.api.update_order(number, {"discord_channel_id": str(ticket.id)}):
                return  # the next pass tries it again
        if payment:
            await self._close_payment_ticket(
                guild, {**order, "discord_channel_id": str(payment.id)}, "Your team goes on with your order.",
            )

    async def _close_payment_ticket(self, guild: discord.Guild, order: dict, what_now: str) -> bool:
        """The payment is confirmed: say it in its ticket, once, wait and delete it. True if it waited, also if it failed
        then."""
        number, waited = order["order_number"], False
        channel = self._payment_ticket(guild, order)
        if not channel or channel.id in self._closing_payments:
            return False  # it has none any more, or it is closing already
        self._closing_payments.add(channel.id)
        try:
            if channel.id not in self._told_end:  # or Discord did not let the bot delete it the last time
                await channel.send(embed=discord.Embed(
                    **looks.heading("confirmed", "Payment Confirmed"), description=f"The payment of order **{number}** is confirmed.\n\n{what_now}",
                ))
                self._told_end.add(channel.id)
                waited = True
                await asyncio.sleep(30)
            await channel.delete(reason=f"Payment confirmed for {number}")
            self._told_end.discard(channel.id)
            logger.info("[OrderCheck] Deleted payment ticket for %s", number)
            await self._forget_ticket(number, channel.id)
        except (discord.NotFound, discord.Forbidden) as e:
            logger.warning("[OrderCheck] Cannot delete the payment ticket of %s: %s", number, e)
        except discord.HTTPException as e:
            logger.error("[OrderCheck] Discord error deleting the payment ticket of %s: %s", number, e)
        except Exception as e:
            logger.error("[OrderCheck] Error deleting the payment ticket of %s: %s", number, e)
        finally:
            self._closing_payments.discard(channel.id)
        return waited

    async def _read_again(self, order: dict) -> dict | None:
        """A confirmed order after a wait: an admin can have given it to somebody, or cancelled it, meanwhile.

        None if it is not the same any more, or if it cannot be read: the next pass takes it up with what it is then.
        """
        number = order["order_number"]
        now = await self.api.get_order(number)
        same = (
            now and now["status"] == "confirmed" and not now.get("pending_acceptance")
            and now.get("booster_discord_id") == order.get("booster_discord_id")
            and not self.is_opening(number)  # /admin assign is opening its ticket
        )
        return {**order, **now} if same else None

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

            # Together: each ticket waits before it is deleted
            await asyncio.gather(*(self._attend_cancelled(order) for order in orders))

        except discord.HTTPException as e:
            logger.error("[CancellationCheck] Discord error: %s", e, exc_info=True)
        except Exception as e:
            logger.error("[CancellationCheck] Error: %s", e, exc_info=True)

    async def _attend_cancelled(self, order: dict) -> None:
        """Tell everybody in an order that it is cancelled, and close its ticket. Once: the order says that it was told."""
        try:
            await self._tell_cancelled(order)
        except Exception as e:  # the others go on
            logger.error("[CancellationCheck] Could not attend %s: %s", order["order_number"], e, exc_info=True)

    async def _tell_cancelled(self, order: dict) -> None:
        order_number = order["order_number"]
        order_id = order.get("id")

        # Skip if DM was already sent (persisted in database)
        if order.get("cancellation_dm_sent"):
            return

        # Skip if already processed in this session (local cache)
        if order_number in self.processed_cancellations:
            return

        logger.info("[CancellationCheck] Processing cancellation for %s", order_number)
        reason = cancellation_reason(order)

        guild = server(self.bot)
        if not guild:
            return  # its ticket cannot be seen now: told already, the order would leave it open

        boosters = [order["booster_discord_id"]] if order.get("booster_discord_id") else []
        if order.get("required_boosters", 1) > 1:
            team = await self.api.get_group(order_number)
            if team is None:
                return  # the next pass tells everybody
            boosters = [
                place["discord_id"] for place in team["boosters"] if place["status"] in ("accepted", "active")
            ]
            recruitment_cog = self.bot.get_cog("RecruitmentCog")
            if recruitment_cog:  # nobody has to answer an invitation to it any more
                await recruitment_cog.sync_team(order_number, action="cancel", repost=False)

        # Mark as processed immediately to prevent double processing in this session
        self.processed_cancellations.add(order_number)

        # Process ticket channel cleanup if exists. With an open dispute it stays until that ends
        if not order.get("open_dispute") and (ticket_channel := saved_channel(guild, order)):
            await self._end_ticket(ticket_channel, order)

        # Notify customer via DM
        try:
            customer = await self.bot.fetch_user(int(order["customer_discord_id"]))
            if customer:
                customer_embed = discord.Embed(
                    **looks.heading("cancelled", "Order Cancelled"), description=f"Your order **{order_number}** has been cancelled.",
                )
                customer_embed.add_field(name="Service", value=as_text(order["service_name"]), inline=True)
                if reason:
                    customer_embed.add_field(name="Reason", value=reason, inline=False)
                if who := who_has_it(order):
                    customer_embed.add_field(name="Gold With Your Advertiser", value=comes_back(who), inline=False)
                can_say_it = add_already_paid(customer_embed, order.get("collected_by"), is_cancelled=True)
                add_page(customer_embed, "/services", "Order again in {}")
                customer_embed.set_footer(text="If you have any questions, tell us with /ticket.")
                await customer.send(
                    embed=customer_embed, **({"view": AlreadyPaidView(order_number, order["customer_discord_id"])} if can_say_it else {}),
                )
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
                        **looks.heading("cancelled", "Order Cancelled"), description=f"Your order **{order_number}** has been cancelled.",
                    )
                    booster_embed.add_field(name="Service", value=as_text(order["service_name"]), inline=True)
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

    @check_cancellations_task.before_loop
    async def before_check_cancellations(self):
        await self.bot.wait_until_ready()

    @tasks.loop(seconds=60)
    async def check_payment_tickets_task(self):
        """Every ticket that asks for the gold of an order says whom to pay and has the button that says that it was sent. The messages
        that ask for it bring both: this is for the tickets from before the bot had the button, for the orders that got their price on
        the web, and for the ones that an admin took from their advertiser while the bot was off. The backend says that only once, and also
        that the gold of a seat has to wait, or that it is free again."""
        try:
            guild = server(self.bot)
            if not guild:
                return
            for order in await self.api.list_orders(status="pending", limit=500):
                try:
                    await self._follow_payment_ticket(guild, order)
                except discord.HTTPException as e:  # the next pass tries it again
                    logger.warning("[PaymentTickets] Could not bring the ticket of %s up to date: %s", order["order_number"], e)
        except Exception as e:
            logger.error("[PaymentTickets] Error: %s", e, exc_info=True)

    async def _follow_payment_ticket(self, guild: discord.Guild, order: dict) -> None:
        asks, former, seat = order.get("asks_for_gold"), _paid_until_now(order), order.get("seat")
        # Nobody has anything to do for a seat whose gold was sent, or whose sales are closed
        follows = bool(seat) and (seat["hold"] or seat["can_pay"])
        channel = self.open_payment_ticket(guild, order) if asks or former or follows else None
        if not channel or _is_new(channel.created_at):
            return  # it has none, or its first message is on its way, with all of it
        if follows and self._waits.get(channel.id) != seat["hold"]:
            await self._say_if_it_waits(channel, order)
        # First who is paid: that message brings the button too
        if former and channel.id not in self._says_who_is_paid:
            if await self._has(channel, _says_who_is_paid) or await self._say_who_is_paid(channel, order, former):
                self._says_who_is_paid.add(channel.id)
        if asks and channel.id not in self._with_button:
            if not await self._has(channel, lambda message: _has_button(message, "payment:sent:")):
                await self._give_sent_button(channel, order)
            self._with_button.add(channel.id)

    @staticmethod
    async def _has(channel: discord.TextChannel, which) -> bool:
        async for message in channel.history(limit=None):
            if which(message):
                return True
        return False

    async def _say_if_it_waits(self, channel: discord.TextChannel, order: dict) -> None:
        """Somebody else says that they paid for the last seat, or it is free again. The ticket says it if it said the contrary last."""
        says = False
        async for message in channel.history(limit=None):
            if (said := _says_to_wait(message)) is not None:
                says = said
                break
        if says != order["seat"]["hold"]:
            number = order["order_number"]
            now, payment = await self.api.get_order(number), await self.api.get_payment(number)
            if not now or not payment:
                return  # the next pass asks again
            # It can have changed since the list was read, and the backend says that
            if bool(payment.get("hold")) != says and (what := how_its_payment_is(number, now, payment, None)):
                called, message = what
                await channel.send(called, **message)
                says = not says
        self._waits[channel.id] = says

    async def _say_who_is_paid(self, channel: discord.TextChannel, order: dict, former: str) -> bool:
        """What the backend said when an admin took the order. False if nobody pays now, or the API does not say how it is."""
        number = order["order_number"]
        now, payment = await self.api.get_order(number), await self.api.get_payment(number)  # the list has no date to pay before
        says = how_its_payment_is(number, now, payment, former) if now and payment else None
        if says is None:
            return False
        called, message = says
        await channel.send(called, **message)
        return True

    @staticmethod
    async def _give_sent_button(channel: discord.TextChannel, order: dict) -> None:
        """Nobody is called: they have nothing new to do."""
        number, advertiser = order["order_number"], collector(order)
        then = f"{named(advertiser['name'])} hands your gold to an admin, and your order starts then" if advertiser else "an admin will check it"
        await channel.send(
            embed=discord.Embed(
                title="Sent the Gold?", color=discord.Color.gold(),
                description=(
                    f"When you have made the trade for order **{number}**, press the button: {then}. "
                    f"[Your order page]({Config.FRONTEND_URL}/lookup?order={number}) has it too, and says how to pay and until when."
                ),
            ),
            view=PaymentSentView(number, order["customer_discord_id"]),
        )

    @check_payment_tickets_task.before_loop
    async def before_check_payment_tickets(self):
        await self.bot.wait_until_ready()

    @tasks.loop(seconds=60)
    async def check_stale_payout_tickets_task(self):
        """Close the tickets of the orders that ended, and take off the orders the tickets that are gone."""
        try:
            guild = server(self.bot)
            if not guild:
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
        self._in_the_background(self.close_ended_tickets(guild))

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

        number, category = order["order_number"], guild.get_channel(Config.TICKET_CATEGORY_ID)
        if not category:
            await self._cannot_open(number, "its category is not there")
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

        channel_name = f"order-{number.lower()}"

        try:
            channel = await guild.create_text_channel(
                name=channel_name,
                category=category,
                overwrites=overwrites,
                reason=f"Order ticket for {number} - Booster: {booster.display_name}"
            )
        except discord.Forbidden as e:
            await self._cannot_open(number, e)
            return None
        except discord.HTTPException as e:
            if e.status == 400:  # its category is full: every check tries it again, and only an admin makes room
                await self._tell_no_ticket(number)
            raise
        self._told_no_ticket.discard(number)
        self._refused_at.pop(number, None)
        try:
            await self.introduce_order_ticket(guild, channel, order, booster, customer_id, role)
        except discord.Forbidden as e:  # it is open: whoever tries again finds it, and calls them into it (open_ticket)
            logger.warning("[Assignment] Discord does not let the bot write in the ticket of %s: %s", number, e)
            return None
        return channel

    async def _cannot_open(self, order_number: str, why) -> None:
        """Another try ends the same until an admin does something: the bot tries again later, and not in every check."""
        logger.warning("[Assignment] Discord does not let the bot open the ticket of %s: %s", order_number, why)
        self._refused_at[order_number] = discord.utils.utcnow()
        await self._tell_no_ticket(order_number)

    def was_refused(self, order_number: str) -> bool:
        """Did Discord not let the bot open this ticket, since the bot started?"""
        return order_number in self._refused_at

    def ends_its_roll(self, order_number: str) -> bool:
        """Does the channel of the orders still offer it? Whoever ends its round there opens the ticket of a team, and tells its
        leader that they won."""
        return order_number in self._active_roll_views or order_number in (self._left_open or ())

    def can_try_again(self, order_number: str) -> bool:
        """Discord did not let the bot open this ticket, and an admin can have solved it since then."""
        refused_at = self._refused_at.get(order_number)
        return refused_at is not None and discord.utils.utcnow() - refused_at >= TRY_AGAIN

    async def _tell_no_ticket(self, order_number: str) -> None:
        """The admins hear it once, and not in every check that tries to open it again."""
        if order_number not in self._told_no_ticket and await self.api.no_ticket(order_number):
            self._told_no_ticket.add(order_number)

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
                f"Booster {booster.mention} has been assigned as **Leader** of its team."
                if is_multi
                else f"Booster {booster.mention} has been assigned to this order."
            ),
            color=discord.Color.green()
        )
        embed.add_field(name="Customer", value=customer_mention, inline=True)
        embed.add_field(name="Booster", value=with_role(booster.mention, role), inline=True)
        embed.add_field(name="Service", value=as_text(order["service_name"]), inline=True)
        embed.add_field(name="Character", value=as_text(f"{order['character_name']}-{order['character_realm']}"), inline=True)
        embed.add_field(name="Region", value=region_and_faction(order["region"], order["faction"]), inline=True)
        embed.add_field(name="Total", value=order_price(order), inline=True)
        add_what_was_asked(embed, order)

        if is_multi:  # how many there are is in the message of the team, which changes with it
            embed.add_field(
                name="Next Steps for the Leader",
                value=(
                    f"1. `/invite @booster1 @booster2` invites the {counted(required - 1, 'booster')} that you need. Without names, `/invite` says who can come.\n"
                    "2. `/remove @booster` takes somebody out.\n"
                    "3. `/start` begins the boost, when every place is taken."
                ),
                inline=False,
            )

        await channel.send(embed=embed)
        await channel.send(f"{booster.mention} {customer_mention} This is the ticket of your order.")

        # Post the message of the team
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
        guild = server(self.bot)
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

        self._in_the_background(cleanup())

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

    @staticmethod
    async def _member(guild: discord.Guild, discord_id: str | None) -> discord.Member | None:
        """Somebody in the server. None if they are not in it. It raises discord.HTTPException if Discord does not say."""
        try:
            return guild.get_member(int(discord_id)) or await guild.fetch_member(int(discord_id))
        except (TypeError, ValueError, discord.NotFound):
            return None

    @staticmethod
    def _in_server(guild: discord.Guild, discord_id: str | None) -> discord.Member | None:
        """The same without asking Discord, for the checks: whoever joins the server appears by themselves."""
        return guild.get_member(int(discord_id)) if (discord_id or "").isdigit() else None

    @staticmethod
    def _former_of(order: dict, former_id: str | None = None) -> set[str]:
        """Who had the order and has no business in its ticket now."""
        still = {order.get("booster_discord_id"), order["customer_discord_id"], None}
        return {who for who in {*order.get("former_boosters", ()), former_id} - still if who.isdigit()}

    async def match_ticket(
        self, guild: discord.Guild, order: dict, booster: discord.Member | None, *,
        former_id: str | None = None, role: str | None = None,
    ) -> discord.TextChannel | None:
        """The one ticket of an order for one booster. Its customer, that booster and the admins read it, and nobody who had
        the order before.

        Every way of giving an order to somebody ends here: a roll, the web, a command or the check of the orders. `order`
        is how it is now and `booster` who does it, or None if they are not in the server. Doing it again changes nothing.
        Somebody whom an admin added by hand stays. The caller holds opening_ticket. Returns None if there is no ticket: it
        opens when the order plays, with its booster.
        """
        number, saved_id = order["order_number"], order.get("discord_channel_id")
        channel, others = order_ticket(guild, order), named_channels(guild, order)  # before, it could have two with that name
        for one in others if channel is None or channel in others else [channel, *others]:
            for discord_id in self._former_of(order, former_id):
                await take_out(self.bot, one, discord_id, reason=f"Order {number} was given to another booster")

        plays = order["status"] == "in_progress"
        of_the_payment = self._payment_ticket(guild, order) if plays else None
        # The customer too: they can have joined the server after it was opened
        customer = self._in_server(guild, order["customer_discord_id"]) if plays else None
        outside = [
            who for who in (customer, booster) if who and channel and channel.overwrites_for(who).read_messages is None
        ]
        for who in outside:
            await channel.set_permissions(
                who, read_messages=True, send_messages=True, attach_files=True, reason=f"Order {number} is theirs now",
            )
        if outside and saved_id == str(channel.id):
            if booster in outside:
                await self.introduce_order_ticket(guild, channel, order, booster, int(order["customer_discord_id"]), role)
            else:
                await channel.send(f"{customer.mention} This is the ticket of your order.")
        if booster and (channel or plays):
            channel, _ = await self.open_ticket(guild, order, booster, role)
        if channel:
            self._seen_tickets.add(number)
        if of_the_payment:
            self._in_the_background(self._close_payment_ticket(
                guild, {**order, "discord_channel_id": str(of_the_payment.id)},
                "Your booster has been notified and will start shortly.",
            ))
        return channel

    def _in_the_background(self, work) -> None:
        task = asyncio.create_task(work)
        self._cleanup_tasks.add(task)
        task.add_done_callback(self._cleanup_tasks.discard)

    async def follow_booster(self, order_number: str, former_id: str | None = None) -> bool:
        """An admin named who does an order, or somebody started it: its ticket follows. False if it has to be tried again:
        Discord or the API is not there, or somebody is at it now."""
        guild = server(self.bot)
        if not guild or self.is_opening(order_number):
            return False
        async with self.opening_ticket(order_number):
            order = await self.api.get_order(order_number)
            if not order:
                return False
            # A team has its own way (recruitment.py), and a winner who has not answered has no ticket yet.
            if (
                order.get("required_boosters", 1) == 1 and order.get("booster_discord_id") and not order.get("pending_acceptance")
                and order["status"] not in ("completed", "cancelled")
            ):
                await self.match_ticket(
                    guild, order, await self._member(guild, order["booster_discord_id"]), former_id=former_id,
                    role=await self._rolled_with(order),
                )
        return True

    async def _rolled_with(self, order: dict) -> str | None:
        """The role that the booster of an order won it with. Only the round knows it."""
        winner = (await self.api.get_order_rolls(order["order_number"]) or {}).get("winner") or {}
        return winner.get("role") if winner.get("discord_id") == order.get("booster_discord_id") else None

    @staticmethod
    def _was_closed(guild: discord.Guild, order: dict) -> bool:
        """Did somebody close the ticket of its booster, maybe before the bot was started? The API has its id and it is gone. One from
        before the order started the first time is where it was paid: with another booster it starts again, in the same ticket."""
        saved_id = order.get("discord_channel_id")
        return bool(saved_id) and guild.get_channel(int(saved_id)) is None and is_of(discord.Object(int(saved_id)), order["first_started_at"])

    async def follow_tickets(self, playing: list[dict]) -> None:
        """Bring the tickets up to date when a notice did not arrive, or the bot was off: a ticket that nobody opened,
        whoever has the order and cannot read it, or whoever had it and still can. And a customer who was not in the server."""
        guild = server(self.bot)
        if not guild:
            return
        missing = set()
        for order in playing:
            number, booster_id = order["order_number"], order.get("booster_discord_id")
            if order.get("required_boosters", 1) > 1:
                self._in_the_background(self._back_to_its_team(guild, order))  # it can start as soon as it is paid
                continue
            if not (booster_id or "").isdigit() or self.is_opening(number):
                continue
            channel = order_ticket(guild, order)
            booster, customer = self._in_server(guild, booster_id), self._in_server(guild, order["customer_discord_id"])
            former = self._former_of(order)
            if channel:
                self._seen_tickets.add(number)
                is_known = order.get("discord_channel_id") == str(channel.id)
                behind = (
                    any(not channel.overwrites_for(discord.Object(int(who))).is_empty() for who in former)
                    or booster and not is_known
                    or any(who and channel.overwrites_for(who).read_messages is None for who in (booster, customer))
                    or is_known and self._payment_ticket(guild, order)
                )
            else:
                late = (
                    booster and Config.TICKET_CATEGORY_ID and number not in self._seen_tickets and started_lately(order)
                    and not self._was_closed(guild, order)
                )
                if late:
                    missing.add(number)
                # The notice of who got it opens it, and tells them: it has until the next check to arrive.
                behind = late and number in self._missing_tickets
            asked = (booster_id, tuple(sorted(former)), bool(booster), bool(customer), channel and channel.id)
            if not behind or self._no_way.get(number) == asked and (channel or not self.can_try_again(number)):
                continue
            try:
                if await self.follow_booster(number) and number not in self._seen_tickets:
                    self._no_way[number] = asked  # it still has no ticket, and it would have none in every check
                    logger.warning("[Assignment] The ticket of %s could not be opened: see its category", number)
            except discord.Forbidden as e:
                self._no_way[number] = asked  # it would fail in every check
                logger.warning("[Assignment] Discord does not let the bot match the ticket of %s: %s", number, e)
            except Exception as e:
                logger.error("[Assignment] Could not match the ticket of %s: %s", number, e)
        self._missing_tickets = missing

    async def open_ticket(
        self, guild: discord.Guild, order: dict, booster: discord.Member, role: str | None = None
    ) -> tuple[discord.TextChannel | None, bool]:
        """The ticket of an order, and whether it was opened and announced before the bot restarted."""
        order_number = order["order_number"]
        ticket_channel = order_ticket(guild, order)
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
        lock = self._opening.get(order_number)
        return lock is not None and lock.locked()

    @asynccontextmanager
    async def opening_ticket(self, order_number: str):
        """Only one at a time opens the ticket of an order. Whoever does not want to wait asks is_opening first."""
        lock = self._opening.setdefault(order_number, asyncio.Lock())
        async with lock:
            yield

    async def open_accepted_order(
        self, guild: discord.Guild, order: dict, booster: discord.Member, role: str | None = None
    ) -> discord.TextChannel | None:
        """Open the ticket of an accepted order and tell the booster. The backend tells the customer."""
        order_number, saved_id = order["order_number"], order.get("discord_channel_id")
        before = order_ticket(guild, order)
        ticket_channel = await self.match_ticket(guild, order, booster, role=role)
        if not before or saved_id != str(before.id):  # or it was opened and announced before the bot restarted
            await self._dm_ready(
                booster, order, f"You accepted order **{order_number}**. It is now in progress.", ticket_channel,
            )
        return ticket_channel

    async def announce_assignment_accepted(self, order_number: str, booster_discord_id: str | None) -> bool:
        """The winner accepted: open the ticket, once, and close the roll announcement.

        False while the ticket is not open: the Discord server or the order is
        missing, or another call is opening it and may still fail.
        """
        if order_number in self.accepted_orders:
            return True
        guild = server(self.bot)
        if not guild or self.is_opening(order_number):
            return False

        async with self.opening_ticket(order_number):
            order = await self.api.get_order(order_number)
            if not order:
                return False

            discord_id = booster_discord_id or order.get("booster_discord_id")
            if order["status"] != "in_progress" or order.get("booster_discord_id") != discord_id:
                # A late notice: the order was cancelled, or it has another booster.
                return True

            role = await self._rolled_with(order)
            ticket_channel, booster = None, await self._member(guild, discord_id)
            if booster:
                ticket_channel = await self.open_accepted_order(guild, order, booster, role)
            else:
                # They rolled on the web, or left. There is nobody to open a ticket for.
                logger.warning("[Assignment] Booster %s of %s is not in the server", discord_id, order_number)
            self.accepted_orders.add(order_number)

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
        if not order or not server(self.bot):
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
        guild = server(self.bot)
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

    async def on_assignment_update(
        self, order_number: str, action: str, booster_discord_id: str | None, former_discord_id: str | None = None,
    ) -> bool:
        """React to what a solo winner answered, or that they did not, and to an order that an admin gave to somebody.
        False if it could not be attended."""
        if action == "assigned":
            return await self.follow_booster(order_number, former_discord_id)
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
        guild = server(self.bot)
        channel = guild.get_channel(Config.ORDER_CHANNEL_ID) if guild and Config.ORDER_CHANNEL_ID else None
        if not channel:
            return None
        won, left_open = won_title(""), set()
        try:
            async for message in channel.history(limit=50):
                if message.author != self.bot.user or not message.embeds:
                    continue
                title = message.embeds[0].title or ""
                if number := offered_in(title):
                    left_open.add(number)
                elif title.startswith(won):
                    self._left_waiting[title.removeprefix(won)] = winner_in(message.embeds[0])
        except discord.HTTPException as e:
            logger.warning("[OrderRoll] Could not read the orders channel: %s", e)
            return None
        return left_open

    async def sync_roll(self, number: str, order: dict | None = None) -> bool:
        """Read a round from the API and show it, open or closed. False if it has to be read again."""
        guild = server(self.bot)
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
        guild = server(self.bot)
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
        if message and offered_in(message.embeds[0].title or "") != number:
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
            return order_ticket(guild, order) if is_team else None
        told = (number, winner_id, state.get("invitation_expires_at"))
        if told in self._closed_rounds:
            return order_ticket(guild, order) if is_team else None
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
            return order_ticket(guild, order)
        async with self.opening_ticket(number):
            ticket_channel, already_open = await self.open_ticket(guild, order, leader, role)
        if already_open:
            return ticket_channel
        recruitment_cog = self.bot.get_cog("RecruitmentCog")
        if ticket_channel and recruitment_cog:
            try:
                await recruitment_cog.update_group_embed(order["order_number"], ticket_channel)
            except discord.HTTPException as e:
                logger.warning("[OrderRoll] Could not present the group of %s: %s", order["order_number"], e)
        await self._announce_leader(order, leader, ticket_channel)
        return ticket_channel

    async def _announce_leader(
        self, order: dict, leader: discord.Member, ticket_channel: discord.TextChannel | None
    ) -> None:
        """DM the leader of a team that they won, with their ticket. The backend tells the customer who leads their team."""
        order_number = order["order_number"]
        try:
            leader_embed = discord.Embed(
                **looks.heading("roll_won", "You Won the Roll"),
                description=f"You lead the team of order **{order_number}**, of **{order['required_boosters']}** boosters. "
                            + ("Build it in its ticket." if ticket_channel else invite_without_ticket()),
            )
            add_what_to_do(leader_embed, order)
            add_page(leader_embed, "/booster/orders")
            if ticket_channel:
                leader_embed.add_field(name="Ticket", value=f"Go to {ticket_channel.mention}", inline=False)
            await leader.send(embed=leader_embed)
        except discord.Forbidden:
            logger.warning("[OrderRoll] Cannot DM winner %s - DMs disabled", leader.id)
        except discord.HTTPException as e:
            logger.error("[OrderRoll] Failed to DM winner: %s", e)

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

    @booster_group.command(name="available", description="Say if you take orders now")
    @is_booster_or_admin()
    @app_commands.checks.cooldown(2, 15.0)
    async def toggle_available(self, interaction: discord.Interaction):
        """It changes to the other one each time."""
        await interaction.response.defer(ephemeral=True)

        result = await self.api.toggle_booster_availability(str(interaction.user.id))

        # Record manual override so auto-presence doesn't immediately undo this
        presence_cog = self.bot.get_cog("PresenceCog")
        if presence_cog:
            presence_cog.record_manual_toggle(str(interaction.user.id))

        if await refused(interaction, result):
            return

        is_available = result["is_available"]

        if is_available:
            embed = discord.Embed(
                title="🟢 You Are Available",
                description=(
                    "✓ You are suggested to the admins for the orders that fit you\n"
                    "✓ You are among the first candidates for a team\n"
                    f"✓ Your public profile says **{looks.BOOSTER['available']}**\n"
                    "✓ You can roll for orders in the orders channel"
                ),
                color=discord.Color.green()
            )
        else:
            embed = discord.Embed(
                title="⚫ You Are Unavailable",
                description=(
                    "✗ You are not suggested to the admins. They can still choose you\n"
                    "✗ You are among the last candidates for a team\n"
                    f"✗ Your public profile says **{looks.BOOSTER['unavailable']}**\n"
                    "✓ You can still roll for orders"
                ),
                color=discord.Color.greyple()
            )

        embed.add_field(
            name="For How Long", inline=False,
            value=f"After {lasted(Config.PRESENCE_MANUAL_OVERRIDE_MINUTES)} it follows your status in Discord again. To change it before, use "
                  "`/booster available` again.",
        )

        await interaction.followup.send(embed=embed, ephemeral=True)

    @booster_group.command(name="specialties", description="Say what you boost: Mythic+, raids, PvP...")
    @is_booster_or_admin()
    @app_commands.checks.cooldown(2, 15.0)
    async def say_specialties(self, interaction: discord.Interaction):
        """The list of Settings on the web, with what they have said already chosen."""
        await interaction.response.defer(ephemeral=True)
        await show_specialties(interaction, self.api)

    @booster_group.command(name="my-orders", description="View the orders that you boost")
    @app_commands.checks.cooldown(2, 15.0)
    @is_booster_or_admin()
    async def my_assigned_orders(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        orders = await self.api.get_booster_orders(str(interaction.user.id))
        if await refused(interaction, orders):
            return
        my_orders = [o for o in orders if o["status"] in ("confirmed", "in_progress", "completed")]

        if not my_orders:
            await interaction.followup.send(
                f"You have no orders yet. Look in the orders channel, or in {link('/booster/queue')} on the website.", ephemeral=True)
            return

        embed = discord.Embed(
            title="My Orders",
            color=discord.Color.blue()
        )

        # The ones that wait for their answer are first, as on the web
        for order in sorted(my_orders, key=lambda order: not order["pending_acceptance"])[:10]:
            look = looks.WAITS_FOR_THEM if order["pending_acceptance"] else looks.of(_state_of(order))
            embed.add_field(
                name=f"{look.icon} {order['order_number']}",
                value=(
                    f"**{as_text(order['service_name'])}**\n"
                    f"{as_text(order['character_name'] + '-' + order['character_realm'])}\n"
                    f"Your Payout: {payout_each(order['booster_earnings'], order.get('required_boosters', 1))}\n"
                    f"Status: {look.name}"
                ),
                inline=True
            )

        await interaction.followup.send(embed=embed, ephemeral=True)

    @booster_group.command(name="track", description="Say which stage your order is at")
    @app_commands.checks.cooldown(2, 15.0)
    @is_booster_or_admin()
    @app_commands.describe(
        order_number="Order number",
        step="The stage that it is at now"
    )
    @app_commands.choices(step=[
        app_commands.Choice(name=stage, value=value) for value, stage in STAGES.items()
    ])
    async def update_track(
        self,
        interaction: discord.Interaction,
        order_number: str,
        step: app_commands.Choice[str]
    ):
        """Move an order to another stage."""
        await interaction.response.defer(ephemeral=True)

        order_number = validate_order_number(order_number)
        if not order_number:
            await interaction.followup.send("Invalid order number format. Expected e.g. WOW-0001.", ephemeral=True)
            return

        order = await self.api.read_order(order_number)
        if await refused(interaction, order):
            return

        if order["status"] != "in_progress":
            await interaction.followup.send("This order is not in progress.", ephemeral=True)
            return

        # The API decides who moves it: the same people as on the web
        result = await self.api.move_stage(order_number, str(interaction.user.id), step.value)
        if await refused(interaction, result, lost=may_be_done(f"the stage of order **{order_number}** may be saved", _page_of(order_number))):
            return

        # The notice of the backend writes it in the ticket, as when it is moved on the web (handle_tracking_update)
        text = f"✅ Order **{order_number}** is at a new stage: **{STAGES[step.value]}**."
        if step.value == "waiting_completion":
            text += "\nThe admins know that it is ready. When it is done, complete it with `/booster complete`."
        await interaction.followup.send(text, ephemeral=True)

    @booster_group.command(name="complete", description="Complete your order, once it is at its last stage")
    @app_commands.checks.cooldown(2, 15.0)
    @is_booster_or_admin()
    @app_commands.describe(order_number="Order number")
    async def complete_order(self, interaction: discord.Interaction, order_number: str):
        """Complete an order, as its booster does on the web."""
        await interaction.response.defer(ephemeral=True)
        order_number = validate_order_number(order_number)
        if not order_number:
            await interaction.followup.send("Invalid order number format. Expected e.g. WOW-0001.", ephemeral=True)
            return
        # The API decides who completes it and when: the rules of the web. It tells the customer too.
        result = await self.api.complete_order(order_number, str(interaction.user.id))
        if await refused(interaction, result, lost=may_be_done(f"order **{order_number}** may be completed", "`/booster my-orders`")):
            return
        await interaction.followup.send(
            f"🏆 Order **{order_number}** is completed. See what you earned with `/booster earnings`.", ephemeral=True,
        )

    @booster_group.command(name="progress", description="Tell the customer how your order goes")
    @app_commands.checks.cooldown(2, 15.0)
    @is_booster_or_admin()
    @app_commands.describe(
        order_number="Order number",
        message="What happened",
        percent="How much is done, from 0 to 100",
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

        order = await self.api.read_order(order_number)
        if await refused(interaction, order):
            return

        if order["status"] != "in_progress":
            await interaction.followup.send("This order is not in progress.", ephemeral=True)
            return

        # Validate percent
        if percent is not None and (percent < 0 or percent > 100):
            await interaction.followup.send("How much is done is a number from 0 to 100.", ephemeral=True)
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
        # Posted twice, the customer is told twice
        if await refused(
            interaction, result, lost=may_be_done(f"your progress update of order **{order_number}** may be posted", _page_of(order_number)),
        ):
            return

        # Send progress update to ticket channel
        if order.get("discord_channel_id"):
            try:
                ticket_channel = saved_channel(interaction.guild, order)
                if ticket_channel:
                    progress_embed = discord.Embed(**looks.heading("progress_update", "Progress Update"), description=as_text(message))
                    progress_embed.add_field(name="Order", value=order_number, inline=True)
                    if percent is not None:
                        progress_bar = "█" * (percent // 10) + "░" * (10 - percent // 10)
                        progress_embed.add_field(name="Progress", value=f"{progress_bar} {as_percent(percent)}", inline=True)
                    progress_embed.set_footer(text=f"Posted by {interaction.user.display_name}")
                    await ticket_channel.send(embed=progress_embed)
            except discord.HTTPException as e:
                logger.error("Discord error sending progress to ticket channel: %s", e)
            except Exception as e:
                logger.error("Error sending to ticket channel: %s", e)

        # The backend tells the customer
        await interaction.followup.send(f"Your progress update of order **{order_number}** is posted.", ephemeral=True)

    @booster_group.command(name="earnings", description="View what you have earned")
    @app_commands.checks.cooldown(2, 15.0)
    @is_booster_or_admin()
    async def view_earnings(self, interaction: discord.Interaction):
        """View booster earnings and statistics."""
        await interaction.response.defer(ephemeral=True)

        info = await self.api.get_booster_info(str(interaction.user.id))
        if await refused(interaction, info):
            return
        embed = discord.Embed(title="Earnings", color=discord.Color.gold())
        on_its_way = f"\n{info['on_its_way']:,}g of it is on its way" if info["on_its_way"] else ""
        embed.add_field(name=looks.EARNING["pending"], value=f"{info['pending_earnings']:,}g{on_its_way}")
        embed.add_field(name=looks.EARNING["confirmed"], value=f"{info['confirmed_earnings']:,}g")
        embed.add_field(name="Total", value=f"{info['lifetime_earnings']:,}g")
        embed.add_field(name="Completed Orders", value=str(info["completed_orders"]))
        embed.add_field(name="Orders In Progress", value=str(info["in_progress_orders"]))
        if info["recent_entries"]:
            recent = "\n".join(
                f"{e['order_number']} · {as_text(e['service_name'], 25)} · {e['gold_amount']:,}g ({looks.EARNING[e['status']]})"
                for e in info["recent_entries"]
            )
            embed.add_field(name="Recently Completed", value=recent, inline=False)
        embed.set_footer(text="What you earn of each completed order")

        await interaction.followup.send(embed=embed, ephemeral=True)


async def setup(bot):
    await bot.add_cog(TicketsCog(bot))
    await bot.add_cog(BoosterCog(bot))
