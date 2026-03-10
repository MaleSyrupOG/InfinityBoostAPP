"""Macro/price export cog for addon integration.

Generates [IBDiscord:1] encoded strings from live service prices
that boosters can import into the WoW addon.
"""

import json
import base64
import logging
from io import BytesIO

import discord
from discord.ext import commands
from discord import app_commands
from config import Config

logger = logging.getLogger(__name__)


def _format_gold(amount: int) -> str:
    """Format gold amount for display in macro text."""
    if amount >= 1_000_000:
        return f"{amount / 1_000_000:.1f}M"
    elif amount >= 1_000:
        return f"{amount / 1_000:.0f}k"
    return str(amount)


def _encode_payload(payload: dict) -> str:
    """Encode a dict as [IBDiscord:1] + base64(JSON)."""
    raw = json.dumps(payload, separators=(",", ":"))
    encoded = base64.b64encode(raw.encode()).decode()
    return f"[IBDiscord:1]{encoded}"


# Default localvars for macro templates
_DEFAULT_LOCALVARS = "local pname = UnitName('player')\nlocal realm = GetRealmName()"

# Category display names for macrotext
_CATEGORY_LABELS = {
    "MYTHIC_PLUS": "M+",
    "RAID": "Raid",
    "PVP": "PvP",
    "LEVELING": "Leveling",
    "BUNDLES": "Bundle",
}


class MacroExportCog(commands.Cog):
    """Commands for exporting service macros to the addon."""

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

    def _is_advertiser_or_admin(self, member: discord.Member) -> bool:
        return any(
            role.id in (Config.ADVERTISER_ROLE_ID, Config.ADMIN_ROLE_ID)
            for role in member.roles
        )

    async def _fetch_services(self) -> list:
        try:
            async with self.bot.api_client.session.get(
                "/services", params={"active_only": "true"}
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                return []
        except Exception as e:
            logger.error("Fetch services error: %s", e)
            return []

    def _build_macro_templates(self, services: list) -> list:
        """Convert services to addon macro template dicts."""
        macros = []
        for svc in services:
            name = svc.get("name", "Unknown Service")
            category = svc.get("category", "OTHER")
            price_eu = svc.get("price_eu", 0)
            price_us = svc.get("price_us", 0)
            cat_label = _CATEGORY_LABELS.get(category, category.title())

            macrotext = (
                f"WTS [{cat_label}] {name}! "
                f"EU: {_format_gold(price_eu)}g | US: {_format_gold(price_us)}g | "
                "Fast & Safe! discord.gg/infinityboost "
                "Whisper ..pname.. on ..realm..!"
            )

            macros.append({
                "macrotext": macrotext,
                "localvars": _DEFAULT_LOCALVARS,
                "channel": "Trade",
                "channels": ["Trade", "Services"],
                "defaultCD": 60,
                "tags": ["pricelist", category.lower()],
            })
        return macros

    @app_commands.command(
        name="macro-export",
        description="Generate addon import string with current service prices (Advertiser/Admin)",
    )
    @app_commands.checks.cooldown(2, 15.0)
    @app_commands.guild_only()
    async def macro_export(self, interaction: discord.Interaction):
        if not self._is_advertiser_or_admin(interaction.user):
            await interaction.response.send_message(
                "Advertiser or Admin role required.", ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True)

        # Check verified character
        characters_cog = self.bot.get_cog("CharactersCog")
        if characters_cog:
            char = await characters_cog.require_verified_character(interaction)
            if not char:
                return

        services = await self._fetch_services()
        if not services:
            await interaction.followup.send(
                "No active services found.", ephemeral=True
            )
            return

        macros = self._build_macro_templates(services)
        payload = {
            "version": 1,
            "source": "discord",
            "macros": macros,
        }
        encoded = _encode_payload(payload)

        embed = discord.Embed(
            title="Macro Export",
            description=f"Generated **{len(macros)}** macro templates from active services.",
            color=discord.Color.gold(),
        )
        embed.add_field(
            name="How to Import",
            value="1. In WoW: `/ib pricelist`\n2. Paste the string below\n3. Click Import",
            inline=False,
        )

        if len(encoded) <= 1900:
            embed.add_field(
                name="Import String",
                value=f"```\n{encoded}\n```",
                inline=False,
            )
            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            # Send as file attachment
            file = discord.File(
                BytesIO(encoded.encode()), filename="ib_macros.txt"
            )
            embed.add_field(
                name="Import String",
                value="String too long for message — see attached file.",
                inline=False,
            )
            await interaction.followup.send(
                embed=embed, file=file, ephemeral=True
            )

    @app_commands.command(
        name="announce-prices",
        description="[Admin] Post macro export string in a channel for all advertisers",
    )
    @app_commands.checks.cooldown(3, 30.0)
    @app_commands.guild_only()
    async def announce_prices(self, interaction: discord.Interaction):
        if not any(role.id == Config.ADMIN_ROLE_ID for role in interaction.user.roles):
            await interaction.response.send_message(
                "Admin role required.", ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True)

        services = await self._fetch_services()
        if not services:
            await interaction.followup.send(
                "No active services found.", ephemeral=True
            )
            return

        macros = self._build_macro_templates(services)
        payload = {
            "version": 1,
            "source": "discord",
            "macros": macros,
        }
        encoded = _encode_payload(payload)

        embed = discord.Embed(
            title="Updated Price List Macros",
            description=(
                f"**{len(macros)}** macro templates updated with latest prices.\n\n"
                "**To import:** In WoW type `/ib pricelist`, paste the string below, click Import."
            ),
            color=discord.Color.gold(),
        )

        # Post in the current channel (non-ephemeral)
        if len(encoded) <= 1900:
            embed.add_field(
                name="Import String",
                value=f"```\n{encoded}\n```",
                inline=False,
            )
            await interaction.channel.send(embed=embed)
        else:
            file = discord.File(
                BytesIO(encoded.encode()), filename="ib_macros.txt"
            )
            await interaction.channel.send(embed=embed, file=file)

        await interaction.followup.send(
            "Price announcement posted.", ephemeral=True
        )


async def setup(bot):
    await bot.add_cog(MacroExportCog(bot))
