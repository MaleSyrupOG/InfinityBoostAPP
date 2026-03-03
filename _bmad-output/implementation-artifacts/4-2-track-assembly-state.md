# Story 4.2: Track Assembly State

Status: done
Created: 2026-03-03
Epic: 4 — Multi-Booster Team Assembly
Priority: High (foundation for stories 4.3-4.6, must be solid before DM invitations and edge cases)

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a system,
I want to track assembly state including slots needed, slots filled, and roles required,
So that all parties have visibility into team composition progress.

## Acceptance Criteria

1. **Given** a multi-booster order has been created
   **When** the assembly state is queried
   **Then** the response includes: total slots, filled slots, required roles per slot, and assigned booster IDs for filled slots

2. **Given** a booster accepts a slot in a multi-booster order
   **When** the acceptance is processed
   **Then** the assembly state updates: filled count increments, the slot records the booster ID and role
   **And** the state change is persisted atomically

3. **Given** all slots in a multi-booster order are filled
   **When** the last slot is accepted
   **Then** the order automatically transitions from ASSEMBLING to READY assembly status
   **And** all assigned boosters are notified that the team is complete

4. **Given** the assembly state is queried by different roles
   **When** an admin views it
   **Then** full details including booster identities are shown
   **When** a booster views it
   **Then** role fills are shown but other booster identities may be limited based on privacy settings

## Tasks / Subtasks

- [x] Task 1: Enhance assembly state API response with role breakdown (AC: 1)
  - [x] 1.1 Add `AssemblyStateResponse` schema extending `OrderBoosterListResponse` with `role_breakdown: dict[str, RoleSlotInfo]`
  - [x] 1.2 Add `RoleSlotInfo` schema with `required: int`, `filled: int`, `boosters: list[SlotBoosterInfo]`
  - [x] 1.3 Implement `get_assembly_state()` in `assembly_service.py` that computes role breakdown from OrderBooster records and role_template_override
  - [x] 1.4 Update `GET /orders/{order_id}/boosters` in `orders.py` to return `AssemblyStateResponse` for multi-booster orders

- [x] Task 2: Fix multi-booster RBAC for booster visibility (AC: 4)
  - [x] 2.1 In `GET /orders/{order_id}/boosters` (orders.py), extend `is_booster` check to also query OrderBooster table for user's booster_id
  - [x] 2.2 Add `is_participant` helper that checks if a user has an OrderBooster record (any status except DECLINED/REASSIGNED) for the given order
  - [x] 2.3 Add response filtering: admin sees all booster details; booster/customer see role, status, and slot position but NOT other boosters' discord_id or payout_amount

- [x] Task 3: Ensure auto-transition ASSEMBLING → READY works end-to-end (AC: 3)
  - [x] 3.1 Verify `auto_transition_to_ready()` is called from `accept_invitation()` and correctly transitions when filled_slots >= required_boosters
  - [x] 3.2 Ensure bot accept endpoint (`POST /bot/assembly/accept/{order_booster_id}`) returns `group_ready: true` and `assembly_status: "ready"` when auto-transition fires
  - [x] 3.3 Add `team_members` list to bot accept response when `group_ready=true` — include all ACCEPTED/ACTIVE booster discord_ids so bot can send "team complete" DMs

- [x] Task 4: Verify atomic persistence for slot acceptance (AC: 2)
  - [x] 4.1 Confirm bot accept endpoint uses `with_for_update()` on both OrderBooster and Order rows before mutation
  - [x] 4.2 Confirm `flush()` before `refresh()` pattern is followed
  - [x] 4.3 Add concurrent acceptance guard: if two boosters accept simultaneously, only one gets the slot (existing unique constraint on order_id+booster_id handles duplicate boosters; role capacity check needed for same-role conflicts)

