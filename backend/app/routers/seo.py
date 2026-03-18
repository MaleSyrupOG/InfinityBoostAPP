"""SEO endpoints: dynamic sitemap.xml generation."""
from datetime import datetime, timezone
from xml.sax.saxutils import escape

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.service import Service
from app.models.marketing import Bundle
from app.redis import redis_client

router = APIRouter(tags=["seo"])

BASE_URL = "https://infinityboost.me"
SITEMAP_CACHE_KEY = "sitemap:xml"
SITEMAP_CACHE_TTL = 300  # 5 minutes

# Static pages with priority and changefreq
STATIC_PAGES = [
    ("/", "daily", "1.0"),
    ("/services", "daily", "0.95"),
    ("/bundles", "weekly", "0.85"),
    ("/join-team", "monthly", "0.8"),
    ("/become-advertiser", "monthly", "0.8"),
    ("/order-lookup", "monthly", "0.7"),
    ("/affiliate", "monthly", "0.65"),
    ("/terms", "yearly", "0.3"),
    ("/privacy", "yearly", "0.3"),
    ("/legal", "yearly", "0.3"),
]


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
    # Try Redis cache first
    try:
        cached = await redis_client.get(SITEMAP_CACHE_KEY)
        if cached:
            return Response(content=cached, media_type="application/xml")
    except Exception:
        pass  # Redis unavailable — generate fresh

    xml = await _generate_sitemap(db)

    # Cache in Redis
    try:
        await redis_client.set(SITEMAP_CACHE_KEY, xml, ex=SITEMAP_CACHE_TTL)
    except Exception:
        pass  # Redis unavailable — serve uncached

    return Response(content=xml, media_type="application/xml")
