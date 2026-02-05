# Phase 8 Plan 01: Alembic Migration & ORM Models Summary

**One-liner:** OrderBooster junction table, 3 PostgreSQL enums, assembly columns on orders/services/users with existing-order backfill

## Execution Details

| Task | Name | Commit | Duration |
|------|------|--------|----------|
| 1 | Alembic migration for multi-booster schema | b26ff90 | ~2 min |
| 2 | ORM models for multi-booster entities | ee631a2 | ~3 min |

**Total Duration:** ~5 min
**Completed:** 2026-02-05

## What Was Built

### Alembic Migration (002_multi_booster.py)
- Created 3 new PostgreSQL enum types: `boosterrole` (lead/tank/healer/mdps/rdps), `orderboosterstatus` (invited/accepted/active/completed/declined), `assemblystatus` (assembling/ready/in_progress/completed)
- Created `order_boosters` junction table with UUID PK, order_id/booster_id FKs, role, status, payout_amount, and timestamp columns
- Added `UniqueConstraint(order_id, booster_id)` and indexes on both FK columns
- Added 4 columns to `orders`: assembly_status, assembly_timeout_at, required_boosters (server_default=1), role_template_override (JSONB)
- Added 2 columns to `services`: default_boosters_required (server_default=1), role_template (JSONB)
- Added 1 column to `users`: wow_roles (JSONB)
- Backfilled existing orders with booster_id into order_boosters with role=lead, mapping order status to booster status
- Full downgrade() reversing all changes including enum type drops

### ORM Models
- `BoosterRole`, `OrderBoosterStatus`, `AssemblyStatus` enum classes with lowercase string values matching PostgreSQL types
- `OrderBooster` association model with all columns, relationships to Order and User, UniqueConstraint
- Order model extended with assembly_status, assembly_timeout_at, required_boosters, role_template_override columns and order_boosters relationship
- Service model extended with default_boosters_required, role_template columns
- User model extended with wow_roles column (JSONB import added)
- All new types exported from models/__init__.py

## Key Files

### Created
- `backend/alembic/versions/002_multi_booster.py` - Alembic migration with upgrade/downgrade

### Modified
- `backend/app/models/order.py` - 3 enums, OrderBooster model, Order columns + relationship
- `backend/app/models/service.py` - 2 new columns
- `backend/app/models/user.py` - JSONB import, wow_roles column
- `backend/app/models/__init__.py` - Exports for OrderBooster, BoosterRole, OrderBoosterStatus, AssemblyStatus, OrderRoll

## Decisions Made

- [08-01-D1]: All enum columns use `create_type=False` with explicit `name=` matching PostgreSQL type name (enum types created by Alembic migration, not SQLAlchemy)
- [08-01-D2]: `required_boosters` and `default_boosters_required` use `server_default="1"` for backward compatibility with existing rows
- [08-01-D3]: Backfill maps order status to OrderBooster status: completed->completed, in_progress/rolling->active, else->accepted
- [08-01-D4]: OrderBooster placed in order.py (same file as Order) to avoid circular imports and match existing pattern (OrderRoll is in same file)

## Deviations from Plan

None -- plan executed exactly as written.

## Verification Results

1. All new types importable from `app.models` without errors
2. OrderBooster has all 8 data columns verified
3. Order has all 4 new columns verified
4. Service has both new columns verified
5. User has wow_roles column verified
6. Enum values match migration exactly (lowercase, correct order)
7. Enum type names match PostgreSQL type names (boosterrole, orderboosterstatus, assemblystatus)
8. No circular dependency issues across all model imports

## Next Phase Readiness

Plan 08-02 (Pydantic schemas and AssemblyService) can proceed. All ORM models and database schema are ready. Key dependencies:
- OrderBooster, BoosterRole, OrderBoosterStatus, AssemblyStatus are all importable
- Order.order_boosters relationship exists for eager/lazy loading
- Service.default_boosters_required available for schema responses
