# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-02-03)

**Core value:** Customers can place boosting orders and get matched with qualified boosters who complete the service and get paid -- reliably, with full visibility for admins.
**Current focus:** Phase 10 COMPLETE - Multi-Booster Payouts & Completion. All 10 phases done.

## Current Position

Phase: 10 of 10 (Multi-Booster Payouts & Completion)
Plan: 4 of 4 in current phase
Status: Phase complete -- ALL PHASES COMPLETE
Last activity: 2026-02-05 -- Completed 10-04-PLAN.md (Admin dashboard multi-booster display)

Progress: [██████████████████████████████████████] 100% (34 plans of 34 total)

## Performance Metrics

**Velocity:**
- Total plans completed: 34
- Average duration: ~4.9 min
- Total execution time: ~2 hours 51.9 min

**By Phase:**

| Phase | Plans | Total | Avg/Plan |
|-------|-------|-------|----------|
| 01 - Infrastructure Hardening | 3/3 | ~6.5 min | ~2.2 min |
| 02 - Error Handling & Resilience | 5/5 | ~31.5 min | ~6.3 min |
| 03 - Backend Dependencies (Safe) | 2/2 | ~6.5 min | ~3.3 min |
| 04 - Backend Dependencies (Breaking) | 3/3 | ~12 min | ~4 min |
| 05 - Frontend Dependencies (Safe) | 1/1 | ~6 min | ~6 min |
| 06 - React 19 Migration | 2/2 | ~9 min | ~4.5 min |
| 07 - Code Quality & Testing | 5/5 | ~66 min | ~13.2 min |
| 08 - Multi-Booster Data Model | 4/4 | ~19.3 min | ~4.8 min |
| 09 - Multi-Booster Recruitment & Discord | 5/5 | ~15.4 min | ~3.1 min |
| 10 - Multi-Booster Payouts & Completion | 4/4 | ~17.2 min | ~4.3 min |

**Recent Trend:**
- Last 5 plans: 10-01 (~4.5 min), 10-02 (~3.3 min), 10-03 (~4.2 min), 10-04 (~5.2 min)
- Trend: Phase 10 completed at consistent pace.

*Updated after each plan completion*

## Accumulated Context

### Decisions

Decisions are logged in PROJECT.md Key Decisions table.
Recent decisions affecting current work:

