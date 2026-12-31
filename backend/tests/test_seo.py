"""What the search engines and the links that are shared read: only pages that exist, and the expansion that is sold."""

from __future__ import annotations

import re

import pytest

from app.models.marketing import Bundle, BundleItem
from app.models.service import Service
from app.redis import redis_client
from app.routers.seo import SITEMAP_CACHE_KEY

SITE = "https://infinityboost.me"


async def test_the_sitemap_has_only_pages_that_exist(client):
    await redis_client.delete(SITEMAP_CACHE_KEY)
    pages = re.findall(rf"<loc>{SITE}(/[^<]*)</loc>", (await client.get("/sitemap.xml")).text)

    # The ones of a service or of a bundle come after them, from the catalogue. The ones that ask to sign in are not here
    assert [page for page in pages if not re.match(r"/(service|bundle)/", page)] == [
        "/", "/services", "/raids", "/join-team", "/become-advertiser", "/affiliate", "/terms", "/privacy", "/legal",
    ]


@pytest.mark.parametrize("path", ["", "services", "affiliate", "lookup", "dashboard", "service/11111111-2222-4333-8444-999999999999"])
async def test_a_link_that_is_shared_is_for_midnight(client, path):
    shown = (await client.get(f"/og/{path}")).text

    assert f'<meta property="og:image" content="{SITE}/og-image.png" />' in shown
    assert not re.search(r"war.within", shown, re.IGNORECASE)
    if path != "lookup":
        assert re.search(r'property="og:description" content="[^"]*for Midnight', shown)


async def test_the_link_of_an_order_leads_to_its_page_and_says_nothing_of_it(client):
    shown = (await client.get("/og/lookup")).text

    assert "Track Your Order" in shown and f'content="0;url={SITE}/lookup"' in shown


async def test_a_bundle_is_there_while_its_page_opens(client, db_session, test_service):
    """One with a service that is not sold any more answers that it does not exist."""
    bundle = Bundle(name="Shared Pack", description="Three keys", discount_type="flat", discount_value=1, price_eu=1000)
    bundle.items = [BundleItem(service_id=test_service.id)]
    db_session.add(bundle)
    await db_session.commit()

    async def read() -> tuple[int, bool, bool]:
        await redis_client.delete(SITEMAP_CACHE_KEY, f"og:bundle:{bundle.id}")
        page = await client.get(f"/marketing/bundles/{bundle.id}")
        pages, link = (await client.get("/sitemap.xml")).text, (await client.get(f"/og/bundle/{bundle.id}")).text
        return page.status_code, f"{SITE}/bundle/{bundle.id}<" in pages, "Shared Pack" in link

    assert await read() == (200, True, True)

    (await db_session.get(Service, test_service.id)).is_active = False
    await db_session.commit()
    assert await read() == (404, False, False)
    await redis_client.delete(SITEMAP_CACHE_KEY, f"og:bundle:{bundle.id}")
