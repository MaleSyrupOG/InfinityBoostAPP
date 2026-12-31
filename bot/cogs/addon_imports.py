"""Addon imports cog — receives data from the WoW addon as codes.

Handles the [IBStats:1] and [IBTrades:1] codes pasted by boosters and advertisers.
"""

import json
import base64
import logging
from datetime import datetime, timezone

import discord
from cogs.base import BaseCog, is_booster_advertiser_or_admin
from discord import app_commands
from config import Config
from validation import as_text
from wording import counted

logger = logging.getLogger(__name__)

NAME = 100  # as much as it is shown of a name that comes in a pasted text
LARGEST = 10**15  # more than there is in the game
COPPER = 10_000  # what 1 gold is in the game. The trades of the export are in copper, in every copy of the addon that people have


def _decode_payload(text: str, expected_prefix: str) -> dict | None:
    """Decode a [PREFIX:1]base64json string. Returns dict or None."""
    prefix = f"[{expected_prefix}:1]"
    if not text.startswith(prefix):
        return None
    encoded = text[len(prefix):]
    try:
        raw = base64.b64decode(encoded).decode()
        payload = json.loads(raw)
    except Exception:
        return None
    return payload if isinstance(payload, dict) else None


class NotANumber(ValueError):
    """A number of the text that is not one. Whoever pasted it reads which one it is."""


def _number(data: dict, field: str) -> int:
    """A number that the addon counts: 0 or more. Without it, 0. Lua writes the large ones like 1e+15."""
    value = data.get(field, 0)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= LARGEST:
        raise NotANumber(field)
    return int(value)


def _wrong_number(error: NotANumber, export: str) -> str:
    return f"The number in `{error}` is not right: it has to be 0 or more. Copy the code again from `{export}`."


def _gold(copper: int) -> str:
    """In whole gold: the silver is left out, also when it is negative."""
    return f"{int(copper / COPPER):,}g"


def _character(data: dict) -> str:
    return "-".join(as_text(str(data.get(part, "?")), NAME) for part in ("character", "realm"))


