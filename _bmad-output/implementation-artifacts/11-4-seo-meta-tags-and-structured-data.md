# Story 11.4: SEO Meta Tags and Structured Data

Status: review

## Story

As a system,
I want to provide SEO-optimized meta tags, structured data, and Open Graph tags for all public pages,
so that search engines can properly index the platform and pages appear rich in search results.

## Context: What Already Exists

**SEO Component (`frontend/src/components/SEO.tsx`):**
- Accepts: title, description, keywords, canonical, ogImage, noIndex
- Renders: `<title>`, `<meta>` (description, keywords, robots, OG, Twitter Card), `<link rel="canonical">`, JSON-LD (WebSite schema only)
- Uses React 19 native `<title>` and `<meta>` (no react-helmet)

**Pages already using `<SEO>` with content-specific props:**
- Home.tsx — title/description about WoW boosting
- Services.tsx — import present, usage present
- ServiceDetail.tsx — dynamic title from `service.name`, dynamic description from `service.plain_description`
- BundleDetail.tsx — import present, usage present
- Bundles.tsx — static SEO for bundle deals
- BoosterProfile.tsx — dynamic title from `booster.discord_username`
- JoinTeam.tsx — static join team content
- BecomeAdvertiser.tsx — import present
- Affiliate.tsx — import present

