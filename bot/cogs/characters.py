"""Character linking cog for addon-Discord verification.

Provides commands for boosters/advertisers to link their WoW character
to their Discord account, enabling all addon integration features.
"""

import asyncio
import logging
import time

import aiohttp
import discord
import looks
from addon_codes import TOKEN, code_of
from cogs.base import BaseCog, RoleNeeded, has_admin_role, refused
from discord import app_commands
from roll_embed import local_time
from shared_api import SharedAPIClient
from talk import NO_ANSWER
from validation import linked_character
from wording import region_and_faction

logger = logging.getLogger(__name__)

# They left Discord, their messages are closed, or Discord did not take it. The character is linked already, so the admin tells them
NOT_SENT = (discord.HTTPException, aiohttp.ClientError, OSError)

NOT_LINKED = "The character was not linked."
EXAMPLE, EXAMPLE_REALM = "Brannor", "Ragnaros"  # of nobody. The same one in every command
EXAMPLE_TOKEN = f"IBV-{EXAMPLE}-{EXAMPLE_REALM}-EU-Horde-{code_of(EXAMPLE, EXAMPLE_REALM)}"


def _whole(saved: dict) -> str:
    """The character that somebody linked, with its region and its faction."""
    return f"**{linked_character(saved)}** ({region_and_faction(saved['region'], saved['faction'])})"


