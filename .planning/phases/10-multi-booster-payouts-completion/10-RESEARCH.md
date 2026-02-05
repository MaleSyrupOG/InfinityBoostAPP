# Phase 10: Multi-Booster Payouts & Completion - Research

**Researched:** 2026-02-05
**Domain:** Payout calculation, admin payment tracking, frontend group composition UI
**Confidence:** HIGH

## Summary

Phase 10 completes the multi-booster feature by connecting payout calculation to the existing OrderBooster junction table, extending admin payment tracking per-booster, and building a frontend group composition UI for all order views. The research investigated the current codebase state across backend models, services, routers, schemas, frontend types, and test infrastructure.

The standard approach is straightforward: (1) populate the existing `OrderBooster.payout_amount` column during assembly approval/order start via the assembly service, (2) add a `payment_status` enum column to the `order_boosters` table via Alembic migration 004, (3) refactor the admin booster-earnings endpoint to aggregate per-booster payouts from OrderBooster records instead of the single `order.booster_id`, and (4) build a React slot-grid component for group composition that renders for all orders (including single-booster as 1/1).

**Primary recommendation:** Wire payout calculation into `AssemblyService.start_order()` (payout locked at assembly approval), add `payment_status` to OrderBooster via migration 004, refactor admin earnings to use OrderBooster records, and build a shared `GroupComposition` React component that renders for all order types.

## Standard Stack

### Core

No new libraries are needed. Phase 10 uses the existing stack:

| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| FastAPI | 0.128.x | API endpoints for payout and payment tracking | Already in use |
| SQLAlchemy 2.0 | 2.0.x | ORM for OrderBooster payout fields | Already in use |
| Alembic | 1.18.x | Migration 004 for payment_status column | Already in use |
| Pydantic v2 | 2.12.x | Schema validation for payout responses | Already in use |
| React 19 | 19.2.x | Frontend group composition component | Already in use |
| TanStack Query v5 | 5.x | Data fetching for group status | Already in use |

### Supporting

| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| asyncpg | 0.31.x | PostgreSQL driver (naive datetime constraint) | All DB operations |

### Alternatives Considered

None. This phase extends existing infrastructure with no new dependencies.

## Architecture Patterns

### Recommended Changes Structure

```
backend/
  alembic/versions/
    004_payment_status.py       # New: Add payment_status to order_boosters
  app/
    models/order.py             # Modify: Add PaymentStatus enum usage on OrderBooster
    services/assembly_service.py # Modify: Populate payout_amount in start_order()
    routers/admin.py            # Modify: Refactor booster-earnings for multi-booster
    routers/orders.py           # Modify: Add payout info to completion cascade
    schemas/order.py            # Modify: Add payment_status + booster display to response
frontend/
  src/
    components/GroupComposition.tsx  # New: Slot grid component
    services/api/orders.ts          # Modify: Add multi-booster fields to Order type
    pages/OrderLookup.tsx           # Modify: Integrate GroupComposition
    pages/admin/tabs/OrdersTab.tsx  # Modify: Multi-booster display + payout tracking
    pages/admin/tabs/BoosterPaysTab.tsx # Modify: Per-booster payment actions
```

### Pattern 1: Payout Locking at Assembly Approval

**What:** Calculate and persist payout amounts when `start_order()` transitions assembly to IN_PROGRESS, not at completion time. This ensures payout amounts are deterministic regardless of mid-order roster changes.

**When to use:** Every time `AssemblyService.start_order()` is called (multi-booster orders) and when a single-booster order transitions to IN_PROGRESS.

**Implementation approach:**
```python
# In AssemblyService.start_order(), after transitioning ACCEPTED->ACTIVE:
payout_per_booster = math.floor((order.total_gold * 0.65) / order.required_boosters)
await db.execute(
    update(OrderBooster)
    .where(
        OrderBooster.order_id == order.id,
        OrderBooster.status == OrderBoosterStatus.ACTIVE,
    )
    .values(payout_amount=payout_per_booster)
)
```

For single-booster orders (no assembly), payout should be calculated at order completion or when order transitions to IN_PROGRESS via the existing flow. The formula with n=1 produces the same result: `floor(total_gold * 0.65 / 1) = floor(total_gold * 0.65)`.

### Pattern 2: Per-Booster Payment Tracking via OrderBooster

**What:** Add a `payment_status` column to `order_boosters` table tracking whether each booster in an order has been paid. This is separate from the existing `BoosterPayment` model which handles the actual gold transfer verification.

**When to use:** Admin views need to show paid/unpaid status per booster per order.

