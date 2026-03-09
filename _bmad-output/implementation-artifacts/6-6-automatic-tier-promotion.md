# Story 6.6: Automatic Tier Promotion

Status: done
Created: 2026-03-09
Epic: 6 — Advertiser Commission & Tier System
Priority: High (FR51, Wave 1 — automatic tier state machine)

## Story

As a system,
I want to automatically promote advertisers when they meet tier thresholds and demote them when metrics fall below thresholds after a grace period,
so that tier advancement is immediate on order completion and demotion is fair with 7-day warning.

## Acceptance Criteria

1. **Given** an advertiser completes an order that causes their 30-day metrics to meet a higher tier threshold
   **When** the order completion event fires
   **Then** the tier evaluation runs immediately for that advertiser
   **And** if qualified, the advertiser is promoted to the higher tier
   **And** the promotion is written atomically to both TierHistory and AuditLog in the same transaction

2. **Given** an advertiser is promoted
   **When** the promotion is processed
   **Then** the advertiser is notified via a Sonner toast with tier-color accent, Shield icon, and celebratory message
   **And** the TierBadge animates with a Framer Motion scale spring

3. **Given** a background demotion evaluation runs every 6 hours
   **When** an advertiser's metrics fall below their current tier threshold
   **Then** a 7-day grace notification is sent before demotion executes
   **And** the grace period allows the advertiser time to recover

4. **Given** a tier evaluation fails for a specific advertiser
   **When** the error occurs
   **Then** the error is logged with advertiser_id
   **And** the failing advertiser is skipped
   **And** the batch evaluation continues for remaining advertisers

## Tasks / Subtasks

- [x] Task 1: Refactor `_process_advertiser_tier()` in orders.py to use new tier system (AC: 1)
  - [x] 1.1 Replace `get_tier_for_gold()` call with `tier_service.evaluate_advertiser(db, user.id)`
  - [x] 1.2 Compare returned tier against `user.advertiser_tier` — if higher, call `tier_service.assign_tier()` with `trigger=TierChangeTrigger.ORDER_COMPLETION`
  - [x] 1.3 Remove gold-threshold-based upgrade logic (`total_advertised_gold`, `get_tier_for_gold()`, threshold comparisons)
  - [x] 1.4 Keep `order.commission_rate_at_completion` snapshot (still needed for payout)
  - [x] 1.5 Keep Discord bot webhook notification on promotion (existing pattern)
  - [x] 1.6 Add error handling: wrap in try/except, log error with advertiser_id, never fail the order completion

- [x] Task 2: Create background tier demotion task in main.py (AC: 3, 4)
  - [x] 2.1 Add `tier_demotion_evaluation_task()` async function:
    - Runs every 6 hours (21600 seconds)
    - Initial offset: 300s after startup (avoid thundering herd with other tasks)
    - Query all active advertisers (users with advertiser role/orders)
    - For each advertiser: call `evaluate_advertiser(db, user.id)`
    - If evaluated tier < current tier: check grace period status
  - [x] 2.2 Grace period logic:
    - First detection (no existing grace): create `TierHistory` entry with `trigger=SCHEDULED_EVALUATION`, `reason="Grace period started: metrics below {current_tier} thresholds"`, BUT do NOT change `user.advertiser_tier` yet
    - Subsequent detection (grace exists, < 7 days old): skip — grace period still active
    - Grace expired (grace entry > 7 days old): execute demotion via `assign_tier()` with `trigger=SCHEDULED_EVALUATION`, `reason="Demoted after 7-day grace period"`
    - Recovery (metrics now qualify): no action needed — grace entry becomes stale, no demotion
  - [x] 2.3 Register task in lifespan startup alongside existing tasks, add to shutdown cancel list
  - [x] 2.4 Error isolation: wrap each advertiser evaluation in try/except, log error, continue batch

- [x] Task 3: Add grace period detection to tier_service.py (AC: 3)
  - [x] 3.1 Add `get_grace_period_entry(db, user_id) -> TierHistory | None`:
    - Query most recent `TierHistory` where `trigger=SCHEDULED_EVALUATION` AND `old_tier == new_tier` (grace marker) AND `created_at` within last 7 days
    - Returns the entry if found, None otherwise
  - [x] 3.2 Add `is_in_grace_period(db, user_id) -> bool`: convenience wrapper over `get_grace_period_entry`
  - [x] 3.3 Add `create_grace_marker(db, user_id, current_tier, reason)`:
    - Creates TierHistory with `old_tier=current_tier`, `new_tier=current_tier` (same tier — grace marker, not actual change)
    - `trigger=SCHEDULED_EVALUATION`
    - `reason=reason`
    - Uses `db.flush()` only

