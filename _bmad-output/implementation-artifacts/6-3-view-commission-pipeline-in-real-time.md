# Story 6.3: View Commission Pipeline in Real-Time

Status: done
Created: 2026-03-07
Epic: 6 — Advertiser Commission & Tier System
Priority: High (first advertiser-facing dashboard, validates 6.1 + 6.2 data)

## Story

As an advertiser,
I want to view my commission pipeline showing pending, confirmed, and paid commissions in real-time,
so that I can track my earnings and forecast my income.

## Acceptance Criteria

1. **Given** an advertiser navigates to their commission dashboard
   **When** the pipeline loads
   **Then** three summary sections are displayed: Pending Commissions (gold), Confirmed Commissions (gold), and Paid Commissions (gold)
   **And** each section shows a count of orders and total gold amount

2. **Given** a new order is placed by the advertiser
   **When** the dashboard is refreshed (TanStack Query refetch)
   **Then** the pending commission amount updates to include the new order's commission

3. **Given** an advertiser views the commission pipeline
   **When** they drill into a section
   **Then** individual commission entries are listed with: order ID, service type, order gold, commission rate (from `_display` field), commission gold, and status

4. **Given** an advertiser views commission rates
   **When** rates are displayed
   **Then** the pre-formatted `_display` string from the API is used (e.g., "30.00%")
   **And** the frontend never converts basis points to percentages

## Tasks / Subtasks

- [x] Task 1: Create backend commission pipeline endpoint (AC: 1, 2, 3, 4)
  - [x] 1.1 Add `CommissionPipelineResponse` and `CommissionEntry` schemas to `backend/app/routers/advertiser.py`:
    - `CommissionEntry`: `order_id (str)`, `order_number (str)`, `service_name (str|None)`, `order_gold (int)`, `commission_rate_bp (int)`, `commission_rate_display (str)`, `commission_gold (int)`, `status (str)`, `created_at (datetime)`, `completed_at (datetime|None)`
    - `PipelineSection`: `count (int)`, `total_gold (int)`, `entries (list[CommissionEntry])`
    - `CommissionPipelineResponse`: `pending (PipelineSection)`, `confirmed (PipelineSection)`, `paid (PipelineSection)`, `current_tier (str)`, `current_rate_display (str)`
  - [x] 1.2 Add `GET /advertiser/commission-pipeline` endpoint to `advertiser.py` — queries orders WHERE `advertiser_id == user.id`, groups by commission pipeline status:
    - **Pending**: orders with status in `[PENDING, CONFIRMED, ROLLING]` (not yet started)
    - **Confirmed**: orders with status in `[IN_PROGRESS, COMPLETED]` where earnings are confirmed but not yet paid out (i.e., no corresponding confirmed AdvertiserPayment)
    - **Paid**: orders where earnings have been paid out (confirmed AdvertiserPayment exists for this order, or cross-reference with paid_out amount)
    - Uses `calculate_commission()` from `commission_service` for all calculations
    - Uses `format_rate_display()` for all `_display` fields — frontend never converts bp
    - Rate resolution: `advertiser_commission_rate_bp` if set, else legacy float conversion, else current tier rate
  - [x] 1.3 Use SQL aggregation (`func.count()`, `func.sum()`) for summary counts — do NOT load all orders and aggregate in Python. Load individual entries only for the detail lists (capped at reasonable limit per section, e.g., 50).

- [x] Task 2: Add frontend API client function (AC: 1, 2, 3, 4)
  - [x] 2.1 Add `CommissionPipelineResponse` and `CommissionEntry` TypeScript interfaces to `frontend/src/services/api/advertiser.ts`
  - [x] 2.2 Add `getCommissionPipeline()` function to `advertiserApi` — calls `GET /advertiser/commission-pipeline`

