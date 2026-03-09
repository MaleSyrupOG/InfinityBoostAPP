# Story 6.4: Tier Assignment by Order Volume with Dynamic Rates

Status: done
Created: 2026-03-09
Epic: 6 — Advertiser Commission & Tier System
Priority: High (foundational for 6.5 tier progress view + 6.6 automatic promotion)

## Story

As a system,
I want to assign advertisers to tiers based on lifetime order volume (Bronze -> Silver -> Gold -> Platinum) with dynamic commission rates per tier,
so that high-performing advertisers are rewarded with better rates.

## Acceptance Criteria

1. **Given** the tier system is configured with thresholds and rates
   **When** tier evaluation runs
   **Then** advertisers are evaluated against: `min_orders_30d` and `min_completion_rate` for each tier
   **And** the highest qualifying tier is assigned

2. **Given** the default tier configuration
   **When** tiers are evaluated
   **Then** Bronze (25%), Silver (30%), Gold (35%), Platinum (38%) rates are applied
   **And** rates are stored as basis points: 2500, 3000, 3500, 3800

3. **Given** tier configs are stored in the `tier_configs` table
   **When** thresholds are set
   **Then** `min_orders_30d` must be monotonically increasing across tiers (Bronze < Silver < Gold < Platinum)
   **And** the API rejects configurations that violate monotonicity

4. **Given** a new advertiser registers
   **When** their account is created
   **Then** they are assigned Bronze tier by default (`server_default='BRONZE'`)
   **And** the assignment is recorded in tier history

5. **Given** an admin updates a tier configuration
   **When** the change is saved
   **Then** the change is written to `tier_configs` table
   **And** the change is recorded in the audit log

## Tasks / Subtasks

- [x] Task 1: Create TierConfig and TierHistory models + migration (AC: 1, 2, 3, 4)
  - [x] 1.1 Add `TierChangeTrigger` enum to `backend/app/models/marketing.py`:
    - Values: `ORDER_COMPLETION`, `SCHEDULED_EVALUATION`, `ADMIN_OVERRIDE`, `SYSTEM_MIGRATION`
    - String enum, lowercase values, matches production UPPERCASE convention in migration
  - [x] 1.2 Add `TierConfig` model to `backend/app/models/marketing.py`:
    - Table: `tier_configs`
    - Columns: `id (UUID PK)`, `tier_level (AdvertiserTier, unique, NOT NULL)`, `display_name (String(50))`, `min_orders_30d (Integer, NOT NULL)`, `min_completion_rate (Float, NOT NULL, 0.0-1.0)`, `commission_rate_bp (Integer, NOT NULL)`, `color (String(10))`, `sort_order (Integer)`, `is_active (Boolean, default=True)`, `created_at (DateTime)`, `updated_at (DateTime)`
  - [x] 1.3 Add `TierHistory` model to `backend/app/models/marketing.py`:
    - Table: `tier_histories`
    - Columns: `id (UUID PK)`, `user_id (UUID FK->users, indexed, NOT NULL)`, `old_tier (AdvertiserTier, NOT NULL)`, `new_tier (AdvertiserTier, NOT NULL)`, `trigger (TierChangeTrigger, NOT NULL)`, `triggered_by_id (UUID FK->users, nullable)`, `reason (Text, nullable)`, `created_at (DateTime)`
  - [x] 1.4 Create Alembic migration `025_tier_configs_history`:
    - Create `tierchangetrigger` enum type (both lowercase AND UPPERCASE values per production convention)
    - Create `tier_configs` table
    - Create `tier_histories` table with FK constraints
    - Seed default tier configs (see Default Tier Configuration below)
    - Downgrade: drop tables, drop enum types
    - **Revision ID must be <=32 chars** (e.g., `025_tier_cfg_hist`)
  - [x] 1.5 Register new models in `backend/app/models/__init__.py`

