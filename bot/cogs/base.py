"""Shared base cog with common error handling."""
import discord
from discord import app_commands
from discord.ext import commands


class BaseCog(commands.Cog):
    """Base cog providing shared error handling for all bot cogs.

    All cogs should inherit from this instead of commands.Cog directly
    to get consistent cooldown error messages.
    """

    async def cog_app_command_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ):
        if isinstance(error, app_commands.CommandOnCooldown):
            await interaction.response.send_message(
                f"Please wait {error.retry_after:.0f}s before using this command again.",
                ephemeral=True,
            )
        else:
            raise error