**Key distinction:** `OrderBooster.payment_status` tracks "has this booster been paid for this order?" while `BoosterPayment` tracks the actual payment transaction with code verification. The two are related but separate concerns: payment_status is per-order-booster tracking, BoosterPayment is per-transaction tracking.

### Pattern 3: Unified Group UI for All Orders

**What:** A single `GroupComposition` component renders a slot grid for every order. Single-booster orders show 1/1 slots. Historical orders before multi-booster migration show 1/1. Multi-booster orders show N/M with booster details.

**When to use:** OrderLookup (customer), BoosterDashboard (booster), admin order detail.

**Key data flow:**
- Backend: `OrderDetailResponse` already includes `order_boosters: list[OrderBoosterResponse]` and `required_boosters: int`
- Frontend: The `Order` TypeScript interface needs `assembly_status`, `required_boosters`, and `order_boosters` fields added
- For orders with no OrderBooster records (historical), render single slot using `order.booster_id` data

### Anti-Patterns to Avoid

- **Calculating payouts at display time:** Payouts must be calculated once and stored, not recomputed on every page load. The `payout_amount` column already exists for this purpose.
- **Separate payout logic per order type:** Single-booster and multi-booster orders must use the same formula `floor(total_gold * 0.65 / n)` with different values of n.
- **Coupling payment_status to BoosterPayment:** The per-order-booster payment tracking should be a simple enum field on OrderBooster, not a join to the BoosterPayment table. Admin "Mark Paid" updates this field directly.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Payout rounding | Custom rounding logic | `math.floor()` | Context says floor rounding, remainder stays with platform |
| Payment state machine | Complex status transitions | Simple enum field (UNPAID/PAID) | Per-booster payment status is binary, not a state machine |
| Group slot rendering | Manual DOM grid | CSS Grid or Flexbox with array.map | Standard React pattern, no special layout library needed |

**Key insight:** The payout system is deliberately simple (equal split, floor rounding). The complexity lives in wiring it into the existing assembly state machine and admin UI, not in the calculation itself.

## Common Pitfalls

### Pitfall 1: Inconsistent Booster Earnings Multiplier

**What goes wrong:** The codebase has TWO different booster earnings multipliers: `0.7` (70%) in `bot.py` at lines 1002, 1065, 1352 and `0.65` (65%) in `admin.py` line 317 and the order_service.py earning split comments.

**Why it happens:** The bot router was written separately from the admin earnings calculation. The bot uses 0.7 for display purposes in Discord embeds, while admin uses 0.65 for actual payment calculations.

**How to avoid:** Phase 10 must establish a single source of truth for the booster earnings multiplier. Extract `BOOSTER_EARNINGS_RATE = 0.65` as a constant and use it everywhere.

**Warning signs:** If payout amounts in admin don't match what the bot tells boosters they'll earn.

### Pitfall 2: Frontend Order Type Missing Multi-Booster Fields

**What goes wrong:** The frontend `Order` TypeScript interface (in `orders.ts`) does not include `assembly_status`, `required_boosters`, or `order_boosters`. Adding these fields without updating the type will cause silent type-safety gaps.

**Why it happens:** The Order interface was defined before Phase 8-9 added multi-booster fields to the backend `OrderResponse` schema.

**How to avoid:** Update the TypeScript `Order` interface to match the backend `OrderResponse` schema exactly. Add the `OrderBooster` TypeScript type.

**Warning signs:** Any TypeScript `as any` casts or `@ts-ignore` comments when accessing multi-booster fields.

### Pitfall 3: BoosterDashboard Also Has 0.7 Bug

**What goes wrong:** `BoosterDashboard.tsx` line 562 uses `0.7` while lines 408, 456, 492 correctly use `0.65`. This means the "Estimated Earnings" in the order detail sidebar shows a different amount than the earnings list.

**Why it happens:** Copy-paste error or different developer authored the sidebar vs. the list.

**How to avoid:** Once payout_amount is populated on OrderBooster, the frontend should read `order_booster.payout_amount` instead of calculating locally.

**Warning signs:** Booster sees different earnings numbers in different parts of the same dashboard.

### Pitfall 4: Naive Datetimes Required by asyncpg

**What goes wrong:** Any `datetime.now(timezone.utc)` passed to PostgreSQL TIMESTAMP WITHOUT TIME ZONE columns causes asyncpg to raise an error.

**Why it happens:** asyncpg enforces strict type matching -- tz-aware Python datetimes cannot be stored in naive timestamp columns.

**How to avoid:** Always use the `_utc_now_naive()` helper from `app.models.order` for all new timestamp fields.

**Warning signs:** `asyncpg.exceptions.InterfaceError` in tests or production.

### Pitfall 5: Admin Earnings Endpoint Only Considers Single Booster

