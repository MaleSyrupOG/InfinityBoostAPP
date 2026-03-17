# Story 9.8: Multi-Role User Support

Status: review

## Story

As a platform user,
I want to hold multiple roles simultaneously (e.g., booster + advertiser),
so that I can participate in different aspects of the platform without needing separate accounts.

## Acceptance Criteria

1. **Given** a user has multiple roles (e.g., booster + advertiser) **When** they log in **Then** they can access dashboards and features for all their active roles
2. **Given** an admin assigns multiple roles to a user **When** the roles are saved **Then** the user's Discord roles update in real-time to match all active roles
3. **Given** a user with booster + advertiser roles **When** they source an order as advertiser **Then** they earn advertiser commission **And** when they complete an order as booster **Then** they earn booster payout — roles don't conflict
4. **Given** a user is a customer (base role) **When** they are promoted to booster **Then** they keep customer capabilities (placing orders) plus gain booster capabilities
5. **Given** a multi-role user **When** the admin removes one role **Then** only that role's access is revoked, other roles remain intact

## Tasks / Subtasks

- [x] Task 1: Database migration — add `roles` JSONB column (AC: #1, #4)
  - [x] 1.1 Add `roles: Mapped[list | None] = mapped_column(JSONB, nullable=True)` to User model
  - [x] 1.2 Create migration: add column + backfill from existing `role` field (e.g., `role="booster"` → `roles=["customer","booster"]`)
  - [x] 1.3 All users get `"customer"` as base role; `"admin"` users get `["customer","admin"]`

- [x] Task 2: Update backend auth dependencies (AC: #1, #3)
  - [x] 2.1 Create `has_role(role: str)` helper: checks `role in (user.roles or [])`
  - [x] 2.2 Update `get_admin_user` → check `"admin" in user.roles`
  - [x] 2.3 Update `get_booster_or_admin` → check `"booster" in user.roles or "admin" in user.roles`
  - [x] 2.4 Update advertiser checks → check `"advertiser" in user.roles`
  - [x] 2.5 Keep `user.role` as "primary role" for backward compat (highest priority role)

- [x] Task 3: Update role assignment flow (AC: #2, #5)
  - [x] 3.1 Admin PATCH /admin/users/{id} — accept `roles: string[]` instead of single `role`
  - [x] 3.2 Frontend role dropdown → multi-select checkboxes (customer always checked + disabled)
  - [x] 3.3 Discord role sync webhook sends full roles array, bot adds/removes all matching Discord roles

- [x] Task 4: Update frontend routing and navigation (AC: #1, #4)
  - [x] 4.1 User interface: add `roles?: string[]` field
  - [x] 4.2 Sidebar/layout: show booster nav items if `roles.includes("booster")`, advertiser items if `roles.includes("advertiser")`
  - [x] 4.3 Dashboard switcher: if user has multiple roles, show tabs or dropdown to switch between booster/advertiser/customer views
  - [x] 4.4 AuthContext: update `hasRole(role)` helper

- [x] Task 5: Update Discord OAuth login flow (AC: #1)
  - [x] 5.1 On login, determine roles from Discord guild roles (not just highest priority)
  - [x] 5.2 If user has both BOOSTER_ROLE_ID and ADVERTISER_ROLE_ID in Discord, set `roles=["customer","booster","advertiser"]`
  - [x] 5.3 Sync roles array to DB on every login

- [x] Task 6: Update order/commission logic (AC: #3)
  - [x] 6.1 Verify booster payout logic works when user also has advertiser role
  - [x] 6.2 Verify advertiser commission logic works when user also has booster role
  - [x] 6.3 Prevent self-referral: user cannot earn both booster payout AND advertiser commission on the same order

- [x] Task 7: Write tests (AC: #1, #2, #3, #4, #5)
  - [x] 7.1 Test user with `["customer","booster"]` can access booster endpoints
  - [x] 7.2 Test user with `["customer","advertiser"]` can access advertiser endpoints
  - [x] 7.3 Test user with `["customer","booster","advertiser"]` can access both
  - [x] 7.4 Test removing one role doesn't affect others
  - [x] 7.5 Test admin role assignment syncs to Discord

## Dev Notes

### Design Decision: JSONB `roles` Array + Keep `role` for Compat

**New field:** `roles: list[str]` (JSONB) — e.g., `["customer", "booster", "advertiser"]`
**Keep existing:** `role: str` — set to highest-priority role for backward compat:
- Priority: admin > advertiser > booster > customer
- Used by: legacy code that hasn't been migrated, API responses

**Customer is always present** — it's the base role. Every user is a customer. Additional roles are additive:
- `["customer"]` — basic customer
- `["customer", "booster"]` — can place orders + complete orders
- `["customer", "advertiser"]` — can place orders + source orders for commission
- `["customer", "booster", "advertiser"]` — all three
- `["customer", "admin"]` — admin (+ admin_permissions for granular access)

### Migration Strategy

1. Add nullable `roles` JSONB column
2. Backfill from existing `role`:
   - `role="customer"` → `roles=["customer"]`
   - `role="booster"` → `roles=["customer","booster"]`
   - `role="advertiser"` → `roles=["customer","advertiser"]`
   - `role="admin"` → `roles=["customer","admin"]`
3. Update auth checks to use `roles` array
4. Keep `role` field synced as primary (highest priority)
5. Frontend: multi-select checkboxes in admin user panel

### Impact Assessment

**Backend (~50 auth checks to update):**
- `user.role == UserRole.BOOSTER` → `"booster" in (user.roles or [])`
- `user.role == UserRole.ADMIN` → `"admin" in (user.roles or [])`
- All router dependencies that check role

**Frontend (~30 role checks to update):**
- `user?.role === 'booster'` → `user?.roles?.includes('booster')`
- Layout routing: show booster/advertiser sections based on roles array
- Dashboard: need role switcher if user has multiple dashboards

**Discord:**
- Login: detect all Discord roles, set full `roles` array
- Admin role change: sync all roles to Discord (add/remove multiple)
- Bot webhook: handle roles array not single role

### Self-Referral Prevention (AC #3)

A user who is both booster AND advertiser must NOT earn both payout and commission on the same order:
- If they source an order (advertiser), they can't be assigned as booster on that order
- If they're assigned as booster, they can't be the sourcing advertiser
- Check at order creation and booster assignment time

### References

- [Source: backend/app/models/user.py — User model, UserRole enum]
- [Source: backend/app/services/auth.py — get_admin_user, get_booster_or_admin]
- [Source: frontend/src/context/AuthContext.tsx — role checks]
- [Source: backend/app/routers/auth.py — Discord OAuth login, role determination]

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
None — clean implementation

### Completion Notes List
- Added `roles` JSONB column to User model with migration 042 (backfill from existing `role`)
- Added `has_role()`, `compute_primary_role()`, `build_roles_from_single()`, `determine_user_roles()` helpers
- Updated all 3 auth dependency functions to check `roles` array
- Updated ~80+ inline role checks across 13 backend router files
- Updated admin user update endpoint to accept `roles[]` array
- Updated application approval flows to sync both `role` and `roles`
- Updated bot webhook handler for multi-role Discord sync (diff-based add/remove)
- Updated Discord OAuth login + `/me` to build and sync `roles` array
- Added `hasRole()` helper to frontend auth service
- Updated 24 frontend files from `user?.role === 'x'` to `hasRole(user, 'x')`
- Updated UsersTab with multi-select role checkboxes (customer always checked + disabled)
- Added self-referral prevention on booster assignment and reassignment
- 15 tests: 7 unit tests for helpers + 8 integration tests for multi-role access, role CRUD, self-referral prevention
- TypeScript compiles clean with zero errors

### File List
- backend/app/models/user.py (modified — added roles column, compute_primary_role, build_roles_from_single)
- backend/app/schemas/user.py (modified — added roles field to UserResponse and AdminUserUpdate)
- backend/app/services/auth.py (modified — added has_role, determine_user_roles, updated auth dependencies)
- backend/app/routers/auth.py (modified — sync roles on login and /me)
- backend/app/routers/admin.py (modified — roles array in user update, JSONB queries, self-referral checks)
- backend/app/routers/orders.py (modified — all role checks updated to has_role)
- backend/app/routers/transactions.py (modified — role checks)
- backend/app/routers/operations.py (modified — role checks)
- backend/app/routers/customer_experience.py (modified — role checks)
- backend/app/routers/customer.py (modified — role checks, booster listing queries)
- backend/app/routers/bot.py (modified — role checks, roles sync on approval)
- backend/app/routers/booster_payments.py (modified — role checks)
- backend/app/routers/booster_applications.py (modified — role checks, roles sync on approval)
- backend/app/routers/advertiser_applications.py (modified — role checks, roles sync on approval)
- backend/app/routers/advertiser_payments.py (modified — role checks)
- backend/alembic/versions/042_user_roles_jsonb.py (new — migration)
- backend/tests/test_multi_role.py (new — 15 tests)
- backend/tests/conftest.py (modified — roles arrays on test fixtures)
- bot/main.py (modified — multi-role Discord sync webhook)
- frontend/src/services/api/auth.ts (modified — roles field, hasRole helper)
- frontend/src/services/api/admin.ts (modified — roles in updateUser)
- frontend/src/pages/admin/tabs/UsersTab.tsx (modified — multi-select role checkboxes)
- frontend/src/components/Layout.tsx (modified — hasRole checks)
- frontend/src/components/booster/BoosterLayout.tsx (modified)
- frontend/src/components/booster/BoosterStatsBar.tsx (modified)
- frontend/src/components/booster/BoosterSidebar.tsx (modified)
- frontend/src/components/advertiser/AdvertiserLayout.tsx (modified)
- frontend/src/components/advertiser/AdvertiserStatsBar.tsx (modified)
- frontend/src/components/advertiser/AdvertiserSidebar.tsx (modified)
- frontend/src/components/admin/AdminLayout.tsx (modified)
- frontend/src/components/NotificationPrompt.tsx (modified)
- frontend/src/pages/Settings.tsx (modified)
- frontend/src/pages/JoinTeam.tsx (modified)
- frontend/src/pages/AdminDashboard.tsx (modified)
- frontend/src/pages/BecomeAdvertiser.tsx (modified)
- frontend/src/pages/booster/*.tsx (6 files modified)
- frontend/src/pages/advertiser/*.tsx (4 files modified)
