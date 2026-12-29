"""What the roll message of an order looks like in the orders channel.

One pure function paints every moment of a round from the state the backend sends,
so a roll made on the web and one made in Discord look the same. No Discord calls,
no API calls and no cog imports.
"""
import re
from datetime import datetime, timezone

import discord

from validation import as_text

# What somebody can roll with, by the names and in the order of the website: a button each.
ROLE_LABELS = {"tank": "Tank", "healer": "Healer", "mdps": "Melee DPS", "rdps": "Ranged DPS"}

MAX_NAME = 32
# Discord refuses a field over 1024 characters, and the whole edit with it. The margin
# is for the line that says how many rolls are missing.
MAX_ROLLS_TEXT = 900


NO_PRICE = "Price TBD"


def order_price(order: dict) -> str:
    """What the customer sends, as the web says it. The API knows why a total is 0."""
    if order.get("needs_price"):
        return NO_PRICE
    return "Paid with balance" if order.get("paid_with_balance") else f"{order['total_gold']:,}g"


def empty_roll_state(order: dict) -> dict:
    """The state of a round nobody has rolled on yet, with the keys the backend sends."""
    return {
        "order_number": order["order_number"],
        "status": "rolling",
        "closed": False,
        "required_boosters": order.get("required_boosters", 1),
        "roll_ends_at": order.get("roll_ends_at"),
        "rolls": [],
        "winner": None,
        "booster": None,
        "pending_acceptance": False,
        "invitation_expires_at": None,
    }


def _utc(naive_iso: str) -> datetime:
    """The API sends UTC times without saying so."""
    return datetime.fromisoformat(naive_iso).replace(tzinfo=timezone.utc)


def seconds_left(naive_iso: str | None, now: datetime | None = None) -> int:
    """Whole seconds until a time the backend stored. Zero once it passed, or without one."""
    if not naive_iso:
        return 0
    return max(0, round((_utc(naive_iso) - (now or datetime.now(timezone.utc))).total_seconds()))


def countdown(naive_iso: str) -> str:
    """The mark Discord turns into the time left. It works in a text or a field, not in a footer."""
    return f"<t:{int(_utc(naive_iso).timestamp())}:R>"


def local_time(naive_iso: str, style: discord.utils.TimestampStyle = "f") -> str:
    """A time of the API in the clock of whoever reads it, and with "D" only the day. A footer does not show it."""
    return discord.utils.format_dt(_utc(naive_iso), style)


def requested_time(naive_iso: str) -> str:
    """When the customer wants the order. With UTC too: the form of /schedule asks for it like that."""
    return f"{local_time(naive_iso)} ({_utc(naive_iso):%Y-%m-%d %H:%M} UTC)"


def with_role(name: str, role: str | None) -> str:
    """A name and the role they rolled with. The rolls made before it was asked for have none."""
    label = ROLE_LABELS.get(role)
    return f"{name} ({label})" if label else name


def roll_lines(state: dict) -> str:
    """One line per roll, highest first, as many as fit in a field."""
    rolls = state.get("rolls") or []
    winner_id = (state.get("winner") or {}).get("discord_id")
    lines: list[str] = []
    length = 0
    for index, roll in enumerate(rolls):
        if state.get("closed"):
            icon = "🏆" if winner_id and roll.get("discord_id") == winner_id else "🎲"
        else:
            icon = "🥇" if index == 0 else "🎲"
        name = with_role(as_text((roll.get("username") or "Unknown")[:MAX_NAME]), roll.get("role"))
        line = f"{icon} {name}: **{roll.get('roll_value', 0)}**"
        size = len(line.encode("utf-16-le")) // 2  # an emoji counts as two
        if length + size > MAX_ROLLS_TEXT:
            lines.append(f"… and {len(rolls) - index} more")
            break
        lines.append(line)
        length += size + 1
    return "\n".join(lines)


def offer_title(order_number: str) -> str:
    """Title of the message while it asks to roll. It tells the bot that nobody closed it yet."""
    return f"Order Available: {order_number}"


def won_title(order_number: str) -> str:
    """Title of the message while the winner of a solo roll has to answer."""
    return f"🎲 Roll Won: {order_number}"


def winner_in(embed: discord.Embed) -> str | None:
    """Discord id of the winner a roll message mentions. After a restart, only the message knows it."""
    named = next((field.value for field in embed.fields if field.name == "Winner"), "")
    mention = re.match(r"<@(\d+)>", named)
    return mention.group(1) if mention else None


def build_order_assigned_embed(
    order_number: str, username: str, ticket_mention: str | None = None, role: str | None = None
) -> discord.Embed:
    """Channel embed once the winner of a solo roll accepted the order."""
    embed = discord.Embed(
        title=f"🎉 Order Assigned: {order_number}",
        description=f"{with_role(f'**{as_text(username)}**', role)} accepted the order.",
        color=discord.Color.green()
    )
    if ticket_mention:
        embed.add_field(name="Ticket", value=ticket_mention, inline=False)
    return embed


