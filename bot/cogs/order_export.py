"""Order, roster, and whisper export cog for addon integration.

Generates [IBOrder:1], [IBRoster:1], [IBWhisper:1] encoded strings
from order data that boosters can import into the WoW addon.
"""

import json
import base64
import logging

import discord
from discord.ext import commands
from discord import app_commands
from config import Config

logger = logging.getLogger(__name__)


def _encode(prefix: str, payload: dict) -> str:
    raw = json.dumps(payload, separators=(",", ":"))
    return f"[{prefix}:1]{base64.b64encode(raw.encode()).decode()}"


class OrderExportCog(commands.Cog):
    """Commands for exporting order data to the addon."""

    def __init__(self, bot):
        self.bot = bot

    @property
    def _session(self):
        return self.bot.api_client.session

    def _is_team_member(self, member: discord.Member) -> bool:
        return any(
            role.id in (Config.ADVERTISER_ROLE_ID, Config.BOOSTER_ROLE_ID, Config.ADMIN_ROLE_ID)
            for role in member.roles
        )

    async def _fetch_order(self, order_number: str) -> dict | None:
        try:
            async with self._session.get(f"/bot/orders/{order_number}") as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except Exception as e:
            logger.error("Fetch order error: %s", e)
            return None

    async def _fetch_order_boosters(self, order_number: str) -> list:
        try:
            async with self._session.get(f"/bot/orders/{order_number}/boosters") as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data if isinstance(data, list) else data.get("boosters", [])
                return []
        except Exception as e:
            logger.error("Fetch order boosters error: %s", e)
            return []

    async def _get_booster_characters(self, discord_ids: list[str]) -> dict:
        """Lookup linked characters for a list of discord IDs. Returns {discord_id: char_dict}."""
        chars = {}
        for did in discord_ids:
            try:
                async with self._session.get(f"/bot/characters/{did}") as resp:
                    if resp.status == 200:
                        chars[did] = await resp.json()
            except Exception as e:
                logger.error("Character lookup error for %s: %s", did, e)
        return chars

    @app_commands.command(
        name="order-export",
        description="Export order data for addon import (Group Inviter + Whisper)",
    )
    @app_commands.describe(order_number="The order number (e.g., IB-001234)")
    @app_commands.guild_only()
    async def order_export(self, interaction: discord.Interaction, order_number: str):
        if not self._is_team_member(interaction.user):
            await interaction.response.send_message("Team role required.", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)

        characters_cog = self.bot.get_cog("CharactersCog")
        if characters_cog:
            char = await characters_cog._require_linked_character(interaction)
            if not char:
                return

        order = await self._fetch_order(order_number)
        if not order:
            await interaction.followup.send(f"Order `{order_number}` not found.", ephemeral=True)
            return

        boosters = await self._fetch_order_boosters(order_number)
        booster_names = []
        for b in boosters:
            # Try to get linked character name
            did = b.get("discord_id") or b.get("booster_discord_id")
            if did:
                try:
                    async with self._session.get(f"/bot/characters/{did}") as resp:
                        if resp.status == 200:
                            ch = await resp.json()
                            booster_names.append({"name": ch["character_name"], "realm": ch["character_realm"]})
                            continue
                except Exception:
                    pass
            # Fallback to booster username
            bname = b.get("character_name") or b.get("discord_username") or "Unknown"
            booster_names.append({"name": bname, "realm": b.get("character_realm", "Unknown")})

        service_name = order.get("service_name", "Unknown Service")
        whisper_template = f"Hi! Your {service_name} boost is ready. Invite incoming!"

        payload = {
            "version": 1,
            "order_number": order_number,
            "buyer": {
                "name": order.get("character_name", "Unknown"),
                "realm": order.get("character_realm", "Unknown"),
            },
            "boosters": booster_names,
            "service": service_name,
            "whisper_template": whisper_template,
        }
        encoded = _encode("IBOrder", payload)

        embed = discord.Embed(title="Order Export", color=discord.Color.blue())
        embed.add_field(name="Order", value=order_number, inline=True)
        embed.add_field(name="Service", value=service_name[:50], inline=True)
        embed.add_field(
            name="Buyer",
            value=f"{payload['buyer']['name']}-{payload['buyer']['realm']}",
            inline=True,
        )
        embed.add_field(
            name="Import",
            value="In WoW: `/ib order` and paste the string below.",
            inline=False,
        )
        if len(encoded) <= 1900:
            embed.add_field(name="String", value=f"```\n{encoded}\n```", inline=False)
        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(
        name="roster-export",
        description="Export booster roster for addon Group Inviter",
    )
    @app_commands.describe(order_number="The order number")
    @app_commands.guild_only()
    async def roster_export(self, interaction: discord.Interaction, order_number: str):
        if not self._is_team_member(interaction.user):
            await interaction.response.send_message("Team role required.", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)

        characters_cog = self.bot.get_cog("CharactersCog")
        if characters_cog:
            char = await characters_cog._require_linked_character(interaction)
            if not char:
                return

        boosters = await self._fetch_order_boosters(order_number)
        if not boosters:
            await interaction.followup.send(f"No boosters assigned to `{order_number}`.", ephemeral=True)
            return

        # Look up linked characters for all boosters
        discord_ids = [b.get("discord_id") or b.get("booster_discord_id") for b in boosters if b.get("discord_id") or b.get("booster_discord_id")]
        chars = await self._get_booster_characters(discord_ids)

        unlinked = []
        players = []
        for b in boosters:
            did = b.get("discord_id") or b.get("booster_discord_id")
            if did and did in chars:
                ch = chars[did]
                players.append({
                    "name": ch["character_name"],
                    "realm": ch["character_realm"],
                    "role": b.get("role", "dps"),
                })
            else:
                unlinked.append(b.get("discord_username") or did or "Unknown")

        if unlinked:
            await interaction.followup.send(
                f"Cannot export roster: these boosters have no linked character: {', '.join(unlinked)}"
                "\nThey need to run `/link-character` first.",
                ephemeral=True,
            )
            return

        payload = {"version": 1, "order_number": order_number, "players": players}
        encoded = _encode("IBRoster", payload)

        embed = discord.Embed(title="Roster Export", color=discord.Color.green())
        embed.add_field(name="Order", value=order_number, inline=True)
        embed.add_field(name="Players", value=str(len(players)), inline=True)
        embed.add_field(name="Import", value="In WoW: `/ib roster`", inline=False)
        if len(encoded) <= 1900:
            embed.add_field(name="String", value=f"```\n{encoded}\n```", inline=False)
        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(
        name="whisper-export",
        description="Export whisper templates for addon Buyer Whisperer",
    )
    @app_commands.describe(order_number="The order number")
    @app_commands.guild_only()
    async def whisper_export(self, interaction: discord.Interaction, order_number: str):
        if not self._is_team_member(interaction.user):
            await interaction.response.send_message("Team role required.", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)

        characters_cog = self.bot.get_cog("CharactersCog")
        if characters_cog:
            char = await characters_cog._require_linked_character(interaction)
            if not char:
                return

        order = await self._fetch_order(order_number)
        if not order:
            await interaction.followup.send(f"Order `{order_number}` not found.", ephemeral=True)
            return

        service_name = order.get("service_name", "Unknown Service")
        buyer_name = order.get("character_name", "Unknown")
        buyer_realm = order.get("character_realm", "Unknown")

        payload = {
            "version": 1,
            "targets": [{
                "name": f"{buyer_name}-{buyer_realm}",
                "realm": buyer_realm,
                "message": f"Hi! Your {service_name} boost is ready. Please accept the group invite!",
            }],
        }
        encoded = _encode("IBWhisper", payload)

        embed = discord.Embed(title="Whisper Export", color=discord.Color.purple())
        embed.add_field(name="Order", value=order_number, inline=True)
        embed.add_field(name="Buyer", value=f"{buyer_name}-{buyer_realm}", inline=True)
        embed.add_field(name="Import", value="In WoW: `/ib import` and paste below.", inline=False)
        if len(encoded) <= 1900:
            embed.add_field(name="String", value=f"```\n{encoded}\n```", inline=False)
        await interaction.followup.send(embed=embed, ephemeral=True)


async def setup(bot):
    await bot.add_cog(OrderExportCog(bot))