- [x] Task 2: Create TierService with evaluation logic (AC: 1, 2)
  - [x] 2.1 Create `backend/app/services/tier_service.py` with:
    - `async get_active_configs(db) -> list[TierConfig]`: Load all active tier configs ordered by `sort_order`
    - `async evaluate_advertiser(db, user_id) -> AdvertiserTier`: Query 30-day order count + completion rate for advertiser, find highest qualifying tier
    - `async assign_tier(db, user_id, new_tier, trigger, triggered_by_id=None, reason=None)`: Update `User.advertiser_tier`, write `TierHistory` entry, write `AuditLog` entry — all in same transaction (flush only, caller commits)
    - `validate_configs(configs: list[TierConfigInput]) -> None`: Validate monotonically increasing `min_orders_30d` across tiers, raise `ValueError` if violated
  - [x] 2.2 `evaluate_advertiser` implementation details:
    - Query orders WHERE `advertiser_id == user_id` AND `status == COMPLETED` AND `created_at >= now - 30 days`
    - Count completed orders = total in that window
    - Completion rate = completed_orders / total_orders (where total = all orders by advertiser in 30 days, any status)
    - Load active tier configs, iterate from highest `sort_order` to lowest
    - Return highest tier where `completed_orders >= min_orders_30d` AND `completion_rate >= min_completion_rate`
    - If no tier qualifies, return BRONZE (lowest tier always qualifies with min_orders_30d=0)
  - [x] 2.3 Add `TIER_PROMOTED` and `TIER_DEMOTED` to `AuditAction` enum in `audit.py` + migration enum add

- [x] Task 3: Update marketing.py tier infrastructure (AC: 2)
  - [x] 3.1 Update `ADVERTISER_TIERS` dict rates to match new system:
    - Bronze: 25% (0.25) — unchanged
    - Silver: 30% (0.30) — was 27%
    - Gold: 35% (0.35) — was 30%
    - Platinum: 38% (0.38) — was 33%
    - Diamond: 40% (0.40) — was 35%
  - [x] 3.2 Add `get_rate_bp_from_config(db, tier) -> int` async function that reads from `tier_configs` table (primary source), falling back to `ADVERTISER_TIERS` dict if no DB config exists
  - [x] 3.3 Update `commission_service.py` `get_rate_bp()` to accept optional tier config override for consistency

- [x] Task 4: Admin tier management endpoints (AC: 3, 5)
  - [x] 4.1 Add Pydantic schemas to `admin.py`:
    - `TierConfigResponse`: mirrors TierConfig model + `commission_rate_display (str)` computed field
    - `TierConfigUpdateRequest`: `min_orders_30d (int, >=0)`, `min_completion_rate (float, 0.0-1.0)`, `commission_rate_bp (int, >0)`, `display_name (str, optional)`, `color (str, optional)`
    - `TierHistoryResponse`: `id`, `user_id`, `user_name (str)`, `old_tier`, `new_tier`, `trigger`, `triggered_by_name (str|None)`, `reason`, `created_at`
    - `TierEvaluateRequest`: empty body (user_id from path)
    - `TierOverrideRequest`: `new_tier (AdvertiserTier)`, `reason (str, required)`
  - [x] 4.2 Add `GET /admin/tiers` endpoint:
    - Returns list of `TierConfigResponse` ordered by `sort_order`
    - Auth: `get_current_admin`
  - [x] 4.3 Add `PUT /admin/tiers/{tier_level}` endpoint:
    - Updates thresholds and rates for a specific tier
    - Validates monotonicity against ALL other active configs before saving
    - Writes audit log entry (`ADMIN_SETTING_CHANGED`)
    - Auth: `get_current_admin`
  - [x] 4.4 Add `POST /admin/tiers/evaluate/{user_id}` endpoint:
    - Runs `tier_service.evaluate_advertiser()` for specified user
    - If tier changed, calls `tier_service.assign_tier()` with trigger=`ADMIN_OVERRIDE`
    - Returns current vs evaluated tier result
    - Auth: `get_current_admin`
  - [x] 4.5 Add `GET /admin/tiers/history` endpoint:
    - Paginated list of tier changes across all advertisers
    - Filter by `user_id` (optional query param)
    - Joins User table for display names
    - Auth: `get_current_admin`