def build_roll_closed_embed(
    order_number: str, reason: str = "The winner no longer has to accept this order."
) -> discord.Embed:
    """Channel embed of a roll whose order went on without its winner's answer, or without a winner."""
    return discord.Embed(
        title=f"🎲 Roll Closed: {order_number}",
        description=reason,
        color=discord.Color.light_grey()
    )


def build_released_embed(order_number: str, username: str, action: str | None) -> discord.Embed:
    """Channel embed once the winner of a solo roll is gone. Without an action, nobody told the bot how."""
    outcome = {
        "declined": "declined the order", "expired": "did not accept in time",
    }.get(action, "did not take the order")
    embed = discord.Embed(
        title=f"↩️ Back in the Queue: {order_number}",
        description=f"**{as_text(username)}** {outcome}.",
        color=discord.Color.orange()
    )
    embed.set_footer(text="The order will be posted again for a new roll.")
    return embed


def _open_embed(order: dict, state: dict) -> discord.Embed:
    required = order.get("required_boosters", 1)
    rolls = state.get("rolls")
    if rolls:
        description = "A new order is ready for boosters! Click your role to roll. **Highest roll wins!**"
    elif required > 1:
        description = (
            f"Highest roll leads a team of **{required}**. "
            "The leader chooses the rest of the team in My Orders or with /invite."
        )
    else:
        description = "A new order is ready for boosters! Click your role to roll."

    embed = discord.Embed(
        title=offer_title(order["order_number"]), description=description, color=discord.Color.gold()
    )
    embed.add_field(name="Service", value=as_text(order["service_name"]), inline=True)
    embed.add_field(name="Region", value=order["region"].upper(), inline=True)
    embed.add_field(name="Your Payout", value=f"{order['booster_earnings']:,}g", inline=True)
    embed.add_field(name="Total", value=order_price(order), inline=True)
    embed.add_field(name="Character", value=as_text(f"{order['character_name']}-{order['character_realm']}"), inline=True)

    if not rolls:
        embed.set_footer(text="Click your role below to roll for this order!")
        return embed

    if required > 1:
        embed.add_field(name="Leader roll", value=f"{required} boosters · {order['booster_earnings']:,}g each")
    embed.add_field(name="🎲 Current Rolls", value=roll_lines(state), inline=False)
    if state.get("roll_ends_at"):
        embed.add_field(
            name="Roll timer",
            value=f"⏱️ Roll closes {countdown(state['roll_ends_at'])}. Highest roll wins!",
            inline=False,
        )
    return embed


def build_roll_embed(order: dict, state: dict) -> discord.Embed:
    """The roll message of this order in this state."""
    if not state.get("closed"):
        return _open_embed(order, state)

    number = order["order_number"]
    winner, booster = state.get("winner"), state.get("booster")
    if state.get("status") == "cancelled":
        # It keeps its winner and its booster, who are not going to do it.
        return build_roll_closed_embed(number, "This order is no longer open for rolls.")
    if not winner:
        if booster:
            return discord.Embed(
                title=f"🎉 Order Assigned: {number}",
                description=f"**{as_text(booster['username'])}** has been assigned to this order.",
                color=discord.Color.green()
            )
        if state.get("status") == "confirmed" and not state.get("rolls"):
            return discord.Embed(
                title=f"⏰ Roll Expired: {number}",
                description="No boosters rolled for this order.",
                color=discord.Color.orange()
            )
        return build_roll_closed_embed(number, "This order is no longer open for rolls.")

    username, value = winner["username"], winner["roll_value"]
    is_team = order.get("required_boosters", 1) > 1
    if not is_team and not state.get("pending_acceptance"):
        return build_order_assigned_embed(number, username, role=winner.get("role"))

    if is_team:
        embed = discord.Embed(
            title=f"🎉 Order Assigned: {number}",
            description=f"**{as_text(username)}** won with a roll of **{value}**!",
            color=discord.Color.green()
        )
    else:
        embed = discord.Embed(
            title=won_title(number),
            description=f"**{as_text(username)}** won the roll with **{value}**. Pending acceptance.",
            color=discord.Color.blue()
        )
    mention = f"<@{winner['discord_id']}>" if winner.get("discord_id") else as_text(username)
    embed.add_field(name="Service", value=as_text(order["service_name"]), inline=True)
    embed.add_field(name="Region", value=order["region"].upper(), inline=True)
    label = ROLE_LABELS.get(winner.get("role"))
    embed.add_field(name="Winner", value=f"{mention} (🎲 {value}{f', {label}' if label else ''})", inline=True)
    if state.get("pending_acceptance") and state.get("invitation_expires_at"):
        embed.add_field(name="Time to accept", value=f"⏱️ Ends {countdown(state['invitation_expires_at'])}", inline=False)
    embed.add_field(name="All Rolls", value=roll_lines(state), inline=False)
    return embed
