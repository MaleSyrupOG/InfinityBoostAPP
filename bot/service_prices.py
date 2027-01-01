"""How Discord writes the price of a service. The API works it out (GET /bot/services): price_eu is what an order
costs now and full_price_eu what it costs without the sale. A full price of 0 means that it is not sold there.
customer_price_eu is what is left for the customer who asks after the discount of their loyalty tier: only they can
read it, so it is for the menus and never for a message or an export for everybody."""
import re
from datetime import datetime, timezone

import discord

from config import Config
from validation import as_text
from wording import percent, said_in_utc

REGIONS = ("eu", "us", "kr", "tw")  # the ones of the web
NOT_SOLD = "Not sold in any region"
WHOLE_TEAM = "Team prices are for the whole team"
TIER_DISCOUNT = "If your loyalty tier has a discount, it comes off when you order"


def _from(service: dict) -> str:
    """Before the prices of a raid: they are the ones of its cheapest seat."""
    return "From " if service["is_raid"] else ""


def _sale_ends(service: dict) -> datetime:
    return datetime.fromisoformat(service["sale"]["ends_at"]).replace(tzinfo=timezone.utc)


def _sale_name(service: dict) -> str:
    """Cut: a page of the catalogue repeats it in each of its 25 services, and a message takes 6,000 characters."""
    name = service["sale"]["name"]
    return as_text(name if len(name) <= 40 else f"{name[:39].rstrip()}…")


def sold_in(service: dict) -> list[str]:
    return [region for region in REGIONS if service[f"full_price_{region}"] > 0]


def with_team(name: str, sold: dict, limit: int = 256) -> str:
    """The name of a service or a bundle, saying how many boosters do it. A long name is cut, never the team."""
    team = f" · Team of {sold['required_boosters']}" if sold["required_boosters"] > 1 else ""
    return name[:limit - len(team)] + team


def add_team(embed: discord.Embed, order: dict | None) -> None:
    """Say, next to the total of an order, that a team does it. One booster needs no explanation."""
    if order and order.get("required_boosters", 1) > 1:
        embed.add_field(
            name="Team", value=f"{order['required_boosters']} boosters · the total is for the whole team", inline=False,
        )


def balance_used(order: dict | None) -> int:
    """The gold of the customer that an order took from their balances."""
    return sum((order or {}).get(name) or 0 for name in ("affiliate_balance_used", "loyalty_balance_used"))


def _discount_name(display: str, discount: int, price: int) -> str:
    """How the API calls it, with the capitals of Discord. An admin can write another price later, and the discount stays as it was: then it is
    without its percentage, which is not the one of this price (as sumOf of price.ts)."""
    rate = re.search(r" \((\d+)%\)$", display)
    if rate and price * int(rate[1]) // 100 != discount:
        display = display[:rate.start()]
    return re.sub(r" discount( \(\d+%\))?$", r" Discount\1", as_text(display))


def add_total(embed: discord.Embed, order: dict, name: str = "Total") -> None:
    """What an order costs and, if the customer has a discount or uses their balance, where it comes from. What comes off it and the last line have
    the names of the web: before they order that one is what they pay (components/PriceSum.tsx), and then it is the total of their order
    (OrderLookup.tsx). Price is only here: it is the service, or the seat and its item, with their sale, which the web says in lines apart before they
    order, and then by its name (sumOf of price.ts)."""
    discount, balance = order.get("loyalty_discount_gold") or 0, balance_used(order)
    price = order["total_gold"] + discount + balance
    if discount or balance:
        embed.add_field(name="Price", value=f"{price:,}g", inline=True)
    if discount:
        embed.add_field(name=_discount_name(order["loyalty_discount_display"], discount, price), value=f"-{discount:,}g", inline=True)
    for called, used in (("Affiliate Balance", "affiliate_balance_used"), ("Milestone Balance", "loyalty_balance_used")):
        if order.get(used):
            embed.add_field(name=called, value=f"-{order[used]:,}g", inline=True)
    embed.add_field(name=name, value=f"{order['total_gold']:,}g", inline=True)


def loyalty_notice(services: list[dict]) -> str | None:
    """For the message of a menu: its prices are not the ones of the catalogue."""
    loyalty = next((service["loyalty"] for service in services if service["loyalty"]), None)
    if not loyalty:
        return None
    return f"Your {as_text(loyalty['tier'])} tier discount ({percent(loyalty['percentage'])}) is already in these prices."


def menu_price(service: dict, after: int = 0) -> str:
    """What this customer pays, for the options of a menu, where Discord neither crosses out a price nor shows a
    local time. `after`: how many characters go after it."""
    regions = sold_in(service)
    if not regions:
        return NOT_SOLD
    text = _from(service) + " / ".join(f"{service[f'customer_price_{region}']:,}g {region.upper()}" for region in regions)
    if service["sale"]:
        before = " / ".join(f"{service[f'full_price_{region}']:,}g" for region in regions)
        # An option of a menu takes 100 characters. With more regions the year goes first, and then the old prices
        ends = _sale_ends(service)
        whole, short = f"until {said_in_utc(ends)}", f"until {said_in_utc(ends, with_year=False)}"
        if len(said := f"{text}, was {before} {whole}") + after <= 100:
            return said
        return next((said for said in (f"{text}, was {before} {short}", f"{text}, sale {short}") if len(said) <= 100), text)
    return text


def embed_price(service: dict) -> str:
    before = {region: f"~~{service[f'full_price_{region}']:,}g~~ " if service["sale"] else "" for region in REGIONS}
    prices = " / ".join(
        f"{before[region]}**{service[f'price_{region}']:,}g** {region.upper()}" for region in sold_in(service)
    )
    text = _from(service) + prices if prices else NOT_SOLD
    if service["sale"]:
        text += f"\n🔥 {_sale_name(service)}, until {discord.utils.format_dt(_sale_ends(service), 'f')}"
    return text


def sale_ends_notice(services: list[dict]) -> str | None:
    """For who exports prices: what they paste in the game stays as it is when a sale ends."""
    ends = sorted({(_sale_ends(service), _sale_name(service)) for service in services if service["sale"]})
    if not ends:
        return None
    lines = [
        f"**{name}** ends {discord.utils.format_dt(end, 'f')} ({discord.utils.format_dt(end, 'R')})"
        for end, name in ends[:5]  # the first to end: a field takes 1024 characters
    ]
    if len(ends) > 5:
        lines.append(f"And {len(ends) - 5} more that end later.")
    return "\n".join([*lines, "The macros keep the price of the sale, so export them again after that."])


def nothing_sold() -> str:
    """There is nothing to choose, and somebody can still ask for what they need."""
    how = f"with **Custom Order** in <#{Config.CREATE_ORDER_CHANNEL_ID}>" if Config.CREATE_ORDER_CHANNEL_ID else "with `/ticket`"
    return f"Nothing is sold here now. Ask for what you need {how}."


def raid_notice(service: dict) -> str | None:
    """A raid is not ordered like the other services, here or on the web."""
    if not service["is_raid"]:
        return None
    return (
        f"**{as_text(service['name'])}** is sold in its runs, by the seat. See their dates and what is left with `/raids`, or on "
        f"their page: {Config.FRONTEND_URL}/raids?raid={service['id']}"
    )


def options_notice(service: dict) -> str | None:
    """The forms of Discord cannot ask for the options that have to be chosen, and the API refuses an order without them."""
    if not service["required_options"]:
        return None
    return (
        f"**{as_text(service['name'])}** has options to choose ({as_text(', '.join(service['required_options']))}). "
        f"Please order it on its page: {Config.FRONTEND_URL}/service/{service['id']}"
    )
