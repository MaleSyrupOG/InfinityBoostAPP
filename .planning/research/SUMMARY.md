# Project Research Summary

**Project:** WoW POS (infinityboost.me) - Multi-Booster Feature & Dependency Modernization
**Domain:** Live platform upgrade - boosting service with Discord integration
**Researched:** 2026-02-03
**Overall Confidence:** HIGH

## Executive Summary

This project is a production WoW boosting platform requiring two parallel tracks: modernizing a legacy dependency stack (React 18 to 19, Vite 5 to 7, FastAPI/Python ecosystem upgrades) and implementing multi-booster group orders while the platform serves real customers. The research reveals a critical architectural constraint: the current system assumes one booster per order across the entire codebase (backend, bot, frontend). Multi-booster support requires careful schema migration using the expand-migrate-contract pattern to avoid breaking existing single-booster flows.

The recommended approach prioritizes infrastructure hardening first (removing production anti-patterns like `--reload`, setting up Alembic, establishing test infrastructure) before any feature work or dependency upgrades. This foundation enables safe incremental changes. The dependency upgrade path follows a strict wave-based strategy where backend and frontend upgrades are isolated into separate deployments to prevent multi-variable debugging scenarios. The most critical risk is attempting to bundle dependency upgrades with feature changes in a single release.

Key finding: The project has zero test coverage and uses `Base.metadata.create_all()` instead of migrations. Introducing Alembic is a prerequisite for any schema changes. The multi-booster feature requires an OrderBooster junction table with dual-write backward compatibility, not a big-bang replacement of the existing `booster_id` column. The highest-risk upgrade is Tailwind CSS 3-to-4 (complete configuration rewrite) which should be deferred unless explicitly required.

## Key Findings

### Recommended Stack (from STACK.md)

The stack upgrade involves 30+ dependencies across backend and frontend. Backend upgrades are mostly safe (SQLAlchemy 2.0.25 to 2.0.46, Pydantic 2.5 to 2.12, discord.py 2.3 to 2.6) with two critical exceptions: python-jose must be replaced with PyJWT (security abandonment) and FastAPI 0.109 to 0.128 changes authentication status codes from 403 to 401 (mitigated by existing `auto_error=False` pattern). Frontend upgrades carry higher risk: React 19 requires third-party library compatibility verification, react-router-dom to react-router is a package rename affecting all imports, and Vite 7 requires Node.js 20.19+.

**Core technology upgrades:**
- **Python 3.11 to 3.12**: Zero breaking changes for this codebase, 5% performance gain, update Dockerfile base images
- **FastAPI 0.109 to 0.128**: Security status code change (401 vs 403), minimal impact due to manual error handling
- **python-jose to PyJWT**: Security-critical replacement, 5-line import change in auth.py, backward-compatible tokens
- **React 18 to 19**: Upgrade to 18.3 first for deprecation warnings, verify react-helmet-async and @tanstack/react-query compatibility
- **Vite 5 to 7**: Two major versions (5→6→7), requires Node.js 20.19+, manualChunks pattern safe
- **Tailwind CSS 3 to 4**: Highest-risk upgrade, complete config rewrite to CSS-first, defer unless required

**Recommended upgrade order:** Infrastructure fixes → Backend safe upgrades → Backend breaking upgrades → Frontend safe upgrades → React/Router → Vite/Tailwind (separate phases, production validation between each).

**Critical version requirements:**
- Alembic >=1.18.2 (avoid 1.18.0 regression)
- SQLAlchemy with `[asyncio]` extra (greenlet dependency)
- Node.js 20.19+ or 22.12+ for Vite 7

### Expected Features (from FEATURES.md)

Multi-booster functionality is required for Mythic+ dungeons (4 boosters + customer) and 3v3 arena (2 boosters + customer). The current system uses a single `booster_id` FK which is referenced across 15-20 locations. Feature research identified 10 table stakes features (T1-T10) with the junction table, group assembly state machine, and invitation flow as the critical path.

