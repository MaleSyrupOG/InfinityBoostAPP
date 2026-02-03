# Domain Pitfalls

**Domain:** Live platform upgrade -- dependency modernization, multi-booster feature addition, test/quality retrofit
**Project:** Infinity Boost (infinityboost.me)
**Researched:** 2026-02-03

---

## Critical Pitfalls

Mistakes that cause production outages, data loss, or multi-day rewrites.

---

### Pitfall 1: Running React 18-to-19 Upgrade Without Auditing Third-Party Library Compatibility

**What goes wrong:** React 19 changed internal APIs that many third-party libraries depend on. Libraries relying on React internals (state management, UI component libraries) break at runtime with cryptic errors. The TypeScript type namespace for JSX also moved, causing hundreds of compile errors that look unrelated to the actual problem.

**Why it happens:** Developers upgrade React itself, see it builds, and deploy -- then discover runtime breakage in components that depend on libraries still pinned to React 18 internals. The project uses `react-helmet-async`, `@tanstack/react-query`, and `react-router-dom` -- all of which need verified React 19 compatibility.

**Consequences:** Production renders break for real users. One documented case involved 127 TypeScript errors surfacing after deploy on a 47-component dashboard. In this project, the AdminDashboard (5006 lines) is the highest-risk component because it uses the most library features.

**Prevention:**
1. Upgrade to React 18.3 first (identical to 18.2 but adds deprecation warnings for all React 19 breaking patterns). Ship this to production and monitor for warnings.
2. Before touching React 19, check every dependency against their React 19 compatibility: `react-helmet-async` (verify v2.x supports React 19), `@tanstack/react-query` v5.x (likely compatible -- verify), `react-router-dom` v6 (compatible but will need separate migration to v7).
3. Run the official React 19 codemod: `npx codemod@latest react/19/replace-reactdom-render` and `npx codemod@latest react/19/remove-forward-ref`.
4. Update `@types/react` and `@types/react-dom` to React 19 types -- this is what fixes the JSX namespace errors.

**Detection:** TypeScript errors mentioning `JSX.Element` or `React.FC` return types. Runtime errors in components that worked on React 18. Console warnings on React 18.3 about deprecated patterns.

**Confidence:** HIGH -- based on official React 19 upgrade guide (react.dev) and multiple documented production migration reports.

**Phase:** Should be addressed in dependency upgrade phase, before any feature work.

---

### Pitfall 2: Database Schema Migration Without Alembic on a Live Database Using create_all

**What goes wrong:** The project currently uses `Base.metadata.create_all` at startup (in `backend/app/database.py` line 44) instead of Alembic migrations. Despite Alembic being listed in `requirements.txt`, there is no `alembic.ini`, no `alembic/` directory, and no migration history. When multi-booster support requires schema changes (new tables, new columns on the orders table), `create_all` cannot ALTER existing columns, add constraints, or backfill data. Developers either:
- Try to add Alembic mid-flight on a production database with existing data, or
- Manually ALTER tables in production SQL, creating drift between code models and actual schema.

**Why it happens:** `create_all` works fine during initial development because tables don't exist yet. The moment you need to modify existing tables (add `booster_slots` column to orders, create `order_booster_assignments` join table), `create_all` silently does nothing for existing tables. This is a documented SQLAlchemy behavior -- `create_all` only creates tables that do not already exist.

**Consequences:** Either the schema change is never applied (new columns missing, foreign keys absent), or manual SQL alterations are applied without version tracking, making rollback impossible and environment reproduction broken. Worst case: data loss from incorrect manual ALTER statements on the production database.

**Prevention:**
1. Before any schema changes, initialize Alembic with a "zero state" migration that captures the current production schema without executing it. Use `alembic stamp head` on the production database to mark it as current.
2. Generate all multi-booster schema changes as proper Alembic migrations with both `upgrade()` and `downgrade()` functions.
3. Remove `Base.metadata.create_all` from the startup sequence and replace it with `alembic upgrade head` in the Docker entrypoint.
4. Always test migrations against a copy of the production database before applying to production.
5. Set `lock_timeout` and `statement_timeout` in Alembic's `env.py` to prevent migrations from blocking all application queries: `connect_args={"options": "-c lock_timeout=4000 -c statement_timeout=5000"}`.

