# Epic 14 Retrospective: Multi-Game & Partner Ecosystem

**Date:** 2026-03-19
**Facilitator:** Claude Opus 4.6
**Participant:** Krase

## Epic Summary

**Epic:** 14 — Multi-Game & Partner Ecosystem
**Stories:** 3/4 delivered, 1 skipped
**Commits:** 8 (3 feature + 3 fix + 2 frontend)
**Migrations:** 3 (044, 045, 046)
**Status:** COMPLETE

### Stories Delivered

| Story | Title | Key Deliverable |
|-------|-------|-----------------|
| 14.1 | Multi-Game Platform Infrastructure | Game model: categories/currency/regions JSONB, Order.game_id FK with backfill, GameContext provider, 2 migrations |
| 14.2 | Per-Game Configurable Catalogs | game_id filter on orders + boosters, admin game-aware category dropdown, currencySymbol in GameContext |
| 14.3 | External Community API Connection | ApiPartner model with SHA-256 hashed keys, scoped permissions, partner endpoints (catalog/orders), admin Partners tab in sidebar, 1 migration |
| 14.4 | Booster Custom Service Listings | **SKIPPED** — business decision: boosters should not manage their own catalog |

## What Went Well

1. **Existing multi-game foundation saved effort.** The Game model, Service.game_id FK, Bundle.game_id FK, and the Services page game selector grid were already built from earlier epics. Story 14.1 extended rather than rebuilt.

2. **Partner API is production-ready.** SHA-256 hashed keys, scoped permissions (`catalog:read`, `orders:create`, `orders:read`), admin CRUD with one-time key display, proper order attribution via `partner_id` FK.

3. **Code review caught critical bugs:**
   - 14.1: Game create/update didn't persist new fields (H1/H2), stale localStorage in GameContext (H4)
   - 14.3: `customer_id=None` would crash on NOT NULL constraint (H1), faction/region enum mismatch (H4), rate limit stored but not enforced (H3)

4. **Quick bug identification.** The "No games available" bug was caused by a shared TanStack Query cache key conflict between GameContext and Services.tsx — different `queryFn` return shapes. Fixed in minutes once identified.

5. **Skipping 14.4 was the right call.** Booster-managed catalog adds moderation complexity and quality control risk. Admin-managed catalog keeps the platform quality consistent.

## What Could Be Improved

1. **Header game selector was added then removed.** Story 14.1 added a `<select>` dropdown in the header which looked bad. Should have checked with the user before adding UI elements. The game selector should only be on the /services page cards.

2. **GameContext query shape conflict.** The `queryKey: ['games']` was shared between GameContext (which unwrapped `res.data`) and Services.tsx (which expected the full axios response). This caused a runtime crash. Lesson: shared query keys must have identical `queryFn` return shapes.

3. **Per-partner rate limiting not implemented.** The `rate_limit_per_minute` field is stored but not enforced. The global 200 req/min middleware still applies to all traffic equally. This should be either implemented or the field removed to avoid false security promises.

4. **Admin sidebar vs tab confusion.** The PartnersTab was initially registered as a tab in AdminDashboard.tsx (old tab-based system) but the admin uses route-based sidebar navigation. Had to fix by adding the sidebar link + route separately.

## Lessons Learned

1. **Shared TanStack Query keys require identical queryFn signatures.** If two components use `queryKey: ['games']` but one returns `Game[]` and the other returns `AxiosResponse<Game[]>`, whichever renders first poisons the cache for the other. Always return the same shape or use different query keys.

2. **Check the admin navigation pattern before adding UI.** The admin uses sidebar + routes, not tabs. New admin pages need: sidebar link in `AdminSidebar.tsx`, route in `App.tsx`, lazy import.

3. **Don't add UI elements without user confirmation.** The header dropdown was removed because it looked bad. Always show the user before shipping visible UI changes.

4. **Partner API keys: hash + return once.** The SHA-256 hash pattern (generate with `secrets.token_urlsafe(32)`, store hash, return plaintext once) is clean and secure. The admin must save the key — there's no way to recover it.

5. **NOT NULL constraints matter.** The partner order creation tried to set `customer_id=None` on a NOT NULL column. Fixed by requiring `customer_discord_id` and resolving to a platform user. Always check column constraints before creating records.

## Action Items

| # | Action | Owner | Priority |
|---|--------|-------|----------|
| 1 | Implement per-partner rate limiting or remove the field | Krase | Medium |
| 2 | Add partner API documentation (OpenAPI/Swagger) for external consumers | Krase | Low |
| 3 | Consider adding API key rotation (generate new key, old one expires in 24h) | Krase | Low |

## Metrics

- **Stories completed:** 3/4 (1 skipped by business decision)
- **Commits:** 8 (3 feature + 3 fix + 2 frontend)
- **Migrations:** 3 (044_game_config_cols, 045_order_game_id, 046_api_partners)
- **Code review findings fixed:** ~10 across 14.1 and 14.3
- **New backend files:** 2 (partner.py model, partner.py router)
- **New frontend files:** 2 (GameContext.tsx, PartnersTab.tsx)
- **API endpoints added:** 8 (4 partner + 4 admin partner CRUD)
- **Bugs caught post-deploy:** 2 (header dropdown UX, GameContext cache conflict)

## Project Milestone

**All 14 epics are now COMPLETE.**

| Epic | Stories | Status |
|------|---------|--------|
| 1-10 | 57/57 | v1 Complete |
| 11 | 6/6 | Done |
| 12 | 4/4 | Done |
| 13 | 2/2 | Done |
| 14 | 3/4 (1 skipped) | Done |

**Total: 72 stories delivered, 3 skipped (6.7, 6.8, 14.4), across 14 epics.**
