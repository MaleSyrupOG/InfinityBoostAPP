"""Payout export cog for addon integration.

Generates [IBPayout:1] encoded strings with gold distribution lists
that collectors can import into the addon's Mail Sender.
Supports multi-order bulk export with per-booster aggregation.
"""

import base64
import json
import logging
from collections import Counter, defaultdict
from io import BytesIO

import discord
from discord.ext import commands
from cogs.base import BaseCog
from discord import app_commands
from config import Config

logger = logging.getLogger(__name__)

FIELD = 1024  # what Discord takes in a field. With more, it refuses the whole message
DETAILS = "ib_payouts_details.txt"


def _encode(prefix: str, payload: dict) -> str:
    raw = json.dumps(payload, separators=(",", ":"))
    return f"[{prefix}:1]{base64.b64encode(raw.encode()).decode()}"


def _fit(lines: list[str]) -> str:
    """The lines that a field takes. If they do not all fit, the file with the details has them."""
    if len("\n".join(lines)) <= FIELD:
        return "\n".join(lines)
    note = f"… all of it in {DETAILS}"
    kept = []
    for line in lines:
        if len("\n".join([*kept, line, note])) > FIELD:
            break
        kept.append(line)
    return "\n".join([*kept, note])


class PayoutExportCog(BaseCog):
    """Commands for exporting payout data to the addon."""

    def __init__(self, bot):
        self.bot = bot

    @property
    def _session(self):
        return self.bot.api_client.session

    async def _get_payout_character(self, discord_id: str) -> dict | None:
        """Get linked character with payout name/realm. {} if they have none, None if it could not be read."""
        try:
            async with self._session.get(f"/bot/characters/{discord_id}") as resp:
                if resp.status == 200:
                    return await resp.json()
                if resp.status == 404:
                    return {}
                logger.warning("[PayoutExport] The character of %s answered %s", discord_id, resp.status)
        except Exception as e:
            logger.warning("[PayoutExport] Could not read the character of %s: %s", discord_id, e)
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

        # Booster Pays knows who is owed what: the share that was saved, and not the ones paid or on their way
        owed = await self.bot.shared_api.payouts_to_send(order_numbers)
        if not owed or "error" in owed:
            reason = owed["error"] if owed else "I could not read the payouts. Try again later."
            await interaction.followup.send(f"Nothing was exported. {reason}", ephemeral=True)
            return

        gold, names, numbers = Counter(), {}, defaultdict(list)
        for row in owed["payouts"]:
            who = row["discord_id"]
            gold[who] += row["amount"]
            names[who] = discord.utils.escape_markdown(row["discord_username"])
            numbers[who].append(row["order_number"])

        # Aggregate per character: {"name-realm": {name, realm, amount, orders}}
        aggregated = {}
        unlinked = []
        for who, amount in gold.items():
            ch = await self._get_payout_character(who)
            if not ch:
                why = "their character could not be read. Try again later" if ch is None \
                    else "without a character. They need `/link-character`"
                unlinked.append(f"{names[who]}: {amount:,}g ({', '.join(numbers[who])}), {why}")
                continue
            payout_name = ch.get("payout_name") or ch["character_name"]
            payout_realm = ch.get("payout_realm") or ch["character_realm"]
            entry = aggregated.setdefault(
                f"{payout_name}-{payout_realm}", {"name": payout_name, "realm": payout_realm, "amount": 0, "orders": []},
            )
            entry["amount"] += amount
            entry["orders"] += numbers[who]

        not_exported = [
            f"**{discord.utils.escape_markdown(row['order_number'])}**: {row['reason']}"
            + (f" ({', '.join(map(discord.utils.escape_markdown, row['boosters']))})" if row["boosters"] else "")
            for row in owed["left_out"]
        ] + unlinked

        breakdown = []
        for key, entry in aggregated.items():
            orders_str = ", ".join(entry["orders"][:3]) + ("..." if len(entry["orders"]) > 3 else "")
            breakdown.append(f"`{key}`: **{entry['amount']:,}g** ({orders_str})")

        files = []
        if any(len("\n".join(lines)) > FIELD for lines in (breakdown, not_exported)):
            everything = "\n".join([*breakdown, "", "Not exported", *not_exported])
            files.append(discord.File(BytesIO(everything.encode()), filename=DETAILS))

        if not aggregated:
            text = "\n".join(["No payouts to export.", *([_fit(not_exported)] if not_exported else [])])
            await interaction.followup.send(text, files=files, ephemeral=True)
            return

        # Build payload
        payouts = [{"name": v["name"], "realm": v["realm"], "amount": v["amount"]} for v in aggregated.values()]
        sent = {number for entry in aggregated.values() for number in entry["orders"]}
        exported = [order["order_number"] for order in owed["orders"] if order["order_number"] in sent]
        encoded = _encode("IBPayout", {"version": 1, "orders": exported, "payouts": payouts})

        # Build embed
        embed = discord.Embed(title="Payout Export", color=discord.Color.green())
        embed.add_field(
            name="Orders",
            value=f"{len(exported)} order(s): {', '.join(exported[:5])}{'...' if len(exported) > 5 else ''}",
            inline=False,
        )
        customers = sum(order["total_gold"] for order in owed["orders"] if order["order_number"] in sent)
        embed.add_field(name="Gold from Customers", value=f"{customers:,}g", inline=True)
        embed.add_field(name="Booster Cut", value=f"{sum(p['amount'] for p in payouts):,}g", inline=True)
        embed.add_field(name="Recipients", value=str(len(payouts)), inline=True)
        embed.add_field(name="Breakdown (per booster)", value=_fit(breakdown), inline=False)
        if not_exported:
            embed.add_field(name="Not Exported", value=_fit(not_exported), inline=False)
        embed.add_field(
            name="Import",
            value="In WoW: `/ib payout` and paste the string below.",
            inline=False,
        )
        embed.add_field(
            name="After Sending It",
            value="Open these payouts in Booster Pays. Until they are there, the next export lists them again.",
            inline=False,
        )

        string = f"```\n{encoded}\n```"
        if len(string) <= FIELD:
            embed.add_field(name="String", value=string, inline=False)
        else:
            files.append(discord.File(BytesIO(encoded.encode()), filename="ib_payouts.txt"))
        await interaction.followup.send(embed=embed, files=files, ephemeral=True)


async def setup(bot):
    await bot.add_cog(PayoutExportCog(bot))
