# Story 3.6: View Earnings Dashboard

Status: done

## Story

As a booster,
I want to view my earnings dashboard with pending, confirmed, and lifetime totals,
so that I can track my income across all orders.

## Acceptance Criteria

1. **AC1 — Summary Cards**: Given a booster navigates to their earnings dashboard, when the page loads, then three summary cards are displayed: Pending Earnings (gold), Confirmed Earnings (gold), and Lifetime Earnings (gold). Data loads within <500ms (API p95).

2. **AC2 — Real-Time Refresh**: Given a booster views their earnings, when a new order is completed, then pending earnings update on the next data refresh. Amounts are displayed as gold values with proper formatting.

3. **AC3 — Earnings List**: Given a booster views their earnings dashboard, when they scroll below the summary cards, then a list of recent earnings entries is displayed with order ID, service type, gold amount, and status (pending/confirmed).

## Tasks / Subtasks

- [x] Task 1: Create backend earnings aggregation endpoint (AC: #1, #2, #3)
  - [x] 1.1 Add `GET /orders/my-earnings` endpoint to `orders.py`
  - [x] 1.2 Create `BoosterEarningsResponse` and `EarningsEntryResponse` Pydantic schemas
  - [x] 1.3 Query `OrderBooster` joined with `Order` + `Service` for current booster
  - [x] 1.4 Aggregate: pending (UNPAID payout_amount), confirmed (PAID), lifetime (all)
  - [x] 1.5 Return recent entries with order_number, service_name, gold amount, status
- [x] Task 2: Add frontend API method (AC: #1)
  - [x] 2.1 Add `getMyEarnings()` to `frontend/src/services/api/orders.ts`
  - [x] 2.2 Export through barrel `api.ts`
- [x] Task 3: Redesign EarningsPage with earnings dashboard (AC: #1, #2, #3)
  - [x] 3.1 Add earnings dashboard section above existing payment confirmation
  - [x] 3.2 Three summary stat cards: Pending, Confirmed, Lifetime (gold values)
  - [x] 3.3 Recent earnings entries list below summary cards
  - [x] 3.4 TanStack Query with 10s refetchInterval for refresh
  - [x] 3.5 Empty state when no earnings exist
  - [x] 3.6 Gold formatting with `.toLocaleString()` + "g" suffix
- [x] Task 4: Backend tests (AC: #1, #2, #3)
  - [x] 4.1 Happy path: booster with completed orders sees correct totals
  - [x] 4.2 Mixed statuses: UNPAID → pending, PAID → confirmed
  - [x] 4.3 Empty state: new booster with no orders returns zeros
  - [x] 4.4 Authorization: customer/admin cannot access booster earnings
  - [x] 4.5 Multi-booster orders: only the booster's own payout_amount is aggregated
  - [x] 4.6 Entries include order_number and service_name
- [x] Task 5: Frontend tests (AC: #1, #3)
  - [x] 5.1 Summary cards render with correct labels and gold formatting
  - [x] 5.2 Earnings list renders entries with order number, service, amount, status
  - [x] 5.3 Empty state displays when no earnings

## Dev Notes

### Critical Context: Two Separate Financial Systems

The codebase has TWO distinct financial tracking systems that serve different purposes:

1. **Per-Order Earnings** (`order_boosters.payout_amount` + `order_boosters.payment_status`): Tracks what each booster has **earned** per order. `payout_amount` is locked at order start/acceptance time. `payment_status` is UNPAID/PAID. **This is what Story 3.6 aggregates.**

2. **Payment Verification** (`booster_payments` table): Tracks admin-initiated gold transfers to boosters with secure payment codes. This is the **payout flow** (Epic 5). The existing `EarningsPage.tsx` currently only shows this data.

Story 3.6 adds per-order earnings aggregation **above** the existing payment confirmation section. Do NOT remove or replace the payment confirmation flow — it stays.

### Existing Code to Reuse

| What | Where | Notes |
|---|---|---|
| `BOOSTER_EARNINGS_RATE = 0.65` | `backend/app/services/assembly_service.py:22` | Import but do NOT use for aggregation — use stored `payout_amount` |
| `calculate_payout_per_booster()` | `backend/app/services/assembly_service.py:24` | Only needed as fallback if `payout_amount` is NULL |
| `OrderBooster` model | `backend/app/models/order.py:252` | Primary query target — join with Order + Service |
| `PaymentStatus` enum | `backend/app/models/order.py:248` | `UNPAID = "unpaid"`, `PAID = "paid"` |
| `OrderBoosterStatus` enum | `backend/app/models/order.py:236` | Filter: `ACTIVE` or `COMPLETED` only |
| `boosterPaymentsApi.getMyPayments()` | `frontend/src/services/api/payments.ts` | Existing — keep for payment confirmation section |
| `EarningsPage.tsx` | `frontend/src/pages/booster/EarningsPage.tsx` | Existing 157-line page — ADD to, do not replace |
| `ordersApi` | `frontend/src/services/api/orders.ts` | Add `getMyEarnings()` here |
| Admin booster-earnings pattern | `backend/app/routers/admin.py:535-704` | Reference for query patterns — but simpler for self-service |

### Backend Endpoint Design

```python
# GET /orders/my-earnings
# Auth: booster or admin role
# Returns: BoosterEarningsResponse

# Query pattern:
result = await db.execute(
    select(OrderBooster, Order, Service)
    .join(Order, OrderBooster.order_id == Order.id)
    .join(Service, Order.service_id == Service.id, isouter=True)
    .where(
        OrderBooster.booster_id == user.id,
        OrderBooster.status.in_([OrderBoosterStatus.ACTIVE, OrderBoosterStatus.COMPLETED]),
    )
    .order_by(Order.created_at.desc())
)
```

**Aggregation logic:**
- `pending_earnings`: SUM of `payout_amount` WHERE `payment_status == UNPAID`
- `confirmed_earnings`: SUM of `payout_amount` WHERE `payment_status == PAID`
- `lifetime_earnings`: SUM of ALL `payout_amount` (UNPAID + PAID)
- Handle NULL `payout_amount`: fallback to `calculate_payout_per_booster(order.total_gold, order.required_boosters)`

**Response schema:**
```python
class EarningsEntryResponse(BaseModel):
    order_id: str           # UUID as string
    order_number: str       # "WOW-XXXX"
    service_name: str       # Service.name
    gold_amount: int        # payout_amount (booster's cut)
    status: str             # "pending" or "confirmed"
    completed_at: datetime | None

class BoosterEarningsResponse(BaseModel):
    pending_earnings: int   # total gold UNPAID
    confirmed_earnings: int # total gold PAID
    lifetime_earnings: int  # pending + confirmed
    recent_entries: list[EarningsEntryResponse]  # last 50 entries
```

### Frontend Design

The existing `EarningsPage.tsx` layout becomes:

```
┌─────────────────────────────────────────────────┐
│  EARNINGS DASHBOARD (new — Story 3.6)           │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐        │
│  │ Pending  │ │Confirmed │ │ Lifetime │        │
│  │ 450,000g │ │ 1.2Mg    │ │ 1.65Mg   │        │
│  └──────────┘ └──────────┘ └──────────┘        │
│                                                 │
│  Recent Earnings                                │
│  ┌─────────────────────────────────────────┐   │
│  │ WOW-1234  M+15 Key    195,000g  pending │   │
│  │ WOW-1230  PvP Rating  120,000g  confirmed│   │
│  │ WOW-1228  Raid Clear   85,000g  confirmed│   │
│  └─────────────────────────────────────────┘   │
├─────────────────────────────────────────────────┤
│  CONFIRM PAYMENT (existing — keep as-is)        │
│  [Enter payment code]  [Confirm]                │
├─────────────────────────────────────────────────┤
│  PAYMENT SUMMARY (existing — keep as-is)        │
│  Total Earned | Pending Payments | Confirmed    │
├─────────────────────────────────────────────────┤
│  PENDING PAYMENTS (existing — keep as-is)       │
│  PAYMENT HISTORY (existing — keep as-is)        │
└─────────────────────────────────────────────────┘
```

### Project Structure Notes

- New endpoint goes in `backend/app/routers/orders.py` — grouped with other booster-facing order endpoints
- New schemas go in `backend/app/schemas/order.py` — alongside existing `OrderBoosterResponse`
- Frontend API method in `frontend/src/services/api/orders.ts` — alongside `ordersApi`
- Tests in `backend/tests/test_earnings.py` (new file)
- Frontend tests in `frontend/tests/earnings.spec.ts` (new file)
- No new migrations needed — all required columns already exist (`payout_amount`, `payment_status` on `order_boosters`)
- No new routes needed — `EarningsPage` already mounted at `/booster/earnings`

### Architecture Compliance

- **No float arithmetic for financial values**: Aggregate using stored `payout_amount` (BigInteger). Fallback uses `calculate_payout_per_booster()` which does `math.floor()`.
- **Naive UTC datetimes**: All datetime fields already stored as naive UTC.
- **selectinload for async**: Use explicit joins in the aggregation query — no lazy-loading.
- **TanStack Query**: `useQuery` with `queryKey: ['booster-earnings']`, `refetchInterval: 10000`.
- **Barrel imports**: Frontend imports from `'../../services/api'`, never subdirectories.
- **Tailwind only**: Match existing card patterns in `EarningsPage.tsx`.
- **No `react-helmet-async`**: Use existing `<SEO>` component.

### Library & Framework Requirements

| Library | Version | Usage |
|---|---|---|
| FastAPI | 0.128 | Endpoint definition, `Depends(get_current_user)` |
| SQLAlchemy 2.0 | async | `select().join().where()` pattern |
| Pydantic v2 | BaseModel | Schema definition with `model_config = ConfigDict(from_attributes=True)` |
| TanStack Query v5 | useQuery | Data fetching with 10s refetch |
| Axios | via `api` instance | HTTP client through `ordersApi` |

### Testing Requirements

**Backend** (`backend/tests/test_earnings.py`):
- Use existing test infrastructure: `client`, `booster_client`, `booster2_client`, `admin_client` fixtures from `conftest.py`
- Create orders through full lifecycle (create → confirm → roll → accept → advance → complete) to populate `order_boosters` with `payout_amount`
- Verify aggregation math: pending + confirmed = lifetime
- Verify entry list includes correct order_number and service_name
- Test authorization: only the booster's own earnings are returned, customers get 403

**Frontend** (`frontend/tests/earnings.spec.ts`):
- Use Playwright with mocked API routes (no backend)
- Mock `GET /orders/my-earnings` response with known test data
- Verify three summary cards render with gold formatting
- Verify earnings list renders entries
- Verify empty state when response has zero earnings

### Key Pitfalls to Avoid

1. **Do NOT recalculate earnings from `total_gold * BOOSTER_EARNINGS_RATE`** — always use stored `payout_amount` from `order_boosters`. The rate may change in the future, and multi-booster orders have split payouts locked at assignment time.

2. **Handle NULL `payout_amount`**: Some legacy orders or edge cases may have `payout_amount = None`. Fallback: `payout_amount or calculate_payout_per_booster(order.total_gold, order.required_boosters)`.

3. **Do NOT confuse `payment_status` on `OrderBooster` with `status` on `BoosterPayment`**: They are different enums tracking different things. OrderBooster.payment_status = UNPAID/PAID (has the booster been paid for this order). BoosterPayment.status = PENDING/AWAITING_CONFIRMATION/CONFIRMED (payment verification flow).

4. **Filter on `OrderBooster.status IN (ACTIVE, COMPLETED)`** only. Do NOT include INVITED or DECLINED boosters in earnings aggregation.

5. **Python enum values are lowercase**: `PaymentStatus.UNPAID.value == "unpaid"`, `PaymentStatus.PAID.value == "paid"`. Production DB stores UPPERCASE but the ORM handles translation.

6. **`with_for_update()` is NOT needed** here — this is a read-only endpoint, no mutations.

7. **Existing `EarningsPage.tsx` must not break** — add the earnings dashboard section above the existing payment confirmation card. Preserve all existing functionality.

8. **The `total_earned` in `BoosterPaymentListResponse` is NOT the same as `lifetime_earnings`** in this story. `total_earned` = sum of confirmed BoosterPayment amounts (gold actually transferred). `lifetime_earnings` = sum of all payout_amounts earned (gold owed regardless of payment).

### Previous Story Intelligence (3.5)

From story 3.5 implementation:
- `complete_order` endpoint already sets `OrderBooster.payout_amount` via backfill for single-booster orders (lines 914-925 in orders.py)
- `OrderBooster.status` is set to `COMPLETED` and `payment_status` remains `UNPAID` after completion
- Code review found: always use `.with_for_update()` for write endpoints, `is_override` for admin bypass
- Test pattern: create order → roll → accept → advance through steps → complete → verify
- Frontend pattern: TanStack Query mutations with `queryClient.invalidateQueries()`

### Git Intelligence

Recent commit pattern: `feat: implement story X.Y — short description`
- Stories 3.1-3.5 all committed and deployed
- All endpoints follow RESTful patterns under `/orders/` prefix
- Schemas in `schemas/order.py`, models in `models/order.py`
- Test files named `test_<feature>.py` in `backend/tests/`
- Frontend tests named `<feature>.spec.ts` in `frontend/tests/`

### References

- [Source: _bmad-output/planning-artifacts/epics.md — Epic 3, Story 3.6]
- [Source: _bmad-output/planning-artifacts/architecture.md — Financial calculation patterns, basis points]
- [Source: _bmad-output/planning-artifacts/prd.md — FR27 Booster Earnings Dashboard]
- [Source: backend/app/models/order.py — OrderBooster, PaymentStatus enums]
- [Source: backend/app/services/assembly_service.py — BOOSTER_EARNINGS_RATE, calculate_payout_per_booster]
- [Source: backend/app/routers/admin.py:535-704 — GET /admin/booster-earnings aggregation pattern]
- [Source: frontend/src/pages/booster/EarningsPage.tsx — Existing page to extend]
- [Source: _bmad-output/implementation-artifacts/3-5-mark-orders-as-completed.md — Previous story learnings]

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
No debug issues encountered.

### Completion Notes List
- Backend endpoint `GET /orders/my-earnings` queries OrderBooster joined with Order + Service, filtering on ACTIVE/COMPLETED status only. Aggregates pending (UNPAID) and confirmed (PAID) totals with NULL payout_amount fallback via `calculate_payout_per_booster()`. Returns last 50 entries sorted by order created_at DESC.
- Frontend EarningsPage extended with new "Earnings Dashboard" section placed above existing payment confirmation card. Uses TanStack Query with `queryKey: ['booster-earnings']` and `refetchInterval: 10000`. Gold values formatted with `toLocaleString() + 'g'`.
- Added `EarningsEntry` and `BoosterEarnings` types to orders.ts with barrel re-export.
- Backend tests: 9 tests covering happy path, mixed statuses, empty state, authorization (customer 403, unauth 401), multi-booster isolation, entry content verification, NULL payout fallback, and INVITED/DECLINED exclusion.
- Frontend tests: 3 Playwright tests with mocked API — summary cards, entries list, and empty state.
- Existing payment confirmation section fully preserved (confirm code form, payment summary, pending payments, payment history).

### Change Log

- 2026-03-02: Story created by create-story workflow with comprehensive context engine analysis
- 2026-03-02: Implemented all 5 tasks — backend endpoint, frontend API, dashboard UI, backend tests (9 pass), frontend tests (3 pass)
- 2026-03-02: Code review (adversarial) — 4 MEDIUM + 4 LOW issues found, all fixed:
  - M1: Added error state handling for earnings query (was silently showing zeros on API failure)
  - M2: Changed fragile else-catch to explicit PaymentStatus.PAID check (skips unknown statuses)
  - M3: Restructured endpoint to use SQL-level aggregation + LIMIT 50 entries (was loading all rows into Python)
  - M4: Fixed test isolation — happy path test now uses dedicated fresh booster with exact assertions
  - L1: Replaced non-null assertion (!) with optional chaining (?.) on entries map
  - L2: Fixed Playwright isApiRequest type annotation to use proper Route type
  - L3: Replaced plain-text loading state with animate-pulse skeleton matching codebase patterns
  - L4: Noted as design limitation — no pagination for entries (acceptable per story spec)

### File List

**Modified:**
- `backend/app/routers/orders.py` — Added `GET /orders/my-earnings` endpoint with earnings aggregation, imported PaymentStatus + new schemas
- `backend/app/schemas/order.py` — Added `BoosterEarningsResponse` and `EarningsEntryResponse` schemas
- `frontend/src/pages/booster/EarningsPage.tsx` — Added earnings dashboard section (summary cards + recent entries list) above existing payment confirmation
- `frontend/src/services/api/orders.ts` — Added `getMyEarnings()` method, `EarningsEntry` and `BoosterEarnings` interfaces
- `frontend/src/services/api.ts` — Added `EarningsEntry`, `BoosterEarnings` type exports

**Created:**
- `backend/tests/test_earnings.py` — 9 backend earnings endpoint tests
- `frontend/tests/earnings.spec.ts` — 3 frontend earnings dashboard Playwright tests
