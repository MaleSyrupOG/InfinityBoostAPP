"""What the backend keeps until Discord has said it, because the bot was off or Discord failed: private messages, and notices for the
admins, which are said in their channel.

The webhook brings each one when it happens (webhook_handlers.handle_notification), and every minute the bot asks for what it did not
hear. Both say it with `say`, so somebody reads it once.
"""
import logging
import re

import discord
from discord.ext import tasks

import looks
from addon_text import FIELD
from cogs.base import BaseCog, server
from config import Config
from run_buttons import RunButton
from validation import as_text

logger = logging.getLogger(__name__)

_RUN_PAGE = re.compile(r"/booster/raids/(\d+)")
# A customer opens the page of their order, and the notice names the run
_RUN_NAME = re.compile(r"\bRUN-(\d{1,9})\b")
_BOOSTER_BUTTONS = {"run_soon": "leave", "run_report": "wrong"}
_SEAT_BUTTONS = {"seat_soon": "absent", "seat_last_call": "mine", "seat_reserved": "mine", "seat_report": "seatwrong"}


async def send_private(bot: discord.Client, discord_id: str, **message) -> bool | None:
    """A private message. False if it will never arrive: they have them closed, or their account is gone. None if Discord failed, and it can
    be tried again."""
    try:
        user = await bot.fetch_user(int(discord_id))
        await user.send(**message)
        return True
    except discord.Forbidden:
        logger.warning("[Notices] Cannot DM %s - DMs disabled", discord_id)
        return False
    except discord.NotFound:
        logger.warning("[Notices] Cannot DM %s - there is no such account", discord_id)
        return False
    except discord.HTTPException as e:
        logger.error("[Notices] Failed to DM %s: %s", discord_id, e)
        return None


async def call_admins(channel: discord.TextChannel | None, notice: dict, message: str, name: str, link: str) -> bool:
    """Write a notice for the admins in a channel, and mention them if somebody waits for one of them. False if it is not there."""
    if channel is None:
        return False
    embed = discord.Embed(title=as_text(notice["title"], 256), description=as_text(message, 4096), color=discord.Color.gold())
    if notice["order_number"]:
        embed.add_field(name="Order", value=notice["order_number"], inline=True)
    embed.add_field(name=as_text(name), value=f"[{as_text(link)}]({Config.FRONTEND_URL}{notice['url']})", inline=False)
    try:
        await channel.send(
            f"<@&{Config.ADMIN_ROLE_ID}>" if notice["call_admins"] and Config.ADMIN_ROLE_ID else None, embed=embed,
            allowed_mentions=discord.AllowedMentions(everyone=False, roles=True, users=False),
        )
    except discord.HTTPException as e:
        logger.warning("[Notices] Could not tell the admins in %s: %s", channel.mention, e)
        return False
    return True


async def call_admins_in_their_channel(guild: discord.Guild, notice: dict) -> bool:
    return await call_admins(guild.get_channel(Config.alerts_channel_id()), notice, notice["message"], "Website", "View on website")


def notice_message(notice: dict) -> dict:
    """What somebody reads of a notice of the backend, and the button of the ones that ask for something."""
    icon, color = looks.of_notice(notice.get("status"))
    embed = discord.Embed(title=f"{icon} {as_text(notice['title'])}", description=as_text(notice["message"], 4096), color=color)
    if notice.get("order_number"):
        embed.add_field(name="Order", value=notice["order_number"], inline=True)
    if notice.get("service_name"):
        embed.add_field(name="Service", value=as_text(notice["service_name"], FIELD), inline=True)
    if notice.get("url"):
        embed.add_field(name="Website", value=f"[View on website]({Config.FRONTEND_URL}{notice['url']})", inline=False)
    embed.set_footer(text="Infinity Boost")
    message = {"embed": embed}
    if (what := _BOOSTER_BUTTONS.get(notice.get("status"))) and (page := _RUN_PAGE.fullmatch(notice.get("url") or "")):
        view = discord.ui.View(timeout=None)
        view.add_item(RunButton(what, int(page[1])))
        message["view"] = view
    elif (what := _SEAT_BUTTONS.get(notice.get("status"))) and (name := _RUN_NAME.search(f"{notice['title']} {notice['message']}")):
        view = discord.ui.View(timeout=None)
        view.add_item(RunButton(what, int(name[1])))
        message["view"] = view
    return message


class NoticesCog(BaseCog):
    def __init__(self, bot):
        self.bot = bot
        self.api = bot.shared_api
        self._said: dict[str, bool] = {}  # whether each one arrived, in case the backend did not hear that it was said
        self._saying: set[str] = set()  # the webhook and the pass can have the same one at once
        self.follow_notices_task.start()

    async def cog_unload(self) -> None:
        self.follow_notices_task.cancel()

    async def say(self, notice: dict) -> bool:
        """Say it once, and tell the backend. Returns if it arrived."""
        ident = notice["notice_id"]
        if ident in self._saying:
            return True  # whoever has it says it
        self._saying.add(ident)
        try:
            if ident not in self._said:
                arrived = await self._send(notice)
                if arrived is None:
                    return False  # the next pass tries again
                self._said[ident] = arrived
            await self.api.notice_said(ident)
            return self._said[ident]
        finally:
            self._saying.discard(ident)

    async def _send(self, notice: dict) -> bool | None:
        """As send_private. One for the admins waits for their channel, which one of them can put right."""
        if "discord_id" in notice:
            return await send_private(self.bot, notice["discord_id"], **notice_message(notice))
        guild = server(self.bot)
        return bool(guild) and await call_admins_in_their_channel(guild, notice) or None

    @tasks.loop(seconds=60)
    async def follow_notices_task(self) -> None:
        try:
            notices = await self.api.get_unsaid_notices()
            if notices is None:
                return
            # What the backend does not keep any more was heard there. What was said while it answered is still in this list
            listed = {notice["notice_id"] for notice in notices}
            self._said = {ident: arrived for ident, arrived in self._said.items() if ident in listed}
            for notice in notices:
                try:
                    await self.say(notice)
                except Exception as e:
                    logger.error("[Notices] Could not say %s: %s", notice["notice_id"], e, exc_info=True)
        except Exception as e:
            logger.error("[Notices] Could not ask for the notices: %s", e, exc_info=True)

    @follow_notices_task.before_loop
    async def before_follow_notices(self) -> None:
        await self.bot.wait_until_ready()


async def setup(bot):
    await bot.add_cog(NoticesCog(bot))
