"""SEO endpoints: dynamic sitemap.xml and OG link preview generation."""
from datetime import datetime, timezone
from html import escape as html_escape
from uuid import UUID
from xml.sax.saxutils import escape

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.service import Service
from app.models.marketing import Bundle
from app.models.user import User
from app.redis import redis_client

router = APIRouter(tags=["seo"])

BASE_URL = "https://infinityboost.me"
DEFAULT_IMAGE = f"{BASE_URL}/WoW_The_War_Within_Clash_Alleria_Wallpaper_Logo_1080x1920.png"
DEFAULT_TITLE = "Infinity Boost | Best WoW Boosting Services for In-Game Gold"
DEFAULT_DESCRIPTION = (
    "Best World of Warcraft boosting services paid with in-game gold. "
    "Mythic+ dungeons, raid carries, PvP boost, leveling. Pay with gold, 100% safe!"
)

SITEMAP_CACHE_KEY = "sitemap:xml"
SITEMAP_CACHE_TTL = 300  # 5 minutes
OG_CACHE_TTL = 600  # 10 minutes

# Private path prefixes — return generic branding only
_PRIVATE_PREFIXES = (
    "dashboard", "admin", "booster", "advertiser", "settings", "auth",
)

# Static pages with priority and changefreq
STATIC_PAGES = [
    ("/", "daily", "1.0"),
    ("/services", "daily", "0.95"),
    ("/raids", "daily", "0.9"),
    ("/bundles", "weekly", "0.85"),
    ("/join-team", "monthly", "0.8"),
    ("/become-advertiser", "monthly", "0.8"),
    ("/order-lookup", "monthly", "0.7"),
    ("/affiliate", "monthly", "0.65"),
    ("/terms", "yearly", "0.3"),
    ("/privacy", "yearly", "0.3"),
    ("/legal", "yearly", "0.3"),
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _format_date(dt: datetime) -> str:
    """Format datetime as YYYY-MM-DD for sitemap lastmod."""
    return dt.strftime("%Y-%m-%d")


def _build_url_entry(loc: str, lastmod: str, changefreq: str, priority: str) -> str:
    return (
        "  <url>\n"
        f"    <loc>{escape(loc)}</loc>\n"
        f"    <lastmod>{lastmod}</lastmod>\n"
        f"    <changefreq>{changefreq}</changefreq>\n"
        f"    <priority>{priority}</priority>\n"
        "  </url>"
    )


def _resolve_image(image_url: str | None) -> str:
    """Resolve a relative upload path to an absolute URL for OG image."""
    if not image_url:
        return DEFAULT_IMAGE
    if image_url.startswith("http"):
        return image_url
    # Relative path like /uploads/services/xxx.webp — prepend backend public URL
    return f"https://api.infinityboost.me{image_url}"


def _og_html(
    title: str,
    description: str,
    image: str,
    canonical_url: str,
    redirect_url: str,
) -> str:
    """Build a minimal HTML document with OG meta tags and instant redirect."""
    t = html_escape(title)
    d = html_escape(description or "")
    img = html_escape(image)
    canon = html_escape(canonical_url)
    redir = html_escape(redirect_url)
    return (
        "<!DOCTYPE html>\n<html>\n<head>\n"
        '  <meta charset="utf-8">\n'
        f"  <title>{t}</title>\n"
        f'  <meta property="og:type" content="website" />\n'
        f'  <meta property="og:site_name" content="Infinity Boost" />\n'
        f'  <meta property="og:locale" content="en_US" />\n'
        f'  <meta property="og:url" content="{canon}" />\n'
        f'  <meta property="og:title" content="{t}" />\n'
        f'  <meta property="og:description" content="{d}" />\n'
        f'  <meta property="og:image" content="{img}" />\n'
        f'  <meta name="twitter:card" content="summary_large_image" />\n'
        f'  <meta name="twitter:title" content="{t}" />\n'
        f'  <meta name="twitter:description" content="{d}" />\n'
        f'  <meta name="twitter:image" content="{img}" />\n'
        f'  <meta http-equiv="refresh" content="0;url={redir}" />\n'
        "</head>\n<body>\n"
        f'  <p>Redirecting to <a href="{redir}">Infinity Boost</a>...</p>\n'
        "</body>\n</html>\n"
    )


async def _cached_og(cache_key: str, builder) -> Response:
    """Return cached OG HTML or generate and cache it."""
    try:
        cached = await redis_client.get(cache_key)
        if cached:
            return Response(content=cached, media_type="text/html")
    except Exception:
        pass

    html = await builder()

    try:
        await redis_client.set(cache_key, html, ex=OG_CACHE_TTL)
    except Exception:
        pass

    return Response(content=html, media_type="text/html")


def _generic_og(path: str = "") -> str:
    """Return generic platform OG HTML with redirect."""
    redirect_url = f"{BASE_URL}/{path}" if path else BASE_URL
    return _og_html(DEFAULT_TITLE, DEFAULT_DESCRIPTION, DEFAULT_IMAGE, redirect_url, redirect_url)


# ---------------------------------------------------------------------------
# Sitemap endpoint
# ---------------------------------------------------------------------------

async def _generate_sitemap(db: AsyncSession) -> str:
    """Generate sitemap XML from active services and bundles."""
    today = _format_date(datetime.now(timezone.utc))

    entries: list[str] = []

    # Static pages
    for path, changefreq, priority in STATIC_PAGES:
        entries.append(_build_url_entry(f"{BASE_URL}{path}", today, changefreq, priority))

    # Active services
    result = await db.execute(
        select(Service.id, Service.created_at).where(Service.is_active.is_(True))
    )
    for service_id, created_at in result.all():
        lastmod = _format_date(created_at) if created_at else today
        entries.append(
            _build_url_entry(f"{BASE_URL}/service/{service_id}", lastmod, "weekly", "0.8")
        )

    # Active bundles (started and not expired)
    now_naive = datetime.now(timezone.utc).replace(tzinfo=None)
    result = await db.execute(
        select(Bundle.id, Bundle.created_at).where(
            Bundle.is_active.is_(True),
            (Bundle.starts_at.is_(None)) | (Bundle.starts_at <= now_naive),
            (Bundle.ends_at.is_(None)) | (Bundle.ends_at > now_naive),
        )
    )
    for bundle_id, created_at in result.all():
        lastmod = _format_date(created_at) if created_at else today
        entries.append(
            _build_url_entry(f"{BASE_URL}/bundle/{bundle_id}", lastmod, "weekly", "0.75")
        )

    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(entries) + "\n"
        "</urlset>\n"
    )
    return xml