**Detection:** The absence of an `alembic/` directory is the warning sign. Any developer trying to add columns to the Order model will discover `create_all` doesn't apply changes.

**Confidence:** HIGH -- verified by reading the actual codebase. `Base.metadata.create_all` is the only schema management mechanism. Alembic is a dependency but unconfigured.

**Phase:** Must be addressed BEFORE the multi-booster feature phase. This is a prerequisite.

---

### Pitfall 3: Adding Multi-Booster Columns to the Orders Table Without Backward Compatibility

**What goes wrong:** The current Order model has a single `booster_id` foreign key. Multi-booster support requires either: (a) a join table `order_booster_assignments`, (b) a JSONB array of booster IDs, or (c) multiple FK columns. If the migration adds a NOT NULL `required_boosters` column or removes/renames `booster_id`, all existing orders break and all code referencing `order.booster_id` (routers, bot cogs, admin dashboard, SLA monitoring) fails simultaneously.

**Why it happens:** Developers think about the target schema for multi-booster orders and write a migration that transforms the table in one step. They forget that:
- The old application code is still running during the migration (Docker Compose restarts are not atomic).
- Existing single-booster orders must continue to work unchanged.
- The bot, backend, and frontend all reference `booster_id` in dozens of locations.

**Consequences:** Production outage during deployment. Existing orders become unqueryable. The roll system breaks because it assigns to `booster_id` which may no longer exist as expected.

**Prevention:**
1. Use the expand-migrate-contract pattern:
   - **Expand:** Add new columns/tables alongside existing ones. Keep `booster_id` as-is. Add `order_booster_assignments` table. Add `required_booster_count` column (default 1, nullable allowed during transition).
   - **Migrate:** Update application code to read from both old and new structures. For single-booster orders, the join table has one entry matching `booster_id`. For multi-booster orders, the join table has N entries.
   - **Contract:** Only after all code paths use the new structure, consider deprecating direct `booster_id` usage (or keep it as a denormalized "lead booster" field -- likely the right call for this project).
2. Never remove `booster_id`. It should remain as `lead_booster_id` -- the booster who won the roll and is responsible for recruiting the group. This preserves all existing query patterns.
3. Add `required_booster_count` with default=1 so existing orders are automatically single-booster orders without backfill.
4. Test the migration on a database dump from production before applying to production.

**Detection:** If a migration script contains `op.drop_column('orders', 'booster_id')` or `op.alter_column(..., nullable=False)` on a new column without a default, it will break production.

**Confidence:** HIGH -- based on codebase analysis showing `booster_id` referenced across 6+ files in backend routers, bot cogs, and frontend components.

**Phase:** Multi-booster feature phase. The migration must be the first step, designed for backward compatibility.

---

### Pitfall 4: Deploying Dependency Upgrades and Feature Changes in a Single Release

**What goes wrong:** Teams bundle React 18-to-19 upgrade + Vite 5-to-7 upgrade + Tailwind 3-to-4 upgrade + multi-booster feature + test infrastructure into one deployment. If anything breaks, it is impossible to identify which change caused it. Rolling back means reverting everything, including changes that worked.

**Why it happens:** The changes are listed together in the project requirements, and it feels efficient to do them simultaneously. With zero test coverage, there is no safety net to catch regressions between changes.

**Consequences:** A production issue (e.g., a Vite 7 build difference causing missing chunks) is conflated with a React 19 runtime error, which is conflated with a multi-booster database migration issue. Debugging becomes a multi-variable problem. Rollback means losing all progress.

