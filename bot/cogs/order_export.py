"""Order, roster, and whisper export cog for addon integration.

Generates [IBOrder:1], [IBRoster:1], [IBWhisper:1] encoded strings
from order data. Supports multi-order bulk export with deduplication.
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


def _encode(prefix: str, payload: dict) -> str:
    raw = json.dumps(payload, separators=(",", ":"))
    return f"[{prefix}:1]{base64.b64encode(raw.encode()).decode()}"


class OrderExportCog(commands.Cog):
    """Commands for exporting order data to the addon."""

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

    def _is_team_member(self, member: discord.Member) -> bool:
        return any(
            role.id in (Config.ADVERTISER_ROLE_ID, Config.BOOSTER_ROLE_ID, Config.ADMIN_ROLE_ID)
            for role in member.roles
        )

    async def _fetch_order(self, order_number: str) -> dict | None:
        try:
            async with self._session.get(f"/bot/orders/{order_number.strip().upper()}") as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except Exception as e:
            logger.error("Fetch order %s error: %s", order_number, e)
            return None

    async def _fetch_order_boosters(self, order_number: str) -> list:
        try:
            async with self._session.get(f"/bot/orders/{order_number.strip().upper()}/boosters") as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data if isinstance(data, list) else data.get("boosters", [])
                return []
        except Exception as e:
            logger.error("Fetch boosters %s error: %s", order_number, e)
            return []

    async def _get_character(self, discord_id: str) -> dict | None:
        try:
            async with self._session.get(f"/bot/characters/{discord_id}") as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except Exception:
            return None

    async def _resolve_booster_name(self, booster: dict) -> dict | None:
        """Resolve booster to {name, realm} from linked character or fallback."""
        did = booster.get("discord_id") or booster.get("booster_discord_id")
        if did:
            ch = await self._get_character(did)
            if ch:
                return {"name": ch["character_name"], "realm": ch["character_realm"]}
        # Fallback
        bname = booster.get("character_name") or booster.get("discord_username")
        if bname:
            return {"name": bname, "realm": booster.get("character_realm", "Unknown")}
        return None

    # ------------------------------------------------------------------
    # /order-export — supports comma-separated order numbers
    # ------------------------------------------------------------------

    @app_commands.command(
        name="order-export",
        description="Export order data for addon (Group Inviter + Whisper). Supports multiple orders.",
    )
    @app_commands.checks.cooldown(2, 15.0)
    @app_commands.describe(
        orders="Order number(s), comma-separated (e.g., WOW-0001,WOW-0002)"
    )
    @app_commands.guild_only()
    async def order_export(self, interaction: discord.Interaction, orders: str):
        if not self._is_team_member(interaction.user):
            await interaction.response.send_message("Team role required.", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)

        characters_cog = self.bot.get_cog("CharactersCog")
        if characters_cog:
            char = await characters_cog._require_linked_character(interaction)
            if not char:
                return

        order_numbers = [o.strip().upper() for o in orders.split(",") if o.strip()]
        if not order_numbers:
            await interaction.followup.send("Provide at least one order number.", ephemeral=True)
            return

        # Collect all buyers and boosters across orders, deduplicated
        all_buyers = {}  # key: "name-realm"
        all_boosters = {}  # key: "name-realm"
        whisper_targets = []
        not_found = []

        for on in order_numbers:
            order = await self._fetch_order(on)
            if not order:
                not_found.append(on)
                continue

            buyer_name = order.get("character_name", "Unknown")
            buyer_realm = order.get("character_realm", "Unknown")
            buyer_key = f"{buyer_name}-{buyer_realm}"
            all_buyers[buyer_key] = {"name": buyer_name, "realm": buyer_realm}

            service_name = order.get("service_name", "Unknown Service")
            whisper_targets.append({
                "name": buyer_key,
                "realm": buyer_realm,
                "message": f"Hi! Your {service_name} boost is ready. Please accept the group invite!",
            })

            boosters = await self._fetch_order_boosters(on)
            for b in boosters:
                resolved = await self._resolve_booster_name(b)
                if resolved:
                    key = f"{resolved['name']}-{resolved['realm']}"
                    all_boosters[key] = resolved

        if not all_buyers:
            msg = "No orders found."
            if not_found:
                msg += f" Not found: {', '.join(not_found)}"
            await interaction.followup.send(msg, ephemeral=True)
            return

        # Build invite list: buyers first, then boosters
        invite_names = list(all_buyers.values()) + list(all_boosters.values())

        payload = {
            "version": 1,
            "order_numbers": order_numbers,
            "buyer": list(all_buyers.values())[0],  # primary buyer for backward compat
            "boosters": list(all_boosters.values()),
            "all_invite_targets": invite_names,
            "service": "Multiple orders" if len(order_numbers) > 1 else whisper_targets[0]["message"] if whisper_targets else "",
            "whisper_template": whisper_targets[0]["message"] if whisper_targets else "",
        }
        encoded = _encode("IBOrder", payload)

        embed = discord.Embed(title="Order Export", color=discord.Color.blue())
        embed.add_field(
            name="Orders",
            value=", ".join(order_numbers[:10]) + ("..." if len(order_numbers) > 10 else ""),
            inline=False,
        )
        embed.add_field(name="Buyers", value=str(len(all_buyers)), inline=True)
        embed.add_field(name="Boosters", value=str(len(all_boosters)), inline=True)
        if not_found:
            embed.add_field(name="Not Found", value=", ".join(not_found), inline=False)
        embed.add_field(name="Import", value="In WoW: `/ib order` and paste below.", inline=False)

        if len(encoded) <= 1900:
            embed.add_field(name="String", value=f"```\n{encoded}\n```", inline=False)
            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            file = discord.File(BytesIO(encoded.encode()), filename="ib_order.txt")
            await interaction.followup.send(embed=embed, file=file, ephemeral=True)

    # ------------------------------------------------------------------
    # /roster-export — supports comma-separated order numbers
    # ------------------------------------------------------------------

    @app_commands.command(
        name="roster-export",
        description="Export booster roster for addon Group Inviter. Supports multiple orders.",
    )
    @app_commands.checks.cooldown(2, 15.0)
    @app_commands.describe(
        orders="Order number(s), comma-separated (e.g., WOW-0001,WOW-0002)"
    )
    @app_commands.guild_only()
    async def roster_export(self, interaction: discord.Interaction, orders: str):
        if not self._is_team_member(interaction.user):
            await interaction.response.send_message("Team role required.", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)

        characters_cog = self.bot.get_cog("CharactersCog")
        if characters_cog:
            char = await characters_cog._require_linked_character(interaction)
            if not char:
                return

        order_numbers = [o.strip().upper() for o in orders.split(",") if o.strip()]
        if not order_numbers:
            await interaction.followup.send("Provide at least one order number.", ephemeral=True)
            return

        # Collect all boosters deduplicated
        all_players = {}  # key: "name-realm"
        unlinked = []
        not_found = []

        for on in order_numbers:
            boosters = await self._fetch_order_boosters(on)
            if not boosters:
                order = await self._fetch_order(on)
                if not order:
                    not_found.append(on)
                continue

            for b in boosters:
                did = b.get("discord_id") or b.get("booster_discord_id")
                if not did:
                    uname = b.get("discord_username", "Unknown")
                    if uname not in unlinked:
                        unlinked.append(uname)
                    continue

                ch = await self._get_character(did)
                if ch:
                    key = f"{ch['character_name']}-{ch['character_realm']}"
                    if key not in all_players:
                        all_players[key] = {
                            "name": ch["character_name"],
                            "realm": ch["character_realm"],
                            "role": b.get("role", "dps"),
                        }
                else:
                    uname = b.get("discord_username", did)
                    if uname not in unlinked:
                        unlinked.append(uname)

        if unlinked:
            await interaction.followup.send(
                "Cannot export roster. Unlinked boosters: " + ", ".join(unlinked) +
                "\nThey need to run `/link-character` first.",
                ephemeral=True,
            )
            return

        if not all_players:
            msg = "No players to export."
            if not_found:
                msg += f" Orders not found: {', '.join(not_found)}"
            await interaction.followup.send(msg, ephemeral=True)
            return

        payload = {
            "version": 1,
            "orders": order_numbers,
            "players": list(all_players.values()),
        }
        encoded = _encode("IBRoster", payload)

        embed = discord.Embed(title="Roster Export", color=discord.Color.green())
        embed.add_field(
            name="Orders",
            value=", ".join(order_numbers[:10]) + ("..." if len(order_numbers) > 10 else ""),
            inline=False,
        )
        embed.add_field(name="Players", value=str(len(all_players)), inline=True)
        if not_found:
            embed.add_field(name="Not Found", value=", ".join(not_found), inline=False)
        embed.add_field(name="Import", value="In WoW: `/ib roster`", inline=False)

        if len(encoded) <= 1900:
            embed.add_field(name="String", value=f"```\n{encoded}\n```", inline=False)
            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            file = discord.File(BytesIO(encoded.encode()), filename="ib_roster.txt")
            await interaction.followup.send(embed=embed, file=file, ephemeral=True)

    # ------------------------------------------------------------------
    # /whisper-export — supports comma-separated order numbers
    # ------------------------------------------------------------------

    @app_commands.command(
        name="whisper-export",
        description="Export whisper templates for addon Buyer Whisperer. Supports multiple orders.",
    )
    @app_commands.checks.cooldown(2, 15.0)
    @app_commands.describe(
        orders="Order number(s), comma-separated (e.g., WOW-0001,WOW-0002)"
    )
    @app_commands.guild_only()
    async def whisper_export(self, interaction: discord.Interaction, orders: str):
        if not self._is_team_member(interaction.user):
            await interaction.response.send_message("Team role required.", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)

        characters_cog = self.bot.get_cog("CharactersCog")
        if characters_cog:
            char = await characters_cog._require_linked_character(interaction)
            if not char:
                return

        order_numbers = [o.strip().upper() for o in orders.split(",") if o.strip()]
        if not order_numbers:
            await interaction.followup.send("Provide at least one order number.", ephemeral=True)
            return

        targets = []
        seen = set()
        not_found = []

        for on in order_numbers:
            order = await self._fetch_order(on)
            if not order:
                not_found.append(on)
                continue

            buyer_name = order.get("character_name", "Unknown")
            buyer_realm = order.get("character_realm", "Unknown")
            buyer_key = f"{buyer_name}-{buyer_realm}"
            service_name = order.get("service_name", "Unknown Service")

            if buyer_key not in seen:
                seen.add(buyer_key)
                targets.append({
                    "name": buyer_key,
                    "realm": buyer_realm,
                    "message": f"Hi! Your {service_name} boost is ready. Please accept the group invite!",
                })

        if not targets:
            msg = "No whisper targets found."
            if not_found:
                msg += f" Orders not found: {', '.join(not_found)}"
            await interaction.followup.send(msg, ephemeral=True)
            return

        payload = {"version": 1, "targets": targets}
        encoded = _encode("IBWhisper", payload)

        embed = discord.Embed(title="Whisper Export", color=discord.Color.purple())
        embed.add_field(
            name="Orders",
            value=", ".join(order_numbers[:10]) + ("..." if len(order_numbers) > 10 else ""),
            inline=False,
        )
        embed.add_field(name="Targets", value=str(len(targets)), inline=True)
        if not_found:
            embed.add_field(name="Not Found", value=", ".join(not_found), inline=False)
        embed.add_field(name="Import", value="In WoW: `/ib import` and paste below.", inline=False)

        if len(encoded) <= 1900:
            embed.add_field(name="String", value=f"```\n{encoded}\n```", inline=False)
            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            file = discord.File(BytesIO(encoded.encode()), filename="ib_whisper.txt")
            await interaction.followup.send(embed=embed, file=file, ephemeral=True)


async def setup(bot):
    await bot.add_cog(OrderExportCog(bot))