**What goes wrong:** The `get_booster_earnings` endpoint in `admin.py` iterates `order.booster` (the lead booster via `order.booster_id`) and calculates `int(order.gold_paid * 0.65)` as a single payout. For multi-booster orders, this misattributes the full 65% to one booster instead of splitting it.

**Why it happens:** The endpoint was written before multi-booster support existed.

**How to avoid:** Refactor to aggregate from `OrderBooster` records. For each order, iterate all ACTIVE/COMPLETED OrderBoosters and use their stored `payout_amount` instead of recalculating.

**Warning signs:** Admin sees inflated earnings for lead boosters on multi-booster orders.

### Pitfall 6: OrderBoosterResponse Missing Booster Display Info

**What goes wrong:** The current `OrderBoosterResponse` schema includes `booster_id` but not `booster.discord_username` or `booster.discord_avatar`. The frontend group composition UI needs display names but can't get them from the response.

**Why it happens:** The response schema was designed for admin/API use, not frontend display.

**How to avoid:** Add `booster_discord_username` and `booster_discord_avatar` fields to `OrderBoosterResponse`, populated via the SQLAlchemy relationship eager load.

**Warning signs:** Frontend showing UUIDs instead of booster names in the group composition view.

## Code Examples

### Payout Calculation

```python
import math

BOOSTER_EARNINGS_RATE = 0.65

def calculate_payout_per_booster(total_gold: int, num_boosters: int) -> int:
    """Calculate equal payout per booster.

    floor((total_gold * 0.65) / num_boosters)
    Remainder stays with the platform.
    """
    return math.floor((total_gold * BOOSTER_EARNINGS_RATE) / num_boosters)
```

### Alembic Migration 004 Structure

```python
# 004_payment_status.py
# Add payment_status enum and column to order_boosters table

def upgrade():
    # Create enum type
    op.execute("CREATE TYPE orderboosterpaymentstatus AS ENUM ('UNPAID', 'PAID')")

    # Add column with server default
    op.add_column('order_boosters', sa.Column(
        'payment_status',
        sa.Enum('UNPAID', 'PAID', name='orderboosterpaymentstatus', create_type=False),
        server_default='UNPAID',
        nullable=False
    ))

def downgrade():
    op.drop_column('order_boosters', 'payment_status')
    op.execute("DROP TYPE orderboosterpaymentstatus")
```

### Frontend Order Type Extension

