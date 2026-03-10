# Story 7.4: Customer Loyalty Tiers

Status: done

## Story

As a system,
I want to assign customers loyalty tiers based on completed order count,
so that returning customers are recognized and rewarded for their continued patronage.

## Acceptance Criteria

1. **Given** a loyalty tier system is configured with order count thresholds
   **When** a customer completes an order
   **Then** their completed order count is evaluated against tier thresholds
   **And** they are assigned the highest tier they qualify for

2. **Given** a customer reaches a new loyalty tier
   **When** the tier is assigned
   **Then** the customer is notified of their new tier and benefits
   **And** the tier change is recorded for analytics

3. **Given** a customer views their profile
   **When** their loyalty tier is displayed
   **Then** they see their current tier, benefits, and progress toward the next tier

4. **Given** the loyalty tier system is configured
   **When** thresholds are set by an admin
   **Then** tier thresholds must be monotonically increasing
   **And** all existing customers are evaluated against the new thresholds

## Tasks / Subtasks

- [x] Task 1: Backend — Customer loyalty tier enum + migration (AC: #1, #4)
  - [x] 1.1 Add `CustomerLoyaltyTier` enum to `backend/app/models/marketing.py` (BRONZE, SILVER, GOLD, PLATINUM, DIAMOND) with `CUSTOMER_LOYALTY_TIERS` dict and `CUSTOMER_TIER_ORDER` list — follow exact pattern from `AdvertiserTier`
  - [x] 1.2 Add `CustomerLoyaltyTierConfig` model to `backend/app/models/marketing.py` — fields: `tier_level` (CustomerLoyaltyTier, unique), `display_name` (String 50), `min_completed_orders` (Integer), `discount_percentage` (Integer, 0-100, basis points NOT needed since discounts are simple percentages), `color` (String 10), `sort_order` (Integer), `is_active` (Boolean). Follow `TierConfig` pattern exactly.
  - [x] 1.3 Add `CustomerTierHistory` model to `backend/app/models/marketing.py` — fields: `user_id` (FK users.id, indexed), `old_tier` (CustomerLoyaltyTier), `new_tier` (CustomerLoyaltyTier), `trigger` (TierChangeTrigger — reuse existing enum), `triggered_by_id` (FK users.id, nullable), `reason` (Text, nullable), `created_at`. Follow `TierHistory` pattern exactly.
  - [x] 1.4 Add `customer_loyalty_tier` column to `User` model in `backend/app/models/user.py` — `Mapped[CustomerLoyaltyTier]` with `default=CustomerLoyaltyTier.BRONZE.value`, `server_default="bronze"`. Place under a new `# Customer loyalty tier system` comment block after the advertiser tier block (line 66).
  - [x] 1.5 Create Alembic migration `028_customer_loyalty` — creates `customerloyaltytier` enum type, `customer_loyalty_tier_configs` table, `customer_tier_histories` table, adds `customer_loyalty_tier` column to `users` (default 'bronze'). Seed default configs. **CRITICAL: Revision ID must be <=32 chars.** Use `depends_on = "027_review_reminder_audit"`.

- [x] Task 2: Backend — Customer loyalty tier service (AC: #1, #2, #4)
  - [x] 2.1 Create `backend/app/services/customer_tier_service.py` — mirror `tier_service.py` structure:
    - `get_active_loyalty_configs(db)` — load CustomerLoyaltyTierConfig ordered by sort_order
    - `get_customer_completed_count(db, user_id)` — SQL `func.count()` of COMPLETED orders where `customer_id == user_id` (lifetime, NOT 30-day window — per FR57 "completed order count")
    - `evaluate_customer_loyalty(db, user_id)` — iterate configs highest-to-lowest, return highest tier where `completed_count >= min_completed_orders`
    - `assign_customer_tier(db, user_id, new_tier, trigger, triggered_by_id=None, reason=None)` — update `User.customer_loyalty_tier`, write `CustomerTierHistory`, write `AuditLog` (reuse TIER_PROMOTED/TIER_DEMOTED actions). Uses `db.flush()` only.
    - `validate_loyalty_configs(configs)` — `min_completed_orders` must be strictly increasing by sort_order
  - [x] 2.2 **CRITICAL: No grace period or demotion for customer loyalty.** Customer tiers are based on lifetime completed orders — they can only go up, never down. No background demotion task needed. This is the key difference from advertiser tiers.

- [x] Task 3: Backend — Trigger tier evaluation on order completion (AC: #1, #2)
  - [x] 3.1 In `backend/app/routers/orders.py`, in the order completion handler (where advertiser tier evaluation already runs), add customer tier evaluation: call `evaluate_customer_loyalty(db, order.customer_id)`, compare with current tier, if higher call `assign_customer_tier(...)` with trigger `ORDER_COMPLETION`
  - [x] 3.2 Add `LOYALTY_TIER_PROMOTED` to `AuditAction` enum in `backend/app/models/audit.py` (separate from advertiser `TIER_PROMOTED` for clarity in audit logs). Add to the PostgreSQL enum in migration.
  - [x] 3.3 Fire Discord webhook notification on promotion (fire-and-forget, same pattern as advertiser tier promotion in orders.py lines 80-124)

- [x] Task 4: Backend — Customer tier API endpoints (AC: #3)
  - [x] 4.1 Add `GET /customer/tier` to `backend/app/routers/customer.py` — returns `CustomerTierProgressResponse` with: `current_tier`, `current_tier_display`, `current_color`, `completed_orders` (lifetime count), `next_tier` (name or null), `next_tier_display`, `next_tier_orders_required` (threshold or null), `orders_progress_pct` (0-100), `tier_benefits` (list of all tiers with is_current/is_next flags, discount_percentage). Follow `GET /advertiser/tier` response pattern.
  - [x] 4.2 Add `GET /customer/tier/history` to `backend/app/routers/customer.py` — paginated tier change history (page, page_size). Returns `CustomerTierHistoryPageResponse` with items, total_count, page, page_size. Follow `GET /advertiser/tier/history` pattern.
  - [x] 4.3 Add `CustomerTierProgressResponse`, `CustomerTierBenefitInfo`, `CustomerTierHistoryItem`, `CustomerTierHistoryPageResponse` schemas **inline in customer.py** (same pattern as `CustomerStatsResponse` — no separate schema file).

- [x] Task 5: Backend — Admin loyalty tier management endpoints (AC: #4)
  - [x] 5.1 Add `GET /admin/loyalty-tiers` to `backend/app/routers/admin.py` — list all active customer loyalty tier configs
  - [x] 5.2 Add `PUT /admin/loyalty-tiers/{tier_level}` to `backend/app/routers/admin.py` — update thresholds, discount_percentage, display_name, color. Validate monotonicity before saving. Log `ADMIN_SETTING_CHANGED` in audit.
  - [x] 5.3 Add `POST /admin/loyalty-tiers/evaluate/{user_id}` — manually evaluate customer tier (promote only, no demotion)
  - [x] 5.4 Add `POST /admin/loyalty-tiers/override/{user_id}` — direct tier override with required reason. Log audit with `triggered_by_id`.

- [x] Task 6: Frontend — Customer tier API types and calls (AC: #3)
  - [x] 6.1 Add `CustomerTierProgress`, `CustomerTierBenefit`, `CustomerTierHistoryItem`, `CustomerTierHistoryPage` interfaces to `frontend/src/services/api/customer.ts`
  - [x] 6.2 Add `getTierProgress()` method — `GET /customer/tier`
  - [x] 6.3 Add `getTierHistory(page?: number)` method — `GET /customer/tier/history`
  - [x] 6.4 Export new types from barrel `frontend/src/services/api.ts`

- [x] Task 7: Frontend — Customer tier display on Dashboard (AC: #3)
  - [x] 7.1 Create `frontend/src/components/customer/CustomerTierCard.tsx` — reuse `TierBadge` and `TierProgressBar` from `frontend/src/components/advertiser/`. Move these shared components to `frontend/src/components/shared/` and re-export from both locations OR import directly from advertiser (simpler, less churn — prefer this).
  - [x] 7.2 CustomerTierCard shows: current tier badge (TierBadge), current discount rate, progress bar to next tier ("X of Y orders"), tier benefits grid (all 5 tiers). Use TanStack Query with key `['customer-tier']`, refetchInterval: 30s.
  - [x] 7.3 Embed CustomerTierCard in `frontend/src/pages/Dashboard.tsx` — place above the orders table, below the stat cards. Only render if `customerTierQuery.data` is loaded.
  - [x] 7.4 Detect tier promotions via `useRef` comparing previous tier to current — show Sonner toast on promotion with tier-color accent

- [x] Task 8: Frontend — Customer tier history page (AC: #3)
  - [x] 8.1 Create `frontend/src/pages/customer/CustomerTierHistoryPage.tsx` — paginated history with tier badges, border color coding (green=promotion, purple=override). Follow `TierHistoryPage.tsx` pattern exactly.
  - [x] 8.2 Add route `/dashboard/tier/history` to `frontend/src/App.tsx` (or routes file) — lazy-loaded
  - [x] 8.3 Add "View tier history" link in CustomerTierCard

- [x] Task 9: Backend tests (AC: all)
  - [x] 9.1 Create `backend/tests/test_customer_loyalty.py`:
    - Test `get_customer_completed_count` returns correct count
    - Test `evaluate_customer_loyalty` promotes correctly at threshold
    - Test `evaluate_customer_loyalty` returns BRONZE for 0 orders
    - Test `assign_customer_tier` writes history + audit log
    - Test `assign_customer_tier` raises ValueError if same tier
    - Test `validate_loyalty_configs` rejects non-monotonic thresholds
  - [x] 9.2 Integration tests:
    - Test `GET /customer/tier` returns progress with correct fields
    - Test `GET /customer/tier/history` returns paginated history
    - Test `GET /admin/loyalty-tiers` returns configs
    - Test `PUT /admin/loyalty-tiers/{tier}` validates monotonicity
    - Test order completion triggers tier evaluation and promotion
    - Test unauthenticated returns 401 on all endpoints

## Dev Notes

### Architecture Decision: Parallel System vs Extending Advertiser Tiers

**Decision: Create a parallel customer loyalty tier system.** The advertiser tier system uses 30-day rolling metrics + commission rates in basis points + grace period demotion. Customer loyalty tiers use lifetime completed order count + discount percentages + no demotion. The data models are similar but the evaluation logic and business rules differ fundamentally. Creating separate models/services avoids coupling these distinct concerns.

**What to REUSE from advertiser tiers:**
- `TierChangeTrigger` enum (ORDER_COMPLETION, SCHEDULED_EVALUATION, ADMIN_OVERRIDE, SYSTEM_MIGRATION) — shared, already in DB
- `TierBadge` and `TierProgressBar` frontend components — import from advertiser directory
- `assign_tier` pattern (User field update + history + audit log + db.flush())
- `validate_configs` monotonicity check pattern
- API response structure (TierProgressResponse, TierHistoryPageResponse)

**What is NEW/DIFFERENT:**
- `CustomerLoyaltyTier` enum (separate from `AdvertiserTier` — different DB column)
- `CustomerLoyaltyTierConfig` table (uses `min_completed_orders` instead of `min_orders_30d` + `min_completion_rate`)
- `CustomerTierHistory` table (uses `CustomerLoyaltyTier` enum instead of `AdvertiserTier`)
- `discount_percentage` field (integer 0-100) instead of `commission_rate_bp`
- **No grace period, no demotion** — lifetime count only goes up
- **No background task** — evaluation only on order completion + admin override

### Default Tier Configuration (Seed in Migration)

| Tier | min_completed_orders | discount_percentage | color | sort_order |
|------|---------------------|--------------------|---------|----|
| Bronze | 0 | 0 | #CD7F32 | 1 |
| Silver | 5 | 3 | #C0C0C0 | 2 |
| Gold | 15 | 5 | #FFD700 | 3 |
| Platinum | 30 | 8 | #E5E4E2 | 4 |
| Diamond | 50 | 12 | #B9F2FF | 5 |

These thresholds and discounts are configurable by admins via `PUT /admin/loyalty-tiers/{tier_level}`. The discount is applied as a simple percentage off the order gold price.

### Migration: `028_customer_loyalty`

**Revision ID:** `028_customer_loyalty` (20 chars, within 32-char limit)
**Depends on:** `027_review_reminder_audit`

Creates:
1. `customerloyaltytier` PostgreSQL enum type (bronze, silver, gold, platinum, diamond)
2. `customer_loyalty_tier_configs` table
3. `customer_tier_histories` table
4. `customer_loyalty_tier` column on `users` table (default 'bronze')
5. Add `LOYALTY_TIER_PROMOTED` to `auditaction` enum

Seed default tier configs (see table above).

**Downgrade:** Drop column, tables, enum type. Use `op.execute("ALTER TYPE auditaction ...")` for enum rollback.

### Backend: `customer_tier_service.py` Key Differences from `tier_service.py`

```python
# customer_tier_service.py — key evaluation function
async def get_customer_completed_count(db: AsyncSession, user_id: UUID) -> int:
    """Count LIFETIME completed orders for a customer."""
    result = await db.execute(
        select(func.count(Order.id))
        .where(Order.customer_id == user_id)
        .where(Order.status == OrderStatus.COMPLETED)
    )
    return result.scalar() or 0

async def evaluate_customer_loyalty(db: AsyncSession, user_id: UUID) -> CustomerLoyaltyTier:
    """Evaluate which loyalty tier a customer qualifies for based on lifetime completed orders."""
    completed_count = await get_customer_completed_count(db, user_id)
    configs = await get_active_loyalty_configs(db)
    configs_desc = sorted(configs, key=lambda c: c.sort_order, reverse=True)
    for config in configs_desc:
        if completed_count >= config.min_completed_orders:
            return config.tier_level
    return CustomerLoyaltyTier.BRONZE
```

**Key:** No 30-day window. No completion rate. Just lifetime completed count. No demotion logic needed.

### Backend: Order Completion Integration

In `backend/app/routers/orders.py`, the order completion handler already evaluates advertiser tiers. Add customer tier evaluation in the same block:

```python
# After existing advertiser tier evaluation (around lines 80-124):
# Customer loyalty tier evaluation
if order.customer_id:
    from app.services.customer_tier_service import evaluate_customer_loyalty, assign_customer_tier
    evaluated_tier = await evaluate_customer_loyalty(db, order.customer_id)
    customer = await db.get(User, order.customer_id)
    current_tier = CustomerLoyaltyTier(customer.customer_loyalty_tier) if isinstance(customer.customer_loyalty_tier, str) else customer.customer_loyalty_tier
    if CUSTOMER_TIER_ORDER.index(evaluated_tier) > CUSTOMER_TIER_ORDER.index(current_tier):
        await assign_customer_tier(
            db, order.customer_id, evaluated_tier,
            trigger=TierChangeTrigger.ORDER_COMPLETION,
            reason=f"Promoted after completing order {order.id}"
        )
```

### Backend: API Response Shapes

**`GET /customer/tier` response:**
```python
class CustomerTierProgressResponse(BaseModel):
    current_tier: str  # "bronze"
    current_tier_display: str  # "Bronze"
    current_color: str  # "#CD7F32"
    current_discount: int  # 0 (percentage)
    completed_orders: int  # lifetime count
    next_tier: str | None
    next_tier_display: str | None
    next_tier_orders_required: int | None  # threshold
    orders_progress_pct: float  # 0-100
    tier_benefits: list[CustomerTierBenefitInfo]

class CustomerTierBenefitInfo(BaseModel):
    tier: str
    display_name: str
    color: str
    min_completed_orders: int
    discount_percentage: int
    is_current: bool
    is_next: bool
```

**`GET /customer/tier/history` response:** Same shape as advertiser `TierHistoryPageResponse` but with `CustomerLoyaltyTier` values.

### Frontend: Component Reuse Strategy

Import `TierBadge` and `TierProgressBar` directly from `frontend/src/components/advertiser/`:
```typescript
import { TierBadge } from '../advertiser/TierBadge'
import { TierProgressBar } from '../advertiser/TierProgressBar'
```

These components are generic — they take tier name, color, and values as props. No advertiser-specific logic inside. Moving to `shared/` is cleaner but higher churn; direct import is sufficient for now.

**CustomerTierCard placement in Dashboard.tsx:** Below stat cards, above orders table. Wrapped in a section with border and padding matching the existing stat card grid.

### Frontend: Tier History Route

Add to the router:
```typescript
{ path: '/dashboard/tier/history', element: <CustomerTierHistoryPage />, lazy: true }
```

The route is under `/dashboard/` (customer namespace) rather than `/customer/` since the existing customer dashboard is at `/dashboard`.

### Existing Fixtures for Tests (conftest.py)

- `customer_client` — httpx.AsyncClient with JWT for customer user
- `admin_client` — httpx.AsyncClient with JWT for admin user
- `test_customer` — seeded User with role=CUSTOMER
- `test_service` — seeded Service
- `async_session` — AsyncSession for direct DB operations
- **New fixture needed:** `seed_loyalty_tier_configs` — insert default CustomerLoyaltyTierConfig rows (Bronze-Diamond). Can be function-scoped since tests use `DROP SCHEMA CASCADE`.

### Anti-Patterns to Avoid

- **DO NOT** reuse `TierConfig` table for customer tiers — create separate `CustomerLoyaltyTierConfig` (different fields: `min_completed_orders` vs `min_orders_30d`/`min_completion_rate`, `discount_percentage` vs `commission_rate_bp`)
- **DO NOT** add demotion logic — customer loyalty is lifetime-only, always ascending
- **DO NOT** add a background evaluation task — evaluate only on order completion + admin override
- **DO NOT** use 30-day rolling window — FR57 says "completed order count" (lifetime)
- **DO NOT** use float for discount — `discount_percentage` is integer (0-100)
- **DO NOT** create `backend/app/schemas/customer_tier.py` — schemas go inline in customer.py router (established pattern)
- **DO NOT** use `datetime.utcnow()` — use `_utc_now_naive()` helper
- **DO NOT** commit in service functions — use `db.flush()` only
- **DO NOT** forget to add `LOYALTY_TIER_PROMOTED` to both Python enum AND PostgreSQL enum (migration)
- **DO NOT** forget `selectinload` when accessing relationships in async context
- **DO NOT** use `advertiser_tier` column for customers — add new `customer_loyalty_tier` column
- **DO NOT** hardcode tier colors in frontend — always use colors from API response (`tier_benefits[].color`)

### Key Patterns from Stories 7.1-7.3

- **Alembic revision ID limit:** <=32 chars. Use `028_customer_loyalty` (20 chars).
- **asyncpg datetime:** All datetimes naive UTC via `_utc_now_naive()`
- **Service functions MUST NOT commit:** Use `db.flush()` only; router owns commit
- **MissingGreenlet prevention:** Use `selectinload()` for relationships in async
- **SQL-first aggregation:** `func.count()` for completed order count — never load all rows
- **Inline schemas in router files:** CustomerStatsResponse pattern (no separate schema file for customer)
- **Flush before referencing auto-generated IDs:** `await db.flush()` after `db.add()` before using `.id`
- **Enum normalization:** `CustomerLoyaltyTier(raw_value) if isinstance(raw_value, str) else raw_value` before comparison

### Project Structure Notes

**Backend (new files):**
- `backend/app/services/customer_tier_service.py` — Evaluation, assignment, config validation
- `backend/alembic/versions/028_customer_loyalty.py` — Migration
- `backend/tests/test_customer_loyalty.py` — Tests

**Backend (modified files):**
- `backend/app/models/marketing.py` — Add `CustomerLoyaltyTier` enum, `CustomerLoyaltyTierConfig`, `CustomerTierHistory`
- `backend/app/models/user.py` — Add `customer_loyalty_tier` column
- `backend/app/models/audit.py` — Add `LOYALTY_TIER_PROMOTED` to `AuditAction`
- `backend/app/routers/orders.py` — Add customer tier evaluation in completion handler
- `backend/app/routers/customer.py` — Add `GET /customer/tier`, `GET /customer/tier/history` endpoints + schemas
- `backend/app/routers/admin.py` — Add loyalty tier management endpoints

**Frontend (new files):**
- `frontend/src/components/customer/CustomerTierCard.tsx` — Tier display card
- `frontend/src/pages/customer/CustomerTierHistoryPage.tsx` — Tier history page

**Frontend (modified files):**
- `frontend/src/services/api/customer.ts` — Add tier types and API calls
- `frontend/src/services/api.ts` — Export new types
- `frontend/src/pages/Dashboard.tsx` — Embed CustomerTierCard
- `frontend/src/App.tsx` (or routes file) — Add tier history route

### References

- [Source: backend/app/models/marketing.py#L21-106] — AdvertiserTier enum, ADVERTISER_TIERS, TIER_ORDER, TierConfig, TierHistory (patterns to mirror)
- [Source: backend/app/services/tier_service.py] — evaluate_advertiser, assign_tier, validate_configs (patterns to mirror)
- [Source: backend/app/routers/advertiser.py#L486-623] — GET /advertiser/tier, /advertiser/tier/history (API patterns to mirror)
- [Source: backend/app/routers/admin.py#L1977-2206] — Admin tier management endpoints (patterns to mirror)
- [Source: backend/app/routers/orders.py#L80-124] — Order completion + advertiser tier evaluation (integration point)
- [Source: backend/app/routers/customer.py] — Customer router (extend with tier endpoints)
- [Source: backend/app/models/user.py#L55-66] — User.advertiser_tier (add customer_loyalty_tier nearby)
- [Source: backend/app/models/audit.py#L90-92] — TIER_PROMOTED/TIER_DEMOTED (add LOYALTY_TIER_PROMOTED)
- [Source: backend/alembic/versions/025_tier_cfg_hist.py] — Tier migration pattern to follow
- [Source: frontend/src/components/advertiser/TierBadge.tsx] — Reusable tier badge component
- [Source: frontend/src/components/advertiser/TierProgressBar.tsx] — Reusable progress bar component
- [Source: frontend/src/components/advertiser/TierCard.tsx] — TierCard pattern to mirror for CustomerTierCard
- [Source: frontend/src/pages/advertiser/TierHistoryPage.tsx] — Tier history page pattern to mirror
- [Source: frontend/src/services/api/advertiser.ts#L87-121] — TierProgressResponse, TierHistoryPage types (patterns to mirror)
- [Source: _bmad-output/planning-artifacts/epics.md#Story-7.4] — Original acceptance criteria
- [Source: _bmad-output/implementation-artifacts/7-3-view-order-history-and-lifetime-statistics.md] — Previous story context

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- Fixed DB password auth by reading `backend/.env` for correct credentials
- Fixed Order NOT NULL violations in tests: added `verification_code`, `character_name`, `character_realm`, `faction`

### Completion Notes List

- All 9 tasks (35 subtasks) implemented and verified
- 16 backend tests passing against real PostgreSQL test database
- Frontend TypeScript check and production build both pass cleanly
- Parallel customer loyalty tier system fully separate from advertiser tiers
- No demotion logic — lifetime completed order count only goes up
- Fire-and-forget Discord webhook on promotion (never blocks order completion)
- Reused TierBadge/TierProgressBar from advertiser components (no duplication)

### File List

**New files:**
- `backend/app/services/customer_tier_service.py` — Tier evaluation, assignment, config validation
- `backend/alembic/versions/028_customer_loyalty.py` — Migration (enum, tables, column, seed data)
- `backend/tests/test_customer_loyalty.py` — 16 tests (unit + integration)
- `frontend/src/components/customer/CustomerTierCard.tsx` — Dashboard tier card with promotion detection
- `frontend/src/pages/customer/CustomerTierHistoryPage.tsx` — Paginated tier history page

**Modified files:**
- `backend/app/models/marketing.py` — Added CustomerLoyaltyTier enum, CustomerLoyaltyTierConfig, CustomerTierHistory models
- `backend/app/models/user.py` — Added `customer_loyalty_tier` column
- `backend/app/models/audit.py` — Added `LOYALTY_TIER_PROMOTED` to AuditAction enum
- `backend/app/routers/orders.py` — Added `_process_customer_loyalty_tier()` in both completion paths
- `backend/app/routers/customer.py` — Added GET /customer/tier, GET /customer/tier/history + inline schemas
- `backend/app/routers/admin.py` — Added loyalty tier management endpoints (GET, PUT, POST evaluate, POST override)
- `frontend/src/services/api/customer.ts` — Added tier types and API methods
- `frontend/src/services/api.ts` — Exported new customer tier types
- `frontend/src/pages/Dashboard.tsx` — Embedded CustomerTierCard
- `frontend/src/App.tsx` — Added /dashboard/tier/history route