**Prevention:**
1. Deploy in strict phases with production verification between each:
   - Phase 1: Infrastructure hardening (remove `--reload`, fix error handling, add health checks). Zero schema changes.
   - Phase 2: Backend dependency upgrades (FastAPI, SQLAlchemy, Python packages). Verify production.
   - Phase 3: Frontend dependency upgrades (React 18.3, then React 19, then Vite 7). Verify production.
   - Phase 4: Test infrastructure (add tests using the now-stable dependencies).
   - Phase 5: Multi-booster feature (schema migration + code changes, tested).
2. Each phase should be independently deployable and rollback-able.
3. Tag Docker images for each phase so rollback is `docker compose pull && docker compose up -d` with the previous tag.

**Detection:** If the deploy plan mentions more than one major dependency upgrade per deployment, the risk is compounded.

**Confidence:** HIGH -- standard software engineering practice, confirmed by the project's zero test coverage making per-change validation impossible without phased deployment.

**Phase:** This is a meta-pitfall about phase ordering. Applies to the entire milestone roadmap.

---

### Pitfall 5: --reload in Production Causing Silent State Loss and Memory Leaks

**What goes wrong:** The production `docker-compose.yml` runs `uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload`. The `--reload` flag spawns a file-watching subprocess that restarts the server whenever any Python file changes. In production with a volume mount (`./backend:/app`), any file system event (log rotation, upload processing, temp files) can trigger an unexpected restart. This kills in-flight requests, resets the in-memory rate limiter state, clears the login attempt tracker, and restarts the SLA monitoring background task (losing its `notified_alerts` set).

**Why it happens:** The flag was set during development and never changed for production. The Docker Compose file uses a single configuration for both environments with no override.

**Consequences:**
- All in-memory state (rate limiting, login tracking, SLA alert deduplication) is lost on every restart.
- Active WebSocket connections are dropped.
- In-flight HTTP requests get 502 errors.
- The uvicorn reload watcher consumes unnecessary CPU and memory.
- The server runs as a single-process watcher instead of multi-worker production mode.

**Prevention:**
1. Create a `docker-compose.prod.yml` override that sets `command: uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4 --limit-max-requests 10000`.
2. Remove the volume mount `./backend:/app` from the production compose -- use the built Docker image instead of mounting source code.
3. Add `--limit-max-requests 10000` to recycle workers periodically, preventing memory leaks from long-running Python processes.
4. This should be the very first fix deployed because every other change relies on production stability.

**Detection:** The `docker-compose.yml` line 75 contains `--reload`. The volume mount on line 73 (`./backend:/app`) enables the reload watcher to see file changes.

**Confidence:** HIGH -- verified in the codebase. This is a well-documented anti-pattern (FastAPI official docs explicitly warn against `--reload` in production).

**Phase:** Infrastructure hardening (Phase 1 -- first thing fixed).

---

## Moderate Pitfalls

Mistakes that cause delays, rework, or accumulate technical debt.

---

### Pitfall 6: Vite 5-to-7 Skip Requires Two Major Version Jumps of Breaking Changes

**What goes wrong:** Vite 5 to Vite 7 is a two-major-version jump. Vite 6 changed CSS output naming in library mode, tightened `commonjsOptions.strictRequires` to true by default, migrated glob behavior from `fast-glob` to `tinyglobby`, and evolved the Runtime API to Module Runner API. Vite 7 then dropped Node.js 18 support (requires Node 20.19+ or 22.12+), removed `splitVendorChunkPlugin`, removed the Sass legacy API, and changed the default browser target from `'modules'` to `'baseline-widely-available'`.

**Prevention:**
1. The project's `vite.config.ts` uses `manualChunks` in `rollupOptions.output` -- this is safe and unaffected by the `splitVendorChunkPlugin` removal (that plugin is different from manual chunks).
2. Verify the Node.js version in the frontend Dockerfile is 20.19+ or 22.12+. If it uses Node 18, the Vite 7 upgrade will fail.
3. The project does not appear to use Sass (uses Tailwind CSS with PostCSS), so the Sass legacy API removal is not a concern.
4. The default browser target change from `'modules'` to `'baseline-widely-available'` may produce slightly different output. Test the production build and verify it works in target browsers.
5. Check that the `@vitejs/plugin-react` version is updated to match Vite 7 requirements.
6. Upgrade Vite 5 to 6 first, then 6 to 7 -- or at least read both migration guides and address all breaking changes.

