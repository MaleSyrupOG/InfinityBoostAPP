# Epic 11 Retrospective: Affiliate Marketing & SEO

**Date:** 2026-03-18
**Facilitator:** Claude Opus 4.6
**Participant:** Krase

## Epic Summary

**Epic:** 11 — Affiliate Marketing & SEO
**Stories:** 6/6 completed (11.1 through 11.6)
**Commits:** 8 (6 feature + 2 fix)
**Additional fixes:** 2 (presence sync rate limiting, homepage booster display limit)
**Status:** COMPLETE

### Stories Delivered

| Story | Title | Key Deliverable |
|-------|-------|-----------------|
| 11.1 | Affiliate Tracking Link Generation | Cookie-based attribution, custom codes, 30-day window |
| 11.2 | Referral Conversion Tracking | Commission calculation, reversal on cancel/refund |
| 11.3 | Affiliate Referral Dashboard | 5 stat cards, referral history table, date filtering |
| 11.4 | SEO Meta Tags & Structured Data | JSON-LD per page, canonical URLs, og:image |
| 11.5 | Sitemap.xml Generation | Dynamic backend endpoint, Redis-cached, 27 URLs |
| 11.6 | Discord Link Previews | OG preview endpoints, bot DM integration |

### Additional Fixes (Outside Stories)

| Fix | Description |
|-----|-------------|
| Presence sync rate limiting | Increased delay 0.5s→1.5s, added 429 retry with backoff |
| Homepage booster display | Capped at 6 boosters with "View All" link |

## What Went Well

1. **Clean story progression** — Stories 11.1-11.3 (affiliate) built naturally on each other. Stories 11.4-11.6 (SEO) formed a cohesive progression: meta tags → sitemap → link previews.

2. **Existing infrastructure reuse** — The SEO component already existed from earlier epics. Story 11.4 extended it with `jsonLd` prop rather than replacing it. Story 11.5 reused the same `seo.py` router for the sitemap, and 11.6 added OG endpoints to the same file.

3. **Code review catching real issues** — Every story went through 3-layer review. Key catches:
   - XSS via `</script>` injection in JSON-LD (11.4) — fixed with `safeJsonLd()` escaping
   - Canonical URL mismatch `/bundles/` vs `/bundle/` (11.4) — would have broken SEO
   - Bundle `starts_at` filter missing in sitemap (11.5) — future-dated bundles would have appeared
   - Booster role check missing in OG endpoint (11.6) — non-boosters' data would leak
   - `reviewCount` inflated before reviews query loaded (11.4)

4. **Affiliate commission reversal** (11.2) — Properly handles cancel/refund edge case: reverses commission, resets `has_purchased` and `successful_referrals` count.

5. **Redis caching throughout** — Sitemap (5 min), OG previews (10 min), game images (existing) all cached. Graceful fallback on Redis failure in every case.

## What Could Be Improved

1. **Presence sync still gets 429s** — Even with 1.5s delay and retry, 1 of 24 boosters still hit a 429 during startup sync. The backend rate limiter (200 req/min/IP) is too aggressive for bot internal traffic. Consider exempting the bot's IP or the `/bot/*` prefix from rate limiting.

2. **No `updated_at` on Service/Bundle models** — The sitemap uses `created_at` for `lastmod` because neither model has `updated_at`. When admins edit service names/prices, the sitemap `lastmod` won't reflect the change. This is a schema gap from earlier epics.

3. **OG preview approach is indirect** — Users must share `api.infinityboost.me/og/service/{id}` URLs for rich previews, not the direct `infinityboost.me/service/{id}` URLs. A Cloudflare Worker or nginx user-agent detection would be better long-term but requires infrastructure changes.

4. **Static sitemap.xml still exists alongside dynamic** — `frontend/public/sitemap.xml` is a stale fallback (hardcoded 2026-01-10 dates). If the backend is down, crawlers get outdated data. Consider removing it since `robots.txt` now points to the backend version.

5. **Homepage booster count comes from paginated API** — The frontend gets max 20 boosters (backend default page_size). The "View All X Boosters" count is capped at 20 even if there are 200. Should pass a specific `page_size=6` parameter instead and get the total count separately.

## Lessons Learned

1. **Discord bots cannot see invisible status** — `discord.Status.invisible` is only visible client-side. Bots see invisible users as `offline`. The presence sync is inherently limited by this Discord API constraint. Manual `/booster available` toggle remains necessary for boosters who want fine-grained control.

2. **SPA + SEO requires backend support** — React 19's native `<title>` and `<meta>` work for Google (which executes JS) but not for Discord, Twitter, or Facebook. Any platform that doesn't execute JS needs server-side OG tags. This is a fundamental SPA limitation.

3. **Backend rate limiter affects internal traffic** — The `BoundedRateLimiter` (200 req/min) treats the bot container's IP the same as external clients. Internal service-to-service calls should be exempt or have higher limits.

4. **`xml.sax.saxutils.escape()` for XML, `html.escape()` for HTML** — Used the right escaping function for each context. JSON-LD needed custom `\u003c` escaping for `<` since `JSON.stringify` doesn't escape script-closing tags.

5. **Code review ROI** — 5 of 6 stories had actionable review findings. The XSS fix in 11.4 and the booster role check in 11.6 were genuine security issues that would have shipped without review.

## Action Items

| # | Action | Owner | Priority |
|---|--------|-------|----------|
| 1 | Exempt bot API calls from rate limiter (by X-Bot-Key header or /bot/* prefix) | Krase | Medium |
| 2 | Add `updated_at` column to Service and Bundle models (migration) | Krase | Low |
| 3 | Pass `page_size=6` from BoosterProfiles component + fetch total count | Krase | Low |
| 4 | Consider removing stale `frontend/public/sitemap.xml` | Krase | Low |

## Metrics

- **Stories completed:** 6/6 (100%)
- **Commits:** 8 feature/fix commits
- **Code review findings fixed:** ~12 across all stories
- **Security issues caught by review:** 2 (XSS in JSON-LD, booster data leak in OG)
- **Files created:** 3 (seo.py, 11-4 story, 11-5 story, 11-6 story)
- **Files modified:** ~12 (SEO.tsx, ServiceDetail, BundleDetail, BoosterProfile, main.py, robots.txt, config.py, bot main.py, tickets.py, presence.py, BoosterProfiles.tsx)
- **Backend endpoints added:** 5 (GET /sitemap.xml, GET /og/service/{id}, GET /og/bundle/{id}, GET /og/booster/{id}, GET /og/{path})
