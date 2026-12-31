"""Macro/price export cog for addon integration.

Generates [IBDiscord:1] codes from live service prices
that boosters can import into the WoW addon.
"""

import re

import discord
from addon_codes import addon_code
from addon_text import add_code
from cogs.base import BaseCog, RoleNeeded, has_admin_role, refused
from discord import app_commands
from config import Config
from service_prices import sale_ends_notice, sold_in
from talk import NO_ANSWER
from wording import counted


def _format_gold(amount: int) -> str:
    """As short as it can be without announcing another price: a sale leaves amounts like 46,500. In the chat of the game
    everybody reads "k" as gold, and "80kg" as a weight."""
    if amount >= 1_000_000:
        millions = f"{amount / 1_000_000:.6f}".rstrip("0")
        return f"{millions}0M" if millions.endswith(".") else f"{millions}M"
    elif amount >= 1_000:
        return f"{amount / 1_000:.3f}".rstrip("0").rstrip(".") + "k"
    return f"{amount}g"


def _as_said(name: str) -> str:
    """A name of the catalogue in a macro, which has two dots around each of its variables."""
    return re.sub(r"\.{2,}", "…", name)


# Default localvars for macro templates. The addon writes these two by itself (PRICE_LIST_VARIABLES in IBMacros.lua)
_DEFAULT_LOCALVARS = "local pname = UnitName('player')\nlocal realm = GetRealmName()"


class MacroExportCog(BaseCog):
    """Commands for exporting service macros to the addon."""

    def __init__(self, bot):
        self.bot = bot

    def _is_advertiser_or_admin(self, member: discord.Member) -> bool:
        return has_admin_role(member) or any(role.id == Config.ADVERTISER_ROLE_ID for role in member.roles)

    async def _for_sale(self) -> list | None:
        """The services to announce: one without a price in any region has nothing to say. None if the API does not say them."""
        services = await self.bot.shared_api.fetch_services()
        return services and [service for service in services if sold_in(service)]

    def _build_macro_templates(self, services: list) -> list:
        """Convert services to addon macro template dicts."""
        macros = []
        for svc in services:
            name = svc["name"]
            category = svc.get("category", "OTHER")
            least = "from " if svc["is_raid"] else ""  # a raid has the price of its cheapest seat
            # The chat of the game takes a | out
            prices = " / ".join(f"{region.upper()}: {least}{_format_gold(svc[f'price_{region}'])}" for region in sold_in(svc))

            macrotext = (
                f"WTS [{_as_said(svc['category_name'])}] {_as_said(name)}! {prices}. "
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
        description="Get the code of the price list for the addon, with the prices of now (advertisers)",
    )
    @app_commands.checks.cooldown(2, 15.0)
    @app_commands.guild_only()
    async def macro_export(self, interaction: discord.Interaction):
        if not self._is_advertiser_or_admin(interaction.user):
            await interaction.response.send_message(str(RoleNeeded("Advertiser")), ephemeral=True)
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
            await interaction.followup.send(NO_ANSWER if services is None else "Nothing is sold now.", ephemeral=True)
            return

        macros = self._build_macro_templates(services)
        payload = {
            "version": 1,
            "source": "discord",
            "macros": macros,
        }
        encoded = addon_code("IBDiscord", payload)

        embed = discord.Embed(
            title="Price List for the Addon",
            description=f"{counted(len(macros), 'macro')}, with the prices of now.",
            color=discord.Color.gold(),
        )
        notice = sale_ends_notice(services)
        if notice:
            embed.add_field(name="Sales in These Prices", value=notice, inline=False)

        attached = add_code(embed, "/ib pricelist", encoded, "ib_macros.txt")
        await interaction.followup.send(embed=embed, ephemeral=True, **attached)

    @app_commands.command(
        name="announce-prices",
        description="Post the code of the price list for the addon in this channel (admins)",
    )
    @app_commands.checks.cooldown(3, 30.0)
    @app_commands.guild_only()
    async def announce_prices(self, interaction: discord.Interaction):
        if not has_admin_role(interaction.user):
            await interaction.response.send_message(str(RoleNeeded("Admin")), ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)

        # Everybody can read the prices. Announcing them is for who manages the services on the web.
        allowed = await self.bot.shared_api.check_permission(interaction.user.id, "MANAGE_CATALOG")
        if await refused(interaction, allowed):
            return

        services = await self._for_sale()
        if not services:
            await interaction.followup.send(NO_ANSWER if services is None else "Nothing is sold now.", ephemeral=True)
            return

        macros = self._build_macro_templates(services)
        payload = {
            "version": 1,
            "source": "discord",
            "macros": macros,
        }
        encoded = addon_code("IBDiscord", payload)

        embed = discord.Embed(
            title="New Price List for the Addon",
            description=f"{counted(len(macros), 'macro')}, with the prices of now.",
            color=discord.Color.gold(),
        )

        # Post in the current channel (non-ephemeral)
        attached = add_code(embed, "/ib pricelist", encoded, "ib_macros.txt")
        await interaction.channel.send(embed=embed, **attached)

        notice = sale_ends_notice(services)
        await interaction.followup.send(
            "The price list is posted." + (f"\n\n{notice}" if notice else ""), ephemeral=True
        )


async def setup(bot):
    await bot.add_cog(MacroExportCog(bot))
