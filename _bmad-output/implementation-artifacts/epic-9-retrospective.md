# Epic 9 Retrospective: Admin Platform Management

**Date:** 2026-03-18
**Facilitator:** Claude Opus 4.6
**Epic:** 9 — Admin Platform Management
**Stories:** 8/8 complete (9.1–9.8, including cross-cutting 9.8)
**Tests:** 15 multi-role + 9 admin-assign = 24 new tests
**Commits:** 8 feature + 18 fix = 26 commits (+ 7 from Epic 8 tail)
**Migrations:** 4 (039–042)

---

## What Went Well

### 1. Permission System Was Clean and Complete
Story 9.6 (role-based admin access) replaced all 36 `Depends(get_admin_user)` across 13 routers with granular `require_permission()` calls in a single pass. 8 permission constants, `["*"]` superadmin convention, and frontend sidebar gating were delivered atomically. No regressions on existing admin functionality.

### 2. Multi-Role Architecture Was Sound
Story 9.8 was the most ambitious change — touching ~80 backend role checks and 24 frontend files. The design decision to keep `role` (primary) alongside `roles` (JSONB array) for backward compatibility meant zero breaking changes. The additive merge strategy (Discord sync never strips admin-granted roles) was caught and fixed during code review before it could cause production issues.

### 3. Code Review Caught Critical Bugs Before Deploy
The 3-layer adversarial review on Story 9.8 found 11 actionable findings:
- **CRITICAL**: Order list booster filter leaked all CONFIRMED/ROLLING orders (flat OR instead of nested AND)
- **CRITICAL**: `/me` endpoint silently stripped admin-granted roles on every page load
- **HIGH**: Self-referral bypass via multi-booster assembly invite path
- **HIGH**: `set()` producing non-deterministic role ordering
- **HIGH**: JSONB `.cast(Text).contains()` substring-fragile queries

### 4. Existing Admin Infrastructure Enabled Fast Story Delivery
Stories 9.1–9.5 largely built on existing components (CommandCenter, DataTable, SlidePanel, OperationsTab). Story 9.5 (booster recruitment pipeline) was already 100% built and only needed verification. This allowed focus on the harder architectural stories (9.6, 9.7, 9.8).

### 5. Discord Integration Patterns Matured
The bot webhook for role sync evolved from single-role (`old_role`/`new_role`) to multi-role arrays with diff-based add/remove. Input validation was added (type checking on arrays, null handling). This pattern is now robust for future webhook handlers.

---

## What Didn't Go Well

### 1. Rate Limiter Debugging Spilled Into Epic 9
The 429 rate-limiting issue from Epic 8 was still being diagnosed during early Epic 9 work (7 debugging commits: `c6df49a`, `6728bf8`, `d03ca27`, `75b369d`, `c6098f3`, `998ec7a`, `e81118e`). The root cause (router-level `RouteRateLimiter(30/min)` on the entire admin router) should have been found in 1 cycle, not 6. The lesson from Epic 8's retrospective ("check all rate limiter layers first") wasn't applied quickly enough.

### 2. Test Environment Issues Were Painful
Story 9.8 tests took multiple iterations to stabilize:
- SSH tunnel to remote test DB kept dying during long test runs
- `asyncio.create_task` for Discord webhook corrupted test session teardown
- `BOT_WEBHOOK_URL` defaulting to `http://bot:8080` caused background tasks to hang in tests
- Pydantic settings `lru_cache` made env overrides ineffective
- Session-scoped fixture mutation caused test ordering dependencies

Fix required: `BackgroundTasks` instead of `asyncio.create_task`, settings cache clear in conftest, `BOT_WEBHOOK_URL=""` override.

### 3. Missing Frontend UI Caught by User
In Story 9.6, the permission checkboxes UI was initially forgotten — task 4.1 was marked done but the actual checkbox UI wasn't built. The user had to ask "Where can I edit the permissions on the webapp?" Similarly, the role dropdown only had "Demote to Customer / Promote to Booster" without advertiser — user had to request it. Lesson: always verify UI changes are visible before marking tasks complete.