class CharactersCog(BaseCog):
    """Commands for linking and verifying WoW characters."""

    def __init__(self, bot):
        self.bot = bot

    @property
    def _session(self):
        return self.bot.api_client.session

    # ------------------------------------------------------------------
    # Shared helper: require verified character before feature use
    # ------------------------------------------------------------------

    async def require_verified_character(
        self, interaction: discord.Interaction
    ) -> dict | None:
        """Check the user has a verified character. Returns char dict or None.

        If None is returned, an error message has already been sent to the user.
        All feature commands should call this before proceeding.
        """
        discord_id = str(interaction.user.id)
        try:
            async with self._session.get(
                f"/bot/characters/{discord_id}"
            ) as resp:
                if resp.status == 404:
                    await interaction.followup.send(
                        "You have no linked character. Use `/link-character`, or `/verify-character` with the addon.",
                        ephemeral=True,
                    )
                    return None
                if resp.status == 200:
                    char = await resp.json()
                    if not char.get("verified"):
                        await interaction.followup.send(
                            f"Your character **{linked_character(char)}** "
                            "is linked and not verified. Type `/ib verify` in the game, and use `/verify-character` with what it gives you.",
                            ephemeral=True,
                        )
                        return None
                    return char
                logger.error("Character lookup failed: %s", resp.status)
                await interaction.followup.send(NO_ANSWER, ephemeral=True)
                return None
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("Character lookup API error: %s", e)
            await interaction.followup.send(NO_ANSWER, ephemeral=True)
            return None
        except Exception as e:
            logger.error("Character lookup error: %s", e)
            await interaction.followup.send(NO_ANSWER, ephemeral=True)
            return None

    # ------------------------------------------------------------------
    # /link-character — quick-link (unverified)
    # ------------------------------------------------------------------

    @app_commands.command(
        name="link-character",
        description="Link your WoW character. To verify it, use /verify-character with the addon",
    )
    @app_commands.checks.cooldown(1, 60.0)
    @app_commands.describe(
        name=f"The name of your character (e.g., {EXAMPLE})",
        realm=f"Its realm (e.g., {EXAMPLE_REALM})",
        region="Your region",
        faction="Your faction",
    )
    @app_commands.choices(
        region=[
            app_commands.Choice(name="EU", value="EU"),
            app_commands.Choice(name="US", value="US"),
            app_commands.Choice(name="KR", value="KR"),
            app_commands.Choice(name="TW", value="TW"),
        ],
        faction=[
            app_commands.Choice(name="Horde", value="Horde"),
            app_commands.Choice(name="Alliance", value="Alliance"),
        ],
    )
    async def link_character(
        self,
        interaction: discord.Interaction,
        name: app_commands.Range[str, 2, 12],  # what the API takes
        realm: app_commands.Range[str, 2, 50],
        region: app_commands.Choice[str],
        faction: app_commands.Choice[str],
    ):
        await interaction.response.defer(ephemeral=True)

        try:
            async with self._session.post(
                "/bot/characters/link",
                json={
                    "discord_id": str(interaction.user.id),
                    "character_name": name.strip(),
                    "character_realm": realm.strip(),
                    "region": region.value,
                    "faction": faction.value,
                },
            ) as resp:
                if resp.status == 200:
                    body = await resp.json()
                    embed = discord.Embed(
                        title="Character Linked, Not Verified",
                        color=discord.Color.yellow(),
                    )
                    embed.add_field(
                        name="Character",
                        value=_whole(body),
                        inline=False,
                    )
                    embed.add_field(
                        name="Next Step",
                        value="Type `/ib verify` in the game, and use `/verify-character` here with what it gives you.",
                        inline=False,
                    )
                    embed.set_footer(text="The addon is locked until your character is verified.")
                    await interaction.followup.send(embed=embed, ephemeral=True)
                else:
                    if resp.status != 409:
                        logger.error("Link failed: %s", resp.status)
                    await refused(interaction, await SharedAPIClient._answer_or_reason(resp), NOT_LINKED)
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("Link character API error: %s", e)
            await interaction.followup.send(f"{NOT_LINKED} {NO_ANSWER}", ephemeral=True)
        except Exception as e:
            logger.error("Link character error: %s", e)
            await interaction.followup.send(f"{NOT_LINKED} {NO_ANSWER}", ephemeral=True)

    # ------------------------------------------------------------------
    # /verify-character — parse addon token, verify, return unlock code
    # ------------------------------------------------------------------

    @app_commands.command(
        name="verify-character",
        description="Verify your WoW character with what /ib verify gives in the game",
    )
    @app_commands.checks.cooldown(1, 60.0)
    @app_commands.describe(
        token=f"What /ib verify gives (e.g., {EXAMPLE_TOKEN})",
    )
    async def verify_character(
        self, interaction: discord.Interaction, token: str
    ):
        await interaction.response.defer(ephemeral=True)

        token = token.strip()
        match = TOKEN.match(token)
        if not match:
            await interaction.followup.send(
                f"This is not what `/ib verify` gives in the game. It is like `{EXAMPLE_TOKEN}`.",
                ephemeral=True,
            )
            return

        char_name, realm, region, faction, code = match.groups()

        try:
            async with self._session.post(
                "/bot/characters/verify",
                json={
                    "discord_id": str(interaction.user.id),
                    "character_name": char_name,
                    "character_realm": realm,
                    "region": region,
                    "faction": faction,
                },
            ) as resp:
                if resp.status == 200:
                    body = await resp.json()
                    # Generate unlock code: IBOK-{code}-{timestamp}
                    unlock_code = f"IBOK-{code}-{int(time.time())}"

                    embed = discord.Embed(**looks.heading("character_verified", "Character Verified"))
                    embed.add_field(
                        name="Character",
                        value=_whole(body),
                        inline=False,
                    )
                    embed.add_field(
                        name="Unlock Your Addon",
                        value=f"Type this in the game:\n```\n/ib unlock {unlock_code}\n```",
                        inline=False,
                    )
                    embed.add_field(name="Payouts Go To", value=f"**{linked_character(body, 'payout')}**", inline=False)
                    await interaction.followup.send(embed=embed, ephemeral=True)
                else:
                    if resp.status != 409:
                        logger.error("Verify failed: %s", resp.status)
                    await refused(interaction, await SharedAPIClient._answer_or_reason(resp), "Your character was not verified.")
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("Verify character API error: %s", e)
            await interaction.followup.send(f"Your character was not verified. {NO_ANSWER}", ephemeral=True)
        except Exception as e:
            logger.error("Verify character error: %s", e)
            await interaction.followup.send(f"Your character was not verified. {NO_ANSWER}", ephemeral=True)

    # ------------------------------------------------------------------
    # /my-character — show linked character status
    # ------------------------------------------------------------------

    @app_commands.command(
        name="my-character",
        description="See your linked WoW character, and where your payouts go",
    )
    @app_commands.checks.cooldown(2, 15.0)
    async def my_character(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        discord_id = str(interaction.user.id)
        try:
            async with self._session.get(
                f"/bot/characters/{discord_id}"
            ) as resp:
                if resp.status == 404:
                    await interaction.followup.send(
                        "You have no linked character. Use `/link-character`, or `/verify-character` with the addon.",
                        ephemeral=True,
                    )
                    return
                if resp.status == 200:
                    body = await resp.json()
                    status = "Verified" if body["verified"] else "Not Verified"
                    color = discord.Color.green() if body["verified"] else discord.Color.yellow()

                    embed = discord.Embed(title="Your Linked Character", color=color)
                    embed.add_field(
                        name="Character",
                        value=_whole(body),
                        inline=True,
                    )
                    embed.add_field(name="Status", value=status, inline=True)
                    embed.add_field(
                        name="Linked By",
                        value=body["linked_by"].capitalize(),
                        inline=True,
                    )
                    if body.get("verified_at"):
                        embed.add_field(
                            name="Verified At",
                            value=local_time(body["verified_at"]),
                            inline=True,
                        )
                    if body.get("payment_character_name"):
                        embed.add_field(
                            name="Payout Character",
                            value=f"**{linked_character(body, 'payment_character')}**",
                            inline=True,
                        )
                    else:
                        embed.add_field(
                            name="Payout Character",
                            value="The same one",
                            inline=True,
                        )
                    await interaction.followup.send(embed=embed, ephemeral=True)
                else:
                    await interaction.followup.send(NO_ANSWER, ephemeral=True)
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("My-character API error: %s", e)
            await interaction.followup.send(NO_ANSWER, ephemeral=True)
        except Exception as e:
            logger.error("My-character error: %s", e)
            await interaction.followup.send(NO_ANSWER, ephemeral=True)

    # ------------------------------------------------------------------
    # /admin-link — admin override
    # ------------------------------------------------------------------

    @app_commands.command(
        name="admin-link",
        description="Change the character that a user has linked (admins)",
    )
    @app_commands.checks.cooldown(3, 30.0)
    @app_commands.describe(
        user="Whose character it is",
        name=f"The name of the character (e.g., {EXAMPLE})",
        realm=f"Its realm (e.g., {EXAMPLE_REALM})",
        region="Its region",
        faction="Its faction",
    )
    @app_commands.choices(
        region=[
            app_commands.Choice(name="EU", value="EU"),
            app_commands.Choice(name="US", value="US"),
            app_commands.Choice(name="KR", value="KR"),
            app_commands.Choice(name="TW", value="TW"),
        ],
        faction=[
            app_commands.Choice(name="Horde", value="Horde"),
            app_commands.Choice(name="Alliance", value="Alliance"),
        ],
    )
    @app_commands.guild_only()
    async def admin_link(
        self,
        interaction: discord.Interaction,
        user: discord.Member,
        name: str,
        realm: str,
        region: app_commands.Choice[str],  # nobody knows them but whoever writes it: /my-character shows them as they are said here
        faction: app_commands.Choice[str],
    ):
        # Admin check
        if not has_admin_role(interaction.user):
            await interaction.response.send_message(str(RoleNeeded("Admin")), ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)

        try:
            async with self._session.post(
                f"/bot/characters/admin-link?admin_discord_id={interaction.user.id}",
                json={
                    "discord_id": str(user.id),
                    "character_name": name.strip(),
                    "character_realm": realm.strip(),
                    "region": region.value,
                    "faction": faction.value,
                },
            ) as resp:
                if resp.status == 200:
                    body = await resp.json()

                    # Generate unlock code for the target user: the one that the addon has for that character
                    unlock_code = f"IBOK-{code_of(body['character_name'], body['character_realm'])}-{int(time.time())}"

                    embed = discord.Embed(
                        title="Character Linked",
                        color=discord.Color.blue(),
                    )
                    embed.add_field(
                        name="User", value=user.mention, inline=True
                    )
                    embed.add_field(
                        name="Character",
                        value=f"**{linked_character(body)}**",
                        inline=True,
                    )
                    embed.add_field(
                        name="Status", value="Verified, by an admin", inline=True
                    )
                    others, paid = body.get("taken_from") or [], body.get("payouts_taken_from") or []
                    if others or paid:
                        embed.add_field(name="Taken From", value=", ".join(f"<@{one}>" for one in (*others, *paid)), inline=False)
                    await interaction.followup.send(embed=embed, ephemeral=True)

                    # DM the target user with unlock code
                    try:
                        dm_embed = discord.Embed(
                            title="An Admin Linked Your Character",
                            description=(
                                f"An admin has linked **{linked_character(body)}** "
                                "to your account."
                            ),
                            color=discord.Color.blue(),
                        )
                        dm_embed.add_field(
                            name="Unlock Your Addon",
                            value=f"Type this in the game:\n```\n/ib unlock {unlock_code}\n```\n"
                                  "If it does not work, type `/ib verify` there and use `/verify-character` in the server with what it gives "
                                  "you: you get another code. If the answer is that it is of another character, its name was written wrong: "
                                  "ask the admin to link you again.",
                            inline=False,
                        )
                        dm_embed.add_field(name="Payouts Go To", value=f"**{linked_character(body, 'payout')}**", inline=False)
                        await user.send(embed=dm_embed)
                    except NOT_SENT as e:
                        logger.warning("Could not send %s their unlock code: %s", user.id, e)
                        await interaction.followup.send(
                            f"{user.mention} could not get their unlock code in private. Send it to them: `{unlock_code}`",
                            ephemeral=True,
                        )
                    for one in others:
                        await self._tell_who_lost_it(interaction, one, linked_character(body))
                    for one in paid:
                        await self._tell_who_lost_it(interaction, one, linked_character(body), only_paid=True)
                else:
                    logger.error("Admin link failed: %s", resp.status)
                    await refused(interaction, await SharedAPIClient._answer_or_reason(resp), NOT_LINKED)
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("Admin link API error: %s", e)
            await interaction.followup.send(
                "The server does not answer, so the character may be linked already. Use the command again to get its code. If somebody else had it, "
                "the Audit Log of the website says who: tell them that it is not theirs now.", ephemeral=True,
            )
        except Exception as e:
            logger.error("Admin link error: %s", e)
            await interaction.followup.send(f"{NOT_LINKED} {NO_ANSWER}", ephemeral=True)


    async def _tell_who_lost_it(
        self, interaction: discord.Interaction, discord_id: str, character: str, *, only_paid: bool = False,
    ) -> None:
        """A character is of one person. The admin reads it if they cannot be told. `only_paid`: they had linked another one, and only their
        payouts went to this."""
        what_now = (
            "so your payouts do not go to it now: they go to the character that you linked. Use `/set-payout-alt` in the server to choose "
            "another one." if only_paid else
            "so you have no character now. Use `/link-character` in the server to link another one: your invites and your payouts go to it."
        )
        try:
            person = await self.bot.fetch_user(int(discord_id))
            await person.send(embed=discord.Embed(
                title="Character Linked to Another Account",
                description=f"An admin has linked **{character}** to another account, {what_now} If it is yours, tell us with `/ticket` in the server.",
                color=discord.Color.orange(),
            ))
        except NOT_SENT as e:
            logger.warning("Could not tell %s that their character is of somebody else now: %s", discord_id, e)
            had = (
                f"whose payouts went to **{character}** and go to the character that they linked now" if only_paid
                else f"who had **{character}** and has no character now"
            )
            await interaction.followup.send(f"I could not write to <@{discord_id}>, {had}. Tell them.", ephemeral=True)

    # ------------------------------------------------------------------
    # /set-payout-alt — choose the character that receives the payouts
    # ------------------------------------------------------------------

    @app_commands.command(
        name="set-payout-alt",
        description="Choose another character for your payouts. Without a name, they go to the linked one again",
    )
    @app_commands.checks.cooldown(1, 60.0)
    @app_commands.describe(
        name="The name of the character. Empty: the one that you linked",
        realm="Its realm. Empty: the one that you linked",
    )
    async def set_payout_alt(
        self,
        interaction: discord.Interaction,
        name: app_commands.Range[str, 0, 12] = "",  # what the API takes, or nothing
        realm: app_commands.Range[str, 0, 50] = "",
    ):
        await interaction.response.defer(ephemeral=True)

        discord_id = str(interaction.user.id)
        char_name = name.strip() or None
        char_realm = realm.strip() or None

        # Both must be set or both null
        if bool(char_name) != bool(char_realm):
            await interaction.followup.send(
                "Write both the name and the realm, or neither.",
                ephemeral=True,
            )
            return

        try:
            async with self._session.post(
                "/bot/characters/payment-alt",
                json={
                    "discord_id": discord_id,
                    "character_name": char_name,
                    "character_realm": char_realm,
                },
            ) as resp:
                if resp.status == 200:
                    body = await resp.json()
                    if char_name:
                        embed = discord.Embed(
                            title="Payout Character Set",
                            color=discord.Color.green(),
                        )
                        embed.add_field(
                            name="Linked Character",
                            value=f"**{linked_character(body)}**",
                            inline=True,
                        )
                        embed.add_field(
                            name="Payouts Go To",
                            value=f"**{linked_character(body, 'payment_character')}**",
                            inline=True,
                        )
                    else:
                        embed = discord.Embed(
                            title="Payout Character Set",
                            description=f"Your payouts go to the character that you linked: **{linked_character(body)}**.",
                            color=discord.Color.yellow(),
                        )
                    await interaction.followup.send(embed=embed, ephemeral=True)
                else:
                    await refused(
                        interaction, await SharedAPIClient._answer_or_reason(resp), "Your payout character was not saved.",
                    )
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("Set payout alt API error: %s", e)
            await interaction.followup.send(f"Your payout character was not saved. {NO_ANSWER}", ephemeral=True)
        except Exception as e:
            logger.error("Set payout alt error: %s", e)
            await interaction.followup.send(f"Your payout character was not saved. {NO_ANSWER}", ephemeral=True)

    # ------------------------------------------------------------------
    # /my-character update — show payment alt info too
    # ------------------------------------------------------------------

    async def _require_linked_character(
        self, interaction: discord.Interaction
    ) -> dict | None:
        """Like require_verified_character but only requires linked (not verified).
        For boosters who don't use the addon."""
        discord_id = str(interaction.user.id)
        try:
            async with self._session.get(
                f"/bot/characters/{discord_id}"
            ) as resp:
                if resp.status == 404:
                    await interaction.followup.send(
                        "You have no linked character. Use `/link-character` first.",
                        ephemeral=True,
                    )
                    return None
                if resp.status == 200:
                    return await resp.json()
                await interaction.followup.send(NO_ANSWER, ephemeral=True)
                return None
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("Character lookup API error (payment alt check): %s", e)
            await interaction.followup.send(NO_ANSWER, ephemeral=True)
            return None
        except Exception as e:
            logger.error("Character lookup error: %s", e)
            await interaction.followup.send(NO_ANSWER, ephemeral=True)
            return None


async def setup(bot):
    await bot.add_cog(CharactersCog(bot))
