# Phase 8 Plan 02: Pydantic Schemas & AssemblyService Summary

**One-liner:** OrderBoosterResponse schema, multi-booster fields on Order/Service/User schemas, and AssemblyService state machine with 6 async methods

## Execution Details

| Task | Name | Commit | Duration |
|------|------|--------|----------|
| 1 | Pydantic schemas for multi-booster fields | c92a0f0 | ~1.5 min |
| 2 | AssemblyService state machine | 42f0819 | ~1 min |

**Total Duration:** ~2.5 min
**Completed:** 2026-02-05

## What Was Built

### Pydantic Schemas (order.py, service.py, user.py)

- `OrderBoosterResponse`: 9-field response schema for OrderBooster ORM serialization (id, order_id, booster_id, role, status, payout_amount, invited_at, accepted_at, completed_at)
- `OrderResponse`: Added assembly_status, required_boosters, role_template_override fields
- `OrderDetailResponse`: Added order_boosters list for eager-loaded booster data
- `AssemblyApproveRequest`: Strict request schema for group approval endpoint
- `OrderBoosterListResponse`: Group composition view with filled_slots and remaining_slots
- `ServiceBase`: Added default_boosters_required (int=1), role_template (dict|None) -- propagates to ServiceCreate and ServiceResponse
- `ServiceUpdate`: Added default_boosters_required, role_template optional fields
- `UserResponse`: Added wow_roles (list[str]|None)
- `UserUpdate`: Added wow_roles (list[str]|None)

### AssemblyService (assembly_service.py)

- `ASSEMBLY_TIMEOUT_MINUTES`: Module-level constant set to 60
- `VALID_TRANSITIONS`: ASSEMBLING->[READY], READY->[ASSEMBLING, IN_PROGRESS], IN_PROGRESS->[COMPLETED]
- `transition_assembly`: Validates transitions, sets order.status and timestamps for IN_PROGRESS/COMPLETED
- `check_group_ready`: Counts ACCEPTED/ACTIVE boosters against required_boosters
- `get_filled_slots`: Returns integer count of filled booster slots
- `auto_transition_to_ready`: Auto-transitions ASSEMBLING->READY when group is full (documented for Phase 9 integration)
- `begin_assembly`: Sets ASSEMBLING status and computes assembly_timeout_at
- `remove_booster`: Prevents lead removal, reverts READY->ASSEMBLING when under count
- `assembly_service`: Singleton instance following operations_service pattern

## Key Files

### Created
- `backend/app/services/assembly_service.py` - Group assembly state machine (153 lines)

### Modified
- `backend/app/schemas/order.py` - OrderBoosterResponse, OrderBoosterListResponse, AssemblyApproveRequest, assembly fields on OrderResponse/OrderDetailResponse
- `backend/app/schemas/service.py` - default_boosters_required, role_template on ServiceBase and ServiceUpdate
- `backend/app/schemas/user.py` - wow_roles on UserResponse and UserUpdate

## Decisions Made

- [08-02-D1]: OrderBoosterResponse uses `from_attributes=True` for ORM serialization; no strict mode (has enum fields that need coercion)
- [08-02-D2]: Multi-booster fields added to ServiceBase (not ServiceResponse) so ServiceCreate inherits them automatically
- [08-02-D3]: AssemblyService follows singleton pattern (`assembly_service = AssemblyService()`) matching operations_service.py
- [08-02-D4]: `remove_booster` flushes state by checking group readiness after delete, using existing `check_group_ready` for DRY recount logic
- [08-02-D5]: `auto_transition_to_ready` documented with Phase 9 integration note in docstring

## Deviations from Plan

None -- plan executed exactly as written.

## Verification Results

1. All schema imports resolve without errors
2. OrderBoosterResponse has all 9 fields verified
3. OrderResponse has assembly_status, required_boosters, role_template_override
4. ServiceResponse has default_boosters_required, role_template (inherited from ServiceBase)
5. UserResponse has wow_roles
6. AssemblyService.VALID_TRANSITIONS covers 3 states with correct target lists
7. All 6 AssemblyService methods import and are callable
8. ASSEMBLY_TIMEOUT_MINUTES = 60 accessible at module level
9. begin_assembly references ASSEMBLY_TIMEOUT_MINUTES in implementation

## Next Phase Readiness

Plan 08-03 (dual-write and assembly endpoints) can proceed. All prerequisites met:
- OrderBoosterResponse serializes OrderBooster ORM objects
- AssemblyService provides validated state transitions for router endpoints
- OrderBoosterListResponse ready for GET /orders/{id}/boosters endpoint
- AssemblyApproveRequest ready for POST /orders/{id}/assembly/approve endpoint
- ServiceBase propagates default_boosters_required to ServiceCreate for order creation flow
