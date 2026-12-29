"""How Discord shows the run of a raid: what the API gives (GET /bot/raids) and nothing that the bot works out.

A pure function of the run: the cog compares what it gives with what its message shows.
"""
from datetime import datetime, timezone

import discord

import looks
from config import Config
from roll_embed import countdown, local_time
from service_prices import TIER_DISCOUNT
from validation import as_text

FIELD = 1024  # the characters that Discord takes in a field
TEXT = 120  # of what a seat or an item is. The whole of it is on the page of the run


def run_page(run: dict) -> str:
    return f"{Config.FRONTEND_URL}/raids/{run['number']}"


def when(run: dict) -> str:
    return f"{local_time(run['start_at'], 'F')} ({countdown(run['start_at'])})"


def _lasts(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    return "About " + " ".join(filter(None, (f"{hours}h" if hours else "", f"{rest}m" if rest else "")))


def _line(sold: dict) -> str:
    before = f"~~{sold['full_price']:,}g~~ " if sold["full_price"] != sold["price"] else ""
    left = f"{sold['left']} left" if sold["left"] else "sold out"
    text = f"\n{as_text(sold['description'], TEXT)}" if sold["description"] else ""
    return f"**{as_text(sold['name'])}** · {before}{sold['price']:,}g · {left}{text}"


def _lines(sells: list[dict]) -> str:
    """As many as fit, and how many are left out."""
    lines = [_line(sold) for sold in sells]
    for shown in range(len(lines), 0, -1):
        rest = [f"And {len(lines) - shown} more on its page"] if shown < len(lines) else []
        if len(text := "\n".join([*lines[:shown], *rest])) <= FIELD:
            break
    return text


def run_title(run: dict) -> str:
    """It starts with the name of the run, which is how its message is found."""
    return as_text(f"{run['name']} · {run['service']['name']}", 200)


def run_embed(run: dict) -> discord.Embed:
    look = looks.RUN[run["status"]]
    embed = discord.Embed(
        title=run_title(run), url=run_page(run), color=look.color,
        description=None if run["status"] == "scheduled" else f"{look.icon} {look.name}",
    )
    embed.add_field(name="When", value=when(run), inline=False)
    embed.add_field(name="Region", value=run["region"].upper())
    if run["status"] != "scheduled":
        return embed
    embed.add_field(name="Seats", value=f"{run['seats_left']} of {run['seats']} left")
    embed.add_field(name="Boosters", value=str(run["boosters"]))
    if run["service"]["estimated_minutes"]:
        embed.add_field(name="Lasts", value=_lasts(run["service"]["estimated_minutes"]))
    if run["armor"]:
        embed.add_field(name="Armor", value=looks.RUN_LOOT.format(armor=run["armor"]), inline=False)
    for name, kind in (("Seats for Sale", "seat"), ("On Top of a Seat", "item")):
        if sells := [sold for sold in run["sells"] if sold["kind"] == kind]:
            embed.add_field(name=name, value=_lines(sells), inline=False)
    if run["sale"]:
        embed.add_field(
            name="Sale", value=f"🔥 {as_text(run['sale']['name'], 100)}, until {local_time(run['sale']['ends_at'])}", inline=False,
        )
    can_cancel = datetime.fromisoformat(run["cancel_until"]).replace(tzinfo=timezone.utc) > discord.utils.utcnow()
    embed.add_field(
        name="Cancel for Your Gold", inline=False,
        value=f"Until {local_time(run['cancel_until'])}" if can_cancel else "A seat can no longer be cancelled for gold",
    )
    embed.set_footer(text=TIER_DISCOUNT)
    return embed


def run_view(run: dict) -> discord.ui.View:
    """The button of a seat, which sells none yet, and the page of the run."""
    view = discord.ui.View(timeout=None)
    if run["status"] == "scheduled":
        view.add_item(discord.ui.Button(label=looks.RUN_SALES[run["sales"]], disabled=True, custom_id=f"raid_seat:{run['number']}"))
    view.add_item(discord.ui.Button(label="See the Run", url=run_page(run)))
    return view


def run_summary(run: dict) -> tuple[str, str]:
    """A run among the others, for /raids: its name and what it is."""
    seats = [sold["price"] for sold in run["sells"] if sold["kind"] == "seat"]
    left = f"{run['seats_left']} of {run['seats']} seats left" if run["seats_left"] else "Full"
    closed = looks.RUN_SALES["closed"] if run["sales"] == "closed" else ""
    what = " · ".join(filter(None, (closed, left, (run["armor"] or "").title(), f"from **{min(seats):,}g**" if seats else "")))
    return f"{run_title(run)} · {run['region'].upper()}", f"{when(run)}\n{what}\n[See the run]({run_page(run)})"