**Pages using `<SEO>` with `noIndex`:** AdminDashboard, all /booster/*, /advertiser/*, customer tier history — correct.

**Static assets already present:**
- `frontend/public/robots.txt` — allows public pages, blocks /admin, /booster, /advertiser, /auth, /api
- `frontend/public/sitemap.xml` — static with 8 URLs, priorities, image metadata
- `frontend/index.html` — comprehensive static OG/Twitter/JSON-LD (Organization, WebSite, Service schemas)

**Gaps to fill:**
1. SEO component does NOT generate per-page JSON-LD (only static WebSite schema) — need Product/Service schemas per service/bundle
2. Pages missing `<SEO>` entirely: TermsOfService, PrivacyPolicy, LegalNotice, OrderLookup, DisputesPage, Dashboard, Settings
3. BoosterProfile needs AggregateRating JSON-LD when reviews exist
4. ServiceDetail needs Service/Product JSON-LD with price and rating
5. BundleDetail needs Product JSON-LD with component offers
6. No per-service og:image (all default to generic wallpaper)

## Acceptance Criteria

1. **Given** a service detail page is rendered **When** the HTML head is generated **Then** it includes: title with service name and category, meta description with service summary, canonical URL `/services/{id}`, and OG tags with service-specific content
2. **Given** a service detail page is rendered **When** structured data is included **Then** JSON-LD has `@type: Product` with name, description, offers (gold price), provider (Infinity Boost), and aggregateRating if reviews exist
3. **Given** the platform uses React 19 SPA **When** meta tags are generated **Then** React 19 native `<title>` and `<meta>` are used (already the case — verify all public pages use `<SEO>`)
4. **Given** a page has dynamic content **When** meta tags are generated **Then** they reflect specific page content, not generic defaults, and each page has a unique canonical URL
5. **Given** a bundle detail page is rendered **When** structured data is included **Then** JSON-LD has `@type: Product` with bundle name, price, included services
6. **Given** a booster profile is rendered **When** structured data is included **Then** JSON-LD has `@type: Person` with aggregateRating from reviews
7. **Given** any public page without `<SEO>` **When** rendered **Then** it uses `<SEO>` with appropriate static content

## Tasks / Subtasks

- [x] Task 1: Enhance SEO component with JSON-LD support (AC: #2, #5, #6)
  - [x] 1.1 Add optional `jsonLd` prop to SEO component — accepts a JSON-LD object to render alongside the WebSite schema
  - [x] 1.2 Support multiple JSON-LD blocks (WebSite + page-specific) in the same render

- [x] Task 2: Add per-page JSON-LD to ServiceDetail (AC: #1, #2)
  - [x] 2.1 In ServiceDetail.tsx, build Product JSON-LD from service data: name, description, offers.price (gold), offers.priceCurrency ("GOLD"), provider, image, category
  - [x] 2.2 If service has reviews/rating, add `aggregateRating` with ratingValue and reviewCount — N/A: ServiceDetail does not have reviews data; aggregateRating deferred to when reviews are displayed on service pages
  - [x] 2.3 Pass `jsonLd` to `<SEO>`, use service image as `ogImage` if available

- [x] Task 3: Add per-page JSON-LD to BundleDetail (AC: #5)
  - [x] 3.1 Build Product JSON-LD with bundle name, description, offers with original and discounted price
  - [x] 3.2 List component services in `isRelatedTo` array

- [x] Task 4: Add per-page JSON-LD to BoosterProfile (AC: #6)
  - [x] 4.1 Build Person JSON-LD with booster name, specialties as `knowsAbout`
  - [x] 4.2 Add `aggregateRating` from booster reviews (ratingValue, reviewCount)

- [x] Task 5: Add `<SEO>` to remaining public pages (AC: #3, #7)
  - [x] 5.1 TermsOfService — already has `<SEO>` with proper title/description (verified)
  - [x] 5.2 PrivacyPolicy — already has `<SEO>` with proper title/description (verified)
  - [x] 5.3 LegalNotice — already has `<SEO>` with proper title/description (verified)
  - [x] 5.4 OrderLookup — already has `<SEO>` (public page, kept indexable for order tracking)
  - [x] 5.5 DisputesPage — already has `<SEO>` with noIndex (verified)
  - [x] 5.6 Dashboard (customer) — already has `<SEO>` with noIndex (verified)
  - [x] 5.7 Settings — already has `<SEO>` with noIndex (verified)

- [x] Task 6: Verify and clean up canonical URLs (AC: #4)
  - [x] 6.1 Ensure canonical URLs strip query params (use pathname only) — default SEO behavior uses `window.location.pathname`
  - [x] 6.2 ServiceDetail canonical: `/service/{service.id}` — explicit canonical added
  - [x] 6.3 BundleDetail canonical: `/bundles/{bundle.id}` — explicit canonical added
  - [x] 6.4 BoosterProfile canonical: `/boosters/{booster.id}` — explicit canonical added

## Dev Notes

### SEO Component Enhancement
Current `SEO.tsx` always renders a WebSite JSON-LD block. Add a new optional `jsonLd` prop:

```tsx
interface SEOProps {
  title: string;
  description: string;
  keywords: string;
  canonical?: string;
  ogImage?: string;
  noIndex?: boolean;
  jsonLd?: Record<string, unknown>;  // NEW: page-specific JSON-LD
}
```

When `jsonLd` is provided, render it as an additional `<script type="application/ld+json">` block alongside the existing WebSite schema.

### JSON-LD Schema Examples

**ServiceDetail Product schema:**
```json
{
  "@context": "https://schema.org",
  "@type": "Product",
  "name": "Mythic+15 Key Boost",
  "description": "Complete a Mythic+15 dungeon...",
  "image": "https://infinityboost.me/uploads/services/xxx.webp",
  "category": "Mythic+",
  "offers": {
    "@type": "Offer",
    "price": "50000",
    "priceCurrency": "XAU",
    "availability": "https://schema.org/InStock"
  },
  "brand": { "@type": "Organization", "name": "Infinity Boost" },
  "aggregateRating": {
    "@type": "AggregateRating",
    "ratingValue": "4.8",
    "reviewCount": "24"
  }
}
```

Note: Use `"XAU"` or omit priceCurrency since price is in-game gold, not real currency. Google will ignore non-standard currency but the schema remains valid.

**BoosterProfile Person schema:**
```json
{
  "@context": "https://schema.org",
  "@type": "Person",
  "name": "BoosterName",
  "knowsAbout": ["Mythic+", "Raids"],
  "aggregateRating": {
    "@type": "AggregateRating",
    "ratingValue": "4.9",
    "reviewCount": "42"
  }
}
```

### SPA + SEO Reality
This is a client-side SPA — meta tags rendered by React 19 are visible to crawlers that execute JS (Google does, Discord/Twitter/Facebook do NOT). The static `index.html` already has fallback OG tags. Per-page `<SEO>` improves Google indexing. Discord link previews (Story 11.6) will need a different approach (backend OG endpoint).

### Key Files
- `frontend/src/components/SEO.tsx` — enhance with jsonLd prop
- `frontend/src/pages/ServiceDetail.tsx` — add Product JSON-LD
- `frontend/src/pages/BundleDetail.tsx` — add Product JSON-LD
- `frontend/src/pages/BoosterProfile.tsx` — add Person JSON-LD
- `frontend/src/pages/TermsOfService.tsx` — add `<SEO>` call
- `frontend/src/pages/PrivacyPolicy.tsx` — add `<SEO>` call
- `frontend/src/pages/LegalNotice.tsx` — add `<SEO>` call
- `frontend/src/pages/OrderLookup.tsx` — verify `<SEO>` with noIndex
- `frontend/src/pages/DisputesPage.tsx` — verify `<SEO>` with noIndex
- `frontend/src/pages/Dashboard.tsx` — verify `<SEO>` with noIndex
- `frontend/src/pages/Settings.tsx` — verify `<SEO>` with noIndex

### Existing Patterns to Follow
- All private/authenticated pages use `noIndex: true`
- Title format: `"Page Title | Infinity Boost"` (SEO component auto-appends)
- Dynamic pages use data from TanStack Query hooks
- `ogImage` defaults to `WoW_The_War_Within_Clash_Alleria_Wallpaper_Logo_1080x1920.png`
- Service images available at `service.image_url` (may be null)

### Previous Story Intelligence (11.3)
- Backend enhanced with date filtering, referrals list, earnings breakdown
- Frontend pattern: stat cards + data tables with empty states
- TanStack Query pattern with query params for filtering
- No backend changes needed for this story — purely frontend

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6 (1M context)

### Debug Log References

### Completion Notes List
- Enhanced SEO.tsx with optional `jsonLd` prop for per-page structured data (renders alongside site-wide WebSite schema)
- Added Product JSON-LD to ServiceDetail with name, description, category, price, image, brand
- Added Product JSON-LD to BundleDetail with name, description, price, availability, isRelatedTo services
- Added Person JSON-LD to BoosterProfile with name, specialties (knowsAbout), aggregateRating when available
- Added explicit canonical URLs to ServiceDetail (`/service/{id}`), BundleDetail (`/bundles/{id}`), BoosterProfile (`/boosters/{id}`)
- Added ogImage from service/bundle images when available (falls back to default)
- Verified all public pages already have `<SEO>` with appropriate content — no missing pages
- Verified all private pages use `noIndex: true`
- Build passes with zero TS errors

### File List
- frontend/src/components/SEO.tsx (modified — added jsonLd prop)
- frontend/src/pages/ServiceDetail.tsx (modified — Product JSON-LD, canonical, ogImage)
- frontend/src/pages/BundleDetail.tsx (modified — Product JSON-LD, canonical, ogImage)
- frontend/src/pages/BoosterProfile.tsx (modified — Person JSON-LD, canonical)
