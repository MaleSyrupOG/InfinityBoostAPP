"""Global command-tree error handler and error-spike alerting.

Provides:
- ErrorAlertTracker: rolling-window counter that fires when errors exceed
  a threshold within a time window (default 5 errors in 10 minutes).
- setup_error_handler(bot): registers a single ``bot.tree.error`` handler
  that (a) responds to every interaction so users never see
  "This interaction failed", (b) logs structured error info, and
  (c) sends admin-channel alerts on error spikes.
"""

import logging
import time
import traceback
from datetime import datetime, timezone

import discord
from discord import app_commands

from config import Config

logger = logging.getLogger(__name__)


class ErrorAlertTracker:
    """Track errors per category using a rolling time window.

    Parameters
    ----------
    threshold:
        Number of errors in ``window_seconds`` before an alert fires.
    window_seconds:
        Length of the rolling window in seconds.
    cooldown_seconds:
        Minimum interval between successive alerts for the same category.
    """

    def __init__(
        self,
        threshold: int = 5,
        window_seconds: int = 600,
        cooldown_seconds: int = 1800,
    ) -> None:
        self.threshold = threshold
        self.window_seconds = window_seconds
        self.cooldown_seconds = cooldown_seconds
        self.errors: dict[str, list[float]] = {}
        self.last_alert: dict[str, float] = {}

    def record_error(self, category: str) -> bool:
        """Record an error timestamp and return True if threshold is breached
        *and* the cooldown for this category has elapsed."""
        now = time.monotonic()
        timestamps = self.errors.setdefault(category, [])
        timestamps.append(now)

        # Prune timestamps outside the window
        cutoff = now - self.window_seconds
        self.errors[category] = [t for t in timestamps if t > cutoff]

        if len(self.errors[category]) >= self.threshold:
            last = self.last_alert.get(category, 0.0)
            if now - last >= self.cooldown_seconds:
                self.last_alert[category] = now
                return True
        return False

    def get_summary(self, category: str) -> str:
        """Return a human-readable summary for the given category."""
        count = len(self.errors.get(category, []))
        minutes = self.window_seconds // 60
        return f"{count} errors in the last {minutes} minutes"


async def _send_alert(
    bot: discord.Client,
    category: str,
    summary: str,
) -> None:
    """Send an error-spike embed to the admin alert channel.

    Wrapped in a broad try/except so alert failures never cascade.
    """
    try:
        channel = bot.get_channel(Config.ERROR_ALERT_CHANNEL_ID)
        if channel is None:
            logger.warning(
                "ERROR_ALERT_CHANNEL_ID %s not found -- skipping alert",
                Config.ERROR_ALERT_CHANNEL_ID,
            )
            return

        embed = discord.Embed(
            title="Error Alert",
            description=summary,
            color=discord.Color.red(),
            timestamp=datetime.now(timezone.utc),
        )
        embed.add_field(name="Category", value=category, inline=True)
        await channel.send(embed=embed)
        logger.info("Sent error alert for category %s", category)
    except Exception:
        logger.exception("Failed to send error alert for category %s", category)


def setup_error_handler(bot: discord.Client) -> None:
    """Register the global ``bot.tree.error`` handler.

    Call this synchronously in ``setup_hook`` (the handler itself is async).
    """
    tracker = ErrorAlertTracker()

    @bot.tree.error
    async def on_app_command_error(
        interaction: discord.Interaction,
        error: app_commands.AppCommandError,
    ) -> None:
        # --- Known, expected errors --------------------------------
        if isinstance(error, app_commands.CheckFailure):
            msg = "You don't have permission to use this command."
            try:
                if interaction.response.is_done():
                    await interaction.followup.send(msg, ephemeral=True)
                else:
                    await interaction.response.send_message(msg, ephemeral=True)
            except discord.HTTPException:
                pass
            return

        if isinstance(error, app_commands.CommandOnCooldown):
            msg = f"This command is on cooldown. Try again in {error.retry_after:.0f}s."
            try:
                if interaction.response.is_done():
                    await interaction.followup.send(msg, ephemeral=True)
                else:
                    await interaction.response.send_message(msg, ephemeral=True)
            except discord.HTTPException:
                pass
            return

        if isinstance(error, app_commands.MissingPermissions):
            missing = ", ".join(error.missing_permissions)
            msg = f"You are missing required permissions: {missing}"
            try:
                if interaction.response.is_done():
                    await interaction.followup.send(msg, ephemeral=True)
                else:
                    await interaction.response.send_message(msg, ephemeral=True)
            except discord.HTTPException:
                pass
            return

        # --- Unexpected errors -------------------------------------
        command_name = interaction.command.qualified_name if interaction.command else "unknown"
        guild_id = interaction.guild_id or 0
        user_id = interaction.user.id

        logger.error(
            "Unhandled error in command '%s' (user=%s, guild=%s): %s",
            command_name,
            user_id,
            guild_id,
            error,
            exc_info=error,
        )

        # Always respond so the user never sees "This interaction failed"
        user_msg = "Something went wrong. Please try again."
        try:
            if interaction.response.is_done():
                await interaction.followup.send(user_msg, ephemeral=True)
            else:
                await interaction.response.send_message(user_msg, ephemeral=True)
        except discord.HTTPException:
            # Interaction may have expired; nothing more we can do.
            pass

        # Record and potentially alert
        should_alert = tracker.record_error("command_error")
        if should_alert:
            summary = tracker.get_summary("command_error")
            await _send_alert(bot, "command_error", summary)
