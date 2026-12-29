"""Macro/price export cog for addon integration.

Generates [IBDiscord:1] encoded strings from live service prices
that boosters can import into the WoW addon.
"""

import base64
import json

import discord
from discord.ext import commands
from addon_text import add_import_text
from cogs.base import BaseCog, has_admin_role, refused
from discord import app_commands
from config import Config
from service_prices import sale_ends_notice, sold_in


def _format_gold(amount: int) -> str:
    """As short as it can be without announcing another price: a sale leaves amounts like 46,500. In the chat of the game
    everybody reads "k" as gold, and "80kg" as a weight."""
    if amount >= 1_000_000:
        millions = f"{amount / 1_000_000:.6f}".rstrip("0")
        return f"{millions}0M" if millions.endswith(".") else f"{millions}M"
    elif amount >= 1_000:
        return f"{amount / 1_000:.3f}".rstrip("0").rstrip(".") + "k"
    return f"{amount}g"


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


class MacroExportCog(BaseCog):
    """Commands for exporting service macros to the addon."""

    def __init__(self, bot):
        self.bot = bot

    def _is_advertiser_or_admin(self, member: discord.Member) -> bool:
        return has_admin_role(member) or any(role.id == Config.ADVERTISER_ROLE_ID for role in member.roles)

    async def _for_sale(self) -> list:
        """The services to announce: one without a price in any region has nothing to say."""
        return [service for service in await self.bot.shared_api.fetch_services() if sold_in(service)]

    def _build_macro_templates(self, services: list) -> list:
        """Convert services to addon macro template dicts."""
        macros = []
        for svc in services:
            name = svc.get("name", "Unknown Service")
            category = svc.get("category", "OTHER")
            least = "from " if svc["is_raid"] else ""  # a raid has the price of its cheapest seat
            prices = "".join(f"{region.upper()}: {least}{_format_gold(svc[f'price_{region}'])} | " for region in sold_in(svc))
            cat_label = _CATEGORY_LABELS.get(category, category.title())

            macrotext = (
                f"WTS [{cat_label}] {name}! {prices}"
                f"Fast & Safe! {Config.DISCORD_INVITE_URL.removeprefix('https://')} "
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

        services = await self._for_sale()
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
        notice = sale_ends_notice(services)
        if notice:
            embed.add_field(name="Sales in These Prices", value=notice, inline=False)

        attached = add_import_text(embed, "Import String", encoded, "ib_macros.txt")
        await interaction.followup.send(embed=embed, ephemeral=True, **attached)

    @app_commands.command(
        name="announce-prices",
        description="[Admin] Post macro export string in a channel for all advertisers",
    )
    @app_commands.checks.cooldown(3, 30.0)
    @app_commands.guild_only()
    async def announce_prices(self, interaction: discord.Interaction):
        if not has_admin_role(interaction.user):
            await interaction.response.send_message(
                "Admin role required.", ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True)

        # Everybody can read the prices. Announcing them is for who manages the services on the web.
        allowed = await self.bot.shared_api.check_permission(interaction.user.id, "MANAGE_CATALOG")
        if await refused(interaction, allowed, "The API does not answer. Please try again later."):
            return

        services = await self._for_sale()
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
        attached = add_import_text(embed, "Import String", encoded, "ib_macros.txt")
        await interaction.channel.send(embed=embed, **attached)

        notice = sale_ends_notice(services)
        await interaction.followup.send(
            "Price announcement posted." + (f"\n\n{notice}" if notice else ""), ephemeral=True
        )


async def setup(bot):
    await bot.add_cog(MacroExportCog(bot))
