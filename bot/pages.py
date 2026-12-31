"""The pages of the web that the messages of the bot link to, each one with the name that it has there (frontend/src/utils/panels.ts):
tests/test_pages.py compares them."""
import re

import discord

from config import Config

ORDER_PAGE, RUN_PAGE = "The page of the order", "The page of the run"
PAGES = {
    "/lookup": ORDER_PAGE, "/dashboard": "My Orders", "/disputes": "My Disputes", "/services": "Services", "/raids": "Raid Runs", "/join-team": "Join Team",
    "/affiliate": "Affiliate",
    "/booster/queue": "Available Orders", "/booster/orders": "My Orders", "/booster/raids": "Raid Runs", "/booster/earnings": "Earnings",
    "/advertiser/orders": "My Orders", "/advertiser/create": "Book Order", "/advertiser/earnings": "Payouts", "/advertiser/tier/history": "Tier Progress",
    "/admin/orders": "All Orders", "/admin/orders/disputes": "Disputes", "/admin/raids": "Raid Runs", "/admin/payments/booster": "Booster Payouts",
    "/admin/payments/advertiser": "Advertiser Payouts", "/admin/payments/transactions": "Transactions", "/admin/payments/receivers": "Gold Receivers",
    "/admin/people/users": "Users", "/admin/people/applications": "Applications",
}


def page_name(url: str) -> str:
    path = re.split(r"[?#]", url)[0]
    if path in PAGES:
        return PAGES[path]
    if re.fullmatch(r"/admin/orders/[^/]+", path):
        return ORDER_PAGE
    return RUN_PAGE if re.fullmatch(r"(/admin|/booster)?/raids/[^/]+", path) else "Infinity Boost"


def link(url: str) -> str:
    """A page, for a message: its name opens it."""
    return f"[{page_name(url)}]({Config.FRONTEND_URL}{url})"


def add_page(embed: discord.Embed, url: str, says: str = "{}") -> None:
    """Where to go on the web for what a message says, in one field with one name. `says`: what is done there, with {} for the link."""
    embed.add_field(name="On the Website", value=says.format(link(url)), inline=False)
