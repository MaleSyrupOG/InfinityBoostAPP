"""What the cogs share: the server, who can use a command and what to say when it cannot be done."""
import discord
from discord import app_commands
from discord.ext import commands

from config import Config


def server(bot: discord.Client) -> discord.Guild | None:
    """The server, if Discord shows it now. In an outage nobody can see its channels: what is there would be taken as gone, and
    what has no channel to open in as done. Whoever asks tries again later."""
    guild = bot.get_guild(Config.GUILD_ID)
    return None if guild is None or guild.unavailable else guild


class RoleNeeded(app_commands.CheckFailure):
    """A command that is shown to everybody and is for the ones with a role. Whoever used it reads which one."""

    def __init__(self, role: str) -> None:
        super().__init__(f"You need the {role} role to use this command.")


def is_booster_or_admin():
    """The check of the commands of the boosters. The admins can use them too. If the settings do not say which role is the one
    of the boosters, nobody has it."""
    async def predicate(interaction: discord.Interaction) -> bool:
        # Discord says their roles in every command. The list of members of the bot can be without them after a restart.
        member = interaction.user
        if interaction.guild and (member.guild_permissions.administrator or any(
            role.id in (Config.ADMIN_ROLE_ID, Config.BOOSTER_ROLE_ID) for role in member.roles
        )):
            return True
        raise RoleNeeded("Booster")
    return app_commands.check(predicate)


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