**Detection:** Build failures after `npm install` with Vite 7. Runtime errors from changed default browser targets. Node.js version mismatch errors.

**Confidence:** HIGH for Vite 7 breaking changes (from official vite.dev migration guide). MEDIUM for project-specific impact (inferred from vite.config.ts analysis).

**Phase:** Frontend dependency upgrade phase.

---

### Pitfall 7: react-router-dom v6 to react-router v7 Package Rename Breaks Imports

**What goes wrong:** React Router v7 consolidated packages: `react-router-dom` is deprecated in favor of importing everything from `react-router`. The project has `react-router-dom` as a dependency and imports `Routes`, `Route`, `Navigate`, `Link`, `useNavigate` from it across many components. Simply upgrading the package version without changing imports may cause resolution errors. Additionally, v7 recommends migrating from `<BrowserRouter>` wrapping to `createBrowserRouter` with `<RouterProvider>`.

**Prevention:**
1. Update to the latest v6.x first and enable all future flags one at a time, verifying each.
2. Change the package from `react-router-dom` to `react-router` (`npm uninstall react-router-dom && npm install react-router`).
3. Update all imports from `'react-router-dom'` to `'react-router'`. This is a mechanical find-and-replace but must be complete.
4. The migration to `createBrowserRouter` is optional but recommended -- it can be deferred if the v6 pattern (`<BrowserRouter>`) still works.
5. Note: v7 is approximately 15% smaller in bundle size, which is a free win.

**Detection:** Import errors referencing `react-router-dom` after upgrading to v7. The `main.tsx` and `App.tsx` files are the primary locations to check.

**Confidence:** HIGH -- based on official React Router v7 migration guide (reactrouter.com/upgrading/v6).

**Phase:** Frontend dependency upgrade phase, done after React 19 migration (both affect JSX/component patterns).

---

### Pitfall 8: Adding Tests to Untested Code by Starting with Unit Tests Instead of Integration Tests

**What goes wrong:** The instinct is to add unit tests for individual functions. But an untested codebase like this one was not designed for unit testing. Functions have hidden dependencies (database sessions, environment variables, HTTP clients, global state). Trying to unit-test `calculate_order_total()` requires mocking the `Service` model, the database session, and understanding the pricing logic -- all without any existing test fixtures. The effort-to-value ratio is poor.

**Why it happens:** Unit tests feel like the "right" starting point. Developers try to achieve 80% coverage by testing every function individually, spending weeks on mock setup before a single meaningful behavior is verified.

**Consequences:** Weeks of effort producing brittle tests coupled to implementation details. When the multi-booster refactor changes function signatures, all these tests break and must be rewritten. Meanwhile, the critical paths (auth, payments, order lifecycle) remain untested at the integration level.

**Prevention:**
1. Start with integration tests that exercise HTTP endpoints. Use `httpx.AsyncClient` with the FastAPI `app` and a test database. These tests verify behavior ("POST /orders creates an order") not implementation.
2. Prioritize tests by business risk: (a) auth/token validation, (b) order creation and status transitions, (c) payment recording and verification, (d) booster assignment/roll system.
3. Use pytest fixtures with an in-memory SQLite or a test PostgreSQL database. The `conftest.py` pattern from the TESTING.md analysis is a good starting point.
4. Only add unit tests for pure functions (order number generation, price calculation) where mocking is unnecessary.
5. Do NOT chase coverage metrics. 30% coverage of critical paths is worth more than 80% coverage of utility functions.

**Detection:** If test files are full of mock setup (more mock code than test code), the testing approach is wrong. If tests break when refactoring internal code without changing behavior, they are testing implementation, not behavior.

**Confidence:** HIGH -- well-documented in testing literature and directly applicable to this project's zero-test state.

