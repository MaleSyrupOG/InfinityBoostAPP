# Roadmap: Infinity Boost

## Overview

This roadmap modernizes a live WoW boosting platform (infinityboost.me) across two tracks: stabilizing infrastructure and upgrading 30+ dependencies, then delivering multi-booster group orders for dungeons and arena. The approach is strictly sequenced -- infrastructure hardening and error handling first to make the platform safe to change, dependency upgrades in isolated waves (backend safe, backend breaking, frontend safe, React 19), code quality refactoring after deps stabilize, and finally multi-booster feature delivery (data model, recruitment/Discord, payouts). Every phase deploys independently with production verification before the next begins.

## Phases

**Phase Numbering:**
- Integer phases (1, 2, 3): Planned milestone work
- Decimal phases (2.1, 2.2): Urgent insertions (marked with INSERTED)

Decimal phases appear between their surrounding integers in numeric order.

- [x] **Phase 1: Infrastructure Hardening** - Remove production anti-patterns, add health checks and graceful shutdown
- [x] **Phase 2: Error Handling & Resilience** - Fix silent failures, bound in-memory state, structured logging
- [x] **Phase 3: Backend Dependencies (Safe)** - Upgrade SQLAlchemy, asyncpg, Alembic, discord.py, aiohttp, websockets
- [x] **Phase 4: Backend Dependencies (Breaking)** - Upgrade FastAPI, Pydantic, uvicorn, httpx, replace python-jose with PyJWT
- [x] **Phase 5: Frontend Dependencies (Safe)** - Upgrade TanStack Query, TypeScript, Vite plugin, axios, PostCSS
- [x] **Phase 6: React 19 Migration** - Upgrade React 18 to 19, react-router-dom to react-router v7, update types
- [x] **Phase 7: Code Quality & Testing** - Split monolithic components, establish test infrastructure, add critical path tests
- [x] **Phase 8: Multi-Booster Data Model** - Junction table, required_boosters field, group assembly state machine
- [x] **Phase 9: Multi-Booster Recruitment & Discord** - Lead booster recruitment, invitation flow, Discord integration
- [x] **Phase 10: Multi-Booster Payouts & Completion** - Payout calculations, admin dashboard, backward compatibility, frontend display

## Phase Details

### Phase 1: Infrastructure Hardening
**Goal**: Production deployment is stable, observable, and safe to iterate on
**Depends on**: Nothing (first phase)
**Requirements**: INFRA-01, INFRA-02, INFRA-03, INFRA-04, INFRA-05, INFRA-06
**Success Criteria** (what must be TRUE):
  1. Backend starts in production mode without file-watcher restarts and survives 24 hours without unexpected restarts
  2. `GET /health` returns database connectivity status and responds within 500ms
  3. Sending SIGTERM to the backend container completes in-flight requests and stops the SLA monitor before exiting
  4. Uploading a file with a mismatched MIME type (e.g., `.jpg` extension with `text/plain` content) is rejected with a clear error
  5. `docker compose config` produces no deprecation warnings
**Plans**: 3 plans

Plans:
- [x] 01-01-PLAN.md -- Production Docker hardening (--reload removal, version key, Python 3.12 base image)
- [x] 01-02-PLAN.md -- Health checks and graceful shutdown with logged startup/shutdown
- [x] 01-03-PLAN.md -- File upload MIME validation via magic bytes (filetype library)

### Phase 2: Error Handling & Resilience
**Goal**: The system fails explicitly with actionable errors instead of silently swallowing failures
**Depends on**: Phase 1
**Requirements**: ERRH-01, ERRH-02, ERRH-03, ERRH-04, ERRH-05, ERRH-06, ERRH-07
**Success Criteria** (what must be TRUE):
  1. Backend logs show structured error messages with exception type and context for every handled error -- no bare `except:` or `except Exception:` with `pass` remains
  2. Passing an invalid enum value to any API endpoint returns an HTTP 422 response listing the valid enum values
  3. Bot makes outbound HTTP requests through a shared aiohttp ClientSession instead of creating a new session per request
  4. Rate limiter memory usage stays bounded under sustained load (10,000+ unique IPs do not cause unbounded dictionary growth)
  5. Login attempt tracker automatically clears expired lockouts and does not grow beyond configured maximum entries
