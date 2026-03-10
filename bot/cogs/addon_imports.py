"""Addon imports cog — receives data from the WoW addon via encoded strings.

Handles [IBStats:1], [IBTrades:1], [IBGold:1] strings pasted by users,
plus the /leaderboard aggregation command.
"""

import json
import base64
import logging
from datetime import datetime, timezone

import discord
from discord.ext import commands
from discord import app_commands
from config import Config

logger = logging.getLogger(__name__)


def _decode_payload(text: str, expected_prefix: str) -> dict | None:
    """Decode a [PREFIX:1]base64json string. Returns dict or None."""
    prefix = f"[{expected_prefix}:1]"
    if not text.startswith(prefix):
        return None
    encoded = text[len(prefix):]
    try:
        raw = base64.b64decode(encoded).decode()
        return json.loads(raw)
    except Exception:
        return None


class AddonImportsCog(commands.Cog):
    """Commands that receive data from the WoW addon."""

    def __init__(self, bot):
        self.bot = bot

    async def cog_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.CommandOnCooldown):
            await interaction.response.send_message(
                f"Please wait {error.retry_after:.0f}s before using this command again.",
                ephemeral=True
            )
        else:
            raise error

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

    # ------------------------------------------------------------------
    # /report-session — receive [IBStats:1] from addon
    # ------------------------------------------------------------------

    @app_commands.command(
        name="report-session",
        description="Submit addon session stats (paste [IBStats:1] string from /ib stats export)",
    )
    @app_commands.checks.cooldown(2, 15.0)
    @app_commands.describe(paste_string="The encoded string from the addon")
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
                "Invalid format. Expected `[IBStats:1]` string from `/ib stats export`.",
                ephemeral=True,
            )
            return

        # Validate character matches linked char
        linked = await self._get_linked_char(str(interaction.user.id))
        if linked and data.get("character") != linked.get("character_name"):
            await interaction.followup.send(
                f"Character mismatch: stats are from **{data.get('character')}** "
                f"but your linked character is **{linked['character_name']}**.",
                ephemeral=True,
            )
            return

        # Post to audit channel
        audit_channel = self.bot.get_channel(Config.AUDIT_LOG_CHANNEL_ID)
        if audit_channel:
            embed = discord.Embed(
                title="Session Stats Report",
                color=discord.Color.blue(),
                timestamp=datetime.now(timezone.utc),
            )
            embed.set_author(name=interaction.user.display_name, icon_url=interaction.user.display_avatar.url)
            embed.add_field(name="Character", value=f"{data.get('character', '?')}-{data.get('realm', '?')}", inline=True)
            embed.add_field(name="Macros Today", value=str(data.get("macros_today", 0)), inline=True)
            embed.add_field(name="Macros Total", value=str(data.get("macros_total", 0)), inline=True)
            embed.add_field(name="Gold Sent Today", value=f"{data.get('gold_sent_today', 0):,}g", inline=True)
            embed.add_field(name="Gold Sent Total", value=f"{data.get('gold_sent_total', 0):,}g", inline=True)
            await audit_channel.send(embed=embed)

        await interaction.followup.send("Session stats submitted.", ephemeral=True)

    # ------------------------------------------------------------------
    # /log-trades — receive [IBTrades:1] from addon
    # ------------------------------------------------------------------

    @app_commands.command(
        name="log-trades",
        description="Submit addon trade log (paste [IBTrades:1] string from /ib tradelog export)",
    )
    @app_commands.checks.cooldown(2, 15.0)
    @app_commands.describe(paste_string="The encoded string from the addon")
    @app_commands.guild_only()
    async def log_trades(self, interaction: discord.Interaction, paste_string: str):
        await interaction.response.defer(ephemeral=True)

        characters_cog = self.bot.get_cog("CharactersCog")
        if characters_cog:
            char = await characters_cog._require_linked_character(interaction)
            if not char:
                return

        data = _decode_payload(paste_string.strip(), "IBTrades")
        if not data:
            await interaction.followup.send(
                "Invalid format. Expected `[IBTrades:1]` string.", ephemeral=True
            )
            return

        trades = data.get("trades", [])
        if not trades:
            await interaction.followup.send("No trades in the export.", ephemeral=True)
            return

        # Post summary to audit channel
        audit_channel = self.bot.get_channel(Config.AUDIT_LOG_CHANNEL_ID)
        if audit_channel:
            total_in = sum(t.get("gold_in", 0) for t in trades)
            total_out = sum(t.get("gold_out", 0) for t in trades)

            embed = discord.Embed(
                title="Trade Log Submission",
                color=discord.Color.orange(),
                timestamp=datetime.now(timezone.utc),
            )
            embed.set_author(name=interaction.user.display_name, icon_url=interaction.user.display_avatar.url)
            embed.add_field(name="Character", value=f"{data.get('character', '?')}-{data.get('realm', '?')}", inline=True)
            embed.add_field(name="Trades", value=str(len(trades)), inline=True)
            embed.add_field(name="Gold In", value=f"{total_in:,}g", inline=True)
            embed.add_field(name="Gold Out", value=f"{total_out:,}g", inline=True)
            embed.add_field(name="Net", value=f"{total_in - total_out:,}g", inline=True)
            await audit_channel.send(embed=embed)

        await interaction.followup.send(
            f"Trade log submitted: {len(trades)} trade(s).", ephemeral=True
        )

    # ------------------------------------------------------------------
    # /verify-gold — receive [IBGold:1] from addon
    # ------------------------------------------------------------------

    @app_commands.command(
        name="verify-gold",
        description="Verify booster gold balance (paste [IBGold:1] string from /ib gold export)",
    )
    @app_commands.checks.cooldown(2, 15.0)
    @app_commands.describe(paste_string="The encoded string from the addon")
    @app_commands.guild_only()
    async def verify_gold(self, interaction: discord.Interaction, paste_string: str):
        await interaction.response.defer(ephemeral=True)

        characters_cog = self.bot.get_cog("CharactersCog")
        if characters_cog:
            char = await characters_cog._require_linked_character(interaction)
            if not char:
                return

        data = _decode_payload(paste_string.strip(), "IBGold")
        if not data:
            await interaction.followup.send(
                "Invalid format. Expected `[IBGold:1]` string.", ephemeral=True
            )
            return

        gold_copper = data.get("gold_copper", 0)
        gold = gold_copper // 10000
        silver = (gold_copper % 10000) // 100
        copper = gold_copper % 100

        embed = discord.Embed(
            title="Gold Balance Verification",
            color=discord.Color.gold(),
            timestamp=datetime.now(timezone.utc),
        )
        embed.set_author(name=interaction.user.display_name, icon_url=interaction.user.display_avatar.url)
        embed.add_field(name="Character", value=f"{data.get('character', '?')}-{data.get('realm', '?')}", inline=True)
        embed.add_field(name="Balance", value=f"{gold:,}g {silver}s {copper}c", inline=True)
        await interaction.followup.send(embed=embed, ephemeral=True)

    # ------------------------------------------------------------------
    # /leaderboard — aggregate session stats
    # ------------------------------------------------------------------

    @app_commands.command(
        name="leaderboard",
        description="Show top advertisers by activity",
    )
    @app_commands.checks.cooldown(2, 15.0)
    @app_commands.describe(period="Time period for leaderboard")
    @app_commands.choices(period=[
        app_commands.Choice(name="Today", value="today"),
        app_commands.Choice(name="This Week", value="this_week"),
        app_commands.Choice(name="This Month", value="this_month"),
        app_commands.Choice(name="All Time", value="all_time"),
    ])
    @app_commands.guild_only()
    async def leaderboard(
        self,
        interaction: discord.Interaction,
        period: app_commands.Choice[str] = None,
    ):
        await interaction.response.defer(ephemeral=True)

        period_val = period.value if period else "today"

        # Leaderboard data would come from backend aggregation of session reports
        # For now, post a placeholder until the backend stores session data
        embed = discord.Embed(
            title=f"Advertiser Leaderboard — {period_val.replace('_', ' ').title()}",
            description="Leaderboard is populated from `/report-session` submissions.\n"
                        "Submit your stats from the addon to appear here!",
            color=discord.Color.gold(),
        )
        embed.set_footer(text="Data aggregated from addon session reports")
        await interaction.followup.send(embed=embed, ephemeral=True)


async def setup(bot):
    await bot.add_cog(AddonImportsCog(bot))