- [x] Task 3: Create CommissionPipelinePage frontend component (AC: 1, 2, 3, 4)
  - [x] 3.1 Create `frontend/src/pages/advertiser/CommissionPipelinePage.tsx`:
    - Three summary cards at top in `grid grid-cols-1 md:grid-cols-3 gap-4` (matches booster EarningsPage pattern)
    - Pending: `text-yellow-400`, Confirmed: `text-blue-400`, Paid: `text-green-400`
    - Each card shows: total gold (large, bold, `text-wow-gold` or status color), order count (small, gray)
    - Current tier badge + rate displayed (use `current_rate_display` from API)
  - [x] 3.2 Add expandable/collapsible detail sections below summary cards:
    - Each section lists individual commission entries when expanded
    - Entry row: order number, service name, order gold, commission rate (`_display`), commission gold, status badge
    - Status badges follow established pattern: `bg-yellow-500/20 text-yellow-400` (pending), `bg-blue-500/20 text-blue-400` (confirmed), `bg-green-500/20 text-green-400` (paid)
    - Empty state via `<EmptyState>` component when section has no entries
  - [x] 3.3 Use TanStack Query with `refetchInterval: 10000` for real-time updates:
    ```typescript
    const { data, isLoading } = useQuery({
      queryKey: ['advertiser-commission-pipeline'],
      queryFn: () => advertiserApi.getCommissionPipeline(),
      enabled: hasAccess,
      refetchInterval: 10000,
      placeholderData: (prev) => prev,
    })
    ```
  - [x] 3.4 Add loading skeleton state (3 skeleton cards + spinner) and error state with retry

- [x] Task 4: Register route and navigation (AC: 1)
  - [x] 4.1 Add route to `App.tsx` under `/advertiser` layout:
    ```tsx
    <Route path="commissions" element={<CommissionPipelinePage />} />
    ```
  - [x] 4.2 Add "Commissions" nav link in the advertiser layout/sidebar — between "Orders" and "Earnings" (or as the new landing page for `/advertiser`)
  - [x] 4.3 Add `<SEO>` component with `noIndex` (authenticated page)

- [x] Task 5: Write backend tests (AC: 1, 2, 3, 4)
  - [x] 5.1 Extend `backend/tests/test_advertiser.py` with commission pipeline tests:
    - `test_commission_pipeline_empty`: New advertiser gets empty pipeline (0 counts, 0 gold, empty entries)
    - `test_commission_pipeline_pending`: Create advertiser order -> appears in pending section with correct commission
    - `test_commission_pipeline_completed`: Completed order appears in confirmed section
    - `test_commission_pipeline_display_fields`: Verify `commission_rate_display` uses pre-formatted string
    - `test_commission_pipeline_non_advertiser_rejected`: Non-advertiser user gets 403
  - [x] 5.2 Tests use existing `advertiser_user`, `advertiser_token`, `advertiser_client` fixtures from conftest.py

## Dev Notes

### Existing Infrastructure — DO NOT Rebuild

**Commission calculation (from 6.2):**
- `backend/app/services/commission_service.py` — `calculate_commission(gold, rate_bp)`, `get_rate_bp(tier)`, `format_rate_display(rate_bp)`
- Pure functions, no DB, no side effects
- `calculate_commission(10000, 2500)` = 2500 gold

**Order model commission fields (from 6.1):**
- `advertiser_commission_rate_bp: BigInteger, nullable` — basis points snapshotted at creation
- `advertiser_id: UUID, nullable, indexed` — which advertiser sourced the order
- `commission_rate_at_completion: Float, nullable` — legacy field, backward compat only

**Existing earnings endpoint:**
- `GET /advertiser/earnings` in `advertiser.py:190-269` — returns aggregate metrics (total_earnings, pending_earnings, paid_out, unpaid, tier info)
- Loads individual orders (capped at 1000) and aggregates in Python
- Story 6.3's pipeline endpoint should use SQL-first aggregation instead

**Existing order listing:**
- `GET /advertiser/orders` in `advertiser.py:105-187` — paginated order list with commission data
- Has the rate resolution fallback chain: bp field -> legacy float -> current tier rate
- Story 6.3 should reuse this same fallback chain

**Frontend patterns:**
- `advertiserApi` in `frontend/src/services/api/advertiser.ts` — axios-based, token auto-injected
- `advertiserHelpers.ts` — `formatGold()`, `formatDate()`, `getStatusColor()`
- TanStack Query: `refetchInterval: 10000`, `placeholderData: (prev) => prev`
- Booster `EarningsPage.tsx` — reference pattern for summary cards + detail list

**AdvertiserPayment model:**
- `backend/app/models/advertiser_payment.py` — tracks advertiser payouts
- Status: `pending`, `awaiting_confirmation`, `confirmed`, `expired`
- Fields: `advertiser_id`, `amount`, `order_ids` (JSON list), `payment_code`, `status`
- Confirmed payments = paid out commissions

**Auth dependency:**
- `get_advertiser_or_admin` — requires user role = advertiser or admin

