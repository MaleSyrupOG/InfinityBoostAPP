"""Payout export cog for addon integration.

Generates [IBPayout:1] encoded strings with gold distribution lists
that collectors can import into the addon's Mail Sender.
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


class PayoutExportCog(commands.Cog):
    """Commands for exporting payout data to the addon."""

    def __init__(self, bot):
        self.bot = bot

    @property
    def _session(self):
        return self.bot.api_client.session

    @app_commands.command(
        name="payout-export",
        description="Export gold payout list for addon Mail Sender",
    )
    @app_commands.describe(order_number="The order number to calculate payouts for")
    @app_commands.guild_only()
    async def payout_export(self, interaction: discord.Interaction, order_number: str):
        if not any(
            role.id in (Config.ADVERTISER_ROLE_ID, Config.ADMIN_ROLE_ID)
            for role in interaction.user.roles
        ):
            await interaction.response.send_message(
                "Advertiser or Admin role required.", ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True)

        characters_cog = self.bot.get_cog("CharactersCog")
        if characters_cog:
            char = await characters_cog._require_linked_character(interaction)
            if not char:
                return

        # Fetch order
        try:
            async with self._session.get(f"/bot/orders/{order_number}") as resp:
                if resp.status != 200:
                    await interaction.followup.send(
                        f"Order `{order_number}` not found.", ephemeral=True
                    )
                    return
                order = await resp.json()
        except Exception as e:
            logger.error("Fetch order error: %s", e)
            await interaction.followup.send("Failed to fetch order.", ephemeral=True)
            return

        # Fetch assigned boosters
        try:
            async with self._session.get(f"/bot/orders/{order_number}/boosters") as resp:
                if resp.status == 200:
                    data = await resp.json()
                    boosters = data if isinstance(data, list) else data.get("boosters", [])
                else:
                    boosters = []
        except Exception as e:
            logger.error("Fetch boosters error: %s", e)
            boosters = []

        if not boosters:
            await interaction.followup.send(
                f"No boosters assigned to `{order_number}`.", ephemeral=True
            )
            return

        total_gold = order.get("total_gold", 0)
        booster_rate = 0.65  # BOOSTER_EARNINGS_RATE from backend config
        per_booster = int((total_gold * booster_rate) / len(boosters))

        # Look up linked characters — use payout_name/payout_realm (payment alt if set)
        payouts = []
        unlinked = []
        for b in boosters:
            did = b.get("discord_id") or b.get("booster_discord_id")
            if not did:
                unlinked.append(b.get("discord_username", "Unknown"))
                continue

            try:
                async with self._session.get(f"/bot/characters/{did}") as resp:
                    if resp.status == 200:
                        ch = await resp.json()
                        # Use payout_name/payout_realm (payment alt if set, else main)
                        payouts.append({
                            "name": ch.get("payout_name") or ch["character_name"],
                            "realm": ch.get("payout_realm") or ch["character_realm"],
                            "amount": per_booster,
                        })
                    else:
                        unlinked.append(b.get("discord_username", did))
            except Exception as e:
                logger.error("Character lookup error: %s", e)
                unlinked.append(b.get("discord_username", did))

        if unlinked:
            await interaction.followup.send(
                "Cannot export payouts. These boosters have no linked character: " + ", ".join(unlinked) +
                "\nThey need to run `/link-character` first.",
                ephemeral=True,
            )
            return

        payload = {
            "version": 1,
            "order_number": order_number,
            "payouts": payouts,
        }
        encoded = _encode("IBPayout", payload)

        embed = discord.Embed(title="Payout Export", color=discord.Color.green())
        embed.add_field(name="Order", value=order_number, inline=True)
        embed.add_field(name="Total Gold", value=f"{total_gold:,}g", inline=True)
        embed.add_field(name="Boosters", value=str(len(payouts)), inline=True)
        embed.add_field(name="Per Booster", value=f"{per_booster:,}g", inline=True)
        embed.add_field(
            name="Import",
            value="In WoW: `/ib payout` and paste the string below.",
            inline=False,
        )
        if len(encoded) <= 1900:
            embed.add_field(name="String", value=f"```\n{encoded}\n```", inline=False)
        await interaction.followup.send(embed=embed, ephemeral=True)


async def setup(bot):
    await bot.add_cog(PayoutExportCog(bot))
