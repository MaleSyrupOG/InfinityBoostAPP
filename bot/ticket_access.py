"""Which ticket of an order a channel is, and who reads it."""
from datetime import datetime, timedelta, timezone

import discord

from config import Config

# What somebody can do in a ticket, the admins and the bot in all of them, and the boosters in one of support. Each ticket says it, because one with
# permissions of its own takes none of its category. In a server where @everyone cannot read what was written before, whoever can only see the
# channel finds it empty: what the bot said when it opened it was before.
READS = {"read_messages": True, "send_messages": True, "read_message_history": True}
GUEST = {**READS, "attach_files": True}
MANAGES = {**READS, "manage_channels": True}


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


# The clocks of Discord and of the API can differ a little.
_CLOCKS = timedelta(minutes=5)


def is_of(channel: discord.abc.Snowflake, made: str | None) -> bool:
    """Can this channel be of an order that was made then? The id of a channel says when Discord made it.

    One that is older is of another order: the server can have the tickets of an older copy of the app, whose numbers were the
    same. The API has this rule too (POST /bot/tickets/ended). An order that does not say when it was made has none.
    """
    return bool(made) and channel.created_at > datetime.fromisoformat(made).replace(tzinfo=timezone.utc) - _CLOCKS


def named_channels(guild: discord.Guild, order: dict, kind: str = "order") -> list[discord.TextChannel]:
    """The channels of an order by their name: its ticket ("order"), the one where it is paid ("payment") or the one of its
    dispute. `order` is anything of the API that says its order_number and when it was made."""
    name = f"{kind}-{order['order_number'].lower()}"
    return [channel for channel in guild.text_channels if channel.name == name and is_of(channel, order.get("created_at"))]


def saved_channel(guild: discord.Guild, order: dict) -> discord.TextChannel | None:
    """The channel whose id an order has. The age counts here too: before, the bot saved the one that it had found by its
    name."""
    channel = guild.get_channel(int(order["discord_channel_id"])) if order.get("discord_channel_id") else None
    return channel if channel and is_of(channel, order.get("created_at")) else None


def order_ticket(guild: discord.Guild, order: dict) -> discord.TextChannel | None:
    """The ticket of who does an order. With the id that the order has, that one, also with another name: before, it could have
    two."""
    saved = saved_channel(guild, order)
    if saved and kind_of_ticket(saved, order["order_number"]) == "order":
        return saved
    return next(iter(named_channels(guild, order)), None)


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
