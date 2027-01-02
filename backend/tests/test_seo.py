"""What the search engines and the links that are shared read: only pages that exist, the expansion that is sold, and the addresses of this
installation, which are in its settings."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.config import get_settings
from app.models.marketing import Bundle, BundleItem
from app.models.service import Service
from app.redis import redis_client
from app.routers import seo
from app.routers.seo import SITEMAP_CACHE_KEY
from app.services import email_service, push_service

SITE = get_settings().frontend_url.rstrip("/")


async def test_the_sitemap_has_only_pages_that_exist(client):
    await redis_client.delete(SITEMAP_CACHE_KEY)
    pages = re.findall(rf"<loc>{SITE}(/[^<]*)</loc>", (await client.get("/sitemap.xml")).text)

    # The ones of a service or of a bundle come after them, from the catalogue. The ones that ask to sign in are not here
    assert [page for page in pages if not re.match(r"/(service|bundle)/", page)] == [
        "/", "/services", "/raids", "/join-team", "/affiliate", "/terms", "/privacy", "/legal",
    ]


@pytest.mark.parametrize("path", ["", "services", "affiliate", "lookup", "dashboard", "service/11111111-2222-4333-8444-999999999999"])
async def test_a_link_that_is_shared_is_for_midnight(client, path):
    shown = (await client.get(f"/og/{path}")).text

    assert f'<meta property="og:image" content="{SITE}/og-image.png" />' in shown
    assert not re.search(r"war.within", shown, re.IGNORECASE)
    if path != "lookup":
        assert re.search(r'property="og:description" content="[^"]*for Midnight', shown)


@pytest.mark.parametrize("path", ["", "services", "raids", "join-team", "lookup", "dashboard"])
async def test_a_link_that_is_shared_sells_no_gold_and_promises_nothing(client, path):
    """Gold is only how an order is paid. What an admin writes of a service, of a bundle or of a booster is theirs."""
    shown = (await client.get(f"/og/{path}")).text

    assert not re.search(r"wow gold|gold (boost|raid)|for (in-game )?gold|\b(best|fast|safe|legit|reliable|premium|guaranteed?)\b|100%|!\"", shown, re.IGNORECASE)
    if path != "lookup":
        assert "paid with in-game gold" in shown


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


@pytest.fixture
def installed(monkeypatch):
    """A copy of the app in these addresses, as its .env says them."""
    def at(web: str, api: str) -> None:
        monkeypatch.setattr(get_settings(), "frontend_url", web)
        monkeypatch.setattr(get_settings(), "vite_api_url", api)
    return at


@pytest.mark.parametrize("web, api, pictures", [
    ("https://larkspire.example", "https://api.larkspire.example", "https://api.larkspire.example"),
    ("https://larkspire.example/", "https://api.larkspire.example/", "https://api.larkspire.example"),
    ("http://127.0.0.1:13000", "/api", "http://127.0.0.1:13000/api"),
], ids=["as in the README", "with a slash at the end", "the API behind the website"])
async def test_every_address_is_of_the_installation(web, api, pictures, installed, client, db_session, test_service):
    installed(web, api)
    site, ours = web.rstrip("/"), f"/service/{test_service.id}"
    (await db_session.get(Service, test_service.id)).image_url = "/uploads/services/one.webp"  # as it is saved: the API serves it
    await db_session.commit()
    kept = (SITEMAP_CACHE_KEY, f"og:service:{test_service.id}")
    await redis_client.delete(*kept)

    pages = re.findall(r"<loc>([^<]*)</loc>", (await client.get("/sitemap.xml")).text)
    shown, other = [(await client.get(f"/og{path}")).text for path in (ours, "/services")]

    assert f"{site}/" in pages and f"{site}{ours}" in pages and all(page.startswith(f"{site}/") for page in pages)
    assert f'<meta property="og:image" content="{pictures}/uploads/services/one.webp" />' in shown
    assert f'<meta property="og:url" content="{site}{ours}" />' in shown and f'content="0;url={site}{ours}"' in shown
    assert f'<meta property="og:image" content="{site}/og-image.png" />' in other and f'content="0;url={site}/services"' in other
    await redis_client.delete(*kept)


def test_no_address_of_the_website_is_written_in_the_code():
    """The mails and the push notices read the same settings as the rest."""
    for module in (seo, email_service, push_service):
        assert "https://infinityboost" not in Path(module.__file__).read_text(encoding="utf-8"), module.__name__
    assert email_service.FRONTEND_URL == SITE
    assert f'href="{SITE}"' in email_service.get_base_template("Hello", "Text")
    assert (push_service.VAPID_PUBLIC_KEY, push_service.VAPID_CLAIMS_EMAIL) == (get_settings().vapid_public_key, get_settings().vapid_claims_email)
