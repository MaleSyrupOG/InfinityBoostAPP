---
phase: 10-multi-booster-payouts-completion
plan: 01
subsystem: backend-payouts
tags: [alembic, payout, enum, assembly-service, schema]
depends_on:
  requires: [phase-8, phase-9]
  provides: [payment-status-column, payout-calculation, enriched-order-booster-schema]
  affects: [10-02, 10-03, 10-04]
tech-stack:
  added: []
  patterns: [floor-rounding-payout, module-level-constant, orm-property-proxy]
key-files:
  created:
    - backend/alembic/versions/004_payment_status.py
  modified:
    - backend/app/models/order.py
    - backend/app/services/assembly_service.py
    - backend/app/schemas/order.py
    - backend/app/routers/orders.py
    - backend/app/routers/admin.py
decisions:
  - id: "10-01-D1"
    description: "BOOSTER_EARNINGS_RATE=0.65 as module-level constant in assembly_service.py (single source of truth)"
  - id: "10-01-D2"
    description: "Floor rounding for payout calculation -- remainder stays with platform (no fractional gold)"
  - id: "10-01-D3"
    description: "ORM @property getters on OrderBooster for booster_discord_username/avatar (Pydantic from_attributes picks up properties)"
  - id: "10-01-D4"
    description: "Eager loading OrderBooster.booster added to all 3 endpoints returning OrderBoosterResponse"
metrics:
  duration: "~4.5 min"
  completed: "2026-02-05"
---

# Phase 10 Plan 01: Payment Status and Payout Foundation Summary

**One-liner:** Alembic 004 adds payment_status enum column, BOOSTER_EARNINGS_RATE=0.65 constant drives floor-rounded payout calculation, wired into start_order and complete_order.

## What Was Done

### Task 1: Migration 004, PaymentStatus enum, OrderBooster model extension
- Created `004_payment_status.py` migration: creates `orderboosterpaymentstatus` enum type with `UNPAID`/`PAID` values, adds `payment_status` NOT NULL column with `server_default='UNPAID'`
- Added `PaymentStatus` enum class to `models/order.py` (placed after `OrderBoosterStatus`, before `AssemblyStatus`)
- Added `payment_status` mapped column to `OrderBooster` model with `create_type=False` pattern per decision [08-01-D1]
- Commit: `9fe346e`

### Task 2: Payout constant and payout locking
- Added `import math`, `BOOSTER_EARNINGS_RATE: float = 0.65`, and `calculate_payout_per_booster()` helper to `assembly_service.py`
- Wired payout locking into `AssemblyService.start_order()`: after ACCEPTED->ACTIVE bulk update, calculates `floor((total_gold * 0.65) / required_boosters)` and sets `payout_amount` on all ACTIVE OrderBoosters
- Wired single-booster payout into `complete_order()` in `orders.py`: when `required_boosters == 1`, calculates and sets `payout_amount` on COMPLETED OrderBoosters where `payout_amount IS NULL`
- Also covered `update_order()` COMPLETED path for single-booster payout (deviation Rule 2)
- Commit: `1135ad8`

### Task 3: OrderBoosterResponse schema extension
- Imported `PaymentStatus` in `schemas/order.py`
- Added `payment_status`, `booster_discord_username`, `booster_discord_avatar` fields to `OrderBoosterResponse`
- Added `@property` getters on `OrderBooster` ORM model to proxy `discord_username` and `discord_avatar` from the `booster` (User) relationship
- Added `selectinload(OrderBooster.booster)` eager loading to:
  - `orders.py` `get_order()` (via `selectinload(Order.order_boosters).selectinload(OrderBooster.booster)`)
  - `orders.py` `get_order_boosters()`
  - `admin.py` `get_order_boosters()`
- Commit: `587cdea`

## Decisions Made

| ID | Decision | Rationale |
|----|----------|-----------|
| 10-01-D1 | BOOSTER_EARNINGS_RATE=0.65 as module constant | Single source of truth for all payout calculations; easy to adjust |
| 10-01-D2 | Floor rounding for payout | No fractional gold; remainder stays with platform; matches `math.floor` semantics |
| 10-01-D3 | ORM @property for booster display | Pydantic `from_attributes=True` picks up properties; no manual field mapping needed |
| 10-01-D4 | Eager loading on 3 endpoints | Prevents N+1 queries when serializing OrderBoosterResponse with booster display fields |

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing Critical] Added payout calculation to update_order() COMPLETED path**
- **Found during:** Task 2
- **Issue:** The plan specified payout wiring in `complete_order()` for single-booster orders, but `update_order()` also transitions orders to COMPLETED with bulk OrderBooster cascading. Without payout calculation there, orders completed via the PATCH endpoint would have NULL payout_amount.
- **Fix:** Added identical single-booster payout calculation block to the `update_order()` COMPLETED branch
- **Files modified:** `backend/app/routers/orders.py`
- **Commit:** `1135ad8`

## Verification Results

All checks passed:
- `PaymentStatus.UNPAID` and `PaymentStatus.PAID` enum values present
- `payment_status` column in OrderBooster table with UNPAID default
- `BOOSTER_EARNINGS_RATE == 0.65`
- `calculate_payout_per_booster(10000, 4) == 1625`
- `calculate_payout_per_booster(10000, 1) == 6500`
- `calculate_payout_per_booster(9999, 4) == 1624` (floor rounding)
- `OrderBoosterResponse` includes all 3 new fields
- Both routers import without errors

## Next Phase Readiness

Plan 10-01 provides the data foundation for:
- **10-02:** Admin payout dashboard endpoints (will query payment_status and payout_amount)
- **10-03:** Frontend multi-booster display (will consume enriched OrderBoosterResponse)
- **10-04:** Integration tests (will verify payout calculation and payment_status transitions)

Migration 004 must be applied to production before deploying the backend changes.