### 4. Audit Log Enum Migration Required Emergency Fix
The audit log 500 error (mixed-case PostgreSQL enum values — UPPERCASE legacy + lowercase new) required converting `audit_logs.action` from enum to `varchar(100)` (migration 039). This was a pre-existing data integrity issue that surfaced when new audit actions were added. Then a second fix was needed for `created_at: None` on some rows. Two deploy cycles for what should have been caught in one.

---

## Key Patterns Established

| Pattern | Where Introduced | Reuse Potential |
|---------|-----------------|-----------------|
| `require_permission(PERM)` dependency | Story 9.6 | All admin endpoints |
| `admin_permissions` JSONB + `["*"]` superadmin | Story 9.6 | Permission checks everywhere |
| `has_role(user, "x")` / `hasRole(user, 'x')` | Story 9.8 | All role checks |
| `roles` JSONB + `role` primary compat | Story 9.8 | User model standard |
| `compute_primary_role()` / `build_roles_from_single()` | Story 9.8 | Role assignment flows |
| `determine_user_roles()` (additive Discord sync) | Story 9.8 | OAuth login, /me endpoint |
| JSONB `@>` containment queries | Story 9.8 | Any JSONB array filter |
| Self-referral prevention (advertiser != booster) | Story 9.8 | Order assignment |
| `BackgroundTasks` for webhook dispatch | Story 9.8 fix | All fire-and-forget HTTP calls |
| Redis TTL cache for Discord API calls | Story 9.8 | Any external API rate protection |
| `BOT_WEBHOOK_URL=""` in test conftest | Story 9.8 fix | All test suites |

---

## Action Items for Future Epics

1. **Use `BackgroundTasks` not `asyncio.create_task`** for any fire-and-forget HTTP calls — prevents test session corruption and ensures proper lifecycle
2. **Always verify UI changes are visible** before marking frontend tasks complete — open the page, don't just check the code
3. **Add `BOT_WEBHOOK_URL=""` to test environment setup** — already done in conftest, but document in project-context.md
4. **JSONB containment queries only** (`User.roles.contains([role])`) — never `.cast(Text).contains()` substring hack
5. **Test with local Redis running** — auth flow requires Redis for token blacklist; start `redis:7-alpine` locally before running tests
6. **Additive role merge convention** — Discord sync should only ADD roles, never remove admin-granted ones. This is now implemented but should be documented as a rule.

---

## Metrics

| Metric | Value |
|--------|-------|
| Stories completed | 8/8 |
| Tests added | 24 (15 multi-role + 9 admin-assign) |
| Migrations | 4 (039–042) |
| Commits | 26 (8 feature + 18 fix) |
| Code review findings fixed | 11 (Story 9.8) |
| Backend files modified | 18 |
| Frontend files modified | 26 |
| Bot files modified | 1 |
| Alembic version | 042_user_roles_jsonb |
| Permission constants | 8 + superadmin |
| Role checks migrated | ~80 backend + ~50 frontend |

---

## Epic 9 vs Epic 8 Comparison

| Metric | Epic 8 | Epic 9 |
|--------|--------|--------|
| Stories | 7 | 8 |
| Tests added | 64 | 24 |
| Migrations | 5 | 4 |
| Commits | 14 | 26 |
| Review findings | 13+ | 11 |
| Critical bugs caught | 5 | 2 |

Epic 9 had more commits (26 vs 14) due to the rate limiter debugging spill-over and test stabilization. Story 9.8 alone was the most complex single story in v2, touching more files than any previous story.

---

## Next Epic Preview

**Epic 10: Discord Bot Operations** — OAuth authentication, slash commands, ticket channels, DM notifications, persistent buttons, background tasks, web-Discord sync, auto-availability from presence.

The bot codebase (`bot/main.py`) is already large (~2400 lines) with 20+ webhook handlers. Epic 10 will need to refactor toward a proper cog architecture and add slash command equivalents for common admin operations. The multi-role infrastructure from 9.8 should simplify Discord role sync going forward.
