# Infinity Boost

## What This Is

A WoW boosting service platform (infinityboost.me) that connects customers with boosters for in-game services like Mythic+ dungeons, PvP, leveling, and achievements. The system spans three services: a FastAPI backend, a React frontend, and a Discord bot — handling order placement, payment collection (in-game gold), booster assignment via a roll system, and payout tracking. It's live in production on a VPS behind Cloudflare.

## Core Value

Customers can place boosting orders and get matched with qualified boosters who complete the service and get paid — reliably, with full visibility for admins.

## Requirements

### Validated

- ✓ Customer order placement with service selection and options — existing
- ✓ Discord OAuth authentication with role-based access (customer, booster, advertiser, admin) — existing
- ✓ Automatic Discord ticket creation on order placement for admin-customer payment coordination — existing
- ✓ Admin payment confirmation and order status management — existing
- ✓ Booster roll system for order assignment (single booster) — existing
- ✓ Order lifecycle: pending → confirmed → in_progress → completed — existing
- ✓ Booster payout tracking and payment management — existing
- ✓ Advertiser/affiliate system with 30% commission on referred orders — existing
- ✓ Booster and advertiser application system with admin review — existing
- ✓ Discord bot with slash commands, webhook notifications, and ticket management — existing
- ✓ SLA monitoring with breach detection and alerts — existing
- ✓ Admin dashboard with analytics, user management, audit logs, and bulk operations — existing
- ✓ WebSocket real-time order updates — existing
- ✓ Web push notifications (VAPID) — existing
- ✓ Service catalog management with import/export — existing
- ✓ Customer review/feedback system — existing
- ✓ Dispute ticket system — existing

### Active

- [ ] Multi-booster order support — orders that require multiple boosters (dungeons = 4, PvP 3v3 = 2) with lead booster recruitment from roster, equal payout split, and group assembly tracking
- [ ] Update all backend Python dependencies to latest stable versions
- [ ] Update all frontend npm dependencies (React 19, Vite 7, Tailwind 4, etc.)
- [ ] Update Discord bot dependencies (discord.py 2.6.4)
- [ ] Remove `--reload` flag from production Docker Compose backend command
- [ ] Fix Docker Compose: remove deprecated `version` key
- [ ] Upgrade Python base image from 3.11 to 3.12+
- [ ] Replace in-memory rate limiter with bounded/persistent solution
- [ ] Replace in-memory login attempt tracker with bounded solution
- [ ] Fix bare exception handlers across backend and bot (structured logging, no silent swallowing)
- [ ] Fix empty `pass` exception handlers in database and audit modules
- [ ] Fix bot client session management (reuse sessions instead of creating per-request)
- [ ] Split AdminDashboard.tsx (5000+ lines) into separate tab components
- [ ] Split api.ts (1355 lines) into domain-specific API modules
- [ ] Add test coverage for critical paths: auth, payments, order lifecycle, SLA monitoring
- [ ] Add health checks that verify database and service connectivity
- [ ] Add graceful shutdown handling for background tasks and connections
- [ ] Fix enum value conversions with proper error paths instead of silent None
- [ ] Validate file uploads with MIME type checking beyond filename extension

### Out of Scope

- Raid multi-booster automation — deferred to v2 (raids are admin-coordinated for now, complex group sizes)
- Redis/external cache layer — current scale doesn't justify it; bounded in-memory is sufficient
- CI/CD pipeline — desirable but not blocking; manual deploys continue for now
- Mobile app — web-first, Discord handles mobile interaction
- OAuth providers beyond Discord — all users are Discord users by nature of the service
- Migrating JWT from localStorage to httpOnly cookies — would require auth flow rearchitecture; accept XSS risk with CSP headers for now
- Centralized error tracking (Sentry) — would be nice but not critical at current scale
- Frontend linting/formatting setup (ESLint, Prettier) — not blocking

## Context

- **Live production site:** infinityboost.me running on VPS with Cloudflare tunnel
- **Infrastructure:** Docker Compose with 4 containers (PostgreSQL, FastAPI backend, Discord bot, React frontend served via `serve`)
- **WoW game context:** Dungeons are 5-player (1 customer + 4 boosters), PvP 3v3 is 3-player (1 customer + 2 boosters), PvP 2v2 / leveling / achievements need only 1 booster
- **Payment model:** Customers pay with in-game gold to an admin/gold collector, not real money
- **Current pain point:** Roll system assigns 1 booster per order regardless of group content requirements
- **Codebase state:** Functional but zero test coverage, several silent error patterns, monolithic frontend components, outdated dependencies (some 1-2 years behind)
- **Existing codebase map:** `.planning/codebase/` contains detailed analysis (7 documents)

## Constraints

- **Tech stack**: Must stay Python/FastAPI backend, React/TypeScript frontend, Discord.py bot — existing architecture, no rewrite
- **Database**: PostgreSQL with SQLAlchemy async — existing schema with Alembic migrations
- **Deployment**: Docker Compose on VPS — no Kubernetes or cloud-native migration
- **Availability**: Production is live with real users — changes must not break existing functionality
- **Backward compatibility**: Multi-booster feature must coexist with single-booster orders (leveling, achievements, PvP 2v2)

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| Lead booster recruitment model | One booster wins roll, then invites others from roster — simpler than open slot filling, gives accountability | — Pending |
| Equal payout split for group orders | Fair and simple; no complexity around weighted splits | — Pending |
| Raids excluded from multi-booster v1 | Admin-coordinated currently, complex group sizes (10/20/25), defer to v2 | — Pending |
| Bounded in-memory over Redis for rate limiting | Current scale doesn't justify external dependency; fix the unbounded growth problem first | — Pending |
| React 19 major upgrade included | Significant gap (18 → 19), needed for long-term maintainability despite migration effort | — Pending |
| Vite 7 major upgrade included | 2 major versions behind (5 → 7), required for Node.js compatibility and build performance | — Pending |

---
*Last updated: 2026-02-03 after initialization*