- [x] Task 4: Frontend promotion notification (AC: 2)
  - [x] 4.1 Add Sonner toast notification for tier promotion in TierCard:
    - When TanStack Query detects tier change (compare previous data with new data via `onSuccess` or `useEffect`)
    - Toast: tier-color accent, Shield icon, celebratory message "Congratulations! You've been promoted to {tier}!"
    - Use Sonner `toast.success()` with custom styling
  - [x] 4.2 Add Framer Motion scale spring animation to TierBadge:
    - Props: `animate?: boolean` (default false)
    - When `animate=true`: `initial={{ scale: 0.8 }}`, `animate={{ scale: 1 }}`, `transition={{ type: "spring", stiffness: 300, damping: 15 }}`
    - TierCard triggers this by passing `animate={justPromoted}` where `justPromoted` is derived from query data change
  - [x] 4.3 Add demotion/grace period Sonner notification:
    - Grace period: amber warning toast "Your {tier} tier is at risk. Complete X more orders in the next Y days to maintain your status."
    - Demotion: empathetic toast "Your tier has been updated to {tier}. Keep going — you can earn it back!"

- [x] Task 5: Write backend tests (AC: 1, 3, 4)
  - [x] 5.1 Test promotion on order completion:
    - Create advertiser at Bronze, create enough orders to qualify for Silver, complete last order → verify tier changes to SILVER
    - Verify TierHistory entry with `trigger=ORDER_COMPLETION`
    - Verify AuditLog entry with `action=TIER_PROMOTED`
  - [x] 5.2 Test no promotion when already at correct tier:
    - Advertiser at Silver with metrics qualifying for Silver → no change, no error
  - [x] 5.3 Test promotion skips when error occurs:
    - Mock tier_service.evaluate_advertiser to raise → order completion still succeeds
  - [x] 5.4 Test grace period creation:
    - Advertiser at Gold, metrics drop below Gold thresholds → grace marker created, tier unchanged
  - [x] 5.5 Test grace period expiry → demotion:
    - Create stale grace marker (>7 days) → evaluation triggers demotion to lower tier
  - [x] 5.6 Test grace period recovery:
    - Grace marker exists but metrics recovered → no demotion occurs
  - [x] 5.7 Test batch evaluation error isolation:
    - Multiple advertisers, one fails → others still evaluated
  - [x] 5.8 Test demotion never goes below Bronze:
    - Bronze advertiser with poor metrics → stays Bronze, no grace/demotion

## Dev Notes

### Critical Architecture: Two Tier Systems Must Be Reconciled

**Current state (BROKEN):** `_process_advertiser_tier()` in `orders.py` (lines 60–113) uses the **legacy** gold-threshold system:
- `get_tier_for_gold()` from `marketing.py` — threshold-based on cumulative `total_advertised_gold`
- Only upgrades, never downgrades
- Does NOT use `evaluate_advertiser()` from `tier_service.py`

**Target state:** Replace legacy logic with `tier_service.evaluate_advertiser()` which uses:
- 30-day order count (`completed_orders_30d >= config.min_orders_30d`)
- Completion rate (`completion_rate >= config.min_completion_rate`)
- This is the correct tier system as built in stories 6.4 and 6.5

**What to keep in `_process_advertiser_tier()`:**
- `order.commission_rate_at_completion = get_advertiser_rate(user.advertiser_tier)` — still needed (or update to read from tier_configs)
- Discord bot webhook for promotion notification
- Error isolation (order completion must never fail due to tier processing)

**What to remove:**
- `user.total_advertised_gold += order.total_gold` accumulation
- `get_tier_for_gold()` call and threshold comparison
- The "preserve admin override" logic (admin overrides are handled by `assign_tier()` which checks `trigger` type)

### Existing Infrastructure — DO NOT Rebuild

**tier_service.py functions (already exist):**
- `evaluate_advertiser(db, user_id)` — returns highest qualifying tier based on 30-day metrics
- `assign_tier(db, user_id, new_tier, trigger, triggered_by_id, reason)` — atomic dual-write (User + TierHistory + AuditLog), raises ValueError if same tier
- `get_active_configs(db)` — returns all active TierConfig rows ordered by sort_order
- `get_advertiser_metrics(db, user_id)` — returns 30-day order count and completion rate

**TierChangeTrigger enum values (marketing.py):**
- `ORDER_COMPLETION` — use for promotion on order completion
- `SCHEDULED_EVALUATION` — use for background demotion task and grace markers
- `ADMIN_OVERRIDE` — not used in this story
- `SYSTEM_MIGRATION` — not used in this story