@router.get("/sitemap.xml")
async def sitemap_xml(db: AsyncSession = Depends(get_db)):
    """Generate dynamic sitemap.xml with all active public pages."""
    try:
        cached = await redis_client.get(SITEMAP_CACHE_KEY)
        if cached:
            return Response(content=cached, media_type="application/xml")
    except Exception:
        pass

    xml = await _generate_sitemap(db)

    try:
        await redis_client.set(SITEMAP_CACHE_KEY, xml, ex=SITEMAP_CACHE_TTL)
    except Exception:
        pass

    return Response(content=xml, media_type="application/xml")


# ---------------------------------------------------------------------------
# OG link preview endpoints
# ---------------------------------------------------------------------------

@router.get("/og/service/{service_id}")
async def og_service(service_id: UUID, db: AsyncSession = Depends(get_db)):
    """OG preview for a specific service — Discord link previews."""
    cache_key = f"og:service:{service_id}"

    async def _build():
        result = await db.execute(
            select(
                Service.name, Service.plain_description, Service.description,
                Service.image_url, Service.category, Service.is_active,
            ).where(Service.id == service_id)
        )
        row = result.first()
        if not row or not row.is_active:
            return _generic_og(f"service/{service_id}")

        title = f"{row.name} | Infinity Boost"
        desc = row.plain_description or (row.description[:300] if row.description else DEFAULT_DESCRIPTION)
        image = _resolve_image(row.image_url)
        canonical = f"{BASE_URL}/service/{service_id}"
        return _og_html(title, desc, image, canonical, canonical)

    return await _cached_og(cache_key, _build)


@router.get("/og/bundle/{bundle_id}")
async def og_bundle(bundle_id: UUID, db: AsyncSession = Depends(get_db)):
    """OG preview for a specific bundle — Discord link previews."""
    cache_key = f"og:bundle:{bundle_id}"

    async def _build():
        result = await db.execute(
            select(
                Bundle.name, Bundle.description, Bundle.image_url, Bundle.is_active,
            ).where(Bundle.id == bundle_id)
        )
        row = result.first()
        if not row or not row.is_active:
            return _generic_og(f"bundle/{bundle_id}")

        title = f"{row.name} | Bundle Deal | Infinity Boost"
        desc = row.description or f"Save gold with the {row.name} bundle deal from Infinity Boost."
        image = _resolve_image(row.image_url)
        canonical = f"{BASE_URL}/bundle/{bundle_id}"
        return _og_html(title, desc, image, canonical, canonical)

    return await _cached_og(cache_key, _build)


@router.get("/og/booster/{booster_id}")
async def og_booster(booster_id: UUID, db: AsyncSession = Depends(get_db)):
    """OG preview for a booster profile — Discord link previews."""
    cache_key = f"og:booster:{booster_id}"

    async def _build():
        result = await db.execute(
            select(
                User.discord_username, User.booster_bio, User.roles,
            ).where(User.id == booster_id)
        )
        row = result.first()
        if not row or not row.discord_username:
            return _generic_og(f"boosters/{booster_id}")

        # Only serve booster-specific OG for users who are actually boosters
        roles = row.roles or []
        if "booster" not in roles:
            return _generic_og(f"boosters/{booster_id}")

        name = row.discord_username
        title = f"{name} — Booster Profile | Infinity Boost"
        desc = row.booster_bio or f"View {name}'s booster profile, ratings, and reviews on Infinity Boost."
        canonical = f"{BASE_URL}/boosters/{booster_id}"
        return _og_html(title, desc, DEFAULT_IMAGE, canonical, canonical)

    return await _cached_og(cache_key, _build)


@router.get("/og/{path:path}")
async def og_catchall(path: str):
    """Generic OG preview for any other page — Discord link previews."""
    # Private paths get generic branding only
    stripped = path.strip("/")
    if any(stripped.startswith(p) for p in _PRIVATE_PREFIXES):
        return Response(content=_generic_og(), media_type="text/html")

    # Order lookup — generic, no order details
    if stripped == "order-lookup" or stripped.startswith("order-lookup/"):
        html = _og_html(
            "Track Your Order | Infinity Boost",
            "Track your WoW boost order status in real-time on Infinity Boost.",
            DEFAULT_IMAGE,
            f"{BASE_URL}/{stripped}",
            f"{BASE_URL}/{stripped}",
        )
        return Response(content=html, media_type="text/html")

    # All other public pages — generic with correct redirect
    return Response(content=_generic_og(stripped), media_type="text/html")
