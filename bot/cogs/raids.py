"""The runs of the raids: a message for each one in their channel, and /raids."""
import asyncio
import logging

import discord
from discord import app_commands
from discord.ext import tasks

from cogs.base import BaseCog, server
from cogs.services import add_all
from config import Config
from raid_embed import run_embed, run_summary, run_view
from service_prices import TIER_DISCOUNT

logger = logging.getLogger(__name__)

NOT_READ = "The runs could not be read. Please try again later."


class RaidsCog(BaseCog):
    def __init__(self, bot):
        self.bot = bot
        self.api = bot.shared_api
        # The message of each run and what it shows. After a restart the API says the message, and it is edited once.
        self._shown: dict[int, tuple[str, object]] = {}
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

    @follow_runs_task.before_loop
    async def before_follow_runs(self) -> None:
        await self.bot.wait_until_ready()

    async def follow_runs(self, only: int | None = None) -> bool:
        """Every run, or `only` the one with this number, in its message. False if something is left for the next pass."""
        if not Config.RAIDS_CHANNEL_ID:
            return True
        guild = server(self.bot)
        channel = guild.get_channel(Config.RAIDS_CHANNEL_ID) if guild else None
        if not channel:
            return False
        async with self._lock:
            runs = await self.api.get_raid_runs()
            if runs is None:
                return False
            done = True
            for run in runs:
                if only in (None, run["number"]):
                    try:
                        await self.sync_run(channel, run)
                    except discord.HTTPException as e:
                        logger.warning("[Raids] Could not show %s: %s", run["name"], e)
                        done = False
            return done

    async def sync_run(self, channel: discord.TextChannel, run: dict) -> None:
        """The message of a run shows how it is now, also after it leaves the list: an admin can still move it or cancel it. One that
        is over says it, and is not looked at again."""
        number, embed, view = run["number"], run_embed(run), run_view(run)
        looks_like = embed.to_dict(), [(button.label, button.disabled) for button in view.children]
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
        async for message in channel.history(limit=100):
            if message.author.id == self.bot.user.id and message.embeds and (message.embeds[0].title or "").startswith(f"{run['name']} "):
                return message
        return None

    @app_commands.command(name="raids", description="See the raid runs that come, with their dates and the seats that are left")
    @app_commands.checks.cooldown(2, 15.0)
    async def raids(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        runs = await self.api.get_raid_runs()
        if runs is None:
            await interaction.followup.send(NOT_READ, ephemeral=True)
            return
        coming = [run for run in runs if run["is_listed"]]
        embed = discord.Embed(title="📅 Raid Runs", color=discord.Color.gold())
        embed.set_footer(text=TIER_DISCOUNT)
        if coming:
            if any(run["sales"] == "coming_soon" for run in coming):
                embed.description = "Seats go on sale soon."
            add_all(embed, coming, run_summary)
        else:
            embed.description = "No run is scheduled now. The next ones are shown here and on the website."
        view = discord.ui.View()
        view.add_item(discord.ui.Button(label="See Them on the Website", url=f"{Config.FRONTEND_URL}/raids"))
        await interaction.followup.send(embed=embed, view=view, ephemeral=True)


async def setup(bot):
    await bot.add_cog(RaidsCog(bot))
