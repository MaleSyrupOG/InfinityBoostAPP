# Story 11.6: Discord-Optimized Link Previews

Status: done

## Story

As a system,
I want to provide Discord-optimized link previews for shared URLs,
so that when users share platform links in Discord, rich previews appear with relevant information.

## Context: What Already Exists

**Current state:**
- `frontend/index.html` has static OG tags (title: "Infinity Boost | Best WoW Boosting Services", generic image, generic description)
- The `<SEO>` React component renders per-page OG tags client-side — but Discord does NOT execute JavaScript
- Result: every shared link shows the same generic preview regardless of the actual page

**Problem:**
Discord's crawler fetches the raw HTML without JS execution. In an SPA, all OG tags come from `index.html` which is identical for every route. Per-page OG tags rendered by React are invisible to Discord.

**Solution: Backend OG metadata endpoint**
Add a `GET /og/{path}` endpoint on the backend that returns minimal HTML with correct OG meta tags + a redirect to the actual frontend page. Discord fetches the OG tags; browsers get redirected to the SPA.

Alternative considered: Cloudflare Workers to intercept Discord user-agent and inject meta tags — rejected because it adds infrastructure complexity and a Cloudflare paid plan dependency.

**How Discord link previews work:**
1. User pastes `https://infinityboost.me/service/uuid` in Discord
2. Discord fetches that URL, gets `index.html` with generic OG tags
3. Preview shows generic "Infinity Boost" — not the specific service

**With the fix:**
1. User pastes `https://api.infinityboost.me/og/service/uuid` (or we update shared links)
2. Discord fetches the backend endpoint, gets service-specific OG tags
3. Preview shows "Mythic+15 Key Boost | Infinity Boost" with service image

**Practical approach:**
Since we can't intercept the frontend URL (`infinityboost.me/service/...`) without infrastructure changes, the backend provides `/og/service/{id}`, `/og/bundle/{id}`, and `/og/booster/{id}` endpoints. Discord bot DM notifications and shared links from the platform can use these OG-prefixed URLs. The endpoint serves a minimal HTML page with OG tags and a `<meta http-equiv="refresh">` redirect to the real SPA page.

## Acceptance Criteria

1. **Given** a user shares a service OG URL in Discord **When** Discord fetches the OG metadata **Then** the preview displays: service name as title, service description as body, service image or platform logo, and site name "Infinity Boost"
2. **Given** a user shares an order/private URL **When** Discord fetches the metadata **Then** the preview shows generic platform branding (not order-specific details for privacy)
3. **Given** OG tags are served **When** they are rendered **Then** og:type, og:site_name, og:locale, og:url, og:title, og:description, og:image, and Twitter Card meta tags are all present
4. **Given** a shared URL has no specific OG image **When** the preview is generated **Then** the default platform branded image is used as fallback
5. **Given** a real browser visits an OG URL **When** the page loads **Then** it redirects to the actual SPA page within 0 seconds

## Tasks / Subtasks

- [ ] Task 1: Add OG preview endpoints to backend seo.py (AC: #1, #3, #4, #5)
  - [ ] 1.1 Add `GET /og/service/{service_id}` — fetch service by ID, return HTML with service-specific OG tags + redirect to `/service/{id}`
  - [ ] 1.2 Add `GET /og/bundle/{bundle_id}` — fetch bundle by ID, return HTML with bundle-specific OG tags + redirect to `/bundle/{id}`
  - [ ] 1.3 Add `GET /og/booster/{booster_id}` — fetch booster by ID, return HTML with booster-specific OG tags + redirect to `/boosters/{id}`
  - [ ] 1.4 Add `GET /og/{path:path}` catch-all — return generic platform OG tags + redirect to `/{path}` (handles homepage, services listing, etc.)
  - [ ] 1.5 Build helper function `_og_html(title, description, image, url, redirect_url)` that generates the minimal HTML document

- [ ] Task 2: Handle privacy for private routes (AC: #2)
  - [ ] 2.1 Private paths (/dashboard, /admin, /booster, /advertiser, /settings) return generic branding only — no user-specific content
  - [ ] 2.2 Order lookup paths return generic "Track your order on Infinity Boost" — no order details exposed

- [ ] Task 3: Redis caching for OG responses (AC: #1)
  - [ ] 3.1 Cache service/bundle/booster OG HTML for 10 minutes (key: `og:service:{id}`, `og:bundle:{id}`, `og:booster:{id}`)
  - [ ] 3.2 Graceful fallback on Redis failure

## Dev Notes

### OG HTML Template
```html
<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>{title}</title>
  <meta property="og:type" content="website" />
  <meta property="og:site_name" content="Infinity Boost" />
  <meta property="og:locale" content="en_US" />
  <meta property="og:url" content="{canonical_url}" />
  <meta property="og:title" content="{title}" />
  <meta property="og:description" content="{description}" />
  <meta property="og:image" content="{image_url}" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="{title}" />
  <meta name="twitter:description" content="{description}" />
  <meta name="twitter:image" content="{image_url}" />
  <meta http-equiv="refresh" content="0;url={redirect_url}" />
</head>
<body>
  <p>Redirecting to <a href="{redirect_url}">Infinity Boost</a>...</p>
</body>
</html>
```

### Key Constants
- `BASE_URL = "https://infinityboost.me"` (frontend)
- `API_URL = "https://api.infinityboost.me"` (backend, for image URLs)
- `DEFAULT_IMAGE = "https://infinityboost.me/WoW_The_War_Within_Clash_Alleria_Wallpaper_Logo_1080x1920.png"`

### Service Query
Only need `name`, `plain_description`, `description`, `image_url`, `category` — use `select()` with specific columns to keep it lightweight.

### Security
- Escape all user-provided content in HTML output (service names, descriptions) using `html.escape()`
- Never expose order details, user info, or private data in OG tags
- Validate UUID format for service/bundle/booster IDs

### Key Files
- `backend/app/routers/seo.py` — add OG endpoints alongside sitemap
- Bot DM notifications can optionally use OG URLs for richer previews

### Previous Story Intelligence (11.5)
- `seo.py` router already exists with sitemap endpoint
- Same `BASE_URL`, `redis_client` imports can be reused
- Service and Bundle model imports already present
- Need to add User model import for booster lookup

### Model Fields Needed
- Service: `id`, `name`, `plain_description`, `description`, `image_url`, `category`, `is_active`
- Bundle: `id`, `name`, `description`, `image_url`, `is_active`
- User (booster): `id`, `discord_username`, `booster_bio`, `booster_specialties`, `discord_avatar`

## Dev Agent Record

### Agent Model Used

### Debug Log References

### Completion Notes List

### File List
