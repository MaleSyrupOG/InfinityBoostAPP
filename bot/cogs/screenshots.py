"""The pictures of the progress of an order, in Discord.

Each new one goes once to the ticket of its order, or to the customer when they are not in it, and its message is
deleted when somebody deletes the picture on the web. The API says what there is to do: the notice of the backend is
the fast way, and the check of every minute does what was missed while the bot was off.
"""
import asyncio
import io
import logging
from pathlib import PurePosixPath

import discord
from discord.ext import tasks

from cogs.base import BaseCog
from config import Config
from ticket_access import named_channels, saved_channel

logger = logging.getLogger(__name__)


def _build_embed(picture: dict) -> discord.Embed:
    embed = discord.Embed(
        title="📸 New Screenshot", description=picture["caption"] or "The order has a new picture of its progress.",
        color=discord.Color.blue(),
    )
    embed.add_field(name="Order", value=picture["order_number"], inline=True)
    embed.add_field(name="Uploaded by", value=picture["booster_name"], inline=True)
    return embed


async def _send(to: discord.abc.Messageable, limit: int, picture: dict, file: bytes, **kwargs) -> discord.Message:
    """Send the picture itself. If it is gone, or too big for this place, the message links to the page of the order."""
    embed = _build_embed(picture)
    if 0 < len(file) <= limit:
        name = PurePosixPath(picture["image_url"].partition("?")[0]).name
        embed.set_image(url=f"attachment://{name}")
        try:
            return await to.send(embed=embed, file=discord.File(io.BytesIO(file), filename=name), **kwargs)
        except discord.HTTPException as e:
            if e.status != 413:
                raise
    embed = _build_embed(picture)
    embed.description += (
        "\n\nThis picture cannot be shown here. "
        f"[See it on the page of the order]({Config.FRONTEND_URL}/lookup?order={picture['order_number']})"
    )
    return await to.send(embed=embed, **kwargs)


class ScreenshotsCog(BaseCog):
    def __init__(self, bot):
        self.bot = bot
        self.api = bot.shared_api
        self._lock = asyncio.Lock()  # a notice and the check can come at once
        # Picture -> (channel, message), while the API has not heard where it is: it must not be sent again, and if
        # it is deleted on the web only the bot knows that it left a message
        self._shown: dict[str, tuple[int | None, int | None]] = {}
        self.pending: set[asyncio.Task] = set()
        self.follow_screenshots_task.start()

    def cog_unload(self):
        self.follow_screenshots_task.cancel()
        for task in self.pending:
            task.cancel()

    @tasks.loop(seconds=60)
    async def follow_screenshots_task(self):
        try:
            await self._follow()
        except Exception as e:
            logger.error("[Screenshots] Error: %s", e, exc_info=True)

    @follow_screenshots_task.before_loop
    async def before_follow_screenshots(self):
        await self.bot.wait_until_ready()

    def _guild(self) -> discord.Guild | None:
        """The server, if Discord shows its channels now. Without them every picture would go to a private message."""
        guild = self.bot.get_guild(Config.GUILD_ID)
        return None if not guild or guild.unavailable else guild

    def follow_soon(self) -> bool:
        """Look at what the API has, without keeping the backend waiting. False if Discord is not there."""
        if not self._guild():
            return False
        task = asyncio.create_task(self._follow())
        self.pending.add(task)
        task.add_done_callback(self.pending.discard)
        return True

    async def _follow(self) -> None:
        guild = self._guild()
        if not guild:
            return
        async with self._lock:
            waiting = await self.api.screenshots_for_discord()
            if not waiting:
                return
            new = {picture["id"] for picture in waiting["new"]}
            in_no_list = [{"id": id} for id in self._shown if id not in new]
            for what, pictures in ((self._show, waiting["new"] + in_no_list), (self._delete, waiting["deleted"])):
                for picture in pictures:
                    try:
                        await what(guild, picture)
                    except discord.HTTPException as e:  # the next check tries again, and the others do not wait for it
                        logger.warning("[Screenshots] Discord did not take %s: %s", picture["id"], e)
                    except Exception as e:
                        logger.error("[Screenshots] Error with %s: %s", picture["id"], e, exc_info=True)

    async def _show(self, guild: discord.Guild, picture: dict) -> None:
        """Send a picture, and say where it is. If it was sent already, only say it."""
        if picture["id"] not in self._shown:
            file = await self.api.read_file(picture["image_url"])
            if file is None:
                return  # the API is not there
            message = await self._send_to_the_customer(guild, picture, file)
            self._shown[picture["id"]] = (message.channel.id, message.id) if message else (None, None)
        where = self._shown[picture["id"]]
        there = await self.api.screenshot_shown(picture["id"], *where)
        if there is None:
            return
        if not there and where[1]:  # it was deleted on the web meanwhile
            await self._delete_message(*where)
        del self._shown[picture["id"]]

    async def _send_to_the_customer(self, guild: discord.Guild, picture: dict, file: bytes) -> discord.Message | None:
        """In the ticket if they are in it, or else in private: never both. None: there is nobody to show it to."""
        number, customer_id = picture["order_number"], int(picture["customer_discord_id"])
        order = {**picture, "created_at": picture["order_created_at"]}
        ticket = saved_channel(guild, order) or next(iter(named_channels(guild, order)), None)
        customer = guild.get_member(customer_id)
        if ticket and customer and ticket.permissions_for(customer).read_messages:
            try:
                return await _send(
                    ticket, guild.filesize_limit, picture, file, content=customer.mention,
                    allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=[customer]),
                )
            except discord.Forbidden:
                logger.warning("[Screenshots] The bot cannot write in the ticket of %s", number)
        try:
            customer = customer or await self.bot.fetch_user(customer_id)
            return await _send(customer, discord.utils.DEFAULT_FILE_SIZE_LIMIT_BYTES, picture, file)
        except (discord.Forbidden, discord.NotFound):
            logger.warning("[Screenshots] Nobody to show a picture of %s to: private messages closed", number)
            return None

    async def _delete(self, guild: discord.Guild, picture: dict) -> None:
        await self._delete_message(int(picture["channel_id"]), int(picture["message_id"]))
        await self.api.screenshot_message_deleted(picture["id"])

    async def _delete_message(self, channel_id: int, message_id: int) -> None:
        """By its ids alone: it can be older than the memory of the bot, or in a private message."""
        try:
            await self.bot.get_partial_messageable(channel_id).get_partial_message(message_id).delete()
        except discord.NotFound:
            pass  # the ticket was deleted, or the message was
        except discord.Forbidden:
            logger.warning("[Screenshots] The bot cannot read channel %s any more: message %s stays", channel_id, message_id)


async def setup(bot):
    await bot.add_cog(ScreenshotsCog(bot))