**Phase:** Test infrastructure phase, after dependency upgrades are stable.

---

### Pitfall 9: In-Memory Rate Limiter and Login Tracker Unbounded Growth Causing OOM

**What goes wrong:** The `RateLimitMiddleware` (main.py lines 51-83) stores request timestamps in a `defaultdict(list)` keyed by IP address. The `LoginAttemptTracker` (main.py lines 223-268) stores attempt timestamps and lockout expiry times in dicts keyed by IP. Neither has a maximum size. Old entries are cleaned per-request but only for the requesting IP -- entries for IPs that stop sending requests are never cleaned. Under sustained traffic from many unique IPs (bots, scrapers, legitimate users), both dicts grow without bound.

**Prevention:**
1. Replace `defaultdict(list)` with an LRU cache with a maximum size (e.g., `functools.lru_cache` or a bounded dict with max 10,000 entries).
2. Add a periodic cleanup task (every 5 minutes) that evicts entries older than the window.
3. For the login attempt tracker, purge `self.lockouts` entries whose expiry has passed. Currently, expired lockouts are only cleaned when that specific IP makes a new request.
4. Long-term: if the project ever needs horizontal scaling (multiple backend instances), replace with Redis. But the PROJECT.md explicitly marks Redis as out of scope, so bounded in-memory is the correct fix for now.
5. Consider adding a max entries check: if the dict exceeds N entries, evict the oldest 20%.

**Detection:** Monitor memory usage of the backend container over time. If it grows monotonically without plateauing, the dicts are the likely cause. Also check: `len(self.requests)` in RateLimitMiddleware and `len(self.attempts)` in LoginAttemptTracker.

**Confidence:** HIGH -- verified in the codebase. The dicts have no size bounds. This is a documented pattern for memory leaks in Python web applications.

**Phase:** Infrastructure hardening (Phase 1), since it affects production stability.

---

### Pitfall 10: Fixing Bare Exception Handlers by Making Them Too Strict

**What goes wrong:** The codebase has 5+ bare `except Exception:` handlers in the backend and 17+ in the bot. The obvious fix is to catch specific exceptions. But if done incorrectly -- catching too narrowly or re-raising where the original code intentionally swallowed errors -- the "fix" introduces new production failures. For example, the webhook notification handlers (`orders.py` lines 31-49) intentionally swallow errors because a failed Discord notification should not block order completion. Making these raise would mean orders fail when the bot is temporarily unreachable.

**Why it happens:** Developers audit all bare exceptions and apply a uniform "catch specific, re-raise unknown" pattern without considering whether swallowing was intentional. Not all silent error handling is a bug -- some is a deliberate fire-and-forget pattern.

**Consequences:** Previously-working flows start failing because the "fixed" error handling now propagates errors that were intentionally suppressed. The bot going offline causes order creation to fail. A temporary email service outage causes notification endpoints to 500.

**Prevention:**
1. Categorize each bare exception handler before fixing:
   - **Must-not-fail paths** (webhook notifications, email sending, SLA alerts): Keep swallowing, but add structured logging with severity levels. The operation should degrade gracefully, not fail the parent operation.
   - **Should-fail paths** (auth token validation, payment processing, database operations): Replace with specific exceptions and let them propagate. These are bugs that should be visible.
   - **Best-effort paths** (audit logging, analytics recording): Log and continue.
2. For each handler, add at minimum: `logger.exception("Context: what was happening", extra={"order_id": ..., "user_id": ...})` -- structured logging that makes the error searchable without changing the control flow.
3. Replace `print()` statements (48 occurrences in backend) with `logging.getLogger(__name__)` calls.
4. Do NOT add Sentry or external error tracking in this phase (marked out of scope in PROJECT.md). Focus on structured logging to files.

**Detection:** If after the fix, order creation starts failing when the bot container is down, the error handling was made too strict.

**Confidence:** HIGH -- based on codebase analysis showing distinct categories of exception handlers with different intentional behaviors.

