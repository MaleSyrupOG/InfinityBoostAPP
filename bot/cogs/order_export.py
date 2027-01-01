"""Order, roster, and whisper export cog for addon integration.

Generates [IBOrder:1], [IBRoster:1], [IBWhisper:1] codes
from orders and from the runs of a raid. Several of them go at once, each character once.
"""

import asyncio
import logging
import re
from typing import NamedTuple
from urllib.parse import quote

import aiohttp
import discord
from addon_codes import addon_code
from addon_text import FIELD, WHICH, add_code
from cogs.base import BaseCog, RoleNeeded, has_admin_role
from discord import app_commands

import looks
from config import Config
from validation import as_text, validate_order_number

logger = logging.getLogger(__name__)

_RUN = re.compile(r"RUN-(\d{1,9})")
MOST = 50  # in one export: each one is some requests to the API


def _key(one: dict) -> str:
    """How the addon knows a character."""
    return f"{one['name']}-{one['realm']}"


def _with_faction(one: dict, faction: str | None) -> dict:
    """The addon does not invite by itself who plays the other one. Of who has not said it, it knows as much as an older text says."""
    return {**one, "faction": faction} if faction else one


def _whisper(to: dict, says: str, *, may_apply: bool = False) -> dict:
    """`may_apply`: whoever invites may not be able to invite them, because they play the other faction."""
    ends = "If you get no invite, apply to us in the Group Finder!" if may_apply else "Please accept the group invite!"
    return {"name": _key(to), "realm": to["realm"], "message": f"Hi! {says} {ends}"}


def _customer(order: dict, exports: dict | None) -> tuple[dict, dict]:
    """Who bought an order, and what they are told. `exports`: the character of whoever exports it, who invites them. If nobody has said its
    faction, they are told what is true with both."""
    faction = order.get("faction")
    buyer = _with_faction({"name": order.get("character_name", "Unknown"), "realm": order.get("character_realm", "Unknown")}, faction)
    may_apply = bool(faction) and faction != (exports or {}).get("known_faction")
    return buyer, _whisper(buyer, f"Your {order.get('service_name', looks.CUSTOM_ORDER)} boost is ready.", may_apply=may_apply)


class RunPeople(NamedTuple):
    """Who goes in the run of a raid, each one with the character that they said for it."""
    raid: str
    boosters: list[dict]  # name, realm, role and faction, if they have said it
    customers: list[dict]
    unnamed: list[str]  # a booster writes it when they sign up, and an admin can name a leader who did not
    over: str | None  # why nobody is called to it any more, or None
    may_apply: frozenset[str]  # the factions that its leader may not be able to invite
    region: str | None

    def whisper(self, one: dict) -> dict:
        return _whisper(one, f"{self.raid} is about to start.", may_apply=one.get("faction") in self.may_apply)


def _why_not(character: dict, booster: dict, region: str | None) -> str | None:
    """Why somebody is not exported: it was linked before anybody looked at the names, or it is not where the order is. None: they are."""
    name = f"{character['character_name']}-{character['character_realm']}, of {booster.get('discord_username')}"
    if character.get("in_the_game") is False:
        return f"The game has no character called {name}. An admin changes it with /admin-link"
    if region and (theirs := character.get("region")) and theirs.lower() != region:
        return (
            f"{name}, is in {theirs.upper()} and the order in {region.upper()}: invite the one that they play there by hand, or an admin corrects "
            "it with /admin-link"
        )
    return None


class OneRegion:
    """Whoever pastes a text plays in one region, and there the names of the others are of somebody else. It is the one of the first order."""

    def __init__(self) -> None:
        self.first: tuple[str, str] | None = None
        self.apart: list[str] = []

    def why_not(self, number: str, region: str | None) -> str | None:
        """Why this order or run does not go in the same text. None: it does. One that gives nobody to it has no region here."""
        if not region:
            return None
        self.first = self.first or (number, region)
        if region == self.first[1]:
            return None
        self.apart.append(number)
        return f"{number} is in {region.upper()} and {self.first[0]} in {self.first[1].upper()}: export it apart"

    @property
    def region(self) -> str | None:
        """Where the text is pasted: the addon does not know where its names are."""
        return self.first and self.first[1]


