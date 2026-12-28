"""Shared base cog with common error handling."""
import discord
from discord import app_commands
from discord.ext import commands


async def refused(
    interaction: discord.Interaction, answer: dict | list | None, failed: str, *, public: bool = False,
) -> bool:
    """Did the API not do what a command asked for? Then whoever used it reads why: its reason, or `failed` if it does not
    answer. `public`: the channel sees that the command is working, because what it does is for everybody."""
    if answer is not None and not (isinstance(answer, dict) and "error" in answer):
        return False
    if public:
        # Discord shows the first message after that wait to everybody, and this one can say what an account lacks.
        await interaction.delete_original_response()
    await interaction.followup.send(answer["error"] if answer else failed, ephemeral=True)
    return True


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