**AuditAction enum values (already exist):**
- `TIER_PROMOTED` — used by `assign_tier()` when new tier > old tier
- `TIER_DEMOTED` — used by `assign_tier()` when new tier < old tier

**Background task pattern (main.py):**
```python
async def my_monitoring_task():
    await asyncio.sleep(INITIAL_OFFSET)  # Stagger startup
    while True:
        try:
            async with AsyncSessionLocal() as db:
                # ... work ...
                await db.commit()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Task error")
        await asyncio.sleep(INTERVAL)
```
Register in lifespan: `tier_task = asyncio.create_task(tier_demotion_evaluation_task())`
Cancel in shutdown: add to the cancel list alongside `sla_task`, etc.

**Frontend TierCard (already exists):**
- `frontend/src/components/advertiser/TierCard.tsx` — fetches `GET /advertiser/tier` every 30s
- `frontend/src/components/advertiser/TierBadge.tsx` — renders tier badge with dynamic color
- Both already use TanStack Query and Framer Motion

### Grace Period Design

The grace period is implemented as a **TierHistory marker** (old_tier == new_tier, trigger=SCHEDULED_EVALUATION):
- **Why TierHistory?** It's queryable, has timestamps, and the model already supports it. No new table needed.
- **Detection:** Query TierHistory for recent (≤7 days) entries where old_tier == new_tier AND trigger == SCHEDULED_EVALUATION
- **Grace message source:** Story 6.5 already calculates `grace_period_active` and `grace_period_message` in the `GET /advertiser/tier` endpoint — this story adds the actual enforcement (demotion after 7 days)
- **Recovery:** If an advertiser completes enough orders during grace, their metrics recover and no demotion happens. The stale grace marker is harmless.

### Key Design Decisions

1. **Promotion is synchronous, demotion is asynchronous**: Promotions happen in the same request as order completion (fast, rewarding). Demotions happen via background task (fair, gives grace period).

2. **Grace markers use same-tier TierHistory entries**: `old_tier == new_tier` with `trigger=SCHEDULED_EVALUATION` signals "grace period started." This avoids adding a new model or column.

3. **Background task queries ALL advertisers**: Simple batch approach. At current scale (<30 advertisers) this is trivially fast. If scale grows, add pagination or Redis-cached metrics.

4. **assign_tier() raises ValueError on same-tier**: The promotion path must check `new_tier != current_tier` before calling `assign_tier()`. The demotion path must determine the correct lower tier (not just "one tier down" — re-evaluate from scratch).

5. **Order completion must never fail due to tier processing**: Wrap all tier logic in try/except. Log errors, skip tier update, but always complete the order.

### Architecture Compliance

