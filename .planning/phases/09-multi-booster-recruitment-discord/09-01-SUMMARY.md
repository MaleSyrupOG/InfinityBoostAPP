---
phase: 09-multi-booster-recruitment-discord
plan: 01
subsystem: backend
tags: [alembic, sqlalchemy, pydantic, assembly, recruitment, state-machine]
depends_on:
  requires: [phase-08]
  provides: [recruitment-data-layer, invitation-expiry-columns, assembly-service-methods]
  affects: [09-02, 09-03, 09-04, 09-05]
tech-stack:
  added: []
  patterns: [invitation-timeout-pattern, capacity-check-with-pending-slots, expire-as-decline]
key-files:
  created:
    - backend/alembic/versions/003_recruitment.py
  modified:
    - backend/app/models/order.py
    - backend/app/models/service.py
    - backend/app/schemas/order.py
    - backend/app/schemas/service.py
    - backend/app/services/assembly_service.py
decisions:
  - id: 09-01-D1
    summary: "invite_booster accepts a role parameter (defaults to MDPS) instead of hardcoded MEMBER since BoosterRole enum has no MEMBER value"
  - id: 09-01-D2
    summary: "invite_booster rejects LEAD role assignment; leads are assigned during begin_assembly, not invitation"
  - id: 09-01-D3
    summary: "Capacity check counts INVITED + ACCEPTED + ACTIVE (not DECLINED/COMPLETED) to prevent over-inviting"
  - id: 09-01-D4
    summary: "Expired invitations are treated as DECLINED to free slots for new invitations"
  - id: 09-01-D5
    summary: "start_order uses bulk UPDATE for ACCEPTED->ACTIVE transition (efficient for large groups)"
metrics:
  duration: ~3.6 min
  completed: 2026-02-05
---

# Phase 9 Plan 01: Recruitment Data Layer Summary

**One-liner:** Alembic migration for invitation expiry columns, 8 AssemblyService recruitment methods, and 3 new Pydantic schemas for the invite/accept/decline/start flow.

## What Was Done

### Task 1: Alembic migration and model extensions (cbdb049)

Created `003_recruitment.py` migration adding two columns:
- `invitation_expires_at` (DateTime, nullable) on `order_boosters` -- stores UTC deadline for individual invitation expiry
- `invitation_timeout_minutes` (Integer, nullable) on `services` -- per-service config for invitation validity duration

Extended ORM models:
- `OrderBooster.invitation_expires_at` field in `order.py`
- `Service.invitation_timeout_minutes` field in `service.py` (added `Integer` import)

### Task 2: Schema extensions and AssemblyService recruitment methods (2bdbcff)

**Schema additions:**
- `OrderBoosterResponse.invitation_expires_at` field for API serialization
- `InviteBoostersRequest` -- accepts `booster_discord_ids: list[str]`
- `InviteBoostersResponse` -- returns `invited` list and per-booster `errors`
- `GroupStatusResponse` -- adds `is_ready` and `order_number` to booster list view
- `ServiceBase.invitation_timeout_minutes` and `ServiceUpdate.invitation_timeout_minutes`

**AssemblyService methods (8 new):**
1. `get_pending_and_filled_count` -- counts non-DECLINED/non-COMPLETED OrderBoosters for capacity checks
2. `invite_booster` -- validates ASSEMBLING state, duplicate check, capacity check; creates INVITED OrderBooster with expiry
3. `accept_invitation` -- validates INVITED status and expiry; sets ACCEPTED + triggers auto_transition_to_ready
4. `decline_invitation` -- validates INVITED status; sets DECLINED
5. `leave_group` -- validates ASSEMBLING/READY state; delegates to remove_booster
6. `start_order` -- validates READY state and lead booster identity; bulk-updates ACCEPTED to ACTIVE; transitions to IN_PROGRESS
7. `get_expired_invitations` -- queries INVITED OrderBoosters past their expiry deadline
8. `expire_invitation` -- marks expired invitation as DECLINED

**Module constant:** `INVITATION_TIMEOUT_MINUTES = 30` (default invitation timeout)

## Decisions Made

| ID | Decision | Rationale |
|----|----------|-----------|
| 09-01-D1 | invite_booster takes role parameter (default MDPS) | BoosterRole enum has LEAD/TANK/HEALER/MDPS/RDPS but no MEMBER; callers specify the appropriate WoW role |
| 09-01-D2 | LEAD role rejected in invite_booster | Leads are assigned during begin_assembly; invitations are for non-lead members |
| 09-01-D3 | Capacity counts INVITED + ACCEPTED + ACTIVE | Prevents over-inviting when multiple invitations are pending |
| 09-01-D4 | Expired invitations become DECLINED | Frees the slot for new invitations; no separate "expired" status needed |
| 09-01-D5 | Bulk UPDATE for ACCEPTED->ACTIVE on start | Efficient for groups of 4-5 boosters; avoids N+1 queries |

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] BoosterRole.MEMBER does not exist**

- **Found during:** Task 2 (invite_booster implementation)
- **Issue:** Plan specified `role=MEMBER (not LEAD)` but BoosterRole enum has only LEAD/TANK/HEALER/MDPS/RDPS
- **Fix:** Added `role` parameter to invite_booster with default MDPS; added validation rejecting LEAD role
- **Files modified:** backend/app/services/assembly_service.py
- **Commit:** 2bdbcff

## Verification Results

All 6 verification criteria passed:
1. Migration 003_recruitment.py exists with valid upgrade/downgrade
2. OrderBooster model has invitation_expires_at field
3. Service model has invitation_timeout_minutes field
4. AssemblyService has all 8 new methods importable
5. All new schemas importable without errors
6. No circular imports across models/schemas/services

## Next Phase Readiness

Plan 09-02 (Recruitment API endpoints) can proceed immediately. The data layer is complete:
- Models have all necessary columns
- Schemas can serialize all fields
- AssemblyService encapsulates all state transitions
- Remaining: API endpoints need to call these service methods, wire up to FastAPI router
