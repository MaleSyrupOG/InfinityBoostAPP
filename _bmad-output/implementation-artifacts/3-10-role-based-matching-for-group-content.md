# Story 3.10: Role-Based Matching for Group Content

Status: done

## Story

As a **system**,
I want to match boosters to orders by WoW role (tank, healer, DPS) for group content,
so that multi-booster orders are assembled with the correct team composition.

## Acceptance Criteria

### AC1: Role-Aware Recommendation Scoring
**Given** an order for group content specifies required roles (via `Service.role_template` or `Order.role_template_override`, e.g., `{"tank": 1, "healer": 1, "dps": 2}`)
**When** the order enters the queue
**Then** the matching system considers booster role preferences (`User.wow_roles` JSONB) and experience when generating recommendations
**And** a new `role_match` scoring factor (weight 0.10) is incorporated into the existing weighted composite algorithm

### AC2: Role-Matched Recommendations with Highlighted Roles
**Given** a booster has configured their primary WoW roles (e.g., `["tank", "healer"]`)
**When** group content orders are available in the queue
**Then** orders matching their role appear in recommendations with the required role highlighted
**And** the "Role Match" reason tag is displayed on matching recommendations

### AC3: Partial Fill Prioritization
**Given** a group order has partial role fills (e.g., tank filled, healer needed — determined from accepted `OrderBooster` records)
**When** recommendations are generated for healer-specialized boosters
**Then** the unfilled order is prioritized in their recommendations
**And** the current fill status is visible (e.g., "1/5 filled - Healer needed")

### AC4: No Role Recommendations Without Preferences
**Given** a booster's role preference is not set (`User.wow_roles` is null or empty)
**When** group content orders are recommended
**Then** the system assigns `role_match` score of `0.0` for orders with role requirements (reducing but not eliminating them from results)
**And** the booster can still manually browse and roll for any order in the general queue

### AC5: Booster Self-Service Role Configuration
**Given** a booster navigates to the Settings page
**When** they view their profile settings
**Then** a "WoW Roles" selector is available with checkboxes for: Tank, Healer, Melee DPS, Ranged DPS
**And** selected roles are saved via `PATCH /auth/me` and persisted to `User.wow_roles`

## Tasks / Subtasks

- [x] Task 1: Backend — role match scoring function (AC: 1, 3, 4)
  - [x]1.1 Add `_role_match_score(booster_wow_roles, role_template, filled_roles)` pure function to `recommendation_service.py`
  - [x]1.2 Add `_compute_filled_roles(order_boosters)` helper — counts accepted `OrderBooster` records grouped by role
  - [x]1.3 Add `WEIGHT_ROLE_MATCH = 0.10` constant; rebalance weights (specialty 0.25, rating 0.20, others unchanged)
  - [x]1.4 Add `"role_match": "Role Match"` to `REASON_LABELS`
  - [x]1.5 Update `compute_recommendation_score()` signature to accept `role_match` parameter
  - [x]1.6 Update `get_recommended_orders()` to compute effective role_template and filled_roles per order, call `_role_match_score()`

- [x] Task 2: Backend — expose role data in queue/recommendation responses (AC: 2, 3)
  - [x]2.1 Add `required_roles: dict | None = None` and `filled_roles: dict | None = None` to `QueueOrderResponse` in `schemas/order.py`
  - [x]2.2 Add same fields to `RecommendedOrderResponse`
  - [x]2.3 Update `_build_queue_fields()` in `orders.py` to populate `required_roles` from `order.role_template_override or (order.service.role_template if order.service else None)`
  - [x]2.4 Update `_build_queue_fields()` to populate `filled_roles` from `OrderBooster` records on the order
  - [x]2.5 Update `_fetch_queue_orders()` to eagerly load `Order.order_boosters` via `selectinload(Order.order_boosters)`