```typescript
// Add to orders.ts Order interface
export interface Order {
  // ... existing fields ...
  assembly_status: 'ASSEMBLING' | 'READY' | 'IN_PROGRESS' | 'COMPLETED' | null
  required_boosters: number
  order_boosters?: OrderBooster[]
}

export interface OrderBooster {
  id: string
  order_id: string
  booster_id: string
  role: 'LEAD' | 'TANK' | 'HEALER' | 'MDPS' | 'RDPS'
  status: 'INVITED' | 'ACCEPTED' | 'ACTIVE' | 'COMPLETED' | 'DECLINED'
  payout_amount: number | null
  payment_status: 'UNPAID' | 'PAID'
  booster_discord_username: string | null
  booster_discord_avatar: string | null
  invited_at: string
  accepted_at: string | null
  completed_at: string | null
}
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| Single `order.booster_id` for earnings | `OrderBooster` junction table per booster | Phase 8 (2026-02-04) | Earnings must aggregate from OrderBooster, not Order.booster |
| `int(order.gold_paid * 0.65)` per order | `order_booster.payout_amount` stored value | Phase 10 (this phase) | Payouts are pre-calculated and stored, not computed on read |
| No payment tracking per booster | `OrderBooster.payment_status` enum | Phase 10 (this phase) | Admin can track/mark each booster's payment independently |

**Deprecated/outdated:**
- Direct earnings calculation from `order.gold_paid * 0.65` should be replaced by reading `order_booster.payout_amount` wherever possible after Phase 10
- The `0.7` multiplier in `bot.py` and `BoosterDashboard.tsx` is a pre-existing bug that Phase 10 should fix

## Existing Infrastructure Inventory

Critical codebase elements that Phase 10 must integrate with:

### Backend Models
- `OrderBooster.payout_amount` (BigInteger, nullable) -- **exists but never populated**
- `OrderBooster.status` enum: INVITED, ACCEPTED, ACTIVE, COMPLETED, DECLINED
- `OrderBooster.payment_status` -- **does not exist, needs migration 004**
- `Order.required_boosters` (Integer, server_default="1")
- `Order.assembly_status` (AssemblyStatus enum, nullable)
- `Order.total_gold` (BigInteger) -- source for payout calculation
- `BoosterPayment` model -- separate payment verification system with codes

### Backend Services
- `AssemblyService.start_order()` -- transitions ACCEPTED->ACTIVE, verifies lead, checks readiness. **Integration point for payout locking.**
- `AssemblyService.transition_assembly()` -- validates state transitions, sets order.status and timestamps
- Order completion cascade (in `orders.py`) -- already marks ACTIVE/ACCEPTED OrderBoosters as COMPLETED and INVITED as DECLINED

### Backend Routers
- `admin.py` `get_booster_earnings()` -- single-booster earnings aggregation. **Needs multi-booster refactor.**
- `orders.py` `complete_order()` -- order completion with OrderBooster cascade. **Integration point for completion payout finalization.**
- `bot.py` -- uses `0.7` multiplier in 3 places (lines 1002, 1065, 1352). **Bug to fix.**

### Backend Schemas
- `OrderBoosterResponse` -- has `payout_amount` field but missing `payment_status` and booster display name
- `OrderDetailResponse` -- extends OrderResponse with `order_boosters: list[OrderBoosterResponse]`
- `OrderResponse` -- has `assembly_status`, `required_boosters`, `role_template_override`

### Frontend
- `Order` TypeScript interface -- **missing** `assembly_status`, `required_boosters`, `order_boosters`
- `OrderLookup.tsx` -- customer order detail page, no group composition display
- `BoosterDashboard.tsx` -- booster view, has `0.7` bug at line 562, uses local calculation instead of stored payout
- `OrdersTab.tsx` -- admin orders table, single booster column only
- `BoosterPaysTab.tsx` -- admin payment tracking, single-booster oriented

### Alembic State
- Migrations applied: 001_baseline, 002_multi_booster, 003_recruitment
- Next migration: 004 (payment_status on order_boosters)
- Pattern: `create_type=False` with explicit enum name for all enum columns

### Test Infrastructure
- 96 existing tests (13 auth + 8 payments + 18 orders + 16 SLA + 21 multi-booster + 20 recruitment)
- SSH tunnel to production PostgreSQL for test DB
- NullPool, DROP SCHEMA CASCADE pattern
- `_utc_now_naive()` for all datetime fields

## Open Questions

1. **Single-booster payout locking timing**
   - What we know: Multi-booster orders lock payouts during `start_order()` (assembly approval). Single-booster orders have no assembly flow.
   - What's unclear: When should single-booster order payout_amount be populated? Options: (a) at order creation, (b) when booster is assigned, (c) when order transitions to IN_PROGRESS, (d) at completion.
   - Recommendation: Populate at order completion for backward compatibility. The OrderBooster record for single-booster orders is created during the roll/assign flow. The payout can be calculated and stored when `complete_order()` runs, since `total_gold` is known by then. This avoids changing the existing assign/roll flow.

2. **"Pay All" bulk action scope**
   - What we know: Context says both "Pay All" bulk and individual "Mark Paid" buttons.
   - What's unclear: Does "Pay All" mean all unpaid boosters across all orders, or all boosters within a single order?
   - Recommendation: "Pay All" within a single order (mark all boosters in that order as PAID). Cross-order bulk pay is the existing `BoosterPayment` flow.

3. **Relationship between OrderBooster.payment_status and BoosterPayment**
   - What we know: `BoosterPayment` handles actual gold transfer verification (code-based). `OrderBooster.payment_status` is per-order tracking.
   - What's unclear: Should marking a BoosterPayment as CONFIRMED automatically update related OrderBooster.payment_status?
   - Recommendation: Keep them decoupled for Phase 10. "Mark Paid" on OrderBooster is an admin action that records the booster was paid for that specific order. The BoosterPayment system can be integrated in a future phase if needed.

## Sources

### Primary (HIGH confidence)
- Codebase analysis of all backend models, services, routers, schemas (direct file reads)
- Codebase analysis of all frontend components, types, API clients (direct file reads)
- Alembic migration history (001-003)
- Test infrastructure (conftest.py, test_multi_booster.py)
- Phase 10 CONTEXT.md (locked decisions from /gsd:discuss-phase)

### Secondary (MEDIUM confidence)
- Existing patterns from Phases 8-9 (multi-booster data model and recruitment) -- documented in STATE.md decisions

### Tertiary (LOW confidence)
- None. All findings are from direct codebase analysis.

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH - No new libraries needed, all existing infrastructure
- Architecture: HIGH - Clear integration points identified via codebase analysis
- Pitfalls: HIGH - All pitfalls confirmed via grep/read of actual code (0.7 bug verified at specific line numbers)

**Research date:** 2026-02-05
**Valid until:** 2026-03-05 (stable -- internal codebase, no external dependency changes)