**Phase:** Infrastructure hardening (Phase 1), but requires careful categorization before bulk changes.

---

### Pitfall 11: Alembic "Zero State" Migration Trying to Recreate Existing Tables

**What goes wrong:** When introducing Alembic to an existing production database (which has all tables created by `Base.metadata.create_all`), the autogenerated initial migration will contain `CREATE TABLE` statements for every existing table. Running this migration on the production database causes errors because the tables already exist. Running it on a fresh development database works fine, creating a divergence between environments.

**Prevention:**
1. Generate the initial migration capturing current schema: `alembic revision --autogenerate -m "initial schema"`.
2. On the production database, do NOT run this migration. Instead, stamp it: `alembic stamp head`. This tells Alembic "the database is already at this state" without executing SQL.
3. On new development databases, run `alembic upgrade head` normally.
4. Remove `Base.metadata.create_all` from the application startup after Alembic is operational.
5. Add `alembic upgrade head` to the Docker entrypoint script, running before the application starts.
6. Configure `transaction_per_migration=True` in `env.py` so each migration runs in its own transaction.

**Detection:** `sqlalchemy.exc.ProgrammingError: relation "orders" already exists` when running the initial migration on production.

**Confidence:** HIGH -- this is a well-documented Alembic pattern with multiple guides addressing it specifically.

**Phase:** Must be completed before the multi-booster schema changes. Part of infrastructure hardening.

---

## Minor Pitfalls

Mistakes that cause annoyance or small delays but are recoverable.

---

### Pitfall 12: AdminDashboard.tsx Split Breaking Tab State and Query Invalidation

**What goes wrong:** The 5006-line AdminDashboard has 20+ useState hooks and many useQuery hooks with cross-tab invalidation (e.g., confirming a payment in the booster-pays tab invalidates queries used in the orders tab). When splitting into separate tab components, developers extract state and queries into individual files but break the invalidation chains because query keys are now scoped to different component lifecycles.

**Prevention:**
1. Extract tabs into separate components but keep the query invalidation logic at the parent AdminDashboard level, passing `queryClient.invalidateQueries` as props or using a shared context.
2. Move query key constants to a shared file (e.g., `queryKeys.ts`) so all components reference the same keys.
3. Keep the tab state (`activeTab`) in the parent. Lazy-load tab components but don't unmount them aggressively -- use `display: none` or `keepMounted` pattern to preserve query cache.
4. Test each extracted tab independently before removing it from the monolith.

**Detection:** After splitting, switching tabs causes stale data or unnecessary refetches. Payment confirmation in one tab doesn't update order status in another.

**Confidence:** MEDIUM -- based on general React patterns. Specific impact depends on how tightly coupled the tabs are.

**Phase:** Code quality / refactoring phase, after dependency upgrades.

---

### Pitfall 13: Tailwind CSS 3-to-4 Migration Breaking Custom Theme Tokens

**What goes wrong:** The project uses Tailwind CSS 3.4.0 with custom tokens like `text-wow-gold`, `bg-wow-gold/20`, and custom WoW-themed colors. Tailwind CSS 4 has a completely different configuration format (CSS-based instead of `tailwind.config.js`), changes how custom colors and theme extensions work, and may require rewriting the configuration.

**Prevention:**
1. Evaluate whether Tailwind 4 upgrade is necessary in this milestone or can be deferred. The project uses Tailwind for styling only -- v3.4 is stable and actively maintained.
2. If upgrading: use the official Tailwind 4 migration tool (`npx @tailwindcss/upgrade`).
3. Verify all custom WoW-themed colors (`wow-gold`, etc.) are properly migrated to the new CSS-based config format.
4. Test the build output to ensure all custom utility classes still work.

**Detection:** Missing styles in production. Custom colors rendering as default browser colors.

**Confidence:** MEDIUM -- Tailwind 4 is a major config format change but the migration tool handles most cases.

**Phase:** Frontend dependency upgrade phase. Consider deferring if not explicitly required.

---

### Pitfall 14: SQLite Test Database Masking PostgreSQL-Specific Bugs