- [x] Task 3: Backend — booster self-service role configuration (AC: 5)
  - [x]3.1 Add `wow_roles: list[str] | None` to `UserSelfUpdate` schema with `@field_validator` constraining values to `["tank", "healer", "mdps", "rdps", "lead"]`
  - [x]3.2 Update `PATCH /auth/me` handler in `auth.py` to apply `wow_roles` update
  - [x]3.3 Verify `UserResponse` already includes `wow_roles` field (it should from the User model's JSONB column)

- [x] Task 4: Frontend — API client types (AC: 2, 3, 5)
  - [x]4.1 Add `required_roles?: Record<string, number> | null` and `filled_roles?: Record<string, number> | null` to `QueueOrder` interface in `orders.ts`
  - [x]4.2 Add same fields to `RecommendedOrder` interface
  - [x]4.3 Add `wow_roles?: string[] | null` to `User` type in `auth.ts` (if not already present)
  - [x]4.4 Add `wow_roles?: string[]` to `updateMe()` params type

- [x] Task 5: Frontend — WoW role selector on Settings page (AC: 5)
  - [x]5.1 Add "WoW Roles" section to Settings page for booster-role users
  - [x]5.2 Render checkboxes: Tank, Healer, Melee DPS (`mdps`), Ranged DPS (`rdps`)
  - [x]5.3 Wire selection state to `authApi.updateMe({ wow_roles: [...] })` on save
  - [x]5.4 Pre-populate checkboxes from `user.wow_roles` on page load

- [x] Task 6: Frontend — role display on recommendations and queue (AC: 2, 3)
  - [x]6.1 Update `RecommendedOrders.tsx` to show role requirements as small pills when `required_roles` is present
  - [x]6.2 Show fill status badge (e.g., "2/5 filled") on group content orders
  - [x]6.3 Update `QueueOrderDetail` in `QueuePage.tsx` to show required roles and fill status for multi-booster orders

- [x] Task 7: Backend tests (AC: 1, 2, 3, 4, 5)
  - [x]7.1 Unit tests for `_role_match_score()`: booster matches role → 1.0; no match → 0.0; no template → 1.0; no wow_roles + template → 0.0; dps↔mdps/rdps mapping
  - [x]7.2 Unit tests for `_compute_filled_roles()`: empty list, mixed statuses, multiple roles
  - [x]7.3 Integration test: booster with matching role gets higher recommendation score than non-matching booster
  - [x]7.4 Integration test: booster with no wow_roles gets role_match=0.0 for group orders
  - [x]7.5 Integration test: non-group orders (no role_template) unaffected (role_match=1.0)
  - [x]7.6 Integration test: `required_roles` and `filled_roles` appear in queue/recommended responses
  - [x]7.7 Integration test: `PATCH /auth/me` with `wow_roles` validates and persists
  - [x]7.8 Integration test: `PATCH /auth/me` rejects invalid role values

- [x] Task 8: Frontend Playwright tests (AC: 2, 3, 5)
  - [x]8.1 Test: WoW role checkboxes render on Settings page for booster users
  - [x]8.2 Test: "Role Match" reason badge appears on recommendations with role matches
  - [x]8.3 Test: fill status badge renders for group content orders
  - [x]8.4 Test: required roles pills render on recommended orders

## Dev Notes

### Role Match Scoring Algorithm

**New sixth factor added to existing weighted composite (FR32 from PRD):**

| Factor | Old Weight | New Weight | Source | Score Range |
|--------|-----------|-----------|--------|-------------|
| Specialty match | 0.30 | **0.25** | Derived from completed order history | 0.0-1.0 |
| Rating | 0.25 | **0.20** | `User.average_rating` normalized | 0.0-1.0 |
| Workload | 0.20 | 0.20 | Active OrderBooster count | 0.0-1.0 |
| Availability | 0.15 | 0.15 | `User.is_available` boolean | 0.0 or 1.0 |
| Response time | 0.10 | 0.10 | Avg invite→accept minutes | 0.0-1.0 |
| **Role match** | — | **0.10** | Booster wow_roles vs order role_template | 0.0 or 1.0 |

**`_role_match_score()` logic:**

```python
def _role_match_score(
    booster_wow_roles: list[str] | None,
    role_template: dict[str, int] | None,
    filled_roles: dict[str, int] | None,
) -> float:
    # No role template → non-group order → neutral (no penalty)
    if not role_template:
        return 1.0

    # Booster has no roles configured → can't match group content
    if not booster_wow_roles:
        return 0.0

    # Compute unfilled roles
    unfilled: dict[str, int] = {}
    for role, count in role_template.items():
        filled = (filled_roles or {}).get(role, 0)
        remaining = count - filled
        if remaining > 0:
            unfilled[role] = remaining

    # All roles filled → no match possible
    if not unfilled:
        return 0.0

    # Check if booster matches any unfilled role
    # CRITICAL: role_template uses "dps" but BoosterRole uses "mdps"/"rdps"
    booster_set = set(booster_wow_roles)
    for role in unfilled:
        if role in booster_set:
            return 1.0
        # "dps" in template matches "mdps" or "rdps" in booster roles
        if role == "dps" and ("mdps" in booster_set or "rdps" in booster_set):
            return 1.0

    return 0.0  # Booster's roles don't match any unfilled position
```

**`_compute_filled_roles()` logic:**

```python
def _compute_filled_roles(order_boosters: list) -> dict[str, int]:
    """Count accepted/active OrderBooster records by role."""
    filled: dict[str, int] = {}
    for ob in order_boosters:
        if ob.status in (OrderBoosterStatus.ACCEPTED, OrderBoosterStatus.ACTIVE):
            role_val = ob.role.value if ob.role else None
            if role_val:
                filled[role_val] = filled.get(role_val, 0) + 1
    return filled
```

### Critical Role Name Mapping

The system has two role vocabularies that MUST be mapped:

| Context | Values | Where |
|---------|--------|-------|
| `Service.role_template` / `Order.role_template_override` (JSONB keys) | `"tank"`, `"healer"`, `"dps"` | Generic WoW group roles |
| `BoosterRole` enum / `User.wow_roles` (JSONB array) | `"lead"`, `"tank"`, `"healer"`, `"mdps"`, `"rdps"` | Specific booster capabilities |
| `OrderBooster.role` (enum column) | `BoosterRole.LEAD`, `.TANK`, `.HEALER`, `.MDPS`, `.RDPS` | Assigned role per order |

**Mapping rule:** `"dps"` in role_template matches either `"mdps"` or `"rdps"` in booster wow_roles. `"tank"` and `"healer"` map directly. `"lead"` has no template equivalent (assigned by admin, not matched).

### Critical Implementation Constraints

**NO migration needed.** All required columns already exist:
- `users.wow_roles` — JSONB, added in migration `002_multi_booster`
- `services.role_template` — JSONB, added in migration `002_multi_booster`
- `orders.role_template_override` — JSONB, added in migration `002_multi_booster`
- `order_boosters.role` — `BoosterRole` enum, added in migration `002_multi_booster`
- `order_boosters.status` — `OrderBoosterStatus` enum, added in migration `002_multi_booster`

**Effective role template per order:** `order.role_template_override or (order.service.role_template if order.service else None)`. The override takes precedence.

**Eager loading change:** `_fetch_queue_orders()` currently only `selectinload(Order.service)`. Must ADD `selectinload(Order.order_boosters)` to load booster assignments for fill calculation. Both are needed — do not replace, add alongside.

**`UserSelfUpdate` validation for wow_roles:** Constrain to `BoosterRole` enum values: `["tank", "healer", "mdps", "rdps", "lead"]`. Use `@field_validator('wow_roles')` with `@classmethod`. Max 5 entries (one per role). Reject duplicates.

**Performance budget:** `_role_match_score()` is O(roles * booster_roles) per order — trivial (max 5x5). `_compute_filled_roles()` is O(order_boosters) per order — trivial (max ~10). The `selectinload(Order.order_boosters)` adds one additional SQL query (batch load) to `_fetch_queue_orders()` — acceptable.

**Datetime handling:** No datetime fields involved in this story. No `_utc_now_naive()` concerns.

### Frontend Integration

**Settings page modification (`frontend/src/pages/Settings.tsx`):**
- Add a "WoW Roles" section below existing profile fields, conditional on user having booster role
- Checkboxes (not radio — boosters can have multiple roles): Tank, Healer, Melee DPS, Ranged DPS
- Map display names to values: Tank→`"tank"`, Healer→`"healer"`, Melee DPS→`"mdps"`, Ranged DPS→`"rdps"`
- Do NOT show "Lead" — lead is assigned by admin during multi-booster assembly, not self-selected
- Pre-populate from `user.wow_roles` on mount
- Save on existing "Save" button alongside other profile fields
- Style: Tailwind checkboxes with `text-wow-gold` accent color

**RecommendedOrders component modification (`frontend/src/components/booster/RecommendedOrders.tsx`):**
- "Role Match" reason badge appears automatically from backend `reasons` array — no special handling needed
- Add optional role requirement pills when `required_roles` is present: small `bg-gray-700/50 text-xs px-2 py-0.5 rounded-full` badges showing role names
- Add fill status badge when `required_boosters > 1` and `filled_roles` present: e.g., "2/5 filled"
- Role icon mapping (text-based, no images): Tank→shield emoji or "Tank", Healer→"Healer", DPS→"DPS"

**QueuePage modification (`frontend/src/pages/booster/QueuePage.tsx`):**
- In `QueueOrderDetail` component (the expandable detail panel), add a "Roles Required" row when `required_roles` is not null
- Show each role with count: "Tank x1, Healer x1, DPS x2"
- Show fill status: "2/4 slots filled" with breakdown of which roles are taken

**Type updates (`frontend/src/services/api/orders.ts`):**
```typescript
export interface QueueOrder {
  // ... existing fields ...
  required_roles?: Record<string, number> | null;
  filled_roles?: Record<string, number> | null;
}

export interface RecommendedOrder {
  // ... existing fields ...
  required_roles?: Record<string, number> | null;
  filled_roles?: Record<string, number> | null;
}
```

**Auth type updates (`frontend/src/services/api/auth.ts`):**
- Verify `User` type includes `wow_roles?: string[] | null`
- Add `wow_roles?: string[]` to `updateMe()` data parameter type

**Component file structure:**
```
frontend/src/pages/Settings.tsx                          (MODIFY — add WoW roles section)
frontend/src/components/booster/RecommendedOrders.tsx    (MODIFY — add role pills + fill status)
frontend/src/pages/booster/QueuePage.tsx                 (MODIFY — add roles in detail panel)
frontend/src/services/api/orders.ts                      (MODIFY — add required_roles, filled_roles types)
frontend/src/services/api/auth.ts                        (MODIFY — add wow_roles to User + updateMe)
frontend/src/services/api.ts                             (MODIFY — export updated types if needed)
```

### Project Structure Notes

- Backend scoring extension in `backend/app/services/recommendation_service.py` follows existing pure function + async helper pattern established in 3.9
- Schema additions in `backend/app/schemas/order.py` follow existing `QueueOrderResponse` field pattern
- Auth endpoint extension in `backend/app/routers/auth.py` follows existing `UserSelfUpdate` pattern — add field + validator
- User schema in `backend/app/schemas/user.py` — check `UserSelfUpdate` class location and pattern
- Frontend Settings page follows existing checkbox/toggle patterns already in Settings.tsx
- Test files extend existing `test_recommendations.py` (backend) and `recommendations.spec.ts` (frontend)

### References

- [Source: _bmad-output/planning-artifacts/prd.md — FR32] Role-based matching for group content
- [Source: _bmad-output/planning-artifacts/epics.md — Epic 3, Story 3.10] Acceptance criteria and story definition
- [Source: _bmad-output/planning-artifacts/architecture.md — Data Architecture] Basis points and integer gold patterns
- [Source: _bmad-output/project-context.md — Rules 1-78] All project conventions and anti-patterns
- [Source: backend/app/services/recommendation_service.py] Existing scoring algorithm to extend
- [Source: backend/app/models/user.py:84-85] `wow_roles` JSONB column definition
- [Source: backend/app/models/order.py:197-203] `role_template_override` JSONB, `required_boosters`, `assembly_status`
- [Source: backend/app/models/order.py:50-56] `BoosterRole` enum: lead, tank, healer, mdps, rdps
- [Source: backend/app/models/order.py:265-267] `OrderBooster.role` column (BoosterRole enum)
- [Source: backend/app/models/service.py:51-52] `Service.role_template` JSONB, `default_boosters_required`
- [Source: backend/app/routers/orders.py:250-266] `_fetch_queue_orders()` — must add selectinload for order_boosters
- [Source: backend/app/routers/orders.py:307-329] `GET /orders/recommended` endpoint
- [Source: backend/app/routers/auth.py] `PATCH /auth/me` — extend UserSelfUpdate
- [Source: backend/app/schemas/order.py:325-344] `QueueOrderResponse` — add required_roles, filled_roles
- [Source: backend/app/schemas/order.py:444-466] `RecommendedOrderResponse` — add required_roles, filled_roles
- [Source: frontend/src/pages/Settings.tsx] Settings page — add WoW roles selector
- [Source: frontend/src/components/booster/RecommendedOrders.tsx] Recommendations UI — add role pills
- [Source: frontend/src/pages/booster/QueuePage.tsx] Queue page — add roles in detail panel

### Previous Story Intelligence (from 3.9)

**Patterns established that MUST be followed:**
- SQL-level aggregation only — no Python loops over full DB record sets (small in-memory loops for OrderBooster records per order are acceptable since they're eagerly loaded and small)
- Naive UTC datetimes throughout (`_utc_now_naive()`) — not relevant to this story but don't introduce tz-aware datetimes
- Pydantic schemas with `ConfigDict(from_attributes=True)` where applicable
- Export pattern: named export at end of file, not inline `export default function`
- TanStack Query with explicit `staleTime` and `refetchInterval`
- Framer Motion `containerVariants`/`itemVariants` for stagger animations
- Loading skeletons with `animate-pulse` for all async data sections
- Reason tags as `bg-gray-700/50 text-xs px-2 py-0.5 rounded-full` pills

**Problems from 3.9 to avoid:**
- `decimal.Decimal / float` TypeError — PostgreSQL `func.avg()` returns Decimal, need explicit `float()` cast
- Playwright `getByText()` strict mode — use `.first()` when text may appear in multiple elements
- Mock data in Playwright tests must match backend output format exactly

**Code review patterns from 3.9 to pre-apply:**
- Extract shared components when 3+ components share identical logic
- Tighten test assertions (verify value ranges, not just existence)
- Remove redundant type imports/annotations when TypeScript can infer
- Shared queue helpers (`_fetch_queue_orders`, `_build_queue_fields`) already extracted — extend, don't duplicate

### Git Intelligence

**Recent commit pattern (stories 3.1-3.9):**
- Single commit per story: `feat: implement story X.Y — <title> with code review fixes`
- All changes in one commit (backend + frontend + tests + story file + sprint-status)
- Files changed in 3.9: 11 files total

**Established file modification pattern for this story:**
- `backend/app/services/recommendation_service.py` — extend with role match scoring
- `backend/app/routers/orders.py` — extend `_fetch_queue_orders()` and `_build_queue_fields()`
- `backend/app/routers/auth.py` — extend `PATCH /auth/me`
- `backend/app/schemas/order.py` — add fields to existing response schemas
- `backend/app/schemas/user.py` — extend `UserSelfUpdate`
- `backend/tests/test_recommendations.py` — add role match tests
- `frontend/src/services/api/orders.ts` — add types
- `frontend/src/services/api/auth.ts` — add wow_roles type
- `frontend/src/pages/Settings.tsx` — add WoW roles selector
- `frontend/src/components/booster/RecommendedOrders.tsx` — add role pills
- `frontend/src/pages/booster/QueuePage.tsx` — add roles in detail panel
- `frontend/tests/recommendations.spec.ts` — add role match tests

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
- Fixed Playwright strict mode violation: `getByText('WoW Roles')` matched heading + description paragraph — switched to `getByRole('heading', { name: 'WoW Roles' })`

### Completion Notes List
- Added 6th scoring factor `role_match` (weight 0.10) to the recommendation engine, rebalancing specialty (0.30→0.25) and rating (0.25→0.20)
- `_role_match_score()` handles critical dps↔mdps/rdps mapping between Service.role_template and BoosterRole enum
- `_compute_filled_roles()` counts accepted/active OrderBooster records by role
- Queue and recommendation responses now include `required_roles` and `filled_roles` for group content visibility
- `_fetch_queue_orders()` now eagerly loads `Order.order_boosters` alongside `Order.service`
- `UserSelfUpdate` extended with `wow_roles` field with strict validation (BoosterRole enum values only, max 5, no duplicates)
- Settings page shows WoW Roles checkboxes for booster/admin users with pre-populated state
- RecommendedOrders shows role requirement pills and fill status for group orders
- QueueOrderDetail shows roles required breakdown with per-role fill counts
- 9 new unit tests (TestRoleMatchScore, TestComputeFilledRoles) + 6 integration tests + 4 Playwright tests
- No database migration needed — all columns exist from migration 002_multi_booster
- No regressions: 127 Playwright tests pass (was 123, +4 new)

### Change Log
- 2026-03-03: Implemented story 3.10 — role-based matching for group content with scoring engine extension, API response updates, booster self-service configuration, and comprehensive tests

### File List
- `backend/app/services/recommendation_service.py` (MODIFIED) — Added `_role_match_score()`, `_compute_filled_roles()`, `WEIGHT_ROLE_MATCH`, rebalanced weights, updated scoring pipeline
- `backend/app/routers/orders.py` (MODIFIED) — Added `selectinload(Order.order_boosters)`, `required_roles`/`filled_roles` in `_build_queue_fields()`
- `backend/app/schemas/order.py` (MODIFIED) — Added `required_roles`/`filled_roles` to QueueOrderResponse and RecommendedOrderResponse
- `backend/app/schemas/user.py` (MODIFIED) — Added `wow_roles` with strict `@field_validator` to UserSelfUpdate
- `backend/app/routers/auth.py` (MODIFIED) — Added `wow_roles` handling in PATCH /auth/me
- `backend/tests/test_recommendations.py` (MODIFIED) — Added TestRoleMatchScore (9 tests), TestComputeFilledRoles (4 tests), TestWowRolesEndpoint (4 tests), updated composite score tests for rebalanced weights, integration tests for queue role data
- `frontend/src/services/api/orders.ts` (MODIFIED) — Added `required_roles`/`filled_roles` to QueueOrder and RecommendedOrder
- `frontend/src/services/api/auth.ts` (MODIFIED) — Added `wow_roles` to User type and updateMe params
- `frontend/src/pages/Settings.tsx` (MODIFIED) — Added WoW Roles section with checkboxes for booster users
- `frontend/src/components/booster/RecommendedOrders.tsx` (MODIFIED) — Added role requirement pills and fill status badge
- `frontend/src/pages/booster/QueuePage.tsx` (MODIFIED) — Added roles required display with fill counts in QueueOrderDetail
- `frontend/tests/recommendations.spec.ts` (MODIFIED) — Added 4 new tests: role match badge, fill status, role pills, Settings WoW roles
- `_bmad-output/implementation-artifacts/sprint-status.yaml` (MODIFIED) — Story status updated
- `_bmad-output/implementation-artifacts/3-10-role-based-matching-for-group-content.md` (MODIFIED) — Story file completed