- No new router files — tier logic in `orders.py` (promotion) and `main.py` (demotion task) [Source: architecture.md#D6]
- Dual-write: `assign_tier()` already handles TierHistory + AuditLog atomically [Source: architecture.md#D3]
- Tier evaluation: hybrid pattern — ORDER_COMPLETION for promotion, SCHEDULED_EVALUATION for demotion [Source: architecture.md#D4]
- Service functions MUST NOT commit — `db.flush()` only; caller/task owns commit
- Background task uses FastAPI lifespan pattern (same as SLA monitoring) [Source: architecture.md#D4]
- Frontend: Sonner for toasts, Framer Motion for animations [Source: architecture.md#UX: Animations]
- Grace period warning: NO animation (static amber display) [Source: architecture.md#UX: Animations]
- Promotion badge: Framer Motion scale spring [Source: architecture.md#UX: Animations]
- UPPERCASE enum values for all database entries [Source: architecture.md#Naming Patterns]
- Naive UTC datetimes only (asyncpg strict requirement)

### File Structure Requirements

**Files to CREATE:**
- None — all changes extend existing files

**Files to MODIFY:**
- `backend/app/routers/orders.py` — Refactor `_process_advertiser_tier()` to use `tier_service.evaluate_advertiser()` + `assign_tier()`
- `backend/app/main.py` — Add `tier_demotion_evaluation_task()` background task
- `backend/app/services/tier_service.py` — Add `get_grace_period_entry()`, `is_in_grace_period()`, `create_grace_marker()`
- `frontend/src/components/advertiser/TierCard.tsx` — Add promotion/demotion Sonner toast detection
- `frontend/src/components/advertiser/TierBadge.tsx` — Add optional `animate` prop with Framer Motion spring
- `backend/tests/test_tier_service.py` — Add promotion-on-completion, grace period, demotion tests

**Files to REFERENCE (read-only):**
- `backend/app/models/marketing.py` — AdvertiserTier, TierChangeTrigger, TierConfig, TierHistory, `get_advertiser_rate()`
- `backend/app/services/audit_service.py` — `log_audit_event()` pattern (already called by `assign_tier`)
- `backend/app/services/tier_service.py` — existing `evaluate_advertiser()`, `assign_tier()` signatures
- `backend/tests/conftest.py` — Test fixtures (advertiser_user, tier config seeding)
- `frontend/src/components/advertiser/TierCard.tsx` — Current TanStack Query setup
- `frontend/src/components/advertiser/TierBadge.tsx` — Current component API

### Testing Requirements

| Test | What It Validates | File |
|---|---|---|
| `test_promotion_on_order_completion` | Order completion triggers tier promotion via evaluate_advertiser | test_tier_service.py |
| `test_no_promotion_when_same_tier` | Advertiser already at correct tier → no change | test_tier_service.py |
| `test_promotion_error_does_not_fail_order` | Tier error during order completion → order still completes | test_tier_service.py |
| `test_grace_period_creation` | Below-threshold advertiser gets grace marker | test_tier_service.py |
| `test_grace_period_expiry_triggers_demotion` | 7-day-old grace marker → demotion executes | test_tier_service.py |
| `test_grace_period_recovery` | Metrics recovered during grace → no demotion | test_tier_service.py |
| `test_batch_error_isolation` | One advertiser fails → others still evaluated | test_tier_service.py |
| `test_bronze_never_demoted` | Bronze advertiser → no grace/demotion created | test_tier_service.py |

Test infrastructure: Real PostgreSQL via SSH tunnel, NullPool isolation, schema reset per session. Use existing `advertiser_user`, `admin_user` fixtures from `conftest.py`. Create tier config fixtures matching `test_tier_service.py` session-scoped pattern.

### Previous Story Intelligence

**From Story 6.5 (tier progress and benefits):**
- `GET /advertiser/tier` endpoint already detects grace period (`grace_period_active`, `grace_period_message`) — this is display-only. Story 6.6 adds the enforcement.
- `get_advertiser_metrics()` was extracted from `evaluate_advertiser()` — reuse for metrics checks.
- TierCard fetches every 30s — promotion detection can compare previous vs current query data.
- Code review fixed: `evaluate_advertiser()` was refactored to use `get_advertiser_metrics()` internally.

**From Story 6.4 (tier assignment + dynamic rates):**
- `assign_tier()` does dual-write: User.advertiser_tier + TierHistory + AuditLog in single flush
- `assign_tier()` raises ValueError if new_tier == old_tier — caller MUST check before calling
- `validate_configs()` enforces monotonicity — tier ordering is guaranteed consistent
- 19 tests in `test_advertiser_tiers.py` cover admin endpoints, not service-level promotion/demotion

**From Epic 5 retrospective:**
- Service functions MUST NOT commit — `db.flush()` only
- Background task audit-log dedup: query AuditLog for recent entries instead of in-memory sets
- `await db.flush()` before `db.refresh()` when reading back changes

### Library & Framework Requirements

| Technology | Version | Usage in This Story |
|---|---|---|
| FastAPI | 0.128.0 | Background task via lifespan pattern |
| SQLAlchemy | 2.0.46 | TierHistory queries for grace period detection |
| Pydantic | 2.12 | No new schemas needed (existing tier response schemas sufficient) |
| React | 19.2.4 | TierCard promotion detection, TierBadge animation |
| TanStack Query | v5 | `onSuccess` / `useEffect` for detecting tier changes |
| Framer Motion | 12.x | TierBadge scale spring animation on promotion |
| Sonner | latest | Toast notifications for promotion/demotion |
| lucide-react | latest | Shield icon in toast (reuse from TierBadge) |

### Scope Boundaries

**IN SCOPE (Story 6.6):**
- Refactor `_process_advertiser_tier()` to use new tier system
- Background demotion evaluation task (6-hour interval)
- Grace period logic (7-day window with TierHistory markers)
- Frontend promotion Sonner toast + TierBadge animation
- Frontend grace/demotion Sonner notifications
- Backend tests for promotion, demotion, grace period, error isolation

**OUT OF SCOPE (later stories):**
- Story 6.7: Advertiser performance leaderboard
- Story 6.8: Advertiser referral tracking
- Removing legacy `ADVERTISER_TIERS` dict / `get_tier_for_gold()` (leave for backward compat until all endpoints migrated)
- WebSocket tier change events (Wave 2 — current approach uses TanStack Query polling)
- Redis caching for tier evaluation metrics (add later if needed)
- Diamond tier (not seeded in migration, deferred)

### Project Structure Notes

- All changes extend existing files — no new files created
- Background task follows established pattern from SLA monitoring and stale payment monitoring in main.py
- Grace period uses TierHistory model (no new tables or migrations needed)
- Frontend changes are minimal — Sonner toast + animation prop on existing components

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Story 6.6: Automatic Tier Promotion]
- [Source: _bmad-output/planning-artifacts/architecture.md#D4: Tier Evaluation — Hybrid]
- [Source: _bmad-output/planning-artifacts/architecture.md#D3: Tier History — Dual-Write]
- [Source: _bmad-output/planning-artifacts/architecture.md#UX: Animations & Interactions]
- [Source: _bmad-output/planning-artifacts/architecture.md#Process Patterns: Tier Evaluation Pattern]
- [Source: _bmad-output/implementation-artifacts/6-5-view-tier-progress-and-benefits.md]
- [Source: _bmad-output/implementation-artifacts/6-4-tier-assignment-by-order-volume-with-dynamic-rates.md]
- [Source: backend/app/services/tier_service.py#evaluate_advertiser, assign_tier, get_advertiser_metrics]
- [Source: backend/app/routers/orders.py#_process_advertiser_tier (lines 60-113)]
- [Source: backend/app/main.py#lifespan, sla_monitoring_task pattern]
- [Source: backend/app/models/marketing.py#TierChangeTrigger, AdvertiserTier]

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
None — all tests passed on first run.

### Completion Notes List
- Refactored `_process_advertiser_tier()` to use `tier_service.evaluate_advertiser()` + `assign_tier()` instead of legacy `get_tier_for_gold()`. Removed gold accumulation logic. Kept commission rate snapshot and Discord webhook. Full try/except error isolation.
- Added `tier_demotion_evaluation_task()` background task (6h interval, 300s startup offset). Queries all advertiser-role users, evaluates metrics, creates grace markers or executes demotions. Per-advertiser error isolation with rollback.
- Added 3 grace period functions to `tier_service.py`: `get_grace_period_entry()`, `is_in_grace_period()`, `create_grace_marker()`. Grace markers use same-tier TierHistory entries with SCHEDULED_EVALUATION trigger.
- TierBadge: Added optional `animate` prop with Framer Motion scale spring (`initial={scale:0.8}`, spring stiffness 300, damping 15).
- TierCard: Added `useEffect` comparing previous vs current tier via `useRef`. Promotion triggers `toast.success()` with Shield icon and tier-color accent + badge animation. Demotion triggers empathetic toast. Grace period triggers amber warning toast.
- 8 new backend tests (19 total in test_tier_service.py): promotion on order completion, no promotion when same tier, error isolation on order completion, grace period creation, grace period expiry demotion, grace period recovery, batch error isolation, bronze never demoted. All 19 passed.
- Frontend build passes (TypeScript + Vite production build with noUnusedLocals).

### Change Log
- 2026-03-09: Story 6.6 implementation complete — automatic tier promotion/demotion with grace period
- 2026-03-09: Code review (Claude Opus 4.6) — 7 issues found (1H, 4M, 2L), all fixed:
  - H1: Fixed grace period toast firing every 30s poll (added prevGraceRef transition detection)
  - M1: Removed unused `get_tier_for_gold` import from orders.py
  - M2: Extracted `TIER_ORDER` constant to marketing.py, replaced 3 inline duplicates
  - M3: Changed raw string `"advertiser"` to `UserRole.ADVERTISER` enum in demotion task query
  - M4: Removed duplicated `_utc_now_naive()` from main.py, imported from tier_service
  - L1: Improved `test_batch_error_isolation` to use `patch.object` on actual evaluate_advertiser
  - L2: Added tier-color border accent to demotion toast for visual consistency with promotion toast

### File List
- `backend/app/routers/orders.py` — Refactored `_process_advertiser_tier()` to use tier_service
- `backend/app/main.py` — Added `tier_demotion_evaluation_task()` background task + lifespan registration
- `backend/app/services/tier_service.py` — Added `get_grace_period_entry()`, `is_in_grace_period()`, `create_grace_marker()`
- `backend/app/models/marketing.py` — Added `TIER_ORDER` canonical constant
- `frontend/src/components/advertiser/TierBadge.tsx` — Added `animate` prop with Framer Motion spring
- `frontend/src/components/advertiser/TierCard.tsx` — Added promotion/demotion/grace Sonner toast detection
- `backend/tests/test_tier_service.py` — Added 8 new tests for promotion, demotion, grace period, error isolation