- [x] Task 5: Write backend tests (AC: 1, 2, 3, 4, 5)
  - [x] 5.1 Create `backend/tests/test_tier_service.py`:
    - `test_evaluate_advertiser_bronze_default`: New advertiser with no orders evaluates to Bronze
    - `test_evaluate_advertiser_silver_threshold`: Advertiser with sufficient 30-day orders + completion rate evaluates to Silver
    - `test_evaluate_advertiser_highest_qualifying`: Advertiser qualifying for multiple tiers gets the highest
    - `test_evaluate_advertiser_completion_rate_below_threshold`: High order count but low completion rate stays at lower tier
    - `test_assign_tier_writes_history`: Assign tier creates TierHistory entry with correct fields
    - `test_assign_tier_writes_audit_log`: Assign tier creates AuditLog entry
    - `test_assign_tier_updates_user`: Assign tier updates User.advertiser_tier
    - `test_validate_configs_monotonic`: Valid configs pass validation
    - `test_validate_configs_non_monotonic_rejected`: Non-monotonic min_orders_30d raises ValueError
  - [x] 5.2 Extend `backend/tests/test_advertiser.py`:
    - `test_admin_get_tier_configs`: Returns seeded tier configs with correct rates
    - `test_admin_update_tier_config`: Updates threshold and rate, persists correctly
    - `test_admin_update_tier_config_monotonicity_rejected`: Non-monotonic update returns 400/422
    - `test_admin_evaluate_advertiser`: Manual evaluation returns correct result
    - `test_admin_tier_history_paginated`: History endpoint returns tier changes
    - `test_admin_tier_override`: Override sets tier + writes history with ADMIN_OVERRIDE trigger

## Dev Notes

### Default Tier Configuration (Seed Data)

| Tier | sort_order | min_orders_30d | min_completion_rate | commission_rate_bp | rate_display | color |
|------|-----------|----------------|--------------------|--------------------|-------------|-------|
| BRONZE | 1 | 0 | 0.0 | 2500 | 25.00% | #CD7F32 |
| SILVER | 2 | 10 | 0.80 | 3000 | 30.00% | #C0C0C0 |
| GOLD | 3 | 25 | 0.85 | 3500 | 35.00% | #FFD700 |
| PLATINUM | 4 | 50 | 0.90 | 3800 | 38.00% | #E5E4E2 |

Diamond (sort_order=5) is NOT seeded — available via admin CRUD for future addition.

### Existing Infrastructure — DO NOT Rebuild

**AdvertiserTier enum (marketing.py:18-24):**
- 5 values: BRONZE, SILVER, GOLD, PLATINUM, DIAMOND
- DB enum type: `advertisertier` (lowercase values)
- Used on `User.advertiser_tier` column (default BRONZE)

**ADVERTISER_TIERS hardcoded dict (marketing.py:27-58):**
- Current rates: 25/27/30/33/35% — **MUST UPDATE to 25/30/35/38/40%** in Task 3
- Current thresholds use `total_advertised_gold` — this dict remains as FALLBACK only
- Primary source of truth moves to `tier_configs` table

**commission_service.py:**
- `calculate_commission(gold, rate_bp)` — pure function, no changes needed
- `get_rate_bp(tier)` — currently converts float from `ADVERTISER_TIERS`. Will gain optional DB override
- `format_rate_display(rate_bp)` — reuse for `_display` fields

**User model (user.py:55-66):**
- `advertiser_tier: AdvertiserTier` — default BRONZE, server_default "bronze"
- `total_advertised_gold: BigInteger` — keeps tracking lifetime gold (used by existing `_process_advertiser_tier()`)

**_process_advertiser_tier() (orders.py:60-114):**
- Currently handles tier promotion on order completion using gold-based thresholds
- **DO NOT MODIFY in this story** — story 6.6 will refactor this to use TierService
- The existing gold-based promotion continues to work as a parallel system until 6.6 replaces it

**AuditLog model (audit.py:91-100):**
- Standard audit logging with `user_id`, `action`, `resource_type`, `resource_id`, `details`
- Use `audit_service.log_audit_event()` — it calls `db.flush()`, NOT `db.commit()`

**Advertiser earnings endpoint (advertiser.py:352-431):**
- Already returns `current_tier`, `current_rate`, `next_tier_threshold`, `progress_percentage`
- Uses gold-based progression — **DO NOT MODIFY** until story 6.5 replaces with order-volume UX

### Key Design Decisions

1. **Dual system during transition**: The hardcoded `ADVERTISER_TIERS` dict coexists with the `tier_configs` table. The dict serves as fallback for code paths that don't yet query the DB (e.g., `_process_advertiser_tier()` in orders.py). Story 6.6 will complete the migration to DB-only.

