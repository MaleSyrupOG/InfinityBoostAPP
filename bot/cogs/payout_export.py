"""Payout export cog for addon integration.

Generates [IBPayout:1] encoded strings with gold distribution lists
that collectors can import into the addon's Mail Sender.
Supports multi-order bulk export with per-booster aggregation.
"""

import asyncio
import base64
import json
import logging
from io import BytesIO

import aiohttp
import discord
from discord.ext import commands
from cogs.base import BaseCog
from discord import app_commands
from config import Config

logger = logging.getLogger(__name__)


def _encode(prefix: str, payload: dict) -> str:
    raw = json.dumps(payload, separators=(",", ":"))
    return f"[{prefix}:1]{base64.b64encode(raw.encode()).decode()}"


class PayoutExportCog(BaseCog):
    """Commands for exporting payout data to the addon."""

    def __init__(self, bot):
        self.bot = bot

    @property
    def _session(self):
        return self.bot.api_client.session

    async def _fetch_order(self, order_number: str) -> dict | None:
        try:
            async with self._session.get(f"/bot/orders/{order_number.strip().upper()}") as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("Fetch order %s API error: %s", order_number, e)
            return None
        except Exception as e:
            logger.error("Fetch order %s error: %s", order_number, e)
            return None

    async def _fetch_boosters(self, order_number: str) -> list:
        try:
            async with self._session.get(f"/bot/orders/{order_number.strip().upper()}/boosters") as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data if isinstance(data, list) else data.get("boosters", [])
                return []
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("Fetch boosters %s API error: %s", order_number, e)
            return []
        except Exception as e:
            logger.error("Fetch boosters %s error: %s", order_number, e)
            return []

    async def _get_payout_character(self, discord_id: str) -> dict | None:
        """Get linked character with payout name/realm."""
        try:
            async with self._session.get(f"/bot/characters/{discord_id}") as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except (aiohttp.ClientError, asyncio.TimeoutError):
            return None
        except Exception:
            return None

    @app_commands.command(
        name="payout-export",
        description="Export gold payout list for addon Mail Sender (supports multiple orders)",
    )
    @app_commands.checks.cooldown(2, 15.0)
    @app_commands.describe(
        orders="Order number(s), comma-separated (e.g., WOW-0001,WOW-0002,WOW-0003)"
    )
    @app_commands.guild_only()
    async def payout_export(self, interaction: discord.Interaction, orders: str):
        member = interaction.guild.get_member(interaction.user.id) if interaction.guild else None
        is_admin = (
            (member and any(role.id == Config.ADMIN_ROLE_ID for role in member.roles))
            or (member and member.guild_permissions.administrator)
        )
        if not is_admin:
            await interaction.response.send_message(
                "Admin role required.", ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True)

        characters_cog = self.bot.get_cog("CharactersCog")
        if characters_cog:
            char = await characters_cog._require_linked_character(interaction)
            if not char:
                return

        # Parse order numbers
        order_numbers = [o.strip().upper() for o in orders.split(",") if o.strip()]
        if not order_numbers:
            await interaction.followup.send("Provide at least one order number.", ephemeral=True)
            return

        # Aggregate payouts across all orders: {discord_id: {name, realm, total_amount}}
        aggregated = {}  # key: "name-realm", value: {name, realm, amount, orders}
        not_found = []
        no_boosters = []
        unlinked = []
        total_gold_all = 0
        booster_rate = Config.BOOSTER_EARNINGS_RATE

        for on in order_numbers:
            order = await self._fetch_order(on)
            if not order:
                not_found.append(on)
                continue

            boosters = await self._fetch_boosters(on)
            if not boosters:
                no_boosters.append(on)
                continue

            total_gold = order.get("total_gold", 0)
            total_gold_all += total_gold
            per_booster = int((total_gold * booster_rate) / len(boosters))

            for b in boosters:
                did = b.get("discord_id") or b.get("booster_discord_id")
                if not did:
                    uname = b.get("discord_username", "Unknown")
                    if uname not in unlinked:
                        unlinked.append(uname)
                    continue

                ch = await self._get_payout_character(did)
                if not ch:
                    uname = b.get("discord_username", did)
                    if uname not in unlinked:
                        unlinked.append(uname)
                    continue

                payout_name = ch.get("payout_name") or ch["character_name"]
                payout_realm = ch.get("payout_realm") or ch["character_realm"]
                key = f"{payout_name}-{payout_realm}"

                if key in aggregated:
                    aggregated[key]["amount"] += per_booster
                    aggregated[key]["orders"].append(on)
                else:
                    aggregated[key] = {
                        "name": payout_name,
                        "realm": payout_realm,
                        "amount": per_booster,
                        "orders": [on],
                    }

        # Report issues
        warnings = []
        if not_found:
            warnings.append(f"Orders not found: {', '.join(not_found)}")
        if no_boosters:
            warnings.append(f"No boosters assigned: {', '.join(no_boosters)}")
        if unlinked:
            warnings.append(f"Unlinked boosters (need `/link-character`): {', '.join(unlinked)}")

        if not aggregated:
            msg = "No payouts to export."
            if warnings:
                msg += "\n" + "\n".join(warnings)
            await interaction.followup.send(msg, ephemeral=True)
            return

        # Build payload
        payouts = [
            {"name": v["name"], "realm": v["realm"], "amount": v["amount"]}
            for v in aggregated.values()
        ]

        payload = {
            "version": 1,
            "orders": order_numbers,
            "payouts": payouts,
        }
        encoded = _encode("IBPayout", payload)

        # Calculate totals
        total_payout = sum(p["amount"] for p in payouts)

        # Build embed
        embed = discord.Embed(title="Payout Export", color=discord.Color.green())
        embed.add_field(
            name="Orders",
            value=f"{len(order_numbers)} order(s): {', '.join(order_numbers[:5])}{'...' if len(order_numbers) > 5 else ''}",
            inline=False,
        )
        embed.add_field(name="Order Total", value=f"{total_gold_all:,}g", inline=True)
        embed.add_field(name="Booster Cut (65%)", value=f"{total_payout:,}g", inline=True)
        embed.add_field(name="Recipients", value=str(len(payouts)), inline=True)

        # Show breakdown per recipient
        breakdown = []
        for p in payouts:
            orders_str = ", ".join(aggregated[f"{p['name']}-{p['realm']}"]["orders"][:3])
            if len(aggregated[f"{p['name']}-{p['realm']}"]["orders"]) > 3:
                orders_str += "..."
            breakdown.append(f"`{p['name']}-{p['realm']}`: **{p['amount']:,}g** ({orders_str})")
        embed.add_field(
            name="Breakdown (per booster)",
            value="\n".join(breakdown[:15]) + (f"\n... +{len(breakdown) - 15} more" if len(breakdown) > 15 else ""),
            inline=False,
        )

        if warnings:
            embed.add_field(name="Warnings", value="\n".join(warnings), inline=False)

        embed.add_field(
            name="Import",
            value="In WoW: `/ib payout` and paste the string below.",
            inline=False,
        )

        if len(encoded) <= 1900:
            embed.add_field(name="String", value=f"```\n{encoded}\n```", inline=False)
            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            file = discord.File(BytesIO(encoded.encode()), filename="ib_payouts.txt")
            await interaction.followup.send(embed=embed, file=file, ephemeral=True)


async def setup(bot):
    await bot.add_cog(PayoutExportCog(bot))