**What goes wrong:** The TESTING.md analysis recommends using `sqlite+aiosqlite:///:memory:` for tests. SQLite does not enforce foreign key constraints by default, has different type coercion behavior, and does not support PostgreSQL-specific features like JSONB, UUID columns, or array types. Tests pass on SQLite but the code fails on PostgreSQL because the test database masked the incompatibility.

**Prevention:**
1. Use a test PostgreSQL database instead of SQLite for integration tests. Run a test Postgres container in Docker Compose specifically for testing.
2. If SQLite must be used for speed in unit tests, only use it for testing pure logic (price calculation, order number generation) -- never for testing ORM operations with relationships, constraints, or PostgreSQL-specific column types.
3. The Order model uses `UUID(as_uuid=True)` and `JSONB` columns -- these will not work with SQLite without extensive workarounds.
4. Configure a `conftest.py` that spins up a test database using `testcontainers-python` or connects to a Docker Compose test Postgres instance.

**Detection:** Tests pass in CI but the feature breaks in staging/production. Common symptoms: JSONB queries returning wrong results, UUID comparisons failing, foreign key violations not caught.

**Confidence:** HIGH -- the project uses PostgreSQL-specific types extensively (UUID, JSONB, Enum).

**Phase:** Test infrastructure phase.

---

### Pitfall 15: Docker Compose Volume Mounts Overriding Built Images

**What goes wrong:** The current `docker-compose.yml` mounts source code as volumes for both backend (`./backend:/app`) and bot (`./bot:/app`). This means the Docker image's built code is replaced by whatever is on the host filesystem. If the host has uncommitted changes, stale `__pycache__` directories, or missing files, the production containers run different code than what was built.

**Prevention:**
1. Remove volume mounts in production. Use the Docker image's built code.
2. Create a `docker-compose.override.yml` for development that adds the volume mounts back (Docker Compose automatically merges override files in development).
3. Use `docker-compose.prod.yml` with `-f docker-compose.yml -f docker-compose.prod.yml` for production.
4. Keep the `uploads_data` named volume mount -- that is correct (persistent user uploads should outlive container restarts).

**Detection:** Discrepancy between `git log` and actual running code. Container logs showing import errors for modules that exist in the image but not on the host.

**Confidence:** HIGH -- verified in docker-compose.yml lines 73-74 and 111-112.

**Phase:** Infrastructure hardening (Phase 1).

---

## Phase-Specific Warnings

| Phase Topic | Likely Pitfall | Mitigation | Severity |
|-------------|---------------|------------|----------|
| Remove `--reload` from production | Breaking change if code relies on auto-restart behavior | Test manual restart procedures, add proper health checks | Critical |
| Initialize Alembic on live database | Initial migration tries to CREATE existing tables | Use `alembic stamp head` on production, `alembic upgrade head` on new databases | Critical |
| React 18 to 19 upgrade | Third-party library incompatibility at runtime | Upgrade to 18.3 first, audit every dependency, test in staging | Critical |
| Vite 5 to 7 upgrade | Node.js version requirement (20.19+) | Check Dockerfile base image version before upgrading | High |
| react-router-dom to react-router | Import paths change across all components | Mechanical find-replace, but must be complete | Moderate |
| Multi-booster schema migration | Removing/renaming `booster_id` breaks all existing queries | Keep `booster_id` as lead booster, add join table alongside | Critical |
| Split AdminDashboard.tsx | Query invalidation chains break across extracted components | Shared query key constants, parent-level invalidation | Moderate |
| Add test infrastructure | SQLite tests mask PostgreSQL-specific bugs | Use test PostgreSQL container, not SQLite for ORM tests | High |
| Fix exception handlers | Making fire-and-forget handlers strict causes new failures | Categorize handlers by intent before changing behavior | High |
| Backend dependency upgrades | FastAPI/SQLAlchemy version jumps may change API behavior | Read changelogs for each major version, test against real database | High |
| Tailwind 3 to 4 | Custom theme config format completely changed | Use migration tool, verify custom tokens, consider deferring | Moderate |
| Python 3.11 to 3.12+ | Some deprecated stdlib modules removed (e.g., distutils) | Check requirements for dependencies that use removed modules | Low |
| Replace python-jose | JWT library change affects token format/validation | Ensure token backward compatibility during transition | High |