def _listed(names: list[str], limit: int = FIELD, each: int = 40) -> str:
    """As many as Discord takes, each one once, and how many more there are. An order that does not exist comes as it was typed, and
    somebody can type anything."""
    names = list(dict.fromkeys(names))
    shown = [as_text(name[:each]) for name in names]
    text = ", ".join(shown)
    while len(text) > limit:
        shown.pop()
        text = f"{', '.join(shown)} and {len(names) - len(shown)} more"
    return text


def _nobody(says: str, missing: str, over: list[str], unnamed: list[str]) -> str:
    """The answer when there is nobody to export, with everything that is known of why. `missing`: what was not found, with its title. A message
    takes 2,000 letters, and all of it together has fewer."""
    return " ".join(filter(None, [
        "There is nobody to invite." if over or unnamed else says, f"{_listed(over, 450, 300)}." if over else "",
        f"Without a character: {_listed(unnamed, 300)}. They write it with **My raid**, **Add your character**, or in the page of the run." if unnamed else "",
        missing,
    ]))


class OrderExportCog(BaseCog):
    """Commands for exporting order data to the addon."""

    def __init__(self, bot):
        self.bot = bot

    @property
    def _session(self):
        return self.bot.api_client.session

    def _is_team_member(self, member: discord.Member) -> bool:
        return has_admin_role(member) or any(
            role.id in (Config.ADVERTISER_ROLE_ID, Config.BOOSTER_ROLE_ID) for role in member.roles
        )

    @staticmethod
    async def _chosen(interaction: discord.Interaction, orders: str) -> list[str]:
        """The orders and the runs that somebody typed, each one once, before anything is asked for. Without any, or with too many, they read
        it and there is nothing to do."""
        numbers = list(dict.fromkeys(re.sub(r"^RUN-0+(?=\d+$)", "RUN-", one.strip().upper()) for one in orders.split(",") if one.strip()))
        if 0 < len(numbers) <= MOST:
            return numbers
        await interaction.followup.send(
            f"{MOST} orders or runs at most, and these are {len(numbers)}. Export the others apart." if numbers else "Provide at least one order number.",
            ephemeral=True,
        )
        return []

    async def _fetch_order(self, order_number: str, user: discord.Member) -> dict | None:
        """An order with its boosters, if whoever asks is in it or manages the orders: the API decides. For anybody else it is
        not found, and so is what is not the number of an order."""
        number = validate_order_number(order_number)
        if not number:
            return None
        try:
            async with self._session.get(
                f"/bot/orders/{quote(number, safe='')}/export", params={"discord_id": str(user.id)},
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("Fetch order %s API error: %s", order_number, e)
            return None
        except Exception as e:
            logger.error("Fetch order %s error: %s", order_number, e)
            return None

    async def _get_character(self, discord_id: str) -> dict | None:
        try:
            async with self._session.get(f"/bot/characters/{discord_id}") as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except Exception:
            return None

    async def _resolve_booster_name(self, booster: dict, region: str | None, left_out: list[str]) -> dict | None:
        """Resolve booster to {name, realm} from linked character or fallback. `left_out`: who cannot be invited, and why."""
        did = booster.get("discord_id") or booster.get("booster_discord_id")
        if did:
            ch = await self._get_character(did)
            if ch and (why := _why_not(ch, booster, region)):
                left_out.append(why)
                return None
            if ch:
                return _with_faction({"name": ch["character_name"], "realm": ch["character_realm"]}, ch.get("known_faction"))
        # Fallback
        bname = booster.get("character_name") or booster.get("discord_username")
        if bname:
            return {"name": bname, "realm": booster.get("character_realm", "Unknown")}
        return None

    async def _fetch_run(self, number: str, user: discord.Member) -> RunPeople | None:
        """Everybody who goes in the run of a raid, for who goes in it too or manages it: the API decides. None if it is not for them."""
        page = await self.bot.shared_api.get_run_crew(int(number), user.id)
        if not page or page.get("crew") is None:
            return None

        def named(one: dict, role: str) -> dict:
            return _with_faction({"name": one["character_name"], "realm": one["character_realm"], "role": role}, one.get("faction"))

        status = page["run"]["status"]
        return RunPeople(
            page["run"]["service"]["name"], [named(one, one["role"]) for one in page["crew"] if one["character_name"]],
            [named(one, "customer") for one in page["customers"] or ()], [one["name"] for one in page["crew"] if not one["character_name"]],
            None if status in ("scheduled", "in_progress") else f"{page['run']['name']} is {'cancelled' if status == 'cancelled' else 'over'}",
            frozenset(page["run"].get("gets_in") or ()), page["run"].get("region"),
        )

    # ------------------------------------------------------------------
    # /order-export — supports comma-separated order numbers and raid runs
    # ------------------------------------------------------------------

    @app_commands.command(
        name="order-export",
        description="Get the code that invites and whispers everybody of some orders or raid runs with the addon",
    )
    @app_commands.checks.cooldown(2, 15.0)
    @app_commands.describe(orders=WHICH)
    @app_commands.guild_only()
    async def order_export(self, interaction: discord.Interaction, orders: str):
        if not self._is_team_member(interaction.user):
            await interaction.response.send_message(str(RoleNeeded("Booster or the Advertiser")), ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)

        order_numbers = await self._chosen(interaction, orders)
        if not order_numbers:
            return

        characters_cog, char = self.bot.get_cog("CharactersCog"), None
        if characters_cog:
            char = await characters_cog._require_linked_character(interaction)
            if not char:
                return

        # Collect all buyers and boosters across orders, deduplicated
        all_buyers = {}  # key: "name-realm"
        all_boosters = {}  # key: "name-realm"
        whispers = {}  # key: "name-realm"
        has_run = False
        without_character = []
        over = []
        not_found = []
        place = OneRegion()

        for on in order_numbers:
            if run := _RUN.fullmatch(on):
                going = await self._fetch_run(run[1], interaction.user)
                if going is None:
                    not_found.append(on)
                    continue
                if going.over:
                    over.append(going.over)
                    continue
                if why := place.why_not(on, going.region if going.boosters or going.customers else None):
                    over.append(why)
                    continue
                has_run = True
                all_boosters |= {_key(one): one for one in going.boosters}
                for one in going.customers:
                    all_buyers[_key(one)] = {name: value for name, value in one.items() if name != "role"}
                    whispers.setdefault(_key(one), going.whisper(one))
                without_character += going.unnamed
                continue
            order = await self._fetch_order(on, interaction.user)
            if not order:
                not_found.append(on)
                continue
            if why := place.why_not(on, order.get("region")):
                over.append(why)
                continue

            buyer, whisper = _customer(order, char)
            all_buyers[_key(buyer)] = buyer
            whispers.setdefault(_key(buyer), whisper)

            for b in order["boosters"]:
                resolved = await self._resolve_booster_name(b, order.get("region"), over)
                if resolved:
                    all_boosters[_key(resolved)] = resolved

        if not all_buyers and not all_boosters:
            missing = f"Not found: {_listed(not_found)}" if not_found else ""
            await interaction.followup.send(_nobody("No orders found.", missing, over, without_character), ephemeral=True)
            return

        # Buyers first, then boosters. The other way round for a run: the boosters are there, and with one of them the party can be a raid
        groups = (all_boosters, all_buyers) if has_run else (all_buyers, all_boosters)
        targets = list(whispers.values())

        payload = {
            "version": 1,
            "order_numbers": [one for one in order_numbers if one not in not_found and one not in place.apart],
            "all_invite_targets": [
                {name: value for name, value in one.items() if name != "role"} for group in groups for one in group.values()],
            "targets": targets,
            # An addon from before 1.3.0 reads one buyer, and what they are told
            "buyer": next(iter(all_buyers.values()), None),
            "boosters": list(all_boosters.values()),
            "service": "Multiple orders" if len(order_numbers) > 1 else targets[0]["message"] if targets else "",
            "whisper_template": targets[0]["message"] if targets else "",
        }
        encoded = addon_code("IBOrder", payload)

        embed = discord.Embed(title="Orders for the Addon", color=discord.Color.blue())
        embed.add_field(
            name="Orders",
            value=_listed(order_numbers[:10]) + ("..." if len(order_numbers) > 10 else ""),
            inline=False,
        )
        embed.add_field(name="Customers", value=str(len(all_buyers)), inline=True)
        embed.add_field(name="Boosters", value=str(len(all_boosters)), inline=True)
        if without_character:
            embed.add_field(name="Without a Character", value=_listed(without_character), inline=False)
        if over:
            embed.add_field(name="Not Exported", value=_listed(over, each=300), inline=False)
        if not_found:
            embed.add_field(name="Not Found", value=_listed(not_found), inline=False)

        attached = add_code(embed, "/ib order", encoded, "ib_order.txt", place.region)
        await interaction.followup.send(embed=embed, ephemeral=True, **attached)

    # ------------------------------------------------------------------
    # /roster-export — supports comma-separated order numbers and raid runs
    # ------------------------------------------------------------------

    @app_commands.command(
        name="roster-export",
        description="Get the code of the roster of some orders or raid runs for the addon",
    )
    @app_commands.checks.cooldown(2, 15.0)
    @app_commands.describe(orders=WHICH)
    @app_commands.guild_only()
    async def roster_export(self, interaction: discord.Interaction, orders: str):
        if not self._is_team_member(interaction.user):
            await interaction.response.send_message(str(RoleNeeded("Booster or the Advertiser")), ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)

        order_numbers = await self._chosen(interaction, orders)
        if not order_numbers:
            return

        characters_cog = self.bot.get_cog("CharactersCog")
        if characters_cog:
            char = await characters_cog._require_linked_character(interaction)
            if not char:
                return

        # Collect all boosters deduplicated
        all_players = {}  # key: "name-realm"
        unlinked = []
        without_character = []
        over = []
        not_found = []
        place = OneRegion()

        for on in order_numbers:
            if run := _RUN.fullmatch(on):
                going = await self._fetch_run(run[1], interaction.user)
                if going is None:
                    not_found.append(on)
                    continue
                if going.over:
                    over.append(going.over)
                    continue
                if why := place.why_not(on, going.region if going.boosters or going.customers else None):
                    over.append(why)
                    continue
                for one in (*going.boosters, *going.customers):
                    all_players.setdefault(_key(one), one)
                without_character += going.unnamed
                continue
            order = await self._fetch_order(on, interaction.user)
            if not order:
                not_found.append(on)
                continue
            if why := place.why_not(on, order.get("region") if order["boosters"] else None):
                over.append(why)
                continue

            for b in order["boosters"]:
                did = b.get("discord_id") or b.get("booster_discord_id")
                if not did:
                    uname = b.get("discord_username", "Unknown")
                    if uname not in unlinked:
                        unlinked.append(uname)
                    continue

                ch = await self._get_character(did)
                if ch and (why := _why_not(ch, b, order.get("region"))):
                    over.append(why)
                elif ch:
                    key = f"{ch['character_name']}-{ch['character_realm']}"
                    if key not in all_players:
                        all_players[key] = _with_faction({
                            "name": ch["character_name"],
                            "realm": ch["character_realm"],
                            "role": b.get("role", "dps"),
                        }, ch.get("known_faction"))
                else:
                    uname = b.get("discord_username", did)
                    if uname not in unlinked:
                        unlinked.append(uname)

        if unlinked:
            await interaction.followup.send(
                f"Nothing was exported: these boosters have no character. {_listed(unlinked, 1800)}\n"
                "Each one links theirs with `/link-character`.",
                ephemeral=True,
            )
            return

        if not all_players:
            missing = f"Orders not found: {_listed(not_found)}" if not_found else ""
            await interaction.followup.send(_nobody("No players to export.", missing, over, without_character), ephemeral=True)
            return

        payload = {
            "version": 1,
            "orders": [one for one in order_numbers if one not in not_found and one not in place.apart],
            "players": list(all_players.values()),
        }
        encoded = addon_code("IBRoster", payload)

        embed = discord.Embed(title="Roster for the Addon", color=discord.Color.green())
        embed.add_field(
            name="Orders",
            value=_listed(order_numbers[:10]) + ("..." if len(order_numbers) > 10 else ""),
            inline=False,
        )
        embed.add_field(name="Players", value=str(len(all_players)), inline=True)
        if without_character:
            embed.add_field(name="Without a Character", value=_listed(without_character), inline=False)
        if over:
            embed.add_field(name="Not Exported", value=_listed(over, each=300), inline=False)
        if not_found:
            embed.add_field(name="Not Found", value=_listed(not_found), inline=False)

        attached = add_code(embed, "/ib roster", encoded, "ib_roster.txt", place.region)
        await interaction.followup.send(embed=embed, ephemeral=True, **attached)

    # ------------------------------------------------------------------
    # /whisper-export — supports comma-separated order numbers and raid runs
    # ------------------------------------------------------------------

    @app_commands.command(
        name="whisper-export",
        description="Get the code that whispers to the customers of some orders or raid runs with the addon",
    )
    @app_commands.checks.cooldown(2, 15.0)
    @app_commands.describe(orders=WHICH)
    @app_commands.guild_only()
    async def whisper_export(self, interaction: discord.Interaction, orders: str):
        if not self._is_team_member(interaction.user):
            await interaction.response.send_message(str(RoleNeeded("Booster or the Advertiser")), ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)

        order_numbers = await self._chosen(interaction, orders)
        if not order_numbers:
            return

        characters_cog, char = self.bot.get_cog("CharactersCog"), None
        if characters_cog:
            char = await characters_cog._require_linked_character(interaction)
            if not char:
                return

        targets = {}  # key: "name-realm"
        no_customers = []
        over = []
        not_found = []
        place = OneRegion()

        for on in order_numbers:
            if run := _RUN.fullmatch(on):
                going = await self._fetch_run(run[1], interaction.user)
                if going is None:
                    not_found.append(on)
                    continue
                if going.over:
                    over.append(going.over)
                    continue
                if why := place.why_not(on, going.region if going.customers else None):
                    over.append(why)
                    continue
                if not going.customers:
                    no_customers.append(on)
                for one in going.customers:
                    targets.setdefault(_key(one), going.whisper(one))
                continue
            order = await self._fetch_order(on, interaction.user)
            if not order:
                not_found.append(on)
                continue
            if why := place.why_not(on, order.get("region")):
                over.append(why)
                continue

            buyer, whisper = _customer(order, char)
            targets.setdefault(_key(buyer), whisper)

        if not targets:
            msg = "There is no customer to whisper to."
            if no_customers:
                msg += f" {_listed(no_customers, 300)} {'has' if len(no_customers) == 1 else 'have'} no customers yet."
            if over:
                msg += f" {_listed(over, 300)}."
            if not_found:
                msg += f" Orders not found: {_listed(not_found)}"
            await interaction.followup.send(msg, ephemeral=True)
            return

        payload = {"version": 1, "targets": list(targets.values())}
        encoded = addon_code("IBWhisper", payload)

        embed = discord.Embed(title="Whispers for the Addon", color=discord.Color.purple())
        embed.add_field(
            name="Orders",
            value=_listed(order_numbers[:10]) + ("..." if len(order_numbers) > 10 else ""),
            inline=False,
        )
        embed.add_field(name="Customers", value=str(len(targets)), inline=True)
        if over:
            embed.add_field(name="Not Exported", value=_listed(over, each=300), inline=False)
        if not_found:
            embed.add_field(name="Not Found", value=_listed(not_found), inline=False)

        attached = add_code(embed, "/ib import", encoded, "ib_whisper.txt", place.region)
        await interaction.followup.send(embed=embed, ephemeral=True, **attached)


async def setup(bot):
    await bot.add_cog(OrderExportCog(bot))