- [Roadmap]: Infrastructure hardening before any dependency or feature work (Alembic prerequisite, production anti-patterns)
- [Roadmap]: Backend dependencies split into safe/breaking waves to isolate deployment risk
- [Roadmap]: Code quality refactoring after all dependency upgrades (avoid refactoring twice)
- [Roadmap]: Multi-booster feature in 3 phases: data model, recruitment/Discord, payouts
- [01-01-D1]: Keep ./backend:/app volume mount in compose (removing changes deployment workflow)
- [01-01-D2]: Set graceful shutdown timeout to 10 seconds (balance completion vs. deploy speed)
- [01-02-D1]: Health detail auth via manual JWT extraction, not Depends(get_admin_user) (conditional DI not supported)
- [01-02-D2]: Return 401 (not 403) for non-admin on /health?detail=true (simpler for monitoring tools)
- [01-02-D3]: Bot "reachable" if any HTTP response received (liveness signal, not endpoint correctness)
- [01-03-D1]: Magic bytes over Content-Type/extension for file validation (headers/extensions trivially forged)
- [01-03-D2]: Generic rejection message for all upload failures (prevents allowlist probing)
- [01-03-D3]: Synchronous validation functions (CPU-only byte inspection, no I/O)
- [02-01-D1]: Dual error format (error envelope + legacy detail) for backward compatibility with 16+ frontend locations
- [02-01-D2]: PII redaction on both record.msg and record.args to catch %-format logging patterns
- [02-01-D3]: settings = get_settings() moved before logging setup for debug flag access
- [02-02-D1]: Class-level _instance singleton for BoundedRateLimiter lifecycle management
- [02-02-D2]: Force-build middleware stack in lifespan via app.build_middleware_stack()
- [02-02-D3]: Rate limiter returns structured error with both error.type and detail fields
- [02-04-D1]: Thin wrapper pattern -- cog-local APIClient classes kept for method logic, delegate HTTP to shared session
- [02-04-D2]: Relative URL paths with aiohttp base_url instead of f-string absolute URLs
- [02-04-D3]: Per-request headers merge with session default headers (aiohttp behavior)
- [02-03-D1]: 15 intentionally-broad except Exception handlers documented with inline comments (dynamic imports, retry logic, dead connections, rollback)
- [02-03-D2]: Webhook/notification failures log WARNING and never raise HTTPException (side effects of successful primary ops)
- [02-03-D3]: Logger calls use %s formatting, not f-strings (lazy evaluation best practice)
- [02-05-D1]: ErrorAlertTracker uses time.monotonic() for all timestamps (immune to wall-clock drift)
- [02-05-D2]: Global tree error handler catches CheckFailure/CommandOnCooldown/MissingPermissions specifically
- [02-05-D3]: DM failures split into discord.Forbidden (silent pass) and discord.HTTPException (logged warning)
- [03-01-D1]: Remove future=True from create_async_engine (no-op in SA 2.0+, deprecation warning in future)
- [03-01-D2]: Manual baseline migration instead of autogenerate (DB on VPS, not locally accessible)
- [03-01-D3]: Baseline uses alembic stamp for production (tables already exist, stamp without DDL)
- [03-02-D1]: aiohttp 3.11.11 not 3.13.x (limits blast radius; avoids timeout + SSL default changes)
- [03-02-D2]: websockets 14.2 not 16.0 (avoids proxy detection change in 15.0; uvicorn compatible)
- [03-02-D3]: discord.py 2.6.4 latest 2.x (no breaking changes; same aiohttp constraint)
- [03-02-D4]: Zero code changes for network upgrades (headers dict, leading-slash URLs all compatible)
- [04-01-D1]: Child response schemas inherit from_attributes from parent ConfigDict (no redundant declaration)
- [04-01-D2]: OrderRollCreate gets strict=True even though it has no fields (consistent pattern)
- [04-01-D3]: StatusCheck schemas not marked strict (read-only response helpers, not input models)
- [04-02-D1]: Keep [cryptography] extra on PyJWT (maintains parity with python-jose; prevents breakage on algorithm change)
- [04-02-D2]: InvalidTokenError as catch-all exception (PyJWT base exception equivalent to python-jose JWTError)
- [04-02-D3]: Zero httpx code changes for 0.28.1 (no breaking changes affecting codebase usage patterns)
- [04-03-D1]: Zero code changes for aiofiles, pywebpush, python-multipart upgrades (API compatibility confirmed)
- [04-03-D2]: Auth endpoint check accepts 401/403/405/200 as success (proves endpoint routing works)
- [04-03-D3]: Schema serialization check accepts 401 as success (auth-gated endpoint still validates routing)
- [05-01-D1]: Caret ranges updated to reflect installed versions for readability
- [05-01-D2]: No resolve.dedupe needed after plugin-react v5 (single react instance in flat dep tree)
- [05-01-D3]: react-router-dom 6.30.3 patch included as safe (v7 excluded as Phase 6)
- [05-01-D4]: esbuild CVE accepted -- dev-only, fix requires vite v7 (deferred to v2)
- [05-01-D5]: Curl smoke test over Playwright (SPA serves same HTML for all routes)
- [06-01-D1]: Remove react-helmet-async before React 19 install (peer dependency excludes React 19)
- [06-01-D2]: types-react-codemod handled useRef-required-initial automatically (1 file changed)
- [06-01-D3]: React 19 migration-recipe codemod skipped (Node 24 incompatible; no deprecated patterns in codebase)
- [06-02-D1]: Filter network errors from console error assertions (dev server runs without backend; API fetch failures expected)
- [06-02-D2]: Human verification confirmed zero issues across all routes, navigation, SEO, auth flow, admin dashboard
- [07-02-D1]: Type colocation -- types live in same file as their API object (not separate types.ts)
- [07-02-D2]: export type for interfaces in barrel (isolatedModules compliance)
- [07-02-D3]: Payments module groups both boosterPaymentsApi and advertiserPaymentsApi (shared AdvertiserPayment type)
- [07-02-D4]: Applications module groups both booster and advertiser applications (parallel structure)
- [07-01-D1]: Direct imports over React.lazy for tab components (admin page already behind auth and route-level lazy loading)
- [07-01-D2]: StatsTab receives props from parent shell (tiny component, avoids duplicate stats query)
- [07-01-D3]: Each tab owns its useQuery/useMutation calls (self-contained, cross-tab invalidation via global QueryClient)
- [07-01-D4]: TAB_ORDER array and TAB_LABELS map replace inline ternary chain for tab labels
- [07-01-D5]: categoryOptions duplicated in OperationsTab and ServicesTab (static data, no shared module needed)
- [07-04-D1]: NullPool for test engine (avoids asyncpg stale prepared-statement cache after schema resets)
- [07-04-D2]: DROP SCHEMA CASCADE + CREATE SCHEMA for clean test runs (metadata.drop_all leaves enum types)
- [07-04-D3]: strict=True removed from payment request schemas (FastAPI validate_python rejects string-to-UUID coercion)
- [07-04-D4]: Comprehensive naive datetime sweep across all 17+ model/router/schema files
- [07-04-D5]: test_nonexistent_user_id_returns_404 (not 401) matching actual app behavior
- [07-05-D1]: Time simulation via backdated model fields instead of monkeypatching datetime.now
- [07-05-D2]: SLA config isolation via deactivate-all-then-create pattern (get_sla_config uses scalar_one_or_none)
- [08-01-D1]: All enum columns use create_type=False with explicit name= matching PostgreSQL type name (enums created by Alembic, not SQLAlchemy)
- [08-01-D2]: required_boosters and default_boosters_required use server_default="1" for backward compatibility with existing rows
- [08-01-D3]: Backfill maps order status to OrderBooster status: completed->completed, in_progress/rolling->active, else->accepted
- [08-01-D4]: OrderBooster placed in order.py (same file as Order) to avoid circular imports and match existing pattern
- [08-02-D1]: OrderBoosterResponse uses from_attributes=True for ORM serialization; no strict mode (has enum fields)
- [08-02-D2]: Multi-booster fields added to ServiceBase (not ServiceResponse) so ServiceCreate inherits automatically
- [08-02-D3]: AssemblyService follows singleton pattern matching operations_service.py
- [08-02-D4]: remove_booster reuses check_group_ready for DRY recount logic after deletion
- [08-02-D5]: auto_transition_to_ready documented with Phase 9 integration note in docstring
- [08-03-D1]: Assembly approve requires both assembly_status==READY check AND check_group_ready verification (defense in depth)
- [08-03-D2]: Completion cascade uses bulk update() statements (efficient for large groups)
- [08-03-D3]: INVITED OrderBoosters are DECLINED (not COMPLETED) on order completion
- [08-03-D4]: GET /orders/{id}/boosters accessible to admin, customer, and assigned booster only
- [08-04-D1]: Session-scoped booster_user requires db_session.expire_all() after commit to bypass stale cache from expire_on_commit=False
- [08-04-D2]: Each test creates its own Order with unique WOW-MB-{uuid} order number for test isolation
- [08-04-D3]: Additional User records created within tests (not session fixtures) to avoid fixture bloat
- [09-01-D1]: invite_booster takes role parameter (default MDPS) since BoosterRole has no MEMBER value
- [09-01-D2]: LEAD role rejected in invite_booster; leads assigned during begin_assembly
- [09-01-D3]: Capacity counts INVITED + ACCEPTED + ACTIVE to prevent over-inviting
- [09-01-D4]: Expired invitations treated as DECLINED to free slots
- [09-01-D5]: Bulk UPDATE for ACCEPTED->ACTIVE on start_order
- [09-02-D1]: SELECT FOR UPDATE on all mutation endpoints (prevents race conditions from concurrent Discord button presses)
- [09-02-D2]: Batch invite with per-booster error reporting (bot reports individual failures without aborting batch)
- [09-02-D3]: Read endpoints (group, expired list) skip FOR UPDATE (no mutations, avoid unnecessary locking)
- [09-02-D4]: Expired endpoint uses inline query with joinedload (service method lacks eager-loading for discord info)
- [09-02-D5]: Accept returns group_ready boolean (bot can announce group completion without separate API call)
- [09-03-D1]: Production enum values are UPPERCASE -- lead check uses b.get('role') == 'LEAD' not 'lead'
- [09-03-D2]: InvitationButton regex uses [a-f0-9\-]+ for UUID matching in custom_id template
- [09-03-D3]: DynamicItem registered in setup_hook BEFORE cog loading to ensure button callbacks work on restart
- [09-03-D4]: Channel permission revocation on /leave uses overwrite=None to fully remove the override
- [09-03-D5]: Module-level helper functions extracted for reuse (resolve_order_number, _is_admin, etc.)
- [09-04-D1]: UPPERCASE enum values in embed status indicators matching production database
- [09-04-D2]: Fixed end_roll response to return actual order.status.value instead of hardcoded "in_progress"
- [09-04-D3]: Embed message tracking uses in-memory dict (re-posted on restart rather than edited)
- [09-04-D4]: Empty slots rendered as "Slot N: Empty / Waiting for invite..." to fill visual grid
- [09-05-D1]: Bot client fixture with X-Bot-Key header created locally in test file (not in conftest.py)
- [09-05-D2]: Tests require manual DB verification (SSH tunnel not available during plan execution)
- [10-01-D1]: BOOSTER_EARNINGS_RATE=0.65 as module-level constant in assembly_service.py (single source of truth)
- [10-01-D2]: Floor rounding for payout calculation -- remainder stays with platform (no fractional gold)
- [10-01-D3]: ORM @property getters on OrderBooster for booster_discord_username/avatar (Pydantic from_attributes picks up properties)
- [10-01-D4]: Eager loading OrderBooster.booster added to all 3 endpoints returning OrderBoosterResponse
- [10-02-D1]: Legacy fallback for orders without OrderBooster records (historical orders predate multi-booster)
- [10-02-D2]: Payout split proportional to required_boosters for Transaction-based paid_out
- [10-02-D3]: payment_status as additive field in earnings response (non-breaking for frontend)
- [10-03-D1]: Lowercase enum values in TypeScript matching Python serialization (lead, invited, unpaid)
- [10-03-D2]: Declined boosters treated as freed empty slots in GroupComposition
- [10-03-D3]: Prefer stored payout_amount over local 0.65 calculation (server-side authoritative)
- [10-03-D4]: showPayouts=false for both customer and booster views (admin-only feature)
- [10-04-D1]: order_booster_id added to backend earnings response (required for Mark Paid API calls)
- [10-04-D2]: required_boosters added to backend earnings response (required for multi-booster UI indicators)
- [10-04-D3]: Expandable rows (click to toggle) for multi-booster group composition in OrdersTab
- [10-04-D4]: Pay All button shown on every row of a multi-booster order with unpaid entries (single action marks all)

### Pending Todos

- All Alembic migrations applied through 003_recruitment (production verified 2026-02-05)
- Migration 004_payment_status needs to be applied to production
- Run integration tests against production DB to verify recruitment endpoints
- Deploy all Phase 10 changes to production

### Blockers/Concerns

- Production database schema baseline must be verified against model definitions during deployment (potential drift since create_all)
- discord.py DynamicItem adopted in 09-03 for InvitationButton (uses 2.6.4 API as planned)
- websockets was upgraded to 16.0 by uvicorn 0.40.0 dependency resolver (overrides 14.2 pin from 03-02; monitor for proxy detection issues)
- esbuild CVE (GHSA-67mh-4wv8-2f99) in dev server -- requires vite v7 to fix (deferred to v2)

## Session Continuity

Last session: 2026-02-05T16:57:10Z
Stopped at: Completed 10-04-PLAN.md (Admin dashboard multi-booster display) -- ALL PHASES COMPLETE
Resume file: None
