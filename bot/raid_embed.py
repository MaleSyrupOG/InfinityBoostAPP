"""How Discord shows the run of a raid: what the API gives (GET /bot/raids) and nothing that the bot works out.

A pure function of the run: the cog compares what it gives with what its message shows.
"""
from datetime import datetime, timezone

import discord

import looks
from config import Config
from roll_embed import ROLE_LABELS, countdown, local_time
from service_prices import TIER_DISCOUNT
from validation import as_text

FIELD = 1024  # the characters that Discord takes in a field
TEXT = 120  # of what a seat or an item is. The whole of it is on the page of the run
LIST = 4096  # the characters of the text of an embed
CHARACTER, BOUGHT = 38, 18  # of the ones of a line of the channel, so that 40 people fit in it with the longest names


def run_page(run: dict) -> str:
    return f"{Config.FRONTEND_URL}/raids/{run['number']}"


def when(run: dict) -> str:
    return f"{local_time(run['start_at'], 'F')} ({countdown(run['start_at'])})"


def class_name(key: str) -> str:
    """How a class or a specialization is read, from its key: "death_knight". The web does the same (nameOfKey)."""
    return " ".join(word.capitalize() for word in key.split("_"))


def plays(who: dict) -> str:
    return f"{class_name(who['spec'])} {class_name(who['character_class'])}"


def role_counts(roles: list[dict]) -> list[str]:
    """How many of each role are in, and how many the run needs, if somebody fixed them."""
    return [
        f"{ROLE_LABELS[one['role']]} {one['filled']}" + (f" of {one['needed']}" if one["needed"] is not None else "") for one in roles
    ]


def only_faction(run: dict) -> str | None:
    """Which one a run takes, if it takes only one."""
    return looks.RUN_FACTION.get(run.get("faction"))


def add_only_faction(embed: discord.Embed, run: dict) -> None:
    if only := only_faction(run):
        embed.add_field(name="Faction", value=only)


def who_leads(page: dict) -> str:
    """The leader of a run with their faction, once they have said it, for who boosts in it."""
    faction = page["run"].get("leader_faction") if page["leader"] else None
    return as_text(page["leader"] or "Nobody yet") + (f" · {faction.capitalize()}" if faction else "")