**Must have (table stakes):**
- **OrderBooster junction table** (T1): Many-to-many with role (lead/member), status (invited/accepted/declined), contribution percentage
- **Service-level booster count** (T2): Default booster count per service type (M+ = 4, 3v3 = 2, solo = 1)
- **Group assembly state machine** (T3): States: not_applicable, assembling, ready, in_progress, disbanded
- **Lead booster designation** (T4): Roll winner recruits group, accountable for completion
- **Invitation flow** (T5): Discord DM with accept/decline buttons, 5-minute timeout, DynamicItem persistent views
- **Group readiness gate** (T6): Order cannot start until all slots filled and accepted
- **Equal payout split** (T7): `booster_share = (total_gold * 0.65) / num_boosters` with floor() rounding
- **Multi-booster ticket channel** (T8): All accepted boosters get channel permissions
- **Backward compatibility** (T9): Single-booster orders (leveling, 2v2) continue working unchanged
- **Multi-booster notifications** (T10): Each booster gets DMs for invite, acceptance, start, completion

**Should have (improves experience):**
- **Group chat during assembly** (D3): Create ticket when lead wins roll, not when group ready - enables coordination
- **Auto-disband on timeout** (D8): System re-rolls after 2-hour assembly timeout without admin intervention
- **Roster browser** (D1): Lead sees available boosters with online status and specialties

**Defer to v2+:**
- Auto-invite based on performance tracking
- Weighted payout splits (lead premium)
- Self-join open slots
- Group templates

**Anti-features (explicitly avoid):**
- Booster auction/bidding for spots (undermines trust)
- Automatic booster assignment (removes human judgment)
- Partial payout for incomplete groups (too complex for v1)
- Raid support (10-25 player coordination is qualitatively different)

**Data model additions:**
- `order_boosters` table: order_id, user_id, role, status, invited_at, responded_at, payout_amount, UNIQUE(order_id, user_id)
- `orders` table: add `required_boosters` (default 1), `group_status` (ENUM), keep `booster_id` as `lead_booster_id`
- `services` table: add `default_boosters_required` (default 1)

### Architecture Approach (from ARCHITECTURE.md)

The current architecture is a 3-service system (React frontend, FastAPI backend, Discord bot) with PostgreSQL and Docker Compose orchestration. Critical finding: the project uses `Base.metadata.create_all()` instead of Alembic migrations despite having one manual SQL migration file. Zero test infrastructure exists (no conftest.py, no pytest.ini). AdminDashboard.tsx is 5006 lines with 14 tabs (3 already extracted as functions). The api.ts file is 1355 lines with 10+ API modules mixed with type definitions. 45 bare `except Exception` handlers exist across routers and services.

**Major architectural changes required:**

1. **OrderBooster Junction Table Integration** - Use Association Object pattern (not bare table) because junction needs metadata. Implement dual-write strategy: keep `booster_id` as denormalized leader reference, add junction table alongside, populate both on writes, migrate reads incrementally. This avoids big-bang migration breaking 15-20 references.

2. **Alembic Setup (prerequisite)** - Initialize Alembic, configure for async, stamp production database with "zero state" migration, remove `create_all()` from startup, add `alembic upgrade head` to Docker entrypoint. Use expand-migrate-contract pattern for schema changes.

