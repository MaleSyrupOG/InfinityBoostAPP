# Story 11.5: Dynamic Sitemap.xml Generation

Status: review

## Story

As a system,
I want to generate a dynamic sitemap.xml from active services and bundles,
so that search engines can discover and crawl all public pages efficiently.

## Context: What Already Exists

**Static sitemap (`frontend/public/sitemap.xml`):**
- 10 hardcoded URLs: homepage, /services, /bundles, /order-lookup, /join-team, /become-advertiser, /affiliate, /terms, /privacy, /legal
- No individual service detail pages (`/service/{id}`)
- No individual bundle detail pages (`/bundle/{id}`)
- Stale `lastmod` dates (2026-01-10)
- Image metadata on some entries

**robots.txt (`frontend/public/robots.txt`):**
- Points to `https://infinityboost.me/sitemap.xml`
- Already blocks private routes

**Backend service endpoints (no auth required):**
- `GET /services` — returns all active services (filterable)
- `GET /marketing/bundles?region=eu` — returns active bundles
- No existing sitemap endpoint

**Architecture:**
- Frontend is a static SPA served by `serve` (port 3000) — cannot generate dynamic responses
- Backend is FastAPI (port 8000) — can generate dynamic XML
- Cloudflare Tunnel proxies `infinityboost.me` to frontend container
- Backend at `api.infinityboost.me`

## Acceptance Criteria

1. **Given** the platform has active service listings **When** `/sitemap.xml` is requested on the backend **Then** it returns a valid XML sitemap containing URLs for: homepage, services page, all active service detail pages, all active bundle pages, and static pages (terms, privacy, legal, join-team, become-advertiser, affiliate, order-lookup)
2. **Given** a service is created or disabled **When** the sitemap is next requested **Then** it reflects the current set of active services (disabled services excluded)
3. **Given** a search engine crawler requests the sitemap **When** the response is served **Then** proper XML formatting with lastmod, changefreq, and priority attributes, Content-Type `application/xml`
4. **Given** the sitemap is generated **When** the URL count is evaluated **Then** it stays within the 50,000 URL protocol limit

## Tasks / Subtasks

- [x] Task 1: Create backend sitemap endpoint (AC: #1, #2, #3, #4)
  - [x] 1.1 Add `GET /sitemap.xml` endpoint in new `backend/app/routers/seo.py` — queries active services and bundles, generates XML response
  - [x] 1.2 Include static pages with appropriate priority/changefreq: homepage (1.0/daily), /services (0.95/daily), /bundles (0.85/weekly), /join-team (0.8/monthly), /become-advertiser (0.8/monthly), /affiliate (0.65/monthly), /order-lookup (0.7/monthly), /terms (0.3/yearly), /privacy (0.3/yearly), /legal (0.3/yearly)
  - [x] 1.3 Include all active services as `/service/{id}` with priority 0.8, changefreq weekly
  - [x] 1.4 Include all active bundles as `/bundle/{id}` with priority 0.75, changefreq weekly (filtered: active AND not expired)
  - [x] 1.5 Set `lastmod` to service/bundle `created_at` for dynamic entries (no `updated_at` on these models), current date for static pages
  - [x] 1.6 Return Content-Type `application/xml` with proper XML declaration and urlset namespace
  - [x] 1.7 Add Redis cache (5 min TTL) to avoid querying DB on every crawler hit — graceful fallback if Redis unavailable

- [x] Task 2: Update robots.txt (AC: #1)
  - [x] 2.1 Update `Sitemap:` directive to `https://api.infinityboost.me/sitemap.xml`

- [x] Task 3: Keep static sitemap as fallback (AC: #1)
  - [x] 3.1 Keep `frontend/public/sitemap.xml` as fallback (serves basic pages if backend is down)
  - [x] 3.2 robots.txt now points to dynamic backend version as primary

## Dev Notes

### Backend Endpoint Design
New router `backend/app/routers/seo.py` with no prefix — endpoint at `/sitemap.xml` on the backend.
Registered in `main.py` via `app.include_router(seo_router)`.

### XML Generation
- Uses `xml.sax.saxutils.escape()` for safe XML output (prevents XML injection from service/bundle names)
- Lightweight queries: `SELECT id, created_at FROM services WHERE is_active = true`
- Bundle filter: `is_active = true AND (ends_at IS NULL OR ends_at > now())`

### Redis Caching
- Key: `sitemap:xml`, TTL: 300s (5 min)
- Graceful: Redis errors caught and ignored — fresh XML generated on miss

### Key Files
- `backend/app/routers/seo.py` — NEW: sitemap endpoint
- `backend/app/main.py` — register seo_router
- `frontend/public/robots.txt` — updated Sitemap directive

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6 (1M context)

### Debug Log References

### Completion Notes List
- Created `backend/app/routers/seo.py` with `GET /sitemap.xml` endpoint
- Generates valid XML sitemap with 10 static pages + all active services + all active non-expired bundles
- Each URL has loc, lastmod, changefreq, priority attributes
- Redis cache with 5-min TTL, graceful fallback on Redis failure
- XML escaping via `xml.sax.saxutils.escape()` prevents injection
- Updated `robots.txt` Sitemap directive to `https://api.infinityboost.me/sitemap.xml`
- Kept static `frontend/public/sitemap.xml` as crawler fallback
- Service model has no `updated_at` — uses `created_at` for lastmod
- Frontend build passes, backend syntax verified

### File List
- backend/app/routers/seo.py (new)
- backend/app/main.py (modified — added seo_router import and include)
- frontend/public/robots.txt (modified — updated Sitemap directive)
