"""Which ticket of an order a channel is, and who reads it."""
import discord

from config import Config


def kind_of_ticket(channel: discord.TextChannel, order_number: str) -> str | None:
    """"payment": where the customer of an order pays it. "order": the one of whoever does it. By its name, or by its
    category if somebody changed that.

    None if nobody can tell, as when the two kinds have the same category. Then the bot does not close it as the one of the
    payment, lets no booster into it and writes no code there.
    """
    for kind in ("payment", "order"):
        if channel.name == f"{kind}-{order_number.lower()}":
            return kind
    if Config.TICKET_CATEGORY_ID == Config.WFPAYMENT_CATEGORY_ID:
        return None
    return {Config.TICKET_CATEGORY_ID: "order", Config.WFPAYMENT_CATEGORY_ID: "payment"}.get(channel.category_id)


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