3. **Test Infrastructure** - Use pytest-asyncio with real PostgreSQL test database (not SQLite - project uses UUID and JSONB types). Create fixtures for engine, session, client, admin auth. Start with integration tests (HTTP endpoints) not unit tests (untested code wasn't designed for unit testing). Prioritize by risk: auth, order lifecycle, payments, bot integration.

4. **AdminDashboard Component Split** - Extract 14 tabs into separate files under `pages/admin/tabs/`. Use lazy loading with Suspense. Move tab-local state into tab components, keep truly shared state (stats, boosters list) in parent or context. Extract in order of independence: already-extracted tabs first (audit, webhooks, import), then read-only tabs (stats, reviews), then mutation tabs. Each extraction is a separate PR.

5. **API Module Split** - Split api.ts into `api/client.ts`, `api/types/`, and `api/modules/`. Maintain backward compatibility via barrel export in `api/index.ts`. This is a zero-behavior-change refactor enabling parallel development.

6. **Error Handling Migration** - Define custom exception hierarchy (NotFoundError, ValidationError, AuthorizationError, ExternalServiceError), register global handlers, categorize existing bare exceptions by intent (fire-and-forget webhook notifications vs business logic errors), replace print() with structured logging. Migrate one router at a time starting with orders.py.

**Build order dependencies:** Alembic setup blocks all schema changes. Test infrastructure should precede feature work. api.ts split and AdminDashboard split are independent and can proceed in parallel. Multi-booster endpoints depend on junction table and ideally test infrastructure.

### Critical Pitfalls (from PITFALLS.md)

Research identified 15 pitfalls across three severity levels. Five are critical (production outages or data loss), six are moderate (delays or rework), four are minor (recoverable annoyances).

1. **React 19 upgrade without library compatibility audit** - React 19 changed internals that third-party libraries depend on. Must upgrade to React 18.3 first for deprecation warnings, verify react-helmet-async and @tanstack/react-query compatibility, run official codemod, update @types packages. Production dashboard breakage documented in similar projects (127 TypeScript errors post-deploy).

2. **Schema migration without Alembic on live database** - Current use of `Base.metadata.create_all()` cannot ALTER existing tables. Adding multi-booster columns without proper migrations leads to either manual SQL drift or missed schema changes. Must initialize Alembic with zero-state stamp before any schema changes.

3. **Adding multi-booster columns without backward compatibility** - Removing or renaming `booster_id` breaks 15-20 existing references simultaneously. Use expand-migrate-contract: add junction table alongside existing column, dual-write, migrate reads incrementally, keep `booster_id` as denormalized leader reference.

4. **Bundling dependency upgrades with feature changes** - Deploying React 19 + Vite 7 + multi-booster in one release makes debugging impossible (multi-variable failure). Deploy in phases with production verification between each. Tag Docker images per phase for rollback.

5. **Production --reload causing state loss** - Current docker-compose.yml runs uvicorn with `--reload` flag and volume mounts source code. File system events trigger unexpected restarts, killing WebSocket connections and resetting in-memory rate limiter. Remove --reload, use multi-worker production mode, remove volume mounts from production compose.

**Moderate pitfalls:**
- Vite 5-to-7 two-version jump with Node.js 20.19+ requirement
- react-router-dom to react-router package rename affects all imports
- Starting test infrastructure with unit tests instead of integration tests (code not designed for unit testing)
- In-memory rate limiter unbounded growth (defaultdict with no size limit or cleanup)
- Fixing bare exception handlers by making intentional fire-and-forget patterns too strict
- Alembic zero-state migration trying to CREATE existing tables (use `alembic stamp head` on production)

## Implications for Roadmap

Based on research, the project requires strict phase ordering due to dependencies and production constraints. The zero-test environment and use of `create_all()` instead of migrations are architectural debt that must be resolved before feature work. Bundling changes risks multi-variable debugging scenarios.

### Phase 1: Infrastructure Hardening
**Rationale:** Foundation must be stable before changes. Current production configuration has anti-patterns (--reload, volume mounts, in-memory state without bounds) that cause silent failures and make testing unsafe.

**Delivers:**
- Production docker-compose without --reload, with proper worker configuration
- Alembic initialized and zero-state migration stamped on production database
- Test infrastructure (conftest.py, fixtures, first smoke tests)
- Custom exception hierarchy and global error handlers
- Bounded rate limiter and login tracker
- Structured logging replacing print() statements

**Addresses:**
- Pitfall 5 (--reload in production)
- Pitfall 2 (no migration system)
- Pitfall 9 (unbounded memory growth)

**Avoids:** All future phases depend on Alembic being operational. Testing infrastructure enables safe changes in subsequent phases.

**Estimated duration:** 1-2 weeks
**Research flag:** Standard patterns, no additional research needed

### Phase 2: Backend Dependency Upgrades (Safe)
**Rationale:** Backend dependencies with no breaking changes can be upgraded together. These create a stable foundation for breaking upgrades in Phase 3.

**Delivers:**
- SQLAlchemy 2.0.25 to 2.0.46 (keep [asyncio] extra)
- asyncpg 0.29 to 0.31
- alembic 1.13.1 to 1.18.3
- discord.py 2.3.2 to 2.6.4
- aiohttp, websockets, python-multipart bumps

**Uses:** Alembic from Phase 1 to verify no migration issues
**Tests:** Backend starts, API endpoints respond, bot connects, WebSocket connections work

**Estimated duration:** 3-5 days
**Research flag:** Standard upgrades, refer to STACK.md for version-specific notes

### Phase 3: Backend Dependency Upgrades (Breaking)
**Rationale:** Breaking changes must be sequential to isolate failures. python-jose replacement is security-critical.

**Delivers:**
- python-jose to PyJWT replacement (5-line change in auth.py)
- httpx 0.26 to 0.28
- Pydantic 2.5.3 to 2.12.x + pydantic-settings 2.1.0 to 2.7.x
- FastAPI 0.109.0 to 0.128.x + uvicorn 0.27.0 to 0.40.x

**Tests:** Login flow, token validation, expired token handling, Discord OAuth, all API endpoints, WebSocket connections

**Avoids:** Pitfall 4 (bundling with frontend changes)

**Estimated duration:** 1 week
**Research flag:** Standard upgrades, STACK.md provides breaking change details

### Phase 4: Frontend Dependency Upgrades (Safe)
**Rationale:** Frontend dependencies with minor version bumps upgrade together. Establishes stable base for React 19 migration.

**Delivers:**
- @tanstack/react-query 5.14 to latest 5.x
- TypeScript to latest 5.x
- @vitejs/plugin-react update

**Tests:** npm run build succeeds, dev server works, production build

**Estimated duration:** 2-3 days
**Research flag:** Standard upgrades

### Phase 5: React + Router Migration
**Rationale:** React 19 and react-router 7 both affect component patterns. Must be done together but after other dependencies are stable.

**Delivers:**
- React 18.2 to 18.3 (deprecation warnings)
- React 18.3 to 19.0 (run codemod, update types)
- react-router-dom 6.21 to react-router 7.x (package rename, import updates)

**Tests:** All pages render, navigation works, auth callback works, no console warnings

**Addresses:** Pitfall 1 (React 19 library compatibility)
**Avoids:** Pitfall 7 (router package rename breaking imports)

**Estimated duration:** 1-2 weeks
**Research flag:** React 19 compatibility verification needed for react-helmet-async

### Phase 6: Code Quality Refactoring
**Rationale:** Code organization improvements are independent of multi-booster feature and can proceed in parallel with other work. These changes are zero-behavior transformations.

**Delivers:**
- api.ts split into modules with backward-compatible barrel exports
- AdminDashboard tab extraction (start with already-extracted, then simple tabs)
- Error handling migration (one router at a time, starting with orders.py)

**Uses:** Test infrastructure from Phase 1 to verify zero behavior change
**Addresses:** Pitfall 10 (categorize exception handlers before fixing)

**Estimated duration:** 2-3 weeks (can overlap with Phase 7)
**Research flag:** Standard refactoring patterns

### Phase 7: Multi-Booster Data Model
**Rationale:** Schema changes must come before multi-booster endpoints. Junction table with dual-write ensures backward compatibility.

**Delivers:**
- OrderBooster junction table Alembic migration
- Dual-write logic (set booster_id AND create OrderBooster row)
- Service-level booster count configuration
- Backward compatibility validation (single-booster orders still work)
- Tests for junction table CRUD and payout split calculations

**Uses:** Alembic from Phase 1, test infrastructure from Phase 1
**Implements:** ARCHITECTURE.md Association Object pattern
**Addresses:** Pitfall 3 (backward-compatible schema migration)

**Estimated duration:** 1 week
**Research flag:** Standard SQLAlchemy patterns, refer to ARCHITECTURE.md

### Phase 8: Multi-Booster Discord Integration
**Rationale:** Bot interaction layer depends on data model being in place. Group assembly state machine is the most complex component.

**Delivers:**
- Group assembly state machine (5 states, transition logic)
- Lead booster designation (extend roll winner flow)
- Invitation flow (recruitment panel, invite DMs with DynamicItem)
- Group readiness gate (backend validation)
- Multi-booster ticket channel permissions
- Multi-booster notifications (DMs to all group members)

**Uses:** OrderBooster table from Phase 7
**Implements:** FEATURES.md T3-T6, T8, T10
**Addresses:** Discord.py 2.6 persistent views pattern

**Estimated duration:** 2-3 weeks
**Research flag:** discord.py DynamicItem integration needs verification against version 2.6

### Phase 9: Multi-Booster Payout & Admin UX
**Rationale:** Payout split is independent of group assembly logic. Admin dashboard updates complete the multi-booster feature.

**Delivers:**
- Equal payout split calculation with floor() rounding
- Admin batch payment UX (pay all boosters button)
- AdminDashboard orders tab multi-booster display
- Multi-booster API endpoints (invite, respond, remove, disband, start)
- Integration tests for complete multi-booster flow

**Uses:** OrderBooster table, group assembly state machine
**Implements:** FEATURES.md T7, backend API changes

**Estimated duration:** 1-2 weeks
**Research flag:** Standard patterns

### Phase 10: Vite + Tailwind (Optional/Deferred)
**Rationale:** Vite 7 and Tailwind 4 upgrades are highest-risk frontend changes. Vite 7 is a two-version jump with Node.js requirement. Tailwind 4 is a complete configuration rewrite. These should only be done if explicitly required, and only after all other work is stable.

**Delivers:**
- Vite 5 to 6 to 7 migration
- Tailwind CSS 3 to 4 migration (CSS-first config, custom color migration)

**Addresses:** Pitfall 6 (Vite two-version jump), Pitfall 13 (Tailwind config rewrite)
**Avoids:** Pitfall 4 (isolated from other changes)

**Estimated duration:** 1 week
**Research flag:** Tailwind 4 upgrade tool behavior with custom WoW theme needs verification

**Recommendation:** Defer this phase unless Vite 7 or Tailwind 4 features are explicitly required. Vite 5 and Tailwind 3 are stable and actively maintained.

### Phase Ordering Rationale

- **Infrastructure first** because Alembic is a prerequisite for all schema changes, test infrastructure enables safe iteration, and production anti-patterns cause silent failures that mask other issues.
- **Backend before frontend** because backend dependencies are lower risk and backend API must be stable before multi-booster Discord integration.
- **Breaking changes isolated** because zero test coverage means production is the only validation environment. Bundling changes creates multi-variable debugging.
- **Safe upgrades batched, breaking upgrades sequential** to minimize deployment risk and enable fast rollback.
- **Code quality parallel with feature work** because api.ts split and AdminDashboard extraction are zero-behavior changes that don't risk production.
- **Multi-booster data model before integration** because schema must exist before bot can write to it, and dual-write pattern ensures single-booster orders continue working.
- **Vite/Tailwind deferred** because they are highest-risk, lowest-value changes. Vite 5 and Tailwind 3 are sufficient unless specific features from newer versions are required.

### Research Flags

**Phases needing deeper research during planning:**
- **Phase 8 (Discord Integration):** discord.py DynamicItem persistent view pattern needs verification against version 2.6.4. FEATURES.md references unofficial gist. Should verify official examples.
- **Phase 10 (Tailwind 4):** Custom WoW theme color migration with upgrade tool needs testing. Multiple custom color palettes (`wow`, `midnight`) may not be automatically migrated.

**Phases with standard patterns (skip research-phase):**
- **Phase 1 (Infrastructure):** Standard FastAPI production deployment, Alembic initialization, pytest-asyncio setup
- **Phase 2-3 (Backend upgrades):** STACK.md provides comprehensive breaking change analysis
- **Phase 4-5 (Frontend upgrades):** Official migration guides cover all cases
- **Phase 6 (Code quality):** Standard refactoring patterns (component extraction, module splitting)
- **Phase 7 (Data model):** SQLAlchemy Association Object pattern is well-documented
- **Phase 9 (Payouts):** Standard CRUD operations and API endpoints

## Confidence Assessment

| Area | Confidence | Notes |
|------|------------|-------|
| Stack | HIGH | Official documentation verified for all major upgrades. Breaking changes identified via release notes and changelogs. |
| Features | HIGH | Data model derived from codebase analysis (actual schema, existing patterns). Discord UX patterns from community examples. |
| Architecture | HIGH | Direct reading of codebase structure. Patterns (Association Object, expand-migrate-contract) from official SQLAlchemy docs. |
| Pitfalls | HIGH | Critical pitfalls verified in codebase (--reload in docker-compose.yml line 75, create_all in database.py line 44, zero tests). Migration pitfalls from official guides. |

**Overall confidence:** HIGH

Research quality is high because:
- Stack analysis used official release notes and changelogs for every dependency
- Features analysis based on direct codebase reading (actual Order model, existing booster_id references)
- Architecture patterns from official documentation (SQLAlchemy 2.0, FastAPI, pytest-asyncio)
- Pitfalls verified by reading actual configuration files and code

### Gaps to Address

- **discord.py DynamicItem with order/user context:** FEATURES.md references a gist for DynamicItem tutorial. Official discord.py examples should be verified during Phase 8 planning to ensure pattern compatibility with version 2.6.4.

- **Tailwind 4 upgrade tool with complex custom theme:** STACK.md notes custom color palettes (`wow-gold`, `midnight-void`, etc.) need migration from JS to CSS `@theme` syntax. The automated upgrade tool may not handle nested color objects cleanly. Manual verification needed if Phase 10 proceeds.

- **React 19 + react-helmet-async compatibility:** STACK.md flags this as requiring verification. During Phase 5 planning, confirm react-helmet-async v2.x supports React 19 before upgrading.

- **Production database schema baseline:** Alembic zero-state migration assumes production schema matches current models. During Phase 1, verify no manual schema drift exists between production and `Base.metadata` definitions.

- **WebSocket connection handling during worker restart:** Phase 1 removes --reload and adds --workers 4. WebSocket connections may be affected by worker recycling (--limit-max-requests). Test during Phase 1 that WebSocket reconnection logic is robust.

## Sources

### STACK.md Sources (HIGH confidence)
- FastAPI Release Notes (official)
- SQLAlchemy 2.0 Changelog (official)
- Pydantic Changelog (official)
- React 19 Upgrade Guide (official)
- Vite 7 Migration Guide (official)
- Tailwind CSS Upgrade Guide (official)
- discord.py Changelog (official)
- All breaking changes verified via official documentation

### FEATURES.md Sources
- Codebase analysis: backend/app/models/order.py, bot/cogs/, .planning/PROJECT.md (HIGH confidence)
- WoW boosting community patterns: DAWN Boosting, Boosting Buddies forums (MEDIUM confidence - confirms lead-recruiter model)
- discord.py persistent views: official examples, DynamicItem tutorial gist (MEDIUM confidence - needs version verification)

### ARCHITECTURE.md Sources (HIGH confidence)
- SQLAlchemy 2.0 Basic Relationships (official)
- FastAPI Async Tests (official)
- Alembic Tutorial and Cookbook (official)
- Community articles: FastAPI + async SQLAlchemy testing patterns (MEDIUM confidence - multiple sources converge)

### PITFALLS.md Sources (HIGH confidence)
- Verified in codebase: docker-compose.yml line 75 (--reload), database.py line 44 (create_all), zero test files
- Official warnings: FastAPI deployment docs explicitly warn against --reload in production
- React 19 migration reports: official upgrade guide + documented production migrations (MEDIUM confidence for specific error counts, HIGH for pattern)
- Alembic zero-state pattern: multiple guides converge on stamp approach (HIGH confidence)

---
*Research completed: 2026-02-03*
*Ready for roadmap: yes*
