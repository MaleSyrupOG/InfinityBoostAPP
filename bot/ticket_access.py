"""Who reads a ticket."""
import discord


async def take_out(bot, channel: discord.TextChannel, discord_id: int | str, reason: str | None = None) -> None:
    """Take somebody's own permission off a ticket, whether they are in the server or not.

    Discord keeps the permission of whoever leaves the server: they would read the ticket again if they came back.
    Raises discord.HTTPException if it is still there.
    """
    who = discord.Object(int(discord_id))
    if channel.overwrites_for(who).is_empty():
        return
    try:
        # set_permissions refuses a bare id. A user is enough for it, and Discord has one for everybody.
        user = channel.guild.get_member(who.id) or await bot.fetch_user(who.id)
        await channel.set_permissions(user, overwrite=None, reason=reason)
    except discord.NotFound:
        pass  # somebody took it away already, or the account no longer exists: nobody comes back with it