2. **Evaluation criteria change**: Current system uses lifetime gold (`total_advertised_gold`). New system uses 30-day order count + completion rate. Both can coexist — the TierService queries orders directly, doesn't rely on `total_advertised_gold`.

3. **Tier evaluation is a callable service, not automatic (yet)**: Story 6.4 creates the evaluation logic. Story 6.6 wires it into order completion triggers and background tasks. For now, evaluation is triggered only via admin endpoint.

4. **Flush-only service pattern**: `tier_service.assign_tier()` uses `db.flush()` — the router/caller owns the commit. Consistent with `audit_service.log_audit_event()`.

5. **Monotonicity validation at API level**: `min_orders_30d` must strictly increase across tiers. This prevents invalid configs where a higher tier is easier to reach than a lower one. Validation checks ALL active configs, not just the one being modified.

6. **Tier history is separate from audit log**: `TierHistory` provides structured tier change data (old_tier, new_tier, trigger). `AuditLog` provides the standard audit trail. Both written in the same transaction via `assign_tier()`.

### Architecture Compliance

- No new router files — extend existing `admin.py` (per architecture mandate)
- `_display` fields: every rate response returns both raw `_bp` field AND computed `_display` field
- Integer arithmetic for all commission calculations (`gold * bp // 10000`)
- Basis points storage: all rates as integers (2500 = 25.00%)
- Enum values lowercase in Python, both lowercase+UPPERCASE in PostgreSQL migration
- Naive UTC datetimes only (`datetime.now(timezone.utc).replace(tzinfo=None)`)
- Service functions MUST NOT commit — use `db.flush()` only
- Alembic revision ID must be <=32 chars

### File Structure Requirements

**Files to CREATE:**
- `backend/app/services/tier_service.py` — Tier evaluation and assignment service
- `backend/alembic/versions/025_tier_cfg_hist.py` — Migration for tier_configs + tier_histories tables
- `backend/tests/test_tier_service.py` — Tier service unit + integration tests

**Files to MODIFY:**
- `backend/app/models/marketing.py` — Add TierChangeTrigger enum, TierConfig model, TierHistory model; update ADVERTISER_TIERS rates
- `backend/app/models/audit.py` — Add TIER_PROMOTED and TIER_DEMOTED to AuditAction enum
- `backend/app/models/__init__.py` — Register new models
- `backend/app/routers/admin.py` — Add tier management endpoints (GET/PUT /admin/tiers, POST evaluate/override, GET history)
- `backend/app/services/commission_service.py` — Add optional DB config override to `get_rate_bp()`
- `backend/tests/test_advertiser.py` — Add admin tier management tests

**Files to REFERENCE (read-only):**
- `backend/app/models/user.py` — User model with `advertiser_tier`, `total_advertised_gold`
- `backend/app/models/order.py` — Order model with `advertiser_id`, `advertiser_commission_rate_bp`, OrderStatus enum
- `backend/app/routers/orders.py` — `_process_advertiser_tier()` (DO NOT MODIFY — story 6.6 scope)
- `backend/app/routers/advertiser.py` — Advertiser earnings endpoint (DO NOT MODIFY — story 6.5 scope)
- `backend/app/services/audit_service.py` — `log_audit_event()` function
- `backend/tests/conftest.py` — Test fixtures: `advertiser_user`, `advertiser_token`, `admin_user`, `admin_token`

### Testing Requirements

| Test | What It Validates | File |
|---|---|---|
| `test_evaluate_advertiser_bronze_default` | New advertiser with no orders -> Bronze | test_tier_service.py |
| `test_evaluate_advertiser_silver_threshold` | Sufficient 30-day orders + rate -> Silver | test_tier_service.py |
| `test_evaluate_advertiser_highest_qualifying` | Gets highest qualifying tier | test_tier_service.py |
| `test_evaluate_advertiser_completion_rate_gate` | High orders but low rate -> lower tier | test_tier_service.py |
| `test_assign_tier_writes_history` | TierHistory entry created | test_tier_service.py |
| `test_assign_tier_writes_audit_log` | AuditLog entry created | test_tier_service.py |
| `test_assign_tier_updates_user` | User.advertiser_tier updated | test_tier_service.py |
| `test_validate_configs_monotonic` | Valid configs pass | test_tier_service.py |
| `test_validate_configs_non_monotonic` | Non-monotonic raises ValueError | test_tier_service.py |
| `test_admin_get_tier_configs` | Returns seeded configs | test_advertiser.py |
| `test_admin_update_tier_config` | Updates persist correctly | test_advertiser.py |
| `test_admin_update_tier_monotonicity` | Non-monotonic update rejected | test_advertiser.py |
| `test_admin_evaluate_advertiser` | Manual eval returns result | test_advertiser.py |
| `test_admin_tier_history` | History endpoint returns changes | test_advertiser.py |
| `test_admin_tier_override` | Override sets tier + writes history | test_advertiser.py |

