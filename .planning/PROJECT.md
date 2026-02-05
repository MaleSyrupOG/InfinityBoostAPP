# Infinity Boost

## What This Is

A WoW boosting service platform (infinityboost.me) that connects customers with boosters for in-game services like Mythic+ dungeons, PvP, leveling, and achievements. The system spans three services: a FastAPI backend, a React frontend, and a Discord bot — handling order placement, payment collection (in-game gold), booster assignment via a roll system, and payout tracking. It's live in production on a VPS behind Cloudflare.

## Core Value

Customers can place boosting orders and get matched with qualified boosters who complete the service and get paid — reliably, with full visibility for admins.

## Current Milestone: v2.0 Admin Dashboard Redesign

**Goal:** Replace the 14-tab horizontal scrollbar admin dashboard with a sidebar-based layout featuring a command center, shared data table component, unified payment views, proper analytics charts, and real-time notifications — making daily admin operations faster and less error-prone.

**Target features:**
- Sidebar navigation with grouped sections and notification badges
- Command center with action items and quick actions
- Orders split-view with filters, search, and detail panel
- Unified payments workflow (booster + advertiser)
- Shared DataTable component (sort, filter, paginate, export CSV)
- Recharts analytics upgrade (line/area/pie/heatmap charts)
- Real-time polling and notification dropdown
- Mobile-responsive admin layout
- Consistent design tokens, skeleton loading, and confirmation patterns

## Requirements

### Validated

- ✓ Customer order placement with service selection and options — v1
- ✓ Discord OAuth authentication with role-based access (customer, booster, advertiser, admin) — v1
- ✓ Automatic Discord ticket creation on order placement for admin-customer payment coordination — v1
- ✓ Admin payment confirmation and order status management — v1
- ✓ Booster roll system for order assignment (single booster) — v1
- ✓ Order lifecycle: pending → confirmed → in_progress → completed — v1
- ✓ Booster payout tracking and payment management — v1
- ✓ Advertiser/affiliate system with 30% commission on referred orders — v1
- ✓ Booster and advertiser application system with admin review — v1
- ✓ Discord bot with slash commands, webhook notifications, and ticket management — v1
- ✓ SLA monitoring with breach detection and alerts — v1
- ✓ Admin dashboard with analytics, user management, audit logs, and bulk operations — v1
- ✓ WebSocket real-time order updates — v1
- ✓ Web push notifications (VAPID) — v1
- ✓ Service catalog management with import/export — v1
- ✓ Customer review/feedback system — v1
- ✓ Dispute ticket system — v1
- ✓ Multi-booster order support with lead recruitment, group assembly, equal payout split — v1
- ✓ Infrastructure hardening (health checks, graceful shutdown, MIME validation) — v1
- ✓ Error handling & resilience (structured logging, bounded rate limiters) — v1
- ✓ Backend dependencies upgraded (SQLAlchemy 2.0, FastAPI 0.128, Pydantic 2.12, PyJWT) — v1
- ✓ Frontend dependencies upgraded (React 19, react-router v7, TanStack Query v5) — v1
- ✓ Code quality (AdminDashboard split, api.ts modules, 96 tests) — v1

### Active

- [ ] Sidebar navigation replacing 14-tab horizontal scrollbar
- [ ] Command center with action items, today's summary, and recent activity
- [ ] Orders split-view with filters, search, and detail panel
- [ ] Unified payments page (booster + advertiser + transactions)
- [ ] Booster dashboard earnings state clarity fix
- [ ] Shared DataTable component with sort, filter, paginate, export
- [ ] Recharts analytics upgrade (trend lines, comparisons, heatmaps)
- [ ] Real-time polling on all critical queries and notification dropdown
- [ ] Mobile-responsive admin layout
- [ ] Design consistency pass (tokens, skeletons, confirmations, transitions)

### Out of Scope

- WebSocket real-time (evaluate after polling is in place) — complexity vs. polling benefit unclear
- Admin role-based access control (multiple admin levels) — single admin is sufficient
- Custom dashboard layouts (drag-and-drop widgets) — over-engineering for one admin
- Dark/light theme toggle — current dark theme is the brand identity
- Keyboard shortcut overlay/help panel — nice-to-have, not blocking
- Mobile-first admin (native app) — web responsive is sufficient
- Automated reports (scheduled email/Discord summaries) — manual review preferred
- Vite 7 / Tailwind 4 upgrades — deferred, current versions stable
- CI/CD pipeline — manual deploys continue
- Redis/external cache — current scale doesn't justify

## Context

- **Live production site:** infinityboost.me running on VPS with Cloudflare tunnel
- **Infrastructure:** Docker Compose with 4 containers (PostgreSQL, FastAPI backend, Discord bot, React frontend served via `serve`)
- **WoW game context:** Dungeons are 5-player (1 customer + 4 boosters), PvP 3v3 is 3-player (1 customer + 2 boosters), PvP 2v2 / leveling / achievements need only 1 booster
- **Payment model:** Customers pay with in-game gold to an admin/gold collector, not real money
- **Admin dashboard current state:** 14 flat tabs, 131 backend routes, ~49 mutations, ~35 queries across all tabs
- **v1 milestone:** 10 phases, 34 plans, 57 requirements — all complete and deployed
- **Test coverage:** 96 tests (auth, payments, orders, SLA, multi-booster, recruitment)
- **Design system:** Tailwind with custom wow-gold (#FFD100), wow-card (#12111f), midnight theme
- **Alembic:** At migration 004_payment_status on production

## Constraints

- **Tech stack**: Must stay Python/FastAPI backend, React/TypeScript frontend, Discord.py bot — existing architecture, no rewrite
- **Database**: PostgreSQL with SQLAlchemy async — existing schema with Alembic migrations
- **Deployment**: Docker Compose on VPS — no Kubernetes or cloud-native migration
- **Availability**: Production is live with real users — changes must not break existing functionality
- **Frontend-only**: This milestone is primarily frontend restructuring; existing backend API endpoints are sufficient
- **No new dependencies except recharts**: Avoid dependency bloat; existing stack (React 19, TanStack Query v5, react-router v7) covers all needs

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| Lead booster recruitment model | One booster wins roll, then invites others from roster | ✓ Good |
| Equal payout split for group orders | Fair and simple; no complexity around weighted splits | ✓ Good |
| Raids excluded from multi-booster v1 | Admin-coordinated currently, complex group sizes | ✓ Good |
| Bounded in-memory over Redis for rate limiting | Current scale doesn't justify external dependency | ✓ Good |
| React 19 major upgrade | Significant gap (18 → 19), needed for long-term maintainability | ✓ Good |
| Vite 7 deferred | Vite 5 is stable, upgrade requires Node.js 20.19+ | ✓ Good |
| Sidebar navigation for admin | Universal admin dashboard pattern, replaces 14-tab scrollbar | — Pending |
| Recharts for analytics | Lightweight (~45KB gzipped), React-native, no D3 dependency | — Pending |
| URL-based admin routing | `/admin/orders`, `/admin/payments/booster` — deep-linkable, bookmarkable | — Pending |
| Shared DataTable component | Consistent UX across all tabs, reduces per-tab code | — Pending |

---
*Last updated: 2026-02-05 after milestone v2.0 initialization*