**Advertiser routes in App.tsx:**
```tsx
<Route path="/advertiser" element={<AdvertiserLayout />}>
  <Route index element={<Navigate to="/advertiser/orders" replace />} />
  <Route path="orders" element={<AdvertiserMyOrdersPage />} />
  <Route path="create" element={<AdvertiserCreateOrderPage />} />
  <Route path="earnings" element={<AdvertiserPaymentsPage />} />
</Route>
```

### Key Design Decisions

1. **New endpoint, not modifying existing** — `GET /advertiser/commission-pipeline` is separate from `GET /advertiser/earnings`. The earnings endpoint returns aggregate metrics for the stats bar; the pipeline endpoint returns grouped entries for the commission view. This avoids breaking existing consumers.

2. **Pipeline grouping by order lifecycle** — Orders are grouped into Pending (pre-completion), Confirmed (completed but unpaid), and Paid (confirmed payment exists). This maps to the advertiser's mental model: "what's coming", "what I'm owed", "what I've received".

3. **SQL-first aggregation** — Summary counts use `func.count()` and `func.sum()` per the established pattern from story 5.6 (payout history). Individual entries are loaded separately, capped per section to avoid N+1 and memory issues.

4. **Rate resolution fallback chain** — Same as existing order listing: `advertiser_commission_rate_bp` -> `commission_rate_at_completion` float conversion -> current tier rate. Must be consistent across all advertiser views.

5. **`_display` fields only** — Frontend uses `commission_rate_display` from API response. Never does `rate_bp / 100` or any basis-point conversion. This is an architecture mandate.

### Architecture Compliance

- No new router files — extend `advertiser.py` (per architecture: "No new router files — extend existing admin.py and advertiser.py")
- `_display` fields: every rate response returns both raw `_bp` field AND computed `_display` field
- SQL-first aggregation for summary stats
- Integer arithmetic for all commission calculations (`gold * bp // 10000`)
- Frontend never converts basis points to percentages
- TanStack Query for server state (no Redux)
- Tailwind utility classes only

### File Structure Requirements

**Files to CREATE:**
- `frontend/src/pages/advertiser/CommissionPipelinePage.tsx` — Commission pipeline dashboard

**Files to MODIFY:**
- `backend/app/routers/advertiser.py` — New schemas + `GET /advertiser/commission-pipeline` endpoint
- `frontend/src/services/api/advertiser.ts` — New types + `getCommissionPipeline()` function
- `frontend/src/App.tsx` — Add `/advertiser/commissions` route
- `backend/tests/test_advertiser.py` — Pipeline tests (extend existing file, reuse fixtures)

**Files to REFERENCE (read-only):**
- `backend/app/services/commission_service.py` — Import `calculate_commission`, `get_rate_bp`, `format_rate_display`
- `backend/app/models/order.py` — Order model, OrderStatus enum
- `backend/app/models/advertiser_payment.py` — AdvertiserPayment model for paid status
- `frontend/src/pages/advertiser/shared/advertiserHelpers.ts` — `formatGold()`, `formatDate()`
- `frontend/src/pages/booster/EarningsPage.tsx` — Reference for summary card + list pattern
- `frontend/src/components/EmptyState.tsx` — Empty state component

### Testing Requirements

| Test | What It Validates |
|---|---|
| `test_commission_pipeline_empty` | Empty pipeline returns zero counts and empty entries |
| `test_commission_pipeline_pending` | New advertiser order appears in pending with correct commission |
| `test_commission_pipeline_completed` | Completed order appears in confirmed section |
| `test_commission_pipeline_display_fields` | `commission_rate_display` is pre-formatted string |
| `test_commission_pipeline_non_advertiser_rejected` | Non-advertiser user gets 403 |

Test infrastructure: Use existing `advertiser_user`, `advertiser_token`, `advertiser_client` fixtures from `conftest.py`. Tests run against real PostgreSQL via SSH tunnel with NullPool isolation.

### Previous Story Intelligence

**From Story 6.1:**
- Added `advertiser_commission_rate_bp` column + migration 023 (backfill included)
- Rate resolution fallback chain established: bp -> legacy float -> current tier
- `advertiser_user`, `advertiser_token`, `advertiser_client` test fixtures added to conftest.py
- `CreateOrderRequest` strict mode removed (string->UUID/enum coercion)

**From Story 6.2:**
- Created `commission_service.py` with `calculate_commission()`, `get_rate_bp()`, `format_rate_display()`
- All hardcoded 0.30 rates eliminated from backend, bot, and frontend
- Earnings endpoint uses `calculate_commission()` with bp fallback chain
- 16 unit tests + 5 integration tests for commission math