Test infrastructure: Use existing `advertiser_user`, `advertiser_token`, `admin_user`, `admin_token` fixtures from `conftest.py`. Tests run against real PostgreSQL via SSH tunnel with NullPool isolation.

### Previous Story Intelligence

**From Story 6.3 (commission pipeline):**
- CommissionEntry, PipelineSection, CommissionPipelineResponse schemas established in advertiser.py
- Rate resolution fallback chain: `advertiser_commission_rate_bp` -> legacy float -> current tier rate
- SQL aggregation for summary stats (func.count, func.sum)
- ENTRIES_CAP=50 pattern for bounded result sets
- Code review: removed dead SQL queries, renamed fields for clarity, added retry buttons

**From Story 6.2 (commission service):**
- `commission_service.py` is PURE — no DB, no side effects
- `get_rate_bp(tier)` converts float from `ADVERTISER_TIERS[tier]["rate"]` to basis points
- All hardcoded 0.30 rates eliminated from backend, bot, frontend
- 16 unit + 5 integration tests for commission math

**From Story 6.1 (advertiser order creation):**
- `advertiser_commission_rate_bp` column added (migration 023)
- Rate snapshot at order creation: `order.advertiser_commission_rate_bp = get_rate_bp(user.advertiser_tier)`
- Strict mode removed from CreateOrderRequest (string->UUID/enum coercion)

**From Epic 5 retrospective:**
- Service functions MUST NOT commit — use `db.flush()` only
- SQL-first aggregation — never load all rows and aggregate in Python
- `await db.flush()` before `db.refresh()` when reading back changes
- `expire_all()` + async lazy-load danger: save IDs to local vars before expire_all()

### Library & Framework Requirements

| Technology | Version | Usage in This Story |
|---|---|---|
| FastAPI | 0.128.0 | Admin tier management endpoints |
| SQLAlchemy | 2.0.46 | TierConfig + TierHistory models, SQL queries for 30-day metrics |
| Pydantic | 2.12 | Request/response schemas for tier endpoints |
| Alembic | 1.18 | Migration 025 for new tables |
| asyncpg | 0.31 | PostgreSQL driver (naive UTC datetimes only) |

### Migration Details

**Migration 025_tier_cfg_hist:**