def lasts(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    return "About " + " ".join(filter(None, (f"{hours}h" if hours else "", f"{rest}m" if rest else "")))


def _line(sold: dict) -> str:
    before = f"~~{sold['full_price']:,}g~~ " if sold["full_price"] != sold["price"] else ""
    left = f"{sold['left']} left" if sold["left"] else "sold out"
    who = f" · bought by {', '.join(f'{number} {armor}' for armor, number in sold['armors'].items())}" if sold.get("armors") else ""
    text = f"\n{as_text(sold['description'], TEXT)}" if sold["description"] else ""
    return f"**{as_text(sold['name'])}** · {before}{sold['price']:,}g · {left}{who}{text}"


def as_many(lines: list[str], limit: int, rest: str) -> str:
    """As many lines as fit, and how many are left out."""
    for shown in range(len(lines), -1, -1):
        text = "\n".join([*lines[:shown], *([f"And {len(lines) - shown} more {rest}"] if shown < len(lines) else [])])
        if len(text) <= limit:
            break
    return text


def _lines(sells: list[dict]) -> str:
    """As many as fit, and how many are left out."""
    lines = [_line(sold) for sold in sells]
    for shown in range(len(lines), 0, -1):
        rest = [f"And {len(lines) - shown} more on its page"] if shown < len(lines) else []
        if len(text := "\n".join([*lines[:shown], *rest])) <= FIELD:
            break
    return text


def add_what_is_sold(embed: discord.Embed, run: dict) -> None:
    for name, kind in (("Seats for Sale", "seat"), ("On Top of a Seat", "item")):
        if sells := [sold for sold in run["sells"] if sold["kind"] == kind]:
            embed.add_field(name=name, value=_lines(sells), inline=False)


def can_be_cancelled(run: dict) -> bool:
    """A seat of a run, for its gold. It works with a run, and with the seat of an order."""
    return datetime.fromisoformat(run["cancel_until"]).replace(tzinfo=timezone.utc) > discord.utils.utcnow()


def until_when_it_is_cancelled(run: dict, which: str = "This seat") -> str:
    return f"Until {local_time(run['cancel_until'])}" if can_be_cancelled(run) else f"{which} can no longer be cancelled for gold"


def your_seat(seat: dict) -> str:
    """What somebody bought: its type, with its item."""
    return as_text(seat["seat"]) + (f" with {as_text(seat['item'])}" if seat["item"] else "")


def about_a_seat(order: dict) -> str:
    """The seat of an order, wherever Discord shows the order. Until when it is cancelled is only for who has it, or can still have it."""
    seat, status, said = order["seat"], order["status"], []
    if status in ("pending", "confirmed"):
        if can_be_cancelled(seat):
            said.append(f"You can cancel it and get everything back until {local_time(seat['cancel_until'])}.")
        else:
            said.append(f"{'Once it is paid, it' if status == 'pending' else 'It'} can no longer be cancelled for gold.")
    if status not in ("cancelled", "completed"):
        said.append("In its run, **My raid** says how it is.")
    return "\n".join(filter(None, (f"{your_seat(seat)}. It starts {local_time(seat['start_at'], 'F')}.", " ".join(said))))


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
        embed.add_field(name="Lasts", value=lasts(run["service"]["estimated_minutes"]))
    add_only_faction(embed, run)
    if run["armor"]:
        embed.add_field(name="Armor", value=looks.RUN_LOOT.format(armor=run["armor"]), inline=False)
    add_what_is_sold(embed, run)
    if run["sale"]:
        embed.add_field(
            name="Sale", value=f"🔥 {as_text(run['sale']['name'], 100)}, until {local_time(run['sale']['ends_at'])}", inline=False,
        )
    embed.add_field(name="Cancel for Your Gold", value=until_when_it_is_cancelled(run, "A seat"), inline=False)
    embed.set_footer(text=TIER_DISCOUNT)
    return embed


def _view(run: dict, *buttons: discord.ui.Item) -> discord.ui.View:
    """Until it is over: who leads it starts it, and says how it went, with the buttons of its messages."""
    view = discord.ui.View(timeout=None)
    for button in buttons if run["status"] not in ("completed", "cancelled") else ():
        view.add_item(button)
    view.add_item(discord.ui.Button(label="See the Run", url=run_page(run)))
    return view


def run_view(run: dict) -> discord.ui.View:
    """The button of a seat, which only opens while there is one to buy, the ones of the boosters and the page of the run. Once it started
    nobody buys, and somebody can still sign up to take the place of who is not there."""
    from run_buttons import RunButton  # it shows the run with what is here

    number, sales = run["number"], "full" if run["sales"] == "open" and not run["seats_left"] else run["sales"]
    seat = RunButton("seat", number) if sales == "open" else \
        discord.ui.Button(label=looks.RUN_SALES[sales], disabled=True, custom_id=f"raid_seat:{number}")
    others = [RunButton(what, number) for what in ("signup", "mine", "manage") if what != "signup" or run["status"] != "reported"]
    return _view(run, *([seat] if run["status"] == "scheduled" else []), *others)


# --------------------------------------------------------------------------- the message of its own channel


def _booster(who: dict, absent: frozenset[str] | set[str]) -> str:
    name = as_text(who["name"], 32) if who["discord_id"] in absent else f"<@{who['discord_id']}>"
    character = as_text(f"{who['character_name']}-{who['character_realm']}", CHARACTER) if who["character_name"] else None
    return ("👑 " if who["is_leader"] else "") + " · ".join(filter(None, (name, plays(who), character)))


def _customer(who: dict, is_reported: bool) -> str:
    """Never what they paid: everybody in the channel reads it."""
    return " · ".join(filter(None, (
        as_text(f"{who['character_name']}-{who['character_realm']}", CHARACTER),
        class_name(who["character_class"]) if who["character_class"] else None,
        as_text(who["seat"], BOUGHT), as_text(who["item"], BOUGHT) if who["item"] else None,
        ("did not come" if is_reported else "cannot come") if who.get("is_absent") else None,
    )))


def channel_embed(run: dict, absent: frozenset[str] | set[str] = frozenset()) -> discord.Embed:
    """Who goes, by what they play. In lines and not in fields, as the message of a team: Discord takes 25 fields, and 40 people can go.
    `absent` are the ones who are not in the server: a mention would only say a number."""
    about, look = run["channel"], looks.RUN[run["status"]]
    lines = [] if run["status"] == "scheduled" else [f"{look.icon} {look.name}", ""]
    for one, counted in zip(about["roles"], role_counts(about["roles"])):
        lines += [f"**{counted}**", *(_booster(who, absent) for who in about["crew"] if who["role"] == one["role"])]
    if about["customers"]:
        is_reported = run["status"] in ("reported", "completed")
        lines += ["", f"**Customers {len(about['customers'])} of {run['seats']}**", *(_customer(who, is_reported) for who in about["customers"])]
    text = "\n".join(lines)
    embed = discord.Embed(title=run_title(run), url=run_page(run), color=look.color, description=text if len(text) <= LIST else f"{text[:LIST - 1]}…")
    embed.add_field(name="When", value=when(run), inline=False)
    if faction := run.get("leader_faction"):  # not in the list, where 40 people just fit
        embed.add_field(name="Faction of the Leader", value=faction.capitalize(), inline=False)
    embed.add_field(name="Who Gets What", value=looks.WHO_GETS_WHAT, inline=False)
    embed.set_footer(text="This channel is deleted a day after the run ends.")
    return embed


def channel_view(run: dict) -> discord.ui.View:
    from run_buttons import RunButton

    return _view(run, *(RunButton(what, run["number"]) for what in ("mine", "manage")))


def run_summary(run: dict) -> tuple[str, str]:
    """A run among the others, for /raids: its name and what it is."""
    seats = [sold["price"] for sold in run["sells"] if sold["kind"] == "seat"]
    left = f"{run['seats_left']} of {run['seats']} seats left" if run["seats_left"] else "Full"
    closed = looks.RUN_SALES["closed"] if run["sales"] == "closed" else ""
    what = " · ".join(filter(None, (closed, left, (run["armor"] or "").title(), only_faction(run), f"from **{min(seats):,}g**" if seats else "")))
    return f"{run_title(run)} · {run['region'].upper()}", f"{when(run)}\n{what}\n[See the run]({run_page(run)})"