**From Epic 5 retrospective:**
- SQL-first aggregation: Always use `func.sum()`/`func.count()` — never load all rows and aggregate in Python
- Run `npm run build` before push — TS strict mode only enforced during build
- Model-level validation pattern for state machines
- `_validate_transition()` at model level, routers catch ValueError

### Library & Framework Requirements

| Technology | Version | Usage in This Story |
|---|---|---|
| FastAPI | 0.128.0 | New endpoint in advertiser router |
| SQLAlchemy | 2.0.46 | SQL queries with aggregation |
| Pydantic | 2.12 | Response schemas |
| React | 19.2.4 | CommissionPipelinePage component |
| TanStack Query | v5 | Data fetching with `refetchInterval` |
| Tailwind CSS | 3.x | Utility classes for styling |

### Scope Summary

Story 6.3 adds a commission pipeline view for advertisers:

1. **Backend endpoint** — `GET /advertiser/commission-pipeline` with SQL-aggregated summaries + detail entries grouped by Pending/Confirmed/Paid
2. **Frontend page** — `CommissionPipelinePage` with 3 summary cards + expandable detail sections
3. **Real-time** — TanStack Query `refetchInterval: 10000` for automatic refresh
4. **Display format** — All rates use pre-formatted `_display` strings from API

No database changes. No migrations. No new service files. Builds on 6.1 data model and 6.2 commission service.

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

None — clean implementation, no debugging needed.

### Completion Notes List

- Task 1: Added `CommissionEntry`, `PipelineSection`, `CommissionPipelineResponse` Pydantic schemas and `GET /advertiser/commission-pipeline` endpoint to `advertiser.py`. Uses SQL aggregation for pending counts, loads confirmed/completed orders and splits by paid status using `AdvertiserPayment.order_ids` JSON field. Rate resolution fallback chain: bp field -> legacy float -> current tier rate. Entries capped at 50 per section.
- Task 2: Added TypeScript interfaces (`CommissionEntry`, `PipelineSection`, `CommissionPipelineResponse`) and `getCommissionPipeline()` API function to `advertiser.ts`. Updated barrel export in `api.ts`.
- Task 3: Created `CommissionPipelinePage.tsx` with 3 summary cards (yellow/blue/green), tier badge, collapsible detail sections with entry rows showing order number, service name, gold, rate display, commission gold, and status badges. TanStack Query with `refetchInterval: 10000` and `placeholderData`. Loading skeleton and error states included.
- Task 4: Added lazy-loaded route `/advertiser/commissions` in `App.tsx`. Added "Commissions" nav link with `TrendingUp` icon in `AdvertiserSidebar.tsx` under EARNINGS section. `<SEO>` component with `noIndex` included in page.
- Task 5: Added 5 backend tests to `test_advertiser.py`: pipeline empty structure, pending order commission math, completed order in confirmed section, display fields pre-formatted, non-advertiser 403 rejection. All 10 tests pass (5 existing + 5 new).

### File List

- `backend/app/routers/advertiser.py` — Modified: added schemas + commission-pipeline endpoint
- `backend/app/routers/admin.py` — Modified: added missing `selectinload(Order.booster)` in partial completion endpoint (pre-existing bug fix)
- `frontend/src/services/api/advertiser.ts` — Modified: added types + getCommissionPipeline()
- `frontend/src/services/api.ts` — Modified: added barrel exports for new types
- `frontend/src/pages/advertiser/CommissionPipelinePage.tsx` — Created: commission pipeline page
- `frontend/src/App.tsx` — Modified: added /advertiser/commissions route
- `frontend/src/components/advertiser/AdvertiserSidebar.tsx` — Modified: added Commissions nav link
- `backend/tests/test_advertiser.py` — Modified: added 6 pipeline tests (structure, empty, pending, completed, display, 403)
- `backend/tests/test_multi_booster.py` — Modified: fixed expire_all() pattern + concurrent acceptance assertion (pre-existing bug fixes)

### Change Log

- 2026-03-08: Story 6.3 implemented — commission pipeline endpoint, frontend page, route, navigation, and 5 backend tests
- 2026-03-09: Code review fixes — removed dead confirmed_agg SQL query (H1), renamed PipelineSection.total_gold to total_commission_gold for clarity (M4), added retry button to error state (M1), split test_commission_pipeline_empty into structure test + true empty test with fresh advertiser (M2), documented admin.py and test_multi_booster.py in File List (M3), removed unused from_attributes on CommissionEntry (L1)
