"""The runs of the raids: a message for each one in their channel, a private channel for who goes in it, and /raids."""
import asyncio
import logging

import discord
from discord import app_commands
from discord.ext import tasks

from cogs.base import BaseCog, server
from cogs.services import add_all
from cogs.tickets import TRY_AGAIN
from config import Config
from raid_embed import channel_embed, channel_view, run_embed, run_summary, run_view
from service_prices import TIER_DISCOUNT
from talk import NO_ANSWER
from ticket_access import is_of, take_out
from validation import as_text

logger = logging.getLogger(__name__)


class RaidsCog(BaseCog):
    def __init__(self, bot):
        self.bot = bot
        self.api = bot.shared_api
        # The message of each run and what it shows. After a restart the API says the message, and it is edited once.
        self._shown: dict[int, tuple[str, object]] = {}
        # The same of the message that is pinned in the channel of each run, with the id of that channel
        self._pinned: dict[int, tuple[int, str, object]] = {}
        self._absent: set[tuple[int, str]] = set()  # who goes and was not in the server: Discord says when they join
        self._refused_at: dict[int, object] = {}  # when Discord did not let the bot open a channel. The admins know it
        self._lock = asyncio.Lock()  # a notice and a pass at once would post the same run twice
        self.follow_runs_task.start()

    async def cog_unload(self) -> None:
        self.follow_runs_task.cancel()

    @tasks.loop(seconds=15)
    async def follow_runs_task(self) -> None:
        """The channel shows what the API gives, also when a notice did not arrive or the bot was off."""
        try:
            await self.follow_runs()
        except Exception as e:
            logger.error("[Raids] Could not follow the runs: %s", e, exc_info=True)
        if orders := self.bot.get_cog("OrdersCog"):
            try:
                await orders.follow_the_catalogue()
            except Exception as e:
                logger.error("[Orders] Could not follow the catalogue: %s", e, exc_info=True)

    @follow_runs_task.before_loop
    async def before_follow_runs(self) -> None:
        await self.bot.wait_until_ready()

    async def follow_runs(self, only: int | None = None) -> bool:
        """Every run, or `only` the one with this number, in its message and in its channel. False if something is left for the next
        pass. Without the channel of the runs they are only on the website, and the payment tickets of their seats close all the same."""
        if not (Config.RAIDS_CHANNEL_ID or Config.WFPAYMENT_CATEGORY_ID):
            return True
        guild = server(self.bot)
        if not guild:
            return False
        channel = guild.get_channel(Config.RAIDS_CHANNEL_ID)
        async with self._lock:
            runs = await self.api.get_raid_runs()
            if runs is None:
                return False
            done = channel is not None or not Config.RAIDS_CHANNEL_ID
            for run in runs:
                if only not in (None, run["number"]):
                    continue
                if channel is None:
                    self._close_paid_tickets(guild, run, None)
                else:
                    for show in (self.sync_run(channel, run), self.sync_channel(guild, channel, run)):
                        try:
                            await show
                        except discord.HTTPException as e:
                            logger.warning("[Raids] Could not show %s: %s", run["name"], e)
                            done = False
            return done

    async def sync_run(self, channel: discord.TextChannel, run: dict) -> None:
        """The message of a run shows how it is now, also after it leaves the list: an admin can still move it or cancel it. One that
        is over says it, and is not looked at again."""
        number, embed, view = run["number"], run_embed(run), run_view(run)
        if not run["is_listed"] and not run["message_id"] and number not in self._shown:
            return  # it has no message, and it does not get one: it is here for its channel
        looks_like = embed.to_dict(), view.to_components()
        message_id, shows = self._shown.get(number, (run["message_id"], None))
        if shows != looks_like:
            message = await self._message(channel, message_id, run)
            if message:
                await message.edit(embed=embed, view=view)
            elif run["is_listed"]:
                message = await channel.send(embed=embed, view=view, allowed_mentions=discord.AllowedMentions.none())
            message_id = str(message.id) if message else None
            self._shown[number] = message_id, looks_like
        keep = None if run["is_over"] else message_id
        if keep != run["message_id"] and await self.api.save_raid_message(number, keep) is None:
            return  # the next pass tells the API again
        if keep is None:  # the API does not give it again, or it comes back and needs a message
            self._shown.pop(number, None)

    async def _message(self, channel: discord.TextChannel, message_id: str | None, run: dict) -> discord.Message | None:
        """The message of a run. If the API does not know it, the bot may have stopped before it could say it."""
        if message_id:
            try:
                return await channel.fetch_message(int(message_id))
            except discord.NotFound:
                return None  # somebody deleted it, or the channel is another one now
        return await self._written_here(channel, run)

    async def _written_here(self, channel: discord.TextChannel, run: dict) -> discord.Message | None:
        async for message in channel.history(limit=100):
            if message.author.id == self.bot.user.id and message.embeds and (message.embeds[0].title or "").startswith(f"{run['name']} "):
                return message
        return None

    # -- the private channel of a run -------------------------------------------------------------------

    def _close_paid_tickets(self, guild: discord.Guild, run: dict, room: discord.TextChannel | None) -> None:
        """A seat that is reserved needs its payment ticket no more. The passes of the orders do not see it: they are of the work of the
        boosters. Each ticket waits before it is deleted, so nobody waits for it here."""
        boosters = self.bot.get_cog("BoosterCog")
        for order in (run["channel"] or {}).get("paid_tickets") or () if boosters else ():
            ticket = order["discord_channel_id"]
            now = f"Who goes talks in {room.mention}." if room else \
                f"See it on [your order page]({Config.FRONTEND_URL}/lookup?order={order['order_number']})."
            if guild.get_channel(int(ticket)) is None:  # somebody deleted it: the order forgets it, and it is not here again
                boosters._in_the_background(boosters._forget_ticket(order["order_number"], ticket))
                continue
            boosters._in_the_background(boosters._close_payment_ticket(guild, order, f"Your seat in **{as_text(run['name'])}** is reserved. {now}"))

    async def sync_channel(self, guild: discord.Guild, beside: discord.TextChannel, run: dict) -> None:
        """The channel of a run has who goes in it, and one pinned message that says it. The API says when it opens and when it ends."""
        about, number = run["channel"], run["number"]
        if about is None:
            return
        room = self._room(guild, run)
        if about["is_over"] or room is None and run["is_over"]:
            if room:
                await room.delete(reason=f"{run['name']} ended a day ago")
            if await self.api.save_run_channel(number, None, None) is not None:
                self._pinned.pop(number, None)
                self._absent = {one for one in self._absent if one[0] != number}
            return
        if room is None:
            room = await self._open_room(guild, beside, run)
        self._close_paid_tickets(guild, run, room)
        if room is None:
            return
        await self._match_people(guild, room, run)
        pinned_id = await self._pin(guild, room, run)
        if (str(room.id), pinned_id) != (about["id"], about["pinned_id"]):
            await self.api.save_run_channel(number, str(room.id), pinned_id)  # if it fails, the next pass tells it again

    def _room(self, guild: discord.Guild, run: dict) -> discord.TextChannel | None:
        """By its id. If the API does not know it, by its name: the bot may have stopped before it could say it. One that is older than the
        run is of another copy of the app."""
        about = run["channel"]
        if about["id"] and (room := guild.get_channel(int(about["id"]))):
            return room
        known = self._pinned.get(run["number"])
        if known and (room := guild.get_channel(known[0])):
            return room
        name = f"raid-{run['number']}"
        return next((room for room in guild.text_channels if room.name == name and is_of(room, about["made_at"])), None)

    async def _open_room(self, guild: discord.Guild, beside: discord.TextChannel, run: dict) -> discord.TextChannel | None:
        """Next to the channel of the runs, and only for who goes and the admins. None if Discord does not let it: another try would end the
        same until an admin does something, so they hear it once and it is tried again later."""
        number, refused_at = run["number"], self._refused_at.get(run["number"])
        if refused_at and discord.utils.utcnow() - refused_at < TRY_AGAIN:
            return None
        reads = {"read_messages": True, "send_messages": True}
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            guild.me: discord.PermissionOverwrite(**reads, manage_channels=True),
        }
        if admins := guild.get_role(Config.ADMIN_ROLE_ID) if Config.ADMIN_ROLE_ID else None:
            overwrites[admins] = discord.PermissionOverwrite(**reads, manage_channels=True)
        for discord_id in run["channel"]["inside"]:
            if member := await self._member(guild, number, discord_id):
                overwrites[member] = discord.PermissionOverwrite(**reads, attach_files=True)
        try:
            room = await guild.create_text_channel(
                name=f"raid-{number}", category=beside.category, overwrites=overwrites, reason=f"Who goes in {run['name']}",
            )
        except discord.HTTPException as e:
            if not isinstance(e, discord.Forbidden) and e.status != 400:  # 400: its category is full
                raise
            logger.warning("[Raids] Discord does not let the bot open the channel of %s: %s", run["name"], e)
            if number in self._refused_at or await self.api.run_has_no_channel(number):
                self._refused_at[number] = discord.utils.utcnow()
            return None
        self._refused_at.pop(number, None)
        return room

    async def _member(self, guild: discord.Guild, number: int, discord_id: str) -> discord.Member | None:
        """Somebody of a run, if they are in the server. Whoever is not is looked for once: after that, Discord says it if they join."""
        member = guild.get_member(int(discord_id))
        if member is None and (number, discord_id) not in self._absent:
            try:
                member = await guild.fetch_member(int(discord_id))
            except discord.NotFound:
                self._absent.add((number, discord_id))
        return member

    async def _pin(self, guild: discord.Guild, room: discord.TextChannel, run: dict) -> str:
        """The one message of the channel, as the run is now. Returns its id."""
        number = run["number"]
        absent = {who for of, who in self._absent if of == number and guild.get_member(int(who)) is None}
        embed, view = channel_embed(run, absent), channel_view(run)
        looks_like = embed.to_dict(), view.to_components()
        known = self._pinned.get(number)
        if known and known[0] == room.id and known[2] == looks_like:
            return known[1]
        message = None
        saved = known[1] if known and known[0] == room.id else run["channel"]["pinned_id"]
        try:
            message = await room.fetch_message(int(saved)) if saved else await self._written_here(room, run)
        except discord.NotFound:
            pass  # somebody deleted it
        if message:
            await message.edit(embed=embed, view=view)
        else:
            message = await room.send(embed=embed, view=view, allowed_mentions=discord.AllowedMentions.none())
            try:
                await message.pin()
            except discord.HTTPException as e:  # it is there all the same
                logger.warning("[Raids] Could not pin the message of %s: %s", run["name"], e)
        self._pinned[number] = room.id, str(message.id), looks_like
        return str(message.id)

    async def _match_people(self, guild: discord.Guild, room: discord.TextChannel, run: dict) -> None:
        """Who goes reads the channel, and who was in the run and is not in it does not. The admins, and whoever they let in by hand,
        stay as they are. By their id: Discord keeps the permission of whoever left the server."""
        for discord_id in run["channel"]["outside"]:
            if room.overwrites_for(discord.Object(int(discord_id))).read_messages:
                await take_out(self.bot, room, discord_id, reason=f"Out of {run['name']}")
        for discord_id in run["channel"]["inside"]:
            if room.overwrites_for(discord.Object(int(discord_id))).read_messages is None:
                if member := await self._member(guild, run["number"], discord_id):
                    await room.set_permissions(member, read_messages=True, send_messages=True, attach_files=True)

    @app_commands.command(name="raids", description="See the raid runs that come, with their dates and the seats that are left")
    @app_commands.checks.cooldown(2, 15.0)
    async def raids(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        runs = await self.api.get_raid_runs()
        if runs is None:
            await interaction.followup.send(NO_ANSWER, ephemeral=True)
            return
        coming = [run for run in runs if run["is_listed"]]
        embed = discord.Embed(title="📅 Raid Runs", color=discord.Color.gold())
        embed.set_footer(text=TIER_DISCOUNT)
        if coming:
            add_all(embed, coming, run_summary)
        else:
            embed.description = "No run is scheduled now. The next ones are shown here and on the website."
        view = discord.ui.View()
        view.add_item(discord.ui.Button(label="See Them on the Website", url=f"{Config.FRONTEND_URL}/raids"))
        await interaction.followup.send(embed=embed, view=view, ephemeral=True)


async def setup(bot):
    await bot.add_cog(RaidsCog(bot))