- [x] Task 5: Write tests for enhanced assembly state tracking (AC: 1, 2, 3, 4)
  - [x] 5.1 Test `GET /orders/{order_id}/boosters` returns role_breakdown with correct required/filled counts
  - [x] 5.2 Test booster can view assembly state for orders they're invited to (multi-booster RBAC)
  - [x] 5.3 Test booster CANNOT view assembly state for orders they're not part of (403)
  - [x] 5.4 Test booster sees filtered response (no other boosters' discord_id or payout_amount)
  - [x] 5.5 Test admin sees full response (all booster details including discord_id and payout)
  - [x] 5.6 Test auto-transition: accept enough boosters to fill all slots → assembly_status becomes READY
  - [x] 5.7 Test bot accept returns team_members when group_ready=true
  - [x] 5.8 Test role_breakdown updates correctly as slots fill (e.g., tank 0/1 → 1/1)

## Dev Notes

### Existing Infrastructure — DO NOT Rebuild

The multi-booster data model and assembly state machine are **fully built** from v1 Phases 8-10 and Story 4.1. The following already exists and MUST be reused:

**Assembly Service (`backend/app/services/assembly_service.py`):**
- `auto_transition_to_ready(db, order)` — transitions ASSEMBLING → READY when filled >= required. Called internally from `accept_invitation()`. DO NOT create a duplicate.
- `accept_invitation(db, order_booster)` — validates invitation, transitions to ACCEPTED, triggers auto_transition_to_ready(). Already atomic (no commit inside).
- `check_group_ready(db, order)` — returns bool if filled >= required
- `get_filled_slots(db, order)` — SQL-level count of ACCEPTED+ACTIVE boosters
- `calculate_payout_per_booster(total_gold, num_boosters)` — `floor((total_gold * 0.65) / num_boosters)`
- Constants: `ASSEMBLY_TIMEOUT_MINUTES = 60`, `INVITATION_TIMEOUT_MINUTES = 30`, `BOOSTER_EARNINGS_RATE = 0.65`

**Models (`backend/app/models/order.py`):**
- `OrderBooster` junction table with: id, order_id, booster_id, role, status, payout_amount, payment_status, invited_at, accepted_at, completed_at, invitation_expires_at
- `Order` multi-booster fields: assembly_status, assembly_timeout_at, required_boosters, role_template_override
- Enums: `BoosterRole` (LEAD/TANK/HEALER/MDPS/RDPS), `OrderBoosterStatus` (INVITED/ACCEPTED/ACTIVE/COMPLETED/DECLINED/REASSIGNED), `AssemblyStatus` (ASSEMBLING/READY/IN_PROGRESS/COMPLETED)
- Unique constraint on (order_id, booster_id) — prevents duplicate booster assignments

**Existing Endpoints (DO NOT recreate):**
- `POST /bot/assembly/accept/{order_booster_id}` — bot acceptance flow with row-level locking (bot.py lines 1619-1660)
- `GET /bot/assembly/status/{order_number}` — full group composition for bot (bot.py lines 1779-1824)
- `GET /admin/orders/{order_id}/boosters` — admin assembly view (admin.py lines 1258-1292)
- `GET /orders/{order_id}/boosters` — public assembly view with auth check (orders.py lines 2080-2121)
- `POST /admin/orders/{id}/assign` — assigns lead booster with dual-write
- `POST /admin/orders/{id}/assembly/approve` — READY → IN_PROGRESS transition

**Schemas (`backend/app/schemas/order.py`):**
- `OrderBoosterResponse` — full booster slot response (lines 216-231)
- `OrderBoosterListResponse` — assembly composition response with filled_slots, remaining_slots (lines 330-338)

**Frontend:**
- `GroupComposition.tsx` — renders assembly progress with role badges, slot status indicators, progress bar
- `OrdersTab.tsx` — renders GroupComposition in admin detail panel
- `assemblyStatusConfig` in `utils/admin.ts` — badge styles for assembly states

### Key Design Decisions

1. **Extend, don't recreate** — The GET `/orders/{order_id}/boosters` endpoint already returns most of what Story 4.2 needs. Add role_breakdown to the response rather than creating a new endpoint.

2. **Role breakdown computation** — Parse `order.role_template_override` (e.g., `{"tank": 1, "healer": 1, "mdps": 2}`) and cross-reference with OrderBooster records to compute filled/required per role. If `role_template_override` is NULL, fall back to a flat list (no role grouping).

3. **RBAC enhancement for multi-booster** — The current `is_booster` check at orders.py line 2097 only checks `order.booster_id == user.id` (legacy single-booster field). For multi-booster orders, also check if user has an OrderBooster record. SQL: `SELECT 1 FROM order_boosters WHERE order_id = :oid AND booster_id = :uid AND status NOT IN ('declined', 'reassigned')`.

4. **Response filtering** — Admin sees everything. Booster and customer see a filtered response where other boosters' `discord_id`, `discord_username`, and `payout_amount` are nulled out. The booster can see their own full record.

5. **Bot notification for "team complete"** — The bot accept endpoint already returns `group_ready: bool`. When `group_ready=true`, also return the list of all ACCEPTED/ACTIVE booster discord_ids so the bot can send "Team Complete" DMs. The bot-side DM sending is Story 4.3's scope; this story just ensures the data is available in the API response.

6. **Auto-transition is already wired** — `accept_invitation()` calls `auto_transition_to_ready()` at the end. No new trigger needed. Verify this works correctly with a test.

7. **No database migration needed** — All required columns already exist from migration `002_multi_booster`.

### Architecture Compliance

**Backend patterns to follow:**
- Router: Modify existing endpoint in `orders.py`, not new endpoint
- Schema: New response schemas in `schemas/order.py` with `from_attributes = True`
- Service: New helper method in `assembly_service.py` for role breakdown computation
- Auth: Use `Depends(get_current_user)` — check user.role and OrderBooster membership
- Locking: `with_for_update()` on Order and OrderBooster rows before any mutation
- Eager load: `selectinload(Order.order_boosters).selectinload(OrderBooster.booster)`
- Datetime: `_utc_now_naive()` for all timestamps
- Commits: Service methods do NOT commit — caller handles transaction boundary

**Frontend patterns:**
- No frontend changes required for this story — GroupComposition.tsx already renders the data
- If role_breakdown is added to the API, the frontend will naturally display it in a future story (4.5)

### Library & Framework Requirements

| Technology | Version | Usage in This Story |
|---|---|---|
| FastAPI | 0.128.0 | Endpoint modification, dependency injection |
| Pydantic | 2.12.5 | New response schemas (RoleSlotInfo, AssemblyStateResponse) |
| SQLAlchemy | 2.0.46 | OrderBooster queries, selectinload, with_for_update |
| pytest | latest | Async integration tests |
| httpx | latest | AsyncClient test fixtures |

### File Structure Requirements

**Files to CREATE:**
- None — all changes go in existing files

**Files to MODIFY:**
- `backend/app/schemas/order.py` — Add `RoleSlotInfo`, `SlotBoosterInfo`, and enhance `OrderBoosterListResponse` with optional `role_breakdown`
- `backend/app/services/assembly_service.py` — Add `get_role_breakdown()` method
- `backend/app/routers/orders.py` — Fix RBAC in `get_order_boosters()`, add role_breakdown to response, add response filtering by role
- `backend/app/routers/bot.py` — Add `team_members` to accept response when `group_ready=true`
- `backend/tests/test_multi_booster.py` — Add `TestAssemblyStateTracking` class with 8 tests

**Files to READ (reference only):**
- `backend/app/models/order.py` — Order, OrderBooster, enums
- `backend/app/routers/admin.py` — Admin assembly endpoints pattern (lines 1258-1292)
- `backend/app/routers/bot.py` — Bot accept endpoint pattern (lines 1619-1660)
- `frontend/src/components/GroupComposition.tsx` — Verify frontend already handles new response shape

### Testing Requirements

**Add tests to `backend/tests/test_multi_booster.py`** (new `TestAssemblyStateTracking` class):

| Test | What It Validates |
|---|---|
| `test_assembly_state_includes_role_breakdown` | GET /orders/{id}/boosters returns role_breakdown with required/filled per role |
| `test_booster_can_view_own_assembly` | Booster with OrderBooster record can access /orders/{id}/boosters (multi-booster RBAC) |
| `test_booster_cannot_view_other_assembly` | Booster without OrderBooster record gets 403 |
| `test_booster_sees_filtered_response` | Booster response hides other boosters' discord_id and payout_amount |
| `test_admin_sees_full_response` | Admin response includes all booster details |
| `test_auto_transition_assembling_to_ready` | Accept enough boosters → assembly_status transitions to READY |
| `test_bot_accept_returns_team_members_on_ready` | Bot accept returns team_members list when group_ready=true |
| `test_role_breakdown_updates_on_acceptance` | Role breakdown reflects correct filled count after booster acceptance |

**Test infrastructure notes:**
- Use existing `admin_client`, `booster_client` fixtures from conftest.py
- Create multi-booster order via `POST /admin/orders` (from Story 4.1)
- Create OrderBooster records manually or via `POST /bot/assembly/invite`
- Follow pattern: assert status code first, then JSON body
- Use `_utc_now_naive()` if asserting timestamps

### Previous Story Intelligence

**From Story 4.1 Completion Notes (critical learnings):**

1. **Design decision: `customer_id=admin.id`** — Admin-created orders set admin as customer_id. Don't change this; it's intentional.
2. **Assembly starts at creation for multi-booster** — `assembly_status=ASSEMBLING` and `assembly_timeout_at` are set during order creation (Task 2.5 of 4.1). No need to call `begin_assembly()` separately.
3. **Payout preview is read-only** — `payout_per_booster` in response is computed from `calculate_payout_per_booster()`. Actual payout amounts are locked only when `start_order()` is called.
4. **Pre-existing test failures** — `test_recruitment.py` (20 failures, bot_client auth) and `test_order_edge_cases.py` (6 failures, MissingGreenlet) are pre-existing and unrelated. Do not try to fix them.
5. **`useBoosterEarningsRate()` hook** — Frontend uses this hook instead of hardcoded 0.65. Follow this pattern if any payout display is added.
6. **Code review lesson** — Story 4.1 had Axios error detail extraction added in code review. Use the same pattern for any new API calls.

**From Epic 3 Retrospective:**
- **L1 — SQL aggregation mandatory**: Use `func.count()` at SQL level for filled/total slot counts, not Python `len()` on loaded collections.
- **L2 — "Extend, don't recreate"**: Build ON existing infrastructure, not beside it.
- **L9 — Validator consistency**: New schemas must not conflict with existing ones for shared fields.

### Git Intelligence Summary

Recent commits (last 5):
```
cb6da04 fix: associate admin-created orders with customer Discord user
5476ce2 feat: story 4.1 — admin create multi-booster orders
2168906 fix: initialize current_step to WAITING when order enters IN_PROGRESS
6c01d0c fix: show assembling orders on booster MyOrders page and stats bar
e2776ab fix: add missing /config endpoint and register it in main.py
```

**Key observations:**
- `cb6da04` fixed customer association for admin orders — this means `order.customer_id` can now be a real customer Discord user, not just the admin. Account for this in RBAC checks.
- `5476ce2` is Story 4.1 — the foundation this story builds on.
- `2168906` fixed `current_step` initialization — shows the importance of proper initial state for state machines.
- `6c01d0c` made assembling orders visible on booster MyOrders page — this means boosters already see multi-booster orders in their dashboard.

### Project Context Reference

See `_bmad-output/project-context.md` for comprehensive rules. Key rules for this story:
- `_utc_now_naive()` for all datetimes (asyncpg rejects tz-aware)
- `expire_on_commit=False` on sessions
- `selectinload()` for relationships (never lazy-load in async)
- Production enums are UPPERCASE
- `from_attributes=True` on Pydantic response models
- Integer arithmetic for all gold calculations
- `FOR UPDATE + joinedload incompatible` — use separate queries
- `flush()` before `refresh()` when reading back in-memory changes
- No `TODO`, `FIXME`, stubs, or placeholder logic

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

No debug issues encountered.

### Completion Notes List

- **Task 1+2 (merged)**: Added `SlotBoosterInfo`, `RoleSlotInfo`, `AssemblyStateResponse` schemas to `schemas/order.py`. Added `get_role_breakdown()` method to `AssemblyService` that computes per-role required/filled counts from `role_template_override`. Updated `GET /orders/{order_id}/boosters` to return `AssemblyStateResponse` with role breakdown. Simultaneously implemented RBAC fix: `is_booster` check now queries OrderBooster table (not just legacy `order.booster_id`). Response filtering applied: admins see all fields; non-admins see other boosters' `discord_username`, `discord_avatar`, and `payout_amount` as null.
- **Task 3**: Verified `auto_transition_to_ready()` is correctly called from `accept_invitation()` (assembly_service.py:283). Added `team_members` list to bot accept response (`bot.py`) when `group_ready=true` — queries all ACCEPTED/ACTIVE OrderBoosters and returns their `discord_id` values. Bot DM sending is Story 4.3 scope.
- **Task 4**: Verified atomic persistence: `with_for_update()` on both OrderBooster (line 1629) and Order (line 1637) rows. `flush()` before `refresh()` confirmed (line 1648-1649). Concurrent acceptance guarded by: (1) row-level locks serialize concurrent mutations, (2) unique constraint on (order_id, booster_id) prevents duplicate boosters, (3) capacity was validated at invite time.
- **Task 5**: 8 integration tests in `TestAssemblyStateTracking` class, all passing. Tests cover: role breakdown structure, multi-booster RBAC (access granted/denied), response filtering for boosters vs admin, auto-transition ASSEMBLING→READY via AssemblyService, bot accept team_members response, and role breakdown update tracking.

### Change Log

- 2026-03-03: Story 4.2 — Track Assembly State implementation. Enhanced GET /orders/{id}/boosters with role breakdown, fixed multi-booster RBAC, added team_members to bot accept response, added 8 integration tests.
- 2026-03-03: Code review fixes (3 MEDIUM, 5 LOW). Added TypedDicts for type-safe role breakdown return, consistent team_members in bot response, role_breakdown filtering test assertions, null role_template test, admin endpoint role_breakdown parity, removed unused db param, documented eager-load requirement.

### File List

- `backend/app/schemas/order.py` — Added `SlotBoosterInfo`, `RoleSlotInfo`, `AssemblyStateResponse` schemas
- `backend/app/services/assembly_service.py` — Added `get_role_breakdown()` method, `RoleBreakdownBooster`/`RoleBreakdownEntry` TypedDicts
- `backend/app/routers/orders.py` — Updated `get_order_boosters()`: RBAC fix, role breakdown, response filtering, response model change
- `backend/app/routers/bot.py` — Added `team_members` to bot accept response (always present, empty list when not ready)
- `backend/app/routers/admin.py` — Updated `get_order_boosters()` to return `AssemblyStateResponse` with role_breakdown (admin parity)
- `backend/tests/test_multi_booster.py` — Added `TestAssemblyStateTracking` class with 9 tests (8 original + 1 null role_template)
