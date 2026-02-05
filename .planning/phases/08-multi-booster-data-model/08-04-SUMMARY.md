# Phase 8 Plan 04: Multi-Booster Integration Tests Summary

**One-liner:** 21 integration tests against real PostgreSQL covering ORM models, AssemblyService state machine, and dual-write API endpoints with completion cascade

## Execution Details

| Task | Name | Commit | Duration |
|------|------|--------|----------|
| 1 | Multi-booster model and dual-write tests | fe226a0 | ~7 min |

**Total Duration:** ~7 min
**Completed:** 2026-02-05

## What Was Built

### Test File (test_multi_booster.py)

A single comprehensive test file with 21 tests organized into 3 classes:

#### Class 1: TestMultiBoosterModels (5 tests)
- `test_order_booster_creation`: Full field round-trip (role, status, payout_amount, timestamps)
- `test_order_assembly_columns_default`: Verifies required_boosters=1, assembly_status/timeout/template all None
- `test_service_booster_columns_default`: Seed service defaults + new service with default_boosters_required=4 and role_template
- `test_user_wow_roles`: JSONB column round-trip with expire_all for cache invalidation
- `test_order_booster_unique_constraint`: IntegrityError on duplicate (order_id, booster_id)

#### Class 2: TestAssemblyService (8 tests)
- `test_valid_transition_assembling_to_ready`: ASSEMBLING -> READY succeeds
- `test_invalid_transition_assembling_to_in_progress`: Direct ASSEMBLING -> IN_PROGRESS rejected
- `test_invalid_transition_on_non_assembly_order`: None assembly_status raises ValueError
- `test_check_group_ready_true`: 2/2 filled slots returns True
- `test_check_group_ready_false`: 1/4 filled slots returns False
- `test_remove_booster_reverts_to_assembling`: READY -> ASSEMBLING when member removed
- `test_remove_lead_booster_raises`: Lead removal blocked with ValueError
- `test_begin_assembly_sets_timeout`: Sets ASSEMBLING + timeout ~60 min in future (5s tolerance)

#### Class 3: TestDualWriteAPI (8 tests)
- `test_admin_assign_creates_order_booster`: POST /admin/orders/{id}/assign creates LEAD/ACTIVE OrderBooster
- `test_admin_assign_single_booster_goes_to_in_progress`: required_boosters=1 -> IN_PROGRESS
- `test_admin_assign_multi_booster_goes_to_assembling`: required_boosters=4 -> CONFIRMED + ASSEMBLING
- `test_admin_assign_multi_booster_sets_timeout`: assembly_timeout_at set in future
- `test_get_order_boosters`: GET /orders/{id}/boosters returns correct filled/remaining slots
- `test_order_completion_cascades_to_order_boosters`: ACTIVE -> COMPLETED with completed_at
- `test_order_completion_declines_invited_boosters`: ACTIVE/ACCEPTED -> COMPLETED, INVITED -> DECLINED (no completed_at)
- `test_assembly_approve_rejects_when_group_not_full`: 400 when check_group_ready fails

## Key Files

### Created
- `backend/tests/test_multi_booster.py` - 21 integration tests (721 lines)

## Decisions Made

- [08-04-D1]: Session-scoped booster_user fixture requires `db_session.expire_all()` after commit to prevent stale cache (session has `expire_on_commit=False`)
- [08-04-D2]: Each test creates its own Order with unique `WOW-MB-{uuid}` order number to avoid cross-test pollution
- [08-04-D3]: Additional User records created within tests (booster2, member, member_accepted, member_invited) rather than adding more session-scoped fixtures

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Fixed wow_roles test session caching**

- **Found during:** Task 1, initial test run
- **Issue:** Setting `booster_user.wow_roles` on the session-scoped fixture object did not propagate through the per-test `db_session` because the object was created in a different session. Re-querying returned the cached None value.
- **Fix:** Load the user into the per-test session via `select(User).where(...)`, modify that instance, commit, then `db_session.expire_all()` (synchronous) before re-querying.
- **Files modified:** `backend/tests/test_multi_booster.py`
- **Commit:** fe226a0

**2. [Rule 1 - Bug] Fixed expire_all() called with await**

- **Found during:** Task 1, second test run
- **Issue:** `db_session.expire_all()` is a synchronous method on AsyncSession; calling it with `await` raised TypeError.
- **Fix:** Removed `await` from the call.
- **Files modified:** `backend/tests/test_multi_booster.py`
- **Commit:** fe226a0

## Verification Results

1. All 21 tests pass against real PostgreSQL via SSH tunnel (63.99s total)
2. Tests cover all three success criteria from ROADMAP:
   - OrderBooster junction table with role/status/payout_amount
   - Service default_boosters_required (4 for dungeons, 1 default)
   - Order assembly state tracking + dual-write from booster_id
3. Both happy paths and error cases covered
4. No test pollution: each test uses unique order numbers and IDs
5. Completion cascade correctly handles ACTIVE/ACCEPTED -> COMPLETED and INVITED -> DECLINED
6. Assembly approval rejection verified with check_group_ready guard

## Next Phase Readiness

Phase 8 (Multi-Booster Data Model) is now complete. All 4 plans delivered:
- 08-01: Alembic migration and ORM models
- 08-02: Pydantic schemas and AssemblyService
- 08-03: Dual-write and assembly endpoints
- 08-04: Integration tests (21 tests, all passing)

Phase 9 (Multi-Booster Recruitment & Discord) can proceed. Prerequisites met:
- OrderBooster junction table with full lifecycle (INVITED -> ACCEPTED -> ACTIVE -> COMPLETED/DECLINED)
- AssemblyService state machine with auto_transition_to_ready ready for Phase 9 booster acceptance flow
- Dual-write ensures backward compatibility with existing single-booster flows
- All endpoints tested and verified
