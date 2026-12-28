"""Character linking cog for addon-Discord verification.

Provides commands for boosters/advertisers to link their WoW character
to their Discord account, enabling all addon integration features.
"""

import asyncio
import logging
import re
import time

import aiohttp
import discord
from discord.ext import commands
from cogs.base import BaseCog, refused
from discord import app_commands
from config import Config
from roll_embed import local_time
from shared_api import SharedAPIClient

logger = logging.getLogger(__name__)

# Token format: IBV-CharName-Realm-Region-Faction-HexCode
# The addon's GenerateVerifyToken() emits a 10-hex-char code ("%05x%05x", 40 bits
# of entropy). Older addon builds used 6 hex chars. Accept 6-16 to stay compatible
# with both and leave headroom for future entropy bumps without re-introducing the
# version-skew bug where the bot rejected valid tokens as "Invalid token format".
_TOKEN_PATTERN = re.compile(
    r"^IBV-([^-]+)-([^-]+)-([^-]+)-([^-]+)-([0-9a-fA-F]{6,16})$"
)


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
                        "You don't have a linked character. "
                        "Use `/link-character` or verify from the addon with `/verify-character`.",
                        ephemeral=True,
                    )
                    return None
                if resp.status == 200:
                    char = await resp.json()
                    if not char.get("verified"):
                        await interaction.followup.send(
                            f"Your character **{char['character_name']}-{char['character_realm']}** "
                            "is linked but not verified. Complete verification from the addon first.",
                            ephemeral=True,
                        )
                        return None
                    return char
                error = await resp.text()
                logger.error("Character lookup failed: %s %s", resp.status, error)
                await interaction.followup.send(
                    "Failed to check character status. Try again later.",
                    ephemeral=True,
                )
                return None
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("Character lookup API error: %s", e)
            await interaction.followup.send(
                "Failed to check character status. Try again later.",
                ephemeral=True,
            )
            return None
        except Exception as e:
            logger.error("Character lookup error: %s", e)
            await interaction.followup.send(
                "Failed to check character status. Try again later.",
                ephemeral=True,
            )
            return None

    # ------------------------------------------------------------------
    # /link-character — quick-link (unverified)
    # ------------------------------------------------------------------

    @app_commands.command(
        name="link-character",
        description="Quick-link your WoW character (unverified — use addon /ib verify for full verification)",
    )
    @app_commands.checks.cooldown(1, 60.0)
    @app_commands.describe(
        name="Your character name (e.g., Krase)",
        realm="Your realm (e.g., Ragnaros)",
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
        name: str,
        realm: str,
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
                        title="Character Linked (Unverified)",
                        color=discord.Color.yellow(),
                    )
                    embed.add_field(
                        name="Character",
                        value=f"**{body['character_name']}-{body['character_realm']}** "
                              f"({body['region'].upper()}/{body['faction'].capitalize()})",
                        inline=False,
                    )
                    embed.add_field(
                        name="Next Step",
                        value="In WoW, type `/ib verify` to get your verification token, "
                              "then use `/verify-character` here to complete verification.",
                        inline=False,
                    )
                    embed.set_footer(text="Addon features are locked until verification is complete.")
                    await interaction.followup.send(embed=embed, ephemeral=True)
                elif resp.status == 409:
                    detail = (await resp.json()).get("detail", "Already linked.")
                    await interaction.followup.send(detail, ephemeral=True)
                else:
                    error = await resp.text()
                    logger.error("Link failed: %s %s", resp.status, error)
                    detail = (await resp.json()).get("detail", "Failed to link character.")
                    await interaction.followup.send(detail, ephemeral=True)
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("Link character API error: %s", e)
            await interaction.followup.send(
                "Failed to link character. Try again later.", ephemeral=True
            )
        except Exception as e:
            logger.error("Link character error: %s", e)
            await interaction.followup.send(
                "Failed to link character. Try again later.", ephemeral=True
            )

    # ------------------------------------------------------------------
    # /verify-character — parse addon token, verify, return unlock code
    # ------------------------------------------------------------------

    @app_commands.command(
        name="verify-character",
        description="Verify your WoW character using the token from /ib verify in-game",
    )
    @app_commands.checks.cooldown(1, 60.0)
    @app_commands.describe(
        token="The verification token from the addon (e.g., IBV-Krase-Ragnaros-EU-Horde-68c7bd6219)",
    )
    async def verify_character(
        self, interaction: discord.Interaction, token: str
    ):
        await interaction.response.defer(ephemeral=True)

        token = token.strip()
        match = _TOKEN_PATTERN.match(token)
        if not match:
            await interaction.followup.send(
                "Invalid token format. Expected: `IBV-CharName-Realm-Region-Faction-HexCode`\n"
                "Get your token in WoW by typing `/ib verify`.",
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

                    embed = discord.Embed(
                        title="Character Verified!",
                        color=discord.Color.green(),
                    )
                    embed.add_field(
                        name="Character",
                        value=f"**{body['character_name']}-{body['character_realm']}** "
                              f"({body['region'].upper()}/{body['faction'].capitalize()})",
                        inline=False,
                    )
                    embed.add_field(
                        name="Unlock Your Addon",
                        value=f"Type this in WoW:\n```\n/ib unlock {unlock_code}\n```",
                        inline=False,
                    )
                    embed.set_footer(
                        text="After unlocking, all InfinityBoost addon features will be available."
                    )
                    await interaction.followup.send(embed=embed, ephemeral=True)
                elif resp.status == 409:
                    detail = (await resp.json()).get("detail", "Already verified.")
                    await interaction.followup.send(detail, ephemeral=True)
                else:
                    error = await resp.text()
                    logger.error("Verify failed: %s %s", resp.status, error)
                    detail = (await resp.json()).get("detail", "Verification failed.")
                    await interaction.followup.send(detail, ephemeral=True)
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("Verify character API error: %s", e)
            await interaction.followup.send(
                "Verification failed. Try again later.", ephemeral=True
            )
        except Exception as e:
            logger.error("Verify character error: %s", e)
            await interaction.followup.send(
                "Verification failed. Try again later.", ephemeral=True
            )

    # ------------------------------------------------------------------
    # /my-character — show linked character status
    # ------------------------------------------------------------------

    @app_commands.command(
        name="my-character",
        description="Show your linked WoW character and verification status",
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
                        "No character linked. Use `/link-character` or `/ib verify` in WoW.",
                        ephemeral=True,
                    )
                    return
                if resp.status == 200:
                    body = await resp.json()
                    status = "Verified" if body["verified"] else "Unverified"
                    color = discord.Color.green() if body["verified"] else discord.Color.yellow()

                    embed = discord.Embed(title="Your Linked Character", color=color)
                    embed.add_field(
                        name="Character",
                        value=f"**{body['character_name']}-{body['character_realm']}**",
                        inline=True,
                    )
                    embed.add_field(
                        name="Region/Faction",
                        value=f"{body['region'].upper()}/{body['faction'].capitalize()}",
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
                            value=f"**{body['payment_character_name']}-{body['payment_character_realm']}**",
                            inline=True,
                        )
                    else:
                        embed.add_field(
                            name="Payout Character",
                            value="Same as main",
                            inline=True,
                        )
                    await interaction.followup.send(embed=embed, ephemeral=True)
                else:
                    await interaction.followup.send(
                        "Failed to retrieve character info.", ephemeral=True
                    )
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("My-character API error: %s", e)
            await interaction.followup.send(
                "Failed to retrieve character info.", ephemeral=True
            )
        except Exception as e:
            logger.error("My-character error: %s", e)
            await interaction.followup.send(
                "Failed to retrieve character info.", ephemeral=True
            )

    # ------------------------------------------------------------------
    # /admin-link — admin override
    # ------------------------------------------------------------------

    @app_commands.command(
        name="admin-link",
        description="[Admin] Override a user's linked character",
    )
    @app_commands.checks.cooldown(3, 30.0)
    @app_commands.describe(
        user="The Discord user to link",
        name="Character name",
        realm="Character realm",
        region="Region (default: EU)",
        faction="Faction (default: Horde)",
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
        region: app_commands.Choice[str] = None,
        faction: app_commands.Choice[str] = None,
    ):
        # Admin check
        if not any(role.id == Config.ADMIN_ROLE_ID for role in interaction.user.roles):
            await interaction.response.send_message(
                "Admin role required.", ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True)

        region_val = region.value if region else "EU"
        faction_val = faction.value if faction else "Horde"

        try:
            async with self._session.post(
                f"/bot/characters/admin-link?admin_discord_id={interaction.user.id}",
                json={
                    "discord_id": str(user.id),
                    "character_name": name.strip(),
                    "character_realm": realm.strip(),
                    "region": region_val,
                    "faction": faction_val,
                },
            ) as resp:
                if resp.status == 200:
                    body = await resp.json()

                    # Generate unlock code for the target user
                    import secrets as sec
                    code = sec.token_hex(3)
                    unlock_code = f"IBOK-{code}-{int(time.time())}"

                    embed = discord.Embed(
                        title="Admin Character Link",
                        color=discord.Color.blue(),
                    )
                    embed.add_field(
                        name="User", value=user.mention, inline=True
                    )
                    embed.add_field(
                        name="Character",
                        value=f"**{body['character_name']}-{body['character_realm']}**",
                        inline=True,
                    )
                    embed.add_field(
                        name="Status", value="Verified (admin)", inline=True
                    )
                    await interaction.followup.send(embed=embed, ephemeral=True)

                    # DM the target user with unlock code
                    try:
                        dm_embed = discord.Embed(
                            title="Character Linked by Admin",
                            description=(
                                f"An admin has linked **{body['character_name']}-{body['character_realm']}** "
                                "to your account."
                            ),
                            color=discord.Color.blue(),
                        )
                        dm_embed.add_field(
                            name="Unlock Your Addon",
                            value=f"Type this in WoW:\n```\n/ib unlock {unlock_code}\n```",
                            inline=False,
                        )
                        await user.send(embed=dm_embed)
                    except discord.Forbidden:
                        await interaction.followup.send(
                            f"Could not DM {user.mention} the unlock code. "
                            f"Send them manually: `{unlock_code}`",
                            ephemeral=True,
                        )
                else:
                    logger.error("Admin link failed: %s %s", resp.status, await resp.text())
                    await refused(interaction, await SharedAPIClient._answer_or_reason(resp), "Failed to link character.")
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("Admin link API error: %s", e)
            await interaction.followup.send(
                "Failed to link character.", ephemeral=True
            )
        except Exception as e:
            logger.error("Admin link error: %s", e)
            await interaction.followup.send(
                "Failed to link character.", ephemeral=True
            )


    # ------------------------------------------------------------------
    # /set-payment-alt — set payment alt character
    # ------------------------------------------------------------------

    @app_commands.command(
        name="set-payment-alt",
        description="Set a different character to receive gold payouts (or clear it)",
    )
    @app_commands.checks.cooldown(1, 60.0)
    @app_commands.describe(
        name="Alt character name for payouts (leave empty to clear)",
        realm="Alt character realm (leave empty to clear)",
    )
    async def set_payment_alt(
        self,
        interaction: discord.Interaction,
        name: str = "",
        realm: str = "",
    ):
        await interaction.response.defer(ephemeral=True)

        discord_id = str(interaction.user.id)
        char_name = name.strip() or None
        char_realm = realm.strip() or None

        # Both must be set or both null
        if bool(char_name) != bool(char_realm):
            await interaction.followup.send(
                "Provide both name and realm, or leave both empty to clear.",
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
                            name="Main Character",
                            value=f"**{body['character_name']}-{body['character_realm']}**",
                            inline=True,
                        )
                        embed.add_field(
                            name="Payouts Go To",
                            value=f"**{body['payment_character_name']}-{body['payment_character_realm']}**",
                            inline=True,
                        )
                    else:
                        embed = discord.Embed(
                            title="Payout Character Cleared",
                            description=f"Payouts will go to your main character: **{body['character_name']}-{body['character_realm']}**",
                            color=discord.Color.yellow(),
                        )
                    await interaction.followup.send(embed=embed, ephemeral=True)
                else:
                    detail = (await resp.json()).get("detail", "Failed.")
                    await interaction.followup.send(detail, ephemeral=True)
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("Set payment alt API error: %s", e)
            await interaction.followup.send(
                "Failed to set your payout character.", ephemeral=True
            )
        except Exception as e:
            logger.error("Set payment alt error: %s", e)
            await interaction.followup.send(
                "Failed to set your payout character.", ephemeral=True
            )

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
                        "You don't have a linked character. Use `/link-character` first.",
                        ephemeral=True,
                    )
                    return None
                if resp.status == 200:
                    return await resp.json()
                await interaction.followup.send(
                    "Failed to check character status.", ephemeral=True
                )
                return None
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("Character lookup API error (payment alt check): %s", e)
            await interaction.followup.send(
                "Failed to check character status.", ephemeral=True
            )
            return None
        except Exception as e:
            logger.error("Character lookup error: %s", e)
            await interaction.followup.send(
                "Failed to check character status.", ephemeral=True
            )
            return None


async def setup(bot):
    await bot.add_cog(CharactersCog(bot))