**Plans**: 5 plans

Plans:
- [x] 02-01-PLAN.md -- Backend error infrastructure (errors.py, logging_config.py, global exception handlers)
- [x] 02-02-PLAN.md -- Bounded rate limiter and login attempt tracker (middleware.py extraction)
- [x] 02-03-PLAN.md -- Backend exception handler audit across all routers and services
- [x] 02-04-PLAN.md -- Bot shared aiohttp session (api_client.py, cog refactoring)
- [x] 02-05-PLAN.md -- Bot exception handler audit, logging, and admin alerts

### Phase 3: Backend Dependencies (Safe)
**Goal**: Backend runs on current safe-upgrade dependencies without behavioral changes
**Depends on**: Phase 2
**Requirements**: BDEP-01, BDEP-02, BDEP-03, BDEP-04, BDEP-05, BDEP-06
**Success Criteria** (what must be TRUE):
  1. Backend starts successfully and all API endpoints respond with correct status codes (spot-check auth, orders, services)
  2. Discord bot connects to gateway, syncs slash commands, and responds to a test command
  3. WebSocket connections establish and receive real-time order update events
  4. Database migrations run without errors on a fresh database and against the existing schema
**Plans**: 2 plans

Plans:
- [x] 03-01-PLAN.md -- DB stack upgrade (SQLAlchemy 2.0.46, asyncpg 0.31.0, Alembic 1.18.3 bootstrap) and verification script
- [x] 03-02-PLAN.md -- Network stack upgrade (discord.py 2.6.4, aiohttp 3.11.11, websockets 14.2) and full verification

### Phase 4: Backend Dependencies (Breaking)
**Goal**: Backend runs on latest FastAPI/Pydantic/uvicorn stack with python-jose replaced by PyJWT
**Depends on**: Phase 3
**Requirements**: BDEP-07, BDEP-08, BDEP-09, BDEP-10, BDEP-11, BDEP-12, BDEP-13, BDEP-14, BDEP-15
**Success Criteria** (what must be TRUE):
  1. Discord OAuth login flow completes end-to-end: authorization redirect, callback, JWT issued, user session established
  2. Force re-login after upgrade is acceptable -- existing tokens are invalidated by library swap (user decision)
  3. All Pydantic request/response schemas validate correctly with no serialization regressions
  4. Backend runs with multiple uvicorn workers (--workers 4) without crashes or resource contention
  5. Push notifications (VAPID/webpush) send successfully after pywebpush upgrade
**Plans**: 3 plans

Plans:
- [x] 04-01-PLAN.md -- FastAPI/Pydantic/pydantic-settings/uvicorn upgrade with class Config to ConfigDict conversion and strict mode
- [x] 04-02-PLAN.md -- python-jose to PyJWT migration and httpx 0.28.1 upgrade
- [x] 04-03-PLAN.md -- aiofiles/pywebpush/python-multipart upgrades and Phase 4 verification script

### Phase 5: Frontend Dependencies (Safe)
**Goal**: Frontend builds and runs on current safe-upgrade dependencies without behavioral changes
**Depends on**: Phase 4 (backend API must be stable before frontend changes)
**Requirements**: FDEP-01, FDEP-02, FDEP-03, FDEP-04, FDEP-05
**Success Criteria** (what must be TRUE):
  1. `npm run build` completes without errors or warnings
  2. All pages render correctly in the browser (navigation, forms, dashboards)
  3. API calls from the frontend succeed with correct request/response handling (no axios regression)
  4. TypeScript compilation reports zero type errors
**Plans**: 1 plan

