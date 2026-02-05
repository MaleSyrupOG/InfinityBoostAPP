# Phase 8 Plan 03: Dual-Write & Assembly Endpoints Summary

**One-liner:** Dual-write booster assignment across bot/admin/orders routers, assembly approve endpoint with group readiness check, and order completion cascade to OrderBooster records

## Execution Details

| Task | Name | Commit | Duration |
|------|------|--------|----------|
| 1 | Dual-write in bot end-roll and admin assign, with assembly approve | b15e356 | ~2.5 min |
| 2 | Dual-write in orders update, boosters endpoint, and completion cascade | cc01623 | ~2.3 min |

**Total Duration:** ~4.8 min
**Completed:** 2026-02-05

## What Was Built

### Bot Router (bot.py)
- `bot_end_roll` now creates an `OrderBooster` record with `role=LEAD`, `status=ACTIVE` alongside the existing `Order.booster_id` assignment
- Multi-booster orders (`required_boosters > 1`) enter ASSEMBLING state via `AssemblyService.begin_assembly()` instead of going directly to IN_PROGRESS
- Single-booster orders maintain existing direct-to-IN_PROGRESS behavior
- All `datetime.now(timezone.utc)` usages replaced with `_utc_now_naive()` (6 instances fixed)

### Admin Router (admin.py)
- `assign_booster` now creates an `OrderBooster` record with `role=LEAD`, `status=ACTIVE` alongside the existing `Order.booster_id` assignment
- Multi-booster orders enter assembly flow; single-booster orders go to IN_PROGRESS as before
- New `POST /admin/orders/{order_id}/assembly/approve` endpoint: validates `assembly_status == READY`, verifies group is full via `check_group_ready`, transitions to IN_PROGRESS via `AssemblyService.transition_assembly`
- New `GET /admin/orders/{order_id}/boosters` endpoint: returns `OrderBoosterListResponse` with filled_slots and remaining_slots counts
- `datetime.now(timezone.utc).replace(tzinfo=None)` in `record_transaction` replaced with `_utc_now_naive()`

### Orders Router (orders.py)
- `update_order` dual-writes to `OrderBooster` when admin sets `booster_id`, with `assembly_status=ASSEMBLING` for multi-booster orders
- `update_order` completion handler cascades to OrderBooster: ACCEPTED/ACTIVE -> COMPLETED (with `completed_at`), INVITED -> DECLINED
- `complete_order` also cascades to OrderBooster with same terminal state logic
- `end_roll` now dual-writes to OrderBooster (deviation: critical missing path)
- New `GET /orders/{order_id}/boosters` endpoint with access control (admin, customer, or assigned booster)
- All `datetime.now(timezone.utc).replace(tzinfo=None)` replaced with `_utc_now_naive()` (3 instances)

## Key Files

### Modified
- `backend/app/routers/bot.py` - Dual-write in end-roll, multi-booster assembly branching, naive datetime fix
- `backend/app/routers/admin.py` - Dual-write in assign_booster, assembly approve endpoint, boosters endpoint
- `backend/app/routers/orders.py` - Dual-write in update_order and end_roll, completion cascade, boosters endpoint

## Decisions Made

- [08-03-D1]: Assembly approve endpoint requires both `assembly_status == READY` check AND `check_group_ready` verification (defense in depth)
- [08-03-D2]: Completion cascade uses bulk `update()` statements instead of loading and iterating OrderBooster records (efficient for large groups)
- [08-03-D3]: INVITED OrderBoosters are DECLINED (not COMPLETED) on order completion -- they never participated
- [08-03-D4]: GET /orders/{id}/boosters accessible to admin, customer, and assigned booster (not public)

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Fixed all datetime.now(timezone.utc) in bot.py**

- **Found during:** Task 1
- **Issue:** 6 instances of `datetime.now(timezone.utc)` in bot.py writing tz-aware datetimes to TIMESTAMP WITHOUT TIME ZONE columns (asyncpg rejects these)
- **Fix:** Replaced all with `_utc_now_naive()`
- **Files modified:** `backend/app/routers/bot.py`
- **Commit:** b15e356

**2. [Rule 1 - Bug] Fixed datetime.now(timezone.utc).replace(tzinfo=None) in admin.py**

- **Found during:** Task 1
- **Issue:** `record_transaction` used `datetime.now(timezone.utc).replace(tzinfo=None)` instead of the codebase convention `_utc_now_naive()`
- **Fix:** Replaced with `_utc_now_naive()`
- **Files modified:** `backend/app/routers/admin.py`
- **Commit:** b15e356

**3. [Rule 2 - Missing Critical] Added dual-write to orders.py end_roll**

- **Found during:** Task 2
- **Issue:** The `end_roll` endpoint in orders.py assigns a booster via `order.booster_id = winning_roll.booster_id` but had no OrderBooster record creation -- data inconsistency
- **Fix:** Added full dual-write with OrderBooster creation and multi-booster assembly branching, matching bot.py pattern
- **Files modified:** `backend/app/routers/orders.py`
- **Commit:** cc01623

**4. [Rule 1 - Bug] Fixed datetime.now(timezone.utc).replace(tzinfo=None) in orders.py**

- **Found during:** Task 2
- **Issue:** 3 instances in orders.py using verbose `datetime.now(timezone.utc).replace(tzinfo=None)` instead of `_utc_now_naive()`
- **Fix:** Replaced all with `_utc_now_naive()`
- **Files modified:** `backend/app/routers/orders.py`
- **Commit:** cc01623

**5. [Rule 2 - Missing Critical] Added completion cascade to complete_order endpoint**

- **Found during:** Task 2
- **Issue:** The `complete_order` endpoint (POST /{id}/complete) also sets `OrderStatus.COMPLETED` but plan only mentioned `update_order` -- both paths need the cascade
- **Fix:** Added identical OrderBooster completion cascade (ACCEPTED/ACTIVE -> COMPLETED, INVITED -> DECLINED)
- **Files modified:** `backend/app/routers/orders.py`
- **Commit:** cc01623

## Verification Results

1. All three routers import OrderBooster and create records during assignment
2. Single-booster assignment: booster_id set, OrderBooster created, status -> IN_PROGRESS (unchanged behavior)
3. Multi-booster assignment: booster_id set, OrderBooster created, assembly_status -> ASSEMBLING via begin_assembly, status stays CONFIRMED
4. Admin approve endpoint verifies group readiness via check_group_ready before transitioning READY -> IN_PROGRESS
5. Group composition viewable via GET /orders/{id}/boosters (with access control) and GET /admin/orders/{id}/boosters
6. Order completion cascades: ACCEPTED/ACTIVE OrderBoosters -> COMPLETED, INVITED OrderBoosters -> DECLINED
7. No timezone-aware datetimes in any modified code paths
8. begin_assembly called in bot end-roll, admin assign, and orders end-roll for multi-booster orders

## Next Phase Readiness

Plan 08-04 (tests) can proceed. All API endpoints are in place:
- Dual-write confirmed across all 4 booster assignment paths (bot end-roll, admin assign, orders update, orders end-roll)
- Assembly approve with readiness verification
- Boosters endpoint with access control on both admin and orders routers
- Completion cascade covers both update_order and complete_order paths
- No naive datetime violations remain in modified files
