"""The pages that Discord links to have the name that they have on the web, read here from its own files.

Covers:
- Each page of the table is the one of the menus (panels.ts), with the address of routes.ts
- Every address that a notice can bring has a name, also the ones of one order or of one run
"""
import re
from pathlib import Path

import discord
import pytest

from pages import ORDER_PAGE, PAGES, RUN_PAGE, add_page, link, page_name
from tests.fakes import embed_fields

WEB = Path(__file__).resolve().parents[2] / "frontend" / "src"  # in the container, the files that checks.yaml puts there
ROUTES = dict(re.findall(r"^  (\w+): '(/[^']*)',", (WEB / "constants" / "routes.ts").read_text(encoding="utf-8"), re.M))
PANELS = {
    ROUTES[route]: name for name, route in re.findall(r"label: '([^']+)', to: ROUTES\.(\w+)", (WEB / "utils" / "panels.ts").read_text(encoding="utf-8"))
}


def test_a_page_has_the_name_of_the_menus():
    of_the_panels = {path: name for path, name in PAGES.items() if path in PANELS}

    assert of_the_panels == {path: PANELS[path] for path in of_the_panels} and len(of_the_panels) >= 14
    # The ones of the customers have no menu of a panel
    assert set(PAGES) - set(of_the_panels) <= set(ROUTES.values()) and PAGES["/lookup"] == ORDER_PAGE


@pytest.mark.parametrize("url, name", [
    ("/lookup?order=WOW-0001", ORDER_PAGE), ("/admin/orders/0f0f-1", ORDER_PAGE), ("/admin/orders", "All Orders"), ("/admin/orders/disputes?dispute=d-1", "Disputes"),
    ("/disputes?dispute=d-1", "My Disputes"), ("/dashboard?section=milestones", "My Orders"), ("/booster/raids/12", RUN_PAGE), ("/admin/raids/12", RUN_PAGE),
    ("/raids/12", RUN_PAGE), ("/raids", "Raid Runs"), ("/admin/payments/advertiser#gold-with-advertisers", "Advertiser Payouts"),
    ("/admin/payments/transactions?refund=WOW-0001", "Transactions"), ("/advertiser/tier/history", "Tier Progress"), ("/affiliate", "Affiliate"),
    ("/a/page/of/tomorrow", "Infinity Boost"),
])
def test_every_address_has_a_name(url, name):
    assert page_name(url) == name and link(url) == f"[{name}](https://app.test{url})"


def test_it_is_said_in_one_field():
    embed = discord.Embed()

    add_page(embed, "/booster/orders", "Accept or decline in {}")

    assert embed_fields(embed) == {"On the Website": "Accept or decline in [My Orders](https://app.test/booster/orders)"}