Plans:
- [x] 05-01-PLAN.md -- Full npm outdated audit, safe dependency upgrades (plugin-react v5, TanStack Query, axios, autoprefixer), build and route verification

### Phase 6: React 19 Migration
**Goal**: Frontend runs on React 19 with updated router and all pages functional
**Depends on**: Phase 5
**Requirements**: FDEP-06, FDEP-07, FDEP-08, FDEP-09
**Success Criteria** (what must be TRUE):
  1. React 19 renders all pages without console errors or deprecation warnings
  2. Client-side routing works for all routes including the Discord OAuth callback
  3. Page metadata (titles, descriptions via native React 19 metadata) renders correctly
  4. Admin dashboard with all tabs loads and functions without React-level errors
**Plans**: 2 plans

Plans:
- [x] 06-01-PLAN.md -- React 19 core migration (helmet-async removal, React 19 upgrade, react-router v7, TypeScript types)
- [x] 06-02-PLAN.md -- Playwright route verification tests and human verification

### Phase 7: Code Quality & Testing
**Goal**: Monolithic components are split into maintainable modules and critical business logic has test coverage
**Depends on**: Phase 6 (all dependencies stable before refactoring; avoids doing refactoring twice)
**Requirements**: QUAL-01, QUAL-02, QUAL-03, QUAL-04, QUAL-05, QUAL-06, QUAL-07
**Success Criteria** (what must be TRUE):
  1. AdminDashboard.tsx is under 500 lines with each tab in its own file under a `tabs/` directory
  2. Importing from `api.ts` (barrel export) still works, but actual code lives in domain-specific modules under `api/`
  3. `pytest` discovers and runs test suites against a real PostgreSQL test database with async fixtures
  4. Auth tests cover: Discord OAuth token exchange, JWT creation, JWT validation (valid/expired/malformed), role-based endpoint access
  5. Order lifecycle tests cover: creation, status transitions (pending to confirmed to in_progress to completed), assignment, cancellation
**Plans**: 5 plans

Plans:
- [x] 07-01-PLAN.md -- AdminDashboard.tsx tab extraction (14 tabs to pages/admin/tabs/)
- [x] 07-02-PLAN.md -- api.ts module split with barrel exports (14 domain modules to services/api/)
- [x] 07-03-PLAN.md -- Test infrastructure (pytest-asyncio, conftest.py, async DB fixtures, JWT factories)
- [x] 07-04-PLAN.md -- Auth security edge case tests and payment flow tests
- [x] 07-05-PLAN.md -- Order lifecycle tests and SLA monitoring tests

### Phase 8: Multi-Booster Data Model
**Goal**: Database schema supports multi-booster orders with backward-compatible dual-write for existing single-booster flows
**Depends on**: Phase 7 (test infrastructure available for schema validation)
**Requirements**: MBOOST-01, MBOOST-02, MBOOST-03
**Success Criteria** (what must be TRUE):
  1. OrderBooster junction table exists with role (lead/member), status (invited/accepted/declined), and payout_amount columns
  2. Services have a `default_boosters_required` field that returns 4 for dungeon services, 2 for PvP 3v3, and 1 for all others
  3. Orders track group assembly state (assembling/ready/in_progress/completed) and the existing single-booster assignment flow writes to both `booster_id` and the junction table
**Plans**: 4 plans

Plans:
- [x] 08-01-PLAN.md -- Alembic migration and ORM models (enums, OrderBooster table, new columns on orders/services/users, backfill)
- [x] 08-02-PLAN.md -- Pydantic schemas for multi-booster fields and AssemblyService state machine
- [x] 08-03-PLAN.md -- Dual-write in bot end-roll, admin assign, orders update, and assembly API endpoints
- [x] 08-04-PLAN.md -- Multi-booster integration tests (models, assembly service, dual-write API)