```python
# Revision ID: 025_tier_cfg_hist (<=32 chars)
# Revises: 024_payout_audit_enum

def upgrade():
    # 1. Create tierchangetrigger enum
    tierchangetrigger = postgresql.ENUM(
        'order_completion', 'scheduled_evaluation', 'admin_override', 'system_migration',
        'ORDER_COMPLETION', 'SCHEDULED_EVALUATION', 'ADMIN_OVERRIDE', 'SYSTEM_MIGRATION',
        name='tierchangetrigger', create_type=True
    )
    tierchangetrigger.create(op.get_bind(), checkfirst=True)

    # 2. Create tier_configs table
    op.create_table('tier_configs',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('tier_level', sa.Enum('bronze','silver','gold','platinum','diamond', name='advertisertier', create_type=False), nullable=False, unique=True),
        sa.Column('display_name', sa.String(50), nullable=False),
        sa.Column('min_orders_30d', sa.Integer, nullable=False),
        sa.Column('min_completion_rate', sa.Float, nullable=False),
        sa.Column('commission_rate_bp', sa.Integer, nullable=False),
        sa.Column('color', sa.String(10), nullable=False),
        sa.Column('sort_order', sa.Integer, nullable=False),
        sa.Column('is_active', sa.Boolean, server_default='true', nullable=False),
        sa.Column('created_at', sa.DateTime, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime, server_default=sa.func.now()),
    )

    # 3. Create tier_histories table
    op.create_table('tier_histories',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id'), nullable=False, index=True),
        sa.Column('old_tier', sa.Enum('bronze','silver','gold','platinum','diamond', name='advertisertier', create_type=False), nullable=False),
        sa.Column('new_tier', sa.Enum('bronze','silver','gold','platinum','diamond', name='advertisertier', create_type=False), nullable=False),
        sa.Column('trigger', sa.Enum('order_completion','scheduled_evaluation','admin_override','system_migration', name='tierchangetrigger', create_type=False), nullable=False),
        sa.Column('triggered_by_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id'), nullable=True),
        sa.Column('reason', sa.Text, nullable=True),
        sa.Column('created_at', sa.DateTime, server_default=sa.func.now()),
    )

    # 4. Add TIER_PROMOTED and TIER_DEMOTED to auditaction enum
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'tier_promoted'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'tier_demoted'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'TIER_PROMOTED'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'TIER_DEMOTED'")

    # 5. Seed default tier configs
    op.execute("""
        INSERT INTO tier_configs (id, tier_level, display_name, min_orders_30d, min_completion_rate, commission_rate_bp, color, sort_order)
        VALUES
        (gen_random_uuid(), 'bronze', 'Bronze', 0, 0.0, 2500, '#CD7F32', 1),
        (gen_random_uuid(), 'silver', 'Silver', 10, 0.80, 3000, '#C0C0C0', 2),
        (gen_random_uuid(), 'gold', 'Gold', 25, 0.85, 3500, '#FFD700', 3),
        (gen_random_uuid(), 'platinum', 'Platinum', 50, 0.90, 3800, '#E5E4E2', 4)
    """)

def downgrade():
    op.drop_table('tier_histories')
    op.drop_table('tier_configs')
    # Note: Cannot remove individual enum values in PostgreSQL. tierchangetrigger type remains.
```

### Scope Boundaries

**IN SCOPE (Story 6.4):**
- tier_configs table + model + seed data
- tier_histories table + model
- TierChangeTrigger enum
- TierService (evaluate, assign, validate)
- Admin CRUD endpoints for tier configs
- Admin manual evaluate + override endpoints
- Admin tier history endpoint
- Update ADVERTISER_TIERS rates to match new system
- New AuditAction values (TIER_PROMOTED, TIER_DEMOTED)
- Backend tests

**OUT OF SCOPE (later stories):**
- Story 6.5: Advertiser-facing tier progress view (TierCard, progress bars, tier history page)
- Story 6.6: Automatic tier evaluation triggers (on order completion, background demotion task, grace period)
- Story 6.5: GET /advertiser/tier and GET /advertiser/tier/history endpoints
- Frontend tier components (TierBadge, TierCard, TierProgressBar, etc.)
- Refactoring `_process_advertiser_tier()` in orders.py (story 6.6)

### Project Structure Notes

