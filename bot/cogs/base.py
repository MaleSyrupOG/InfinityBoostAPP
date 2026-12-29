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


def is_owner(user: discord.abc.User) -> bool:
    """The owner of the website, which is not whoever made the server."""
    return str(user.id) == Config.OWNER_DISCORD_ID


def has_admin_role(member: discord.Member) -> bool:
    """Is it an admin? The owner always is: a role that they lost, or a wrong ADMIN_ROLE_ID, would leave them out. What an admin
    can do is in their account on the web, and the API says it."""
    return is_owner(member) or any(role.id == Config.ADMIN_ROLE_ID for role in member.roles)


def is_administrator():
    """The check of a command for the administrators of the server. The owner can use it too."""
    async def predicate(interaction: discord.Interaction) -> bool:
        if is_owner(interaction.user) or interaction.permissions.administrator:
            return True
        raise app_commands.MissingPermissions(["administrator"])
    return app_commands.check(predicate)


class RoleNeeded(app_commands.CheckFailure):
    """A command that is shown to everybody and is for the ones with a role. Whoever used it reads which one."""

    def __init__(self, role: str) -> None:
        super().__init__(f"You need the {role} role to use this command.")


def can_act_as(member: discord.Member, *settings: str) -> bool:
    """Has it one of these roles ("BOOSTER_ROLE_ID")? The admins and the administrators of the server do all that the others do.
    A role that the settings do not say is one that nobody has.

    `member` is interaction.user: Discord says their roles in every command and button. The list of members of the bot can be
    without them after a restart or an outage."""
    return member.guild_permissions.administrator or has_admin_role(member) or any(
        role.id in [getattr(Config, setting) for setting in settings] for role in member.roles
    )


def is_admin():
    """The check of the commands of the admins. What each one can do is in their account on the web: the API looks at it every
    time, and says what is missing."""
    async def predicate(interaction: discord.Interaction) -> bool:
        return bool(interaction.guild) and can_act_as(interaction.user)
    return app_commands.check(predicate)


def _needs(role: str, *settings: str):
    async def predicate(interaction: discord.Interaction) -> bool:
        if interaction.guild and can_act_as(interaction.user, *settings):
            return True
        raise RoleNeeded(role)
    return app_commands.check(predicate)


def is_booster_or_admin():
    """The check of the commands of the boosters. The admins can use them too."""
    return _needs("Booster", "BOOSTER_ROLE_ID")


def is_booster_advertiser_or_admin():
    """The check of what whoever works here sends to the staff."""
    return _needs("Booster or the Advertiser", "BOOSTER_ROLE_ID", "ADVERTISER_ROLE_ID")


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