### Phase 9: Multi-Booster Recruitment & Discord
**Goal**: Lead booster can recruit a full group through Discord and the order cannot start until all slots are filled
**Depends on**: Phase 8
**Requirements**: MBOOST-04, MBOOST-05, MBOOST-06, MBOOST-07, MBOOST-08, MBOOST-09
**Success Criteria** (what must be TRUE):
  1. Lead booster (roll winner) sees a list of available boosters and can send invitations from the order ticket
  2. Invited boosters receive a Discord DM with accept/decline buttons and can respond
  3. Lead booster can replace a booster who declined or did not respond with a new invitation
  4. Order status cannot transition to in_progress until all required booster slots show "accepted" status
  5. Discord ticket channel shows current group composition with filled and open slots, and all accepted boosters have channel access
**Plans**: 5 plans

Plans:
- [x] 09-01-PLAN.md -- Migration, model/schema extensions, and AssemblyService recruitment methods
- [x] 09-02-PLAN.md -- Recruitment API endpoints (invite, accept, decline, leave, start, group, expire)
- [x] 09-03-PLAN.md -- Discord bot recruitment cog with slash commands and DynamicItem DM buttons
- [x] 09-04-PLAN.md -- Group embed, expiry background task, and roll-win integration
- [x] 09-05-PLAN.md -- Recruitment API integration tests

### Phase 10: Multi-Booster Payouts & Completion
**Goal**: Multi-booster orders complete with equal payout splits and full visibility in admin dashboard and frontend
**Depends on**: Phase 9
**Requirements**: MBOOST-10, MBOOST-11, MBOOST-12, MBOOST-13
**Success Criteria** (what must be TRUE):
  1. Completing a 4-booster dungeon order calculates payout as `floor((total_gold * 0.65) / 4)` for each booster
  2. Admin dashboard order detail shows all group members with individual payout amounts and payment status
  3. Existing single-booster orders (leveling, achievements, PvP 2v2) complete with unchanged payout logic and no regressions
  4. Frontend order detail page displays group composition, member roles, and slot status for multi-booster orders
**Plans**: 4 plans

Plans:
- [x] 10-01-PLAN.md -- Migration 004 (payment_status), PaymentStatus enum, payout calculation constant, payout locking in start_order/complete_order, OrderBoosterResponse extension
- [x] 10-02-PLAN.md -- Admin earnings refactor for multi-booster, per-booster payment endpoints, bot.py 0.7 fix
- [x] 10-03-PLAN.md -- Frontend types (Order + OrderBooster), GroupComposition component, OrderLookup + BoosterDashboard integration
- [x] 10-04-PLAN.md -- Admin BoosterPaysTab per-booster payment tracking, OrdersTab multi-booster display

## Progress

**Execution Order:**
Phases execute in numeric order: 1 -> 2 -> 3 -> 4 -> 5 -> 6 -> 7 -> 8 -> 9 -> 10

| Phase | Plans Complete | Status | Completed |
|-------|----------------|--------|-----------|
| 1. Infrastructure Hardening | 3/3 | Complete | 2026-02-03 |
| 2. Error Handling & Resilience | 5/5 | Complete | 2026-02-04 |
| 3. Backend Dependencies (Safe) | 2/2 | Complete | 2026-02-04 |
| 4. Backend Dependencies (Breaking) | 3/3 | Complete | 2026-02-04 |
| 5. Frontend Dependencies (Safe) | 1/1 | Complete | 2026-02-04 |
| 6. React 19 Migration | 2/2 | Complete | 2026-02-04 |
| 7. Code Quality & Testing | 5/5 | Complete | 2026-02-05 |
| 8. Multi-Booster Data Model | 4/4 | Complete | 2026-02-05 |
| 9. Multi-Booster Recruitment & Discord | 5/5 | Complete | 2026-02-05 |
| 10. Multi-Booster Payouts & Completion | 4/4 | Complete | 2026-02-05 |

---
*Roadmap created: 2026-02-03*
*Last updated: 2026-02-05 after Phase 10 execution — MILESTONE COMPLETE*