---

## Sources

**React 19 Migration:**
- [React 19 Upgrade Guide -- Official](https://react.dev/blog/2024/04/25/react-19-upgrade-guide) (HIGH confidence)
- [React v19 Release Blog](https://react.dev/blog/2024/12/05/react-19) (HIGH confidence)
- [Real-world React 19 migration report (3 apps)](https://medium.com/@quicksilversel/i-upgraded-three-apps-to-react-19-heres-what-broke-648087c7217b) (MEDIUM confidence)
- [Production migration report -- 47-component dashboard](https://javascript.plainenglish.io/react-19-just-broke-50-of-my-components-migration-guide-they-didnt-give-you-d0adb91158ef) (MEDIUM confidence)
- [React 18 to 19 Codemod docs](https://docs.codemod.com/guides/migrations/react-18-19) (HIGH confidence)

**Vite Migration:**
- [Vite 5 to 6 Migration Guide](https://v6.vite.dev/guide/migration) (HIGH confidence)
- [Vite 6 to 7 Migration Guide](https://vite.dev/guide/migration) (HIGH confidence)
- [Vite 7.0 Announcement](https://vite.dev/blog/announcing-vite7) (HIGH confidence)

**React Router Migration:**
- [React Router v6 to v7 Upgrade Guide](https://reactrouter.com/upgrading/v6) (HIGH confidence)

**Alembic / Database Migrations:**
- [Alembic Migrations Without Downtime (Exness)](https://medium.com/exness-blog/alembic-migrations-without-downtime-a3507d5da24d) (MEDIUM confidence)
- [Zero-Downtime Upgrades with Alembic (that.guru)](https://that.guru/blog/zero-downtime-upgrades-with-alembic-and-sqlalchemy/) (MEDIUM confidence)
- [Zero State Migrations for Existing Databases](https://www.pythontutorials.net/blog/creating-zero-state-migration-for-existing-db-with-sqlalchemy-alembic-and-faking-zero-migration-for-that-existing-db/) (MEDIUM confidence)
- [Database Migration Risks (Datafold)](https://www.datafold.com/blog/common-data-migration-risks) (MEDIUM confidence)

**Production Deployment / uvicorn:**
- [FastAPI Production Deployment Best Practices (Render)](https://render.com/articles/fastapi-production-deployment-best-practices) (MEDIUM confidence)
- [FastAPI Deployment Concepts -- Official](https://fastapi.tiangolo.com/deployment/concepts/) (HIGH confidence)
- [Complete Guide to Deploying FastAPI in Production](https://blog.greeden.me/en/2026/01/20/complete-guide-to-deploying-fastapi-in-production-reliable-operations-with-uvicorn-multi-workers-docker-and-a-reverse-proxy/) (MEDIUM confidence)

**In-Memory Rate Limiting:**
- [Python Rate Limiting for APIs (techbuddies)](https://www.techbuddies.io/2025/12/13/python-rate-limiting-for-apis-implementing-robust-throttling-in-fastapi/) (MEDIUM confidence)
- [Rate Limiting with FastAPI (Upstash)](https://upstash.com/docs/redis/tutorials/python_rate_limiting) (MEDIUM confidence)

**Testing Untested Codebases:**
- [Best Way to Start Testing Untested Code](https://understandlegacycode.com/blog/best-way-to-start-testing-untested-code/) (MEDIUM confidence)
- [Rapidly Introduce Tests with No Coverage](https://medium.com/swlh/how-to-rapidly-introduce-tests-when-there-is-no-test-coverage-8bb07930a3ee) (MEDIUM confidence)

---

*Pitfalls audit: 2026-02-03*
