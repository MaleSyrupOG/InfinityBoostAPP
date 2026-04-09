"""Presence cog — auto-syncs booster Discord presence to is_available flag.

Online/idle → available, offline/dnd → unavailable (with grace period).
Manual /booster available overrides auto-sync for PRESENCE_MANUAL_OVERRIDE_MINUTES.
"""
import asyncio
import logging
import time

import aiohttp
import discord
from discord.ext import commands

from cogs.base import BaseCog
from config import Config

logger = logging.getLogger(__name__)

AVAILABLE_STATUSES = {discord.Status.online, discord.Status.idle}
UNAVAILABLE_STATUSES = {discord.Status.offline, discord.Status.dnd, discord.Status.invisible}


class PresenceCog(BaseCog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        # Pending offline toggles: discord_id → asyncio.Task
        self._pending_offline: dict[str, asyncio.Task] = {}
        # Generation counter per user to prevent stale offline toggles after rapid flapping
        self._generation: dict[str, int] = {}
        # Manual override timestamps: discord_id → monotonic time of last manual toggle
        self._manual_overrides: dict[str, float] = {}
        self._startup_sync_done = False

    def _is_booster(self, member: discord.Member) -> bool:
        """Check if the member has the booster role in Discord."""
        if not Config.BOOSTER_ROLE_ID:
            return False
        return any(role.id == Config.BOOSTER_ROLE_ID for role in member.roles)

    async def _is_booster_in_db(self, discord_id: str) -> bool:
        """Check if the user has booster role in the database (fallback for users without Discord role)."""
        try:
            async with self.bot.api_client.session.get(
                f"/bot/boosters/{discord_id}/availability",
            ) as resp:
                # If the endpoint returns 404, user is not a booster in DB
                return resp.status != 404
        except Exception:
            return False

    def _has_manual_override(self, discord_id: str) -> bool:
        """Check if booster recently toggled manually (within override window)."""
        last_toggle = self._manual_overrides.get(discord_id)
        if last_toggle is None:
            return False
        elapsed = time.monotonic() - last_toggle
        return elapsed < Config.PRESENCE_MANUAL_OVERRIDE_MINUTES * 60

    def record_manual_toggle(self, discord_id: str):
        """Record that a booster manually toggled availability."""
        self._manual_overrides[discord_id] = time.monotonic()

    async def _set_availability(self, discord_id: str, available: bool, retries: int = 0):
        """Call backend to set booster availability. Retries once on 429."""
        try:
            async with self.bot.api_client.session.put(
                f"/bot/boosters/{discord_id}/availability",
                params={"available": str(available).lower()},
            ) as resp:
                if resp.status == 200:
                    result = await resp.json()
                    if result.get("changed"):
                        status_str = "available" if available else "unavailable"
                        logger.info("[Presence] Auto-set %s to %s", discord_id, status_str)
                elif resp.status == 429 and retries < 2:
                    await asyncio.sleep(3)
                    return await self._set_availability(discord_id, available, retries + 1)
                elif resp.status != 404:
                    logger.warning("[Presence] Failed to set availability for %s: HTTP %s", discord_id, resp.status)
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("[Presence] API connection error setting availability for %s: %s", discord_id, e)
        except Exception as e:
            logger.warning("[Presence] API error setting availability for %s: %s", discord_id, e)

    async def _delayed_offline(self, discord_id: str, generation: int):
        """Wait grace period then set booster to unavailable if not superseded."""
        try:
            await asyncio.sleep(Config.PRESENCE_GRACE_MINUTES * 60)
            # Only act if we're still the current generation (not superseded by online event)
            if self._generation.get(discord_id) == generation:
                await self._set_availability(discord_id, False)
        except asyncio.CancelledError:
            pass
        finally:
            self._pending_offline.pop(discord_id, None)

    @commands.Cog.listener()
    async def on_presence_update(self, before: discord.Member, after: discord.Member):
        """Auto-sync booster availability on Discord presence change."""
        # Only process in the configured guild
        if after.guild.id != Config.GUILD_ID:
            return

        # Only process boosters (Discord role check; DB fallback for role mismatch)
        if not self._is_booster(after):
            # Check DB as fallback — covers boosters without Discord role
            if not await self._is_booster_in_db(str(after.id)):
                return

        # Skip if same effective status
        before_available = before.status in AVAILABLE_STATUSES
        after_available = after.status in AVAILABLE_STATUSES
        if before_available == after_available:
            return

        discord_id = str(after.id)

        # Skip if booster recently toggled manually
        if self._has_manual_override(discord_id):
            return

        if after_available:
            # Coming online — bump generation to invalidate any in-flight offline toggle
            self._generation[discord_id] = self._generation.get(discord_id, 0) + 1
            pending = self._pending_offline.pop(discord_id, None)
            if pending:
                pending.cancel()
            await self._set_availability(discord_id, True)
        else:
            # Going offline — schedule delayed toggle with grace period
            if discord_id not in self._pending_offline:
                gen = self._generation.get(discord_id, 0)
                self._pending_offline[discord_id] = asyncio.create_task(
                    self._delayed_offline(discord_id, gen)
                )

    @commands.Cog.listener()
    async def on_ready(self):
        """Sync all boosters' presence on startup (runs once, not on reconnects)."""
        if self._startup_sync_done:
            return
        self._startup_sync_done = True

        await asyncio.sleep(5)  # Wait for member cache to populate

        guild = self.bot.get_guild(Config.GUILD_ID)
        if not guild or not Config.BOOSTER_ROLE_ID:
            if not Config.BOOSTER_ROLE_ID:
                logger.warning("[Presence] BOOSTER_ROLE_ID not configured — presence sync disabled")
            return

        synced = 0
        for member in guild.members:
            if not self._is_booster(member):
                continue
            available = member.status in AVAILABLE_STATUSES
            await self._set_availability(str(member.id), available)
            synced += 1
            await asyncio.sleep(1.5)  # Rate limit: ~0.7 calls/sec to avoid 429s

        logger.info("[Presence] Startup sync complete: %d boosters synced", synced)

    def cog_unload(self):
        """Cancel all pending offline toggles on cog unload."""
        for task in self._pending_offline.values():
            task.cancel()
        self._pending_offline.clear()


async def setup(bot: commands.Bot):
    await bot.add_cog(PresenceCog(bot))