- Alignment with existing service pattern: `tier_service.py` alongside `commission_service.py` and `audit_service.py`
- Admin endpoints in `admin.py` under `/admin/tiers/` namespace — consistent with existing `/admin/advertiser-earnings`
- Models in `marketing.py` alongside existing AdvertiserTier enum — keeps tier code co-located
- Migration follows `NNN_short_desc.py` pattern with `<=32 char` revision IDs

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Story 6.4]
- [Source: _bmad-output/planning-artifacts/epics.md#Architecture: Commission & Tier Engine]
- [Source: _bmad-output/planning-artifacts/epics.md#Architecture: API Design]
- [Source: _bmad-output/planning-artifacts/epics.md#Architecture: Data Migration]
- [Source: _bmad-output/planning-artifacts/epics.md#Architecture: Testing]
- [Source: backend/app/models/marketing.py#AdvertiserTier enum + ADVERTISER_TIERS dict]
- [Source: backend/app/services/commission_service.py#Commission calculation functions]
- [Source: backend/app/routers/orders.py:60-114#_process_advertiser_tier]
- [Source: backend/app/models/audit.py#AuditAction enum + AuditLog model]
- [Source: _bmad-output/implementation-artifacts/6-3-view-commission-pipeline-in-real-time.md#Previous story context]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- Fixed `payment_code` -> `verification_code` in test helper (Order model field name)
- Fixed `old_tier.value` AttributeError: SQLAlchemy returns raw string for enum columns on freshly-created objects; added `AdvertiserTier()` normalization in `assign_tier()`
- Fixed test isolation: tier service tests were polluting shared `advertiser_user` fixture by modifying its tier; switched to dedicated test users
- Fixed pre-existing bug in `test_commission_pipeline_empty`: was using `str(fresh_adv.id)` as JWT subject instead of `discord_id`
- Updated existing test assertions in `test_advertiser_tiers.py` to match new rate values (Silver 0.27->0.30, Gold 0.30->0.35, Platinum 0.33->0.38, Diamond 0.35->0.40)

### Completion Notes List

- All 5 tasks completed with 26 tests passing (9 tier service + 6 admin tier + 11 existing advertiser tests)
- TierConfig and TierHistory models added to marketing.py with proper enum handling
- TierService implements evaluate_advertiser (30-day sliding window), assign_tier (flush-only), validate_configs (monotonicity)
- ADVERTISER_TIERS rates updated: Silver 27%->30%, Gold 30%->35%, Platinum 33%->38%, Diamond 35%->40%
- Admin endpoints: GET/PUT /admin/tiers, POST evaluate/{user_id}, POST override/{user_id}, GET history
- commission_service.py: get_rate_bp() accepts optional config_rate_bp override; new get_rate_bp_from_config() reads from DB with dict fallback
- Migration 025_tier_cfg_hist seeds Bronze/Silver/Gold/Platinum configs

### Senior Developer Review (AI)

**Reviewer:** MaleSyrup on 2026-03-09
**Outcome:** Approved with fixes applied

**Issues Found & Fixed (7 total):**

1. **HIGH — assign_tier same-tier bug**: Added ValueError guard when new_tier == old_tier to prevent incorrect TIER_DEMOTED audit entries. Added `test_assign_tier_same_tier_raises` test.
2. **MEDIUM — Incomplete audit log user info**: assign_tier now loads triggering user to populate user_name and user_role in audit entries.
3. **MEDIUM — No min_completion_rate monotonicity**: validate_configs now checks min_completion_rate is non-decreasing across tiers. Added `test_validate_configs_completion_rate_non_monotonic_rejected` and `test_admin_update_tier_config_completion_rate_rejected` tests.
4. **MEDIUM — Weak history pagination test**: Rewrote `test_admin_tier_history_paginated` with proper assertions for entry structure, total_count, and user_id filtering.
5. **MEDIUM — TierHistory.trigger create_type=True**: Changed to create_type=False to match project convention (Alembic manages enum types).
6. **LOW — Inline imports in commission_service**: Moved sqlalchemy and TierConfig imports to top-level.
7. **LOW — History pagination lacks total count**: Added TierHistoryPageResponse wrapper with total_count, page, page_size fields. Updated all tests consuming the endpoint.

### File List

**Created:**
- `backend/app/services/tier_service.py` — Tier evaluation and assignment service
- `backend/alembic/versions/025_tier_cfg_hist.py` — Migration for tier_configs + tier_histories tables
- `backend/tests/test_tier_service.py` — 12 tier service tests (was 9, +3 from review)

**Modified:**
- `backend/app/models/marketing.py` — Added TierChangeTrigger enum, TierConfig model, TierHistory model; updated ADVERTISER_TIERS rates; fixed create_type on TierHistory.trigger
- `backend/app/models/audit.py` — Added TIER_PROMOTED and TIER_DEMOTED to AuditAction enum
- `backend/app/models/__init__.py` — Registered TierChangeTrigger, TierConfig, TierHistory
- `backend/app/routers/admin.py` — Added tier management endpoints, Pydantic schemas, TierHistoryPageResponse; added completion_rate to validation_list
- `backend/app/services/commission_service.py` — Top-level imports; added config_rate_bp override to get_rate_bp(), added get_rate_bp_from_config()
- `backend/tests/test_advertiser.py` — 9 admin tier management tests (was 6, +2 from review + 1 strengthened), fixed history endpoint response shape
- `backend/tests/test_advertiser_tiers.py` — Updated rate assertions to match new tier rates