class AddonImportsCog(BaseCog):
    """Commands that receive data from the WoW addon. It goes to the audit channel of the staff, so they are for whoever works
    here."""

    def __init__(self, bot):
        self.bot = bot

    @property
    def _session(self):
        return self.bot.api_client.session

    async def _get_linked_char(self, discord_id: str) -> dict | None:
        try:
            async with self._session.get(f"/bot/characters/{discord_id}") as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except Exception:
            return None

    async def _is_of_another(self, interaction: discord.Interaction, data: dict, what: str) -> bool:
        """Is the text of another character than the one that they linked? Then they read it, and the staff gets nothing."""
        linked = await self._get_linked_char(str(interaction.user.id))
        if not linked or data.get("character") == linked.get("character_name"):
            return False
        await interaction.followup.send(
            f"These {what} are of **{as_text(str(data.get('character')), NAME)}**, and your linked character is **{as_text(linked['character_name'])}**.",
            ephemeral=True,
        )
        return True

    async def _send_to_the_staff(self, interaction: discord.Interaction, embed: discord.Embed, what: str, sent: str) -> None:
        """To their audit channel. Whoever sent it reads `sent`, or that they did not get it."""
        embed.timestamp = datetime.now(timezone.utc)
        embed.set_author(name=interaction.user.display_name, icon_url=interaction.user.display_avatar.url)
        channel = self.bot.get_channel(Config.AUDIT_LOG_CHANNEL_ID)
        try:
            if channel:
                await channel.send(embed=embed)
        except discord.HTTPException as e:
            logger.error("[AddonImports] Could not write in the audit channel: %s", e)
            channel = None
        if not channel:
            logger.warning("[AddonImports] The %s of %s did not reach the staff", what, interaction.user.id)
        await interaction.followup.send(
            sent if channel else f"Your {what} could not be sent to the admins: their channel is not set up, or I cannot write in it. "
                                 "Tell them with `/ticket`.",
            ephemeral=True,
        )

    # ------------------------------------------------------------------
    # /report-session — receive [IBStats:1] from addon
    # ------------------------------------------------------------------

    @app_commands.command(
        name="report-session",
        description="Send the figures of your session: paste the code of /ib stats export",
    )
    @app_commands.checks.cooldown(2, 15.0)
    @is_booster_advertiser_or_admin()
    @app_commands.describe(paste_string="The code that the addon gives. It starts with [IBStats:1]")
    @app_commands.guild_only()
    async def report_session(self, interaction: discord.Interaction, paste_string: str):
        await interaction.response.defer(ephemeral=True)

        characters_cog = self.bot.get_cog("CharactersCog")
        if characters_cog:
            char = await characters_cog._require_linked_character(interaction)
            if not char:
                return

        data = _decode_payload(paste_string.strip(), "IBStats")
        if not data:
            await interaction.followup.send(
                "This is not the code of `/ib stats export`, which starts with `[IBStats:1]`.",
                ephemeral=True,
            )
            return

        if await self._is_of_another(interaction, data, "stats"):
            return

        try:
            macros_today, macros_total = _number(data, "macros_today"), _number(data, "macros_total")
            gold_today, gold_total = _number(data, "gold_sent_today"), _number(data, "gold_sent_total")
        except NotANumber as e:
            await interaction.followup.send(_wrong_number(e, "/ib stats export"), ephemeral=True)
            return

        embed = discord.Embed(title="Session Stats", color=discord.Color.blue())
        embed.add_field(name="Character", value=_character(data), inline=True)
        embed.add_field(name="Macros Today", value=str(macros_today), inline=True)
        embed.add_field(name="Macros Total", value=str(macros_total), inline=True)
        embed.add_field(name="Gold Sent Today", value=f"{gold_today:,}g", inline=True)
        embed.add_field(name="Gold Sent Total", value=f"{gold_total:,}g", inline=True)
        await self._send_to_the_staff(interaction, embed, "session stats", "Your session stats are sent to the admins.")

    # ------------------------------------------------------------------
    # /log-trades — receive [IBTrades:1] from addon
    # ------------------------------------------------------------------

    @app_commands.command(
        name="log-trades",
        description="Send your trade log: paste the code of /ib tradelog export",
    )
    @app_commands.checks.cooldown(2, 15.0)
    @is_booster_advertiser_or_admin()
    @app_commands.describe(paste_string="The code that the addon gives. It starts with [IBTrades:1]")
    @app_commands.guild_only()
    async def log_trades(self, interaction: discord.Interaction, paste_string: str):
        await interaction.response.defer(ephemeral=True)

        characters_cog = self.bot.get_cog("CharactersCog")
        if characters_cog:
            char = await characters_cog._require_linked_character(interaction)
            if not char:
                return

        data = _decode_payload(paste_string.strip(), "IBTrades")
        trades = data.get("trades", []) if data else None
        if not isinstance(trades, list) or not all(isinstance(trade, dict) for trade in trades):
            await interaction.followup.send(
                "This is not the code of `/ib tradelog export`, which starts with `[IBTrades:1]`.", ephemeral=True
            )
            return

        if not trades:
            await interaction.followup.send("There are no trades in this code.", ephemeral=True)
            return

        if await self._is_of_another(interaction, data, "trades"):
            return

        try:
            total_in = sum(_number(trade, "gold_in") for trade in trades)
            total_out = sum(_number(trade, "gold_out") for trade in trades)
        except NotANumber as e:
            await interaction.followup.send(_wrong_number(e, "/ib tradelog export"), ephemeral=True)
            return

        embed = discord.Embed(title="Trade Log", color=discord.Color.orange())
        embed.add_field(name="Character", value=_character(data), inline=True)
        embed.add_field(name="Trades", value=str(len(trades)), inline=True)
        embed.add_field(name="Gold In", value=_gold(total_in), inline=True)
        embed.add_field(name="Gold Out", value=_gold(total_out), inline=True)
        embed.add_field(name="Net", value=_gold(total_in - total_out), inline=True)
        await self._send_to_the_staff(interaction, embed, "trade log", f"Your trade log is sent to the admins: {counted(len(trades), 'trade')}.")


async def setup(bot):
    await bot.add_cog(AddonImportsCog(bot))
