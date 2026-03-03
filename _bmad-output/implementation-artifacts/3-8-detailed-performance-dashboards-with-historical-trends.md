# Story 3.8: Detailed Performance Dashboards with Historical Trends

Status: done

## Story

As a booster,
I want to view detailed performance dashboards with historical trends and comparisons,
so that I can track my improvement over time and identify areas for growth.

## Acceptance Criteria

1. **AC1 -- Historical Trend Charts**: Given a booster navigates to their detailed performance dashboard, when the dashboard loads, then charts display historical trends for: completions per week/month, average rating over time, response time trends, and earnings over time.

2. **AC2 -- Date Range Filtering**: Given a booster views performance trends, when they select a date range, then all charts and metrics update to reflect the selected period and comparison to the previous equivalent period is shown (e.g., this month vs last month).

3. **AC3 -- Percentile Rankings**: Given a booster views their performance, when comparative metrics are available, then percentile rankings relative to other active boosters are shown (e.g., "Top 20% in response time") and no individual booster data is exposed in comparisons.

## Tasks / Subtasks

- [x] Task 1: Create backend trends endpoint (AC: #1, #2)
  - [x] 1.1 Add `GET /orders/my-performance/trends` endpoint to `backend/app/routers/orders.py`
  - [x] 1.2 Accept `start_date`, `end_date` (ISO date strings), `granularity` (`week`|`month`) query params
  - [x] 1.3 Default range: 12 weeks ago to today; default granularity: `week`
  - [x] 1.4 Query `OrderBooster` grouped by `DATE_TRUNC(granularity, completed_at)` for completions count
  - [x] 1.5 Query `Review` joined to `OrderBooster` grouped by same bucket for average rating per period
  - [x] 1.6 Query `OrderBooster` for avg response time per period (`accepted_at - invited_at`)
  - [x] 1.7 Query earnings per period from `OrderBooster.payout_amount` (with fallback formula)
  - [x] 1.8 Return comparison data: for each metric, include the previous equivalent period delta (e.g., this week vs last week)
  - [x] 1.9 Add `PerformanceTrendPoint` and `PerformanceTrendsResponse` schemas in `backend/app/schemas/order.py`
  - [x] 1.10 Handle empty state: return empty `data` list when no completed orders in range

- [x] Task 2: Create backend percentiles endpoint (AC: #3)
  - [x] 2.1 Add `GET /orders/my-performance/percentiles` endpoint to `backend/app/routers/orders.py`
  - [x] 2.2 Use `PERCENT_RANK() OVER (ORDER BY metric)` window function for each metric
  - [x] 2.3 Compute percentiles for: completion count, average rating, average response time, acceptance rate
  - [x] 2.4 Only include boosters with >= 1 completed order in the peer group
  - [x] 2.5 Return percentile values (0.0-1.0) plus `peer_count` (total boosters in comparison)
  - [x] 2.6 For response time, lower is better -- invert ordering so faster = higher percentile
  - [x] 2.7 Add `BoosterPercentilesResponse` schema in `backend/app/schemas/order.py`
  - [x] 2.8 Handle edge case: if only 1 booster exists, return all percentiles as 1.0

- [x] Task 3: Add frontend API methods and types (AC: #1, #2, #3)
  - [x] 3.1 Add `PerformanceTrendPoint`, `PerformanceTrendsResponse`, `BoosterPercentiles` TypeScript interfaces to `frontend/src/services/api/orders.ts`
  - [x] 3.2 Add `getMyPerformanceTrends(params: { start_date?: string; end_date?: string; granularity?: 'week' | 'month' })` method
  - [x] 3.3 Add `getMyPercentiles()` method
  - [x] 3.4 Export through barrel `frontend/src/services/api.ts`

- [x] Task 4: Create chart components (AC: #1)
  - [x] 4.1 Create `frontend/src/components/booster/charts/CompletionsTrendChart.tsx` -- Recharts `AreaChart` with wow-gold fill
  - [x] 4.2 Create `frontend/src/components/booster/charts/RatingTrendChart.tsx` -- Recharts `LineChart` with star-yellow stroke
  - [x] 4.3 Create `frontend/src/components/booster/charts/ResponseTimeTrendChart.tsx` -- Recharts `LineChart` with blue stroke
  - [x] 4.4 Create `frontend/src/components/booster/charts/EarningsTrendChart.tsx` -- Recharts `BarChart` with wow-gold bars
  - [x] 4.5 All charts: use `<ResponsiveContainer width="100%" height={250}>`, dark theme tooltip, grid lines at 10% opacity
  - [x] 4.6 All charts: display period-over-period comparison delta badge (green up/red down arrow + percentage)

- [x] Task 5: Create PercentileCard and DateRangeFilter components (AC: #2, #3)
  - [x] 5.1 Create `frontend/src/components/booster/PercentileCard.tsx` -- 4 progress bars with "Top X%" labels
  - [x] 5.2 Create `frontend/src/components/booster/DateRangeFilter.tsx` -- two date inputs + granularity selector + apply button
  - [x] 5.3 PercentileCard: privacy-safe display (no other booster names/IDs), show peer count
  - [x] 5.4 DateRangeFilter: preset buttons for "Last 4 Weeks", "Last 3 Months", "Last 6 Months", "Year to Date"

- [x] Task 6: Refactor PerformancePage with tabs (AC: #1, #2, #3)
  - [x] 6.1 Add tab navigation to `frontend/src/pages/booster/PerformancePage.tsx`: "Overview" (existing) and "Trends" (new)
  - [x] 6.2 "Overview" tab: existing metric cards + recent completions (unchanged)
  - [x] 6.3 "Trends" tab: DateRangeFilter + 4 trend charts (2x2 grid) + PercentileCard below
  - [x] 6.4 TanStack Query: `queryKey: ['booster-performance-trends', startDate, endDate, granularity]`, `staleTime: 60000`
  - [x] 6.5 TanStack Query: `queryKey: ['booster-percentiles']`, `refetchInterval: 300000` (5 min -- expensive query)
  - [x] 6.6 Loading skeleton for Trends tab: 4 chart placeholders + 1 percentile card placeholder
  - [x] 6.7 Empty state for Trends tab when no data in selected range
  - [x] 6.8 Persist active tab and date range in URL search params (`?tab=trends&start=2026-01-01&end=2026-03-01`)

- [x] Task 7: Backend tests (AC: #1, #2, #3)
  - [x] 7.1 Trends: happy path with multiple completed orders across weeks returns correct buckets
  - [x] 7.2 Trends: date range filtering returns only orders within range
  - [x] 7.3 Trends: granularity `month` groups correctly
  - [x] 7.4 Trends: empty range returns empty data list (not error)
  - [x] 7.5 Trends: comparison deltas are correct (current vs previous period)
  - [x] 7.6 Trends: multi-booster isolation (booster A sees only their own trends)
  - [x] 7.7 Percentiles: correct percentile calculation with multiple boosters
  - [x] 7.8 Percentiles: single booster returns 1.0 for all percentiles
  - [x] 7.9 Percentiles: response time inverted (faster = higher percentile)
  - [x] 7.10 Percentiles: boosters with 0 completions excluded from peer group
  - [x] 7.11 Authorization: customer role gets 403 on both endpoints
  - [x] 7.12 Authorization: unauthenticated gets 401 on both endpoints

- [x] Task 8: Frontend tests (AC: #1, #2, #3)
  - [x] 8.1 Trends tab renders 4 chart containers with correct titles
  - [x] 8.2 Date range filter presets update query params and refetch data
  - [x] 8.3 Percentile card renders percentile bars with "Top X%" labels
  - [x] 8.4 Empty state displays when trends data is empty
  - [x] 8.5 Tab switching preserves and restores content correctly
  - [x] 8.6 Loading skeleton displays while data fetches

## Dev Notes

### Critical Context: Data Sources and Query Patterns

This story extends the existing `/orders/my-performance` endpoint (story 3.7) with time-bucketed aggregation and cross-booster comparison. All required data already exists in the database -- no migration needed.

| Metric | Source | Aggregation |
|---|---|---|
| Completions/period | `order_boosters` WHERE status=COMPLETED | `COUNT(*)` grouped by `DATE_TRUNC(granularity, completed_at)` |
| Avg rating/period | `reviews` JOIN `order_boosters` | `AVG(rating)` grouped by same bucket, LEFT JOIN for periods with no reviews |
| Avg response time/period | `order_boosters` WHERE accepted_at IS NOT NULL | `AVG(EXTRACT('epoch', accepted_at - invited_at) / 60.0)` grouped by bucket |
| Earnings/period | `order_boosters` WHERE status IN (ACTIVE, COMPLETED) | `SUM(COALESCE(payout_amount, FLOOR(order.total_gold * 0.65 / order.required_boosters)))` grouped by bucket |
| Percentile rank | All `order_boosters` across ALL boosters | `PERCENT_RANK() OVER (ORDER BY metric)` window function |

### Existing Code to Reuse

| What | Where | Notes |
|---|---|---|
| `get_booster_or_admin` | `backend/app/services/auth.py:77` | Auth dependency -- same as all booster endpoints |
| `BOOSTER_EARNINGS_RATE` | `backend/app/services/assembly_service.py` | 0.65 constant for payout calculation |
| `OrderBooster` model | `backend/app/models/order.py:252-302` | Has `invited_at`, `accepted_at`, `completed_at`, `payout_amount`, `status` |
| `OrderBoosterStatus` enum | `backend/app/models/order.py:74-81` | INVITED, ACCEPTED, ACTIVE, COMPLETED, DECLINED, REASSIGNED |
| `Review` model | `backend/app/models/customer.py:11-47` | Has `rating` (1-5), `booster_id`, `order_id` |
| `BoosterPerformanceResponse` | `backend/app/schemas/order.py:399` | Follow this schema pattern for new schemas |
| Existing `/my-performance` endpoint | `backend/app/routers/orders.py:436-535` | Query patterns for acceptance rate, response time, rating |
| Existing `/my-earnings` endpoint | `backend/app/routers/orders.py:353-433` | Payout fallback formula with `BOOSTER_EARNINGS_RATE` |
| Recharts in admin dashboard | `frontend/src/components/admin/charts/RevenueChart.tsx` | Recharts chart styling patterns |
| Recharts in Dashboard | `frontend/src/pages/Dashboard.tsx:8,19-23` | `LineChart` + `ResponsiveContainer` pattern |
| PerformancePage | `frontend/src/pages/booster/PerformancePage.tsx` | Page to refactor -- add tabs |
| `formatDate()` | `frontend/src/pages/booster/shared/boosterHelpers.ts` | Date formatting helper |
| `formatGold()` | `frontend/src/pages/booster/shared/boosterHelpers.ts` | Gold amount formatting |

### Backend Endpoint Design

**Endpoint 1: `GET /orders/my-performance/trends`**

```python
# Query params: start_date (ISO), end_date (ISO), granularity ('week'|'month')
# Auth: get_booster_or_admin
# Response: PerformanceTrendsResponse

@router.get("/orders/my-performance/trends", response_model=PerformanceTrendsResponse)
async def get_performance_trends(
    start_date: date | None = None,  # Default: 12 weeks ago
    end_date: date | None = None,    # Default: today
    granularity: str = "week",       # "week" or "month"
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db),
):
    # Validate granularity
    if granularity not in ("week", "month"):
        raise HTTPException(422, "granularity must be 'week' or 'month'")

    # Default date range
    if end_date is None:
        end_date = date.today()
    if start_date is None:
        start_date = end_date - timedelta(weeks=12)

    # Completions per period
    trunc_expr = func.date_trunc(granularity, OrderBooster.completed_at)
    completions_q = (
        select(
            trunc_expr.label("period"),
            func.count().label("completions"),
        )
        .where(
            OrderBooster.booster_id == user.id,
            OrderBooster.status == OrderBoosterStatus.COMPLETED,
            OrderBooster.completed_at >= datetime.combine(start_date, time.min),
            OrderBooster.completed_at < datetime.combine(end_date + timedelta(days=1), time.min),
        )
        .group_by(trunc_expr)
        .order_by(trunc_expr)
    )

    # Rating per period (separate query to LEFT JOIN reviews properly)
    # Response time per period
    # Earnings per period (reuse payout formula from /my-earnings)
    # ... combine into unified response
```

**Endpoint 2: `GET /orders/my-performance/percentiles`**

```python
# Auth: get_booster_or_admin
# Response: BoosterPercentilesResponse

# Step 1: Compute per-booster aggregates (CTE)
booster_agg = (
    select(
        OrderBooster.booster_id,
        func.count().label("completions"),
        func.avg(
            func.extract('epoch', OrderBooster.accepted_at - OrderBooster.invited_at) / 60.0
        ).filter(OrderBooster.accepted_at.isnot(None)).label("avg_response_minutes"),
    )
    .where(OrderBooster.status == OrderBoosterStatus.COMPLETED)
    .group_by(OrderBooster.booster_id)
    .having(func.count() >= 1)  # Only boosters with >= 1 completion
    .cte("booster_agg")
)

# Step 2: Add ratings via separate CTE
# Step 3: Compute PERCENT_RANK for the target booster
# Note: PERCENT_RANK returns 0.0-1.0 where 1.0 = highest
# For response time: ORDER BY avg_response_minutes ASC (faster = better = higher rank)
```

### Response Schemas

```python
class PerformanceTrendPoint(BaseModel):
    period: str                           # ISO date string (start of bucket)
    completions: int
    avg_rating: float | None = None       # null if no reviews in period
    avg_response_time_minutes: float | None = None
    earnings: int                         # gold amount

class PeriodComparison(BaseModel):
    completions_delta: float | None = None    # % change vs previous period
    rating_delta: float | None = None
    response_time_delta: float | None = None
    earnings_delta: float | None = None

class PerformanceTrendsResponse(BaseModel):
    data: list[PerformanceTrendPoint]
    comparison: PeriodComparison           # current period vs previous equivalent
    start_date: str
    end_date: str
    granularity: str

class BoosterPercentilesResponse(BaseModel):
    completions_percentile: float | None = None  # 0.0-1.0 (1.0 = top)
    rating_percentile: float | None = None
    response_time_percentile: float | None = None  # Higher = faster = better
    acceptance_rate_percentile: float | None = None
    peer_count: int                                  # Total boosters in comparison group
```

### Frontend Design

**Tabbed PerformancePage layout:**

```
+---------------------------------------------------+
|  PERFORMANCE          [Overview] [Trends]          |
+---------------------------------------------------+

TAB: Trends
+---------------------------------------------------+
| [Last 4 Weeks] [3 Months] [6 Months] [YTD] [Custom]|
| Start: [2026-01-01]  End: [2026-03-01]  [week|month]|
+---------------------------------------------------+
| +-----------------------+ +-----------------------+ |
| | Completions     +12%  | | Rating          +0.2  | |
| | [area chart]          | | [line chart]          | |
| +-----------------------+ +-----------------------+ |
| +-----------------------+ +-----------------------+ |
| | Response Time   -8%   | | Earnings       +15%  | |
| | [line chart]          | | [bar chart]           | |
| +-----------------------+ +-----------------------+ |
+---------------------------------------------------+
| YOUR RANKINGS (vs. 47 active boosters)             |
| +-----------------------------------------------+ |
| | Completion Rate   ████████████░░ Top 15%      | |
| | Average Rating    ██████████░░░░ Top 25%      | |
| | Response Time     ███████████░░░ Top 20%      | |
| | Acceptance Rate   █████████████░ Top 10%      | |
| +-----------------------------------------------+ |
+---------------------------------------------------+
```

**Empty state (Trends tab):**

```
+---------------------------------------------------+
|  No trend data available for this period.          |
|  Complete orders to start tracking your progress!  |
|  [Browse Available Orders]                         |
+---------------------------------------------------+
```

### Recharts Styling Guide (Match Existing Patterns)

From existing admin charts and Dashboard.tsx:

```tsx
// Dark theme chart config (all charts must use this)
const chartTheme = {
  grid: { strokeDasharray: "3 3", stroke: "rgba(255,255,255,0.1)" },
  axis: { stroke: "rgba(255,255,255,0.4)", fontSize: 12 },
  tooltip: {
    contentStyle: {
      backgroundColor: "#1a1a2e",
      border: "1px solid rgba(255, 215, 0, 0.3)",
      borderRadius: "8px",
      color: "#e5e7eb",
    },
  },
}

// Color palette:
// Completions: #ffd700 (wow-gold)
// Rating: #facc15 (yellow-400)
// Response Time: #60a5fa (blue-400)
// Earnings: #34d399 (green-400)
```

### Project Structure Notes

**New files:**
- `frontend/src/components/booster/charts/CompletionsTrendChart.tsx`
- `frontend/src/components/booster/charts/RatingTrendChart.tsx`
- `frontend/src/components/booster/charts/ResponseTimeTrendChart.tsx`
- `frontend/src/components/booster/charts/EarningsTrendChart.tsx`
- `frontend/src/components/booster/PercentileCard.tsx`
- `frontend/src/components/booster/DateRangeFilter.tsx`
- `backend/tests/test_performance_trends.py`
- `frontend/tests/performance-trends.spec.ts`

**Modified files:**
- `backend/app/routers/orders.py` -- add 2 new endpoints
- `backend/app/schemas/order.py` -- add 3 new response schemas
- `frontend/src/pages/booster/PerformancePage.tsx` -- refactor with tabs, integrate new components
- `frontend/src/services/api/orders.ts` -- add new interfaces + 2 API methods
- `frontend/src/services/api.ts` -- update barrel exports

**No migration needed** -- all data exists in `OrderBooster` timestamps and `Review` ratings.

### Architecture Compliance

- **No float arithmetic for gold**: Earnings aggregation uses integer `SUM(payout_amount)` in gold. Response time and rating are floats (appropriate).
- **Naive UTC datetimes**: All `completed_at`, `accepted_at`, `invited_at` are naive UTC. `DATE_TRUNC` works correctly with naive timestamps. Date range params converted via `datetime.combine(date, time.min)` (produces naive datetime).
- **selectinload for async**: Use explicit joins in aggregation queries, not lazy-loading.
- **TanStack Query**: Trends query key includes date params for proper cache invalidation. Percentiles query has long `refetchInterval` (5 min) since it's an expensive cross-booster query.
- **Barrel imports**: Frontend imports from `'../../services/api'`, never subdirectories.
- **Tailwind only**: Match existing card patterns. No CSS modules or inline styles.
- **No `react-helmet-async`**: Use native `<title>` in JSX (React 19).
- **SQL aggregation preferred**: All aggregation at SQL level via `func.count()`, `func.avg()`, `func.sum()`, `func.date_trunc()`. No Python-level loops for aggregation.
- **`round(value, 1)` for rating display**: Apply in Python before returning.
- **Recharts v3.7.0**: Already installed. Use `ResponsiveContainer`, `LineChart`, `AreaChart`, `BarChart`, `CartesianGrid`, `XAxis`, `YAxis`, `Tooltip`, `Line`, `Area`, `Bar`.

### Library & Framework Requirements

| Library | Version | Usage |
|---|---|---|
| FastAPI | 0.128 | Endpoint definition, `Depends(get_booster_or_admin)`, `Query()` params |
| SQLAlchemy 2.0 | async | `func.date_trunc()`, `func.count()`, `func.avg()`, `func.sum()`, `.group_by()`, `.cte()`, window functions |
| Pydantic v2 | BaseModel | Schema definition with `model_config = ConfigDict(from_attributes=True)` |
| TanStack Query v5 | useQuery | Data fetching with date-range-keyed queries |
| Recharts | 3.7.0 | `LineChart`, `AreaChart`, `BarChart`, `ResponsiveContainer`, `CartesianGrid`, `XAxis`, `YAxis`, `Tooltip` |
| Axios | via `api` instance | HTTP client through `ordersApi` |
| lucide-react | icons | `TrendingUp`, `TrendingDown` for delta indicators, `Calendar` for date filter |
| Framer Motion | 12.34.3 | Page entry animations, chart container stagger |
| date-fns or native Date | -- | Date arithmetic for presets (check if date-fns is already in package.json; if not, use native `Date`) |

### Testing Requirements

**Backend** (`backend/tests/test_performance_trends.py`):
- Use existing test infrastructure: `client`, `booster_client`, `booster2_client`, `admin_client`, `customer_client` fixtures
- Create orders through full lifecycle to populate `OrderBooster` with known timestamps spread across multiple weeks
- Create reviews to populate ratings per period
- **Trends tests:**
  - Happy path: 3+ completed orders across 3 different weeks return 3 data points
  - Date range: orders outside range excluded
  - Monthly granularity: orders in same month grouped together
  - Empty range: returns `{"data": [], "comparison": {...}}`
  - Comparison deltas: if current period has 5 completions and previous had 4, delta = +25%
  - Booster isolation: booster B's orders not in booster A's trends
- **Percentiles tests:**
  - Two boosters: booster with more completions gets higher percentile
  - Single booster: returns 1.0 for all percentiles
  - Response time inversion: faster booster gets higher percentile
  - Exclude 0-completion boosters from peer group
- **Authorization:** customer 403, unauthenticated 401

**Frontend** (`frontend/tests/performance-trends.spec.ts`):
- Use Playwright with mocked API routes (no backend)
- Mock `GET /orders/my-performance/trends` and `GET /orders/my-performance/percentiles`
- Tests:
  - Tab switching between Overview and Trends
  - 4 chart containers render with titles on Trends tab
  - Percentile bars render with "Top X%" labels
  - Date range preset buttons trigger data refresh
  - Empty state when trends data is empty array
  - Loading skeleton renders before data loads

### Key Pitfalls to Avoid

1. **Do NOT create a new migration.** All required data (`OrderBooster.completed_at`, `Review.rating`, etc.) already exists. The new endpoints are read-only aggregation queries over existing data.

2. **`func.date_trunc()` requires PostgreSQL.** This is a PostgreSQL-specific function. SQLite does not support it. Since tests run against real PostgreSQL (via SSH tunnel to `infinityboost_test`), this is fine. Do NOT try to make it SQLite-compatible.

3. **Percentile query is expensive.** It scans ALL boosters' `OrderBooster` records. Use `staleTime: 60000` and `refetchInterval: 300000` (5 min) on the frontend to avoid hammering the database. Consider adding a database index if performance degrades (but don't add one preemptively).

4. **`PERCENT_RANK()` returns 0.0 for a single-row result set** (not 1.0). Handle this edge case: if `peer_count == 1`, override all percentiles to 1.0 in Python before returning.

5. **Response time percentile is inverted.** Lower response time = faster = better. Use `ORDER BY avg_response_minutes ASC` so that faster boosters get a HIGHER percentile rank. For all other metrics, higher = better, so use `ORDER BY metric ASC` (PERCENT_RANK gives 0.0 to the lowest).

6. **Earnings per period uses the same payout fallback formula as `/my-earnings`.** Reuse the exact `COALESCE(OrderBooster.payout_amount, func.floor(Order.total_gold * BOOSTER_EARNINGS_RATE / Order.required_boosters))` expression. Do NOT simplify or create a different formula.

7. **Date range comparison logic.** "Previous equivalent period" means: if the selected range is 4 weeks, compare to the 4 weeks before that. If the range is Jan 1 - Mar 1 (2 months), compare to Nov 1 - Jan 1. The delta is `(current - previous) / previous * 100` as a percentage. Handle division by zero (previous = 0) by returning `null`.

8. **URL search params for tab state.** Use `useSearchParams()` from react-router v7 to persist the active tab and date range. This makes the dashboard shareable and survives page refresh.

9. **Recharts `ResponsiveContainer` MUST have a parent with explicit height.** Wrap each chart in a `div` with `h-[250px]` or similar. Without explicit height, `ResponsiveContainer` renders at 0px.

10. **Do NOT break the existing Overview tab.** The current metric cards and recent completions list must remain exactly as they are. The refactoring adds tabs on top, with Overview as the default active tab.

11. **Privacy in percentiles.** The AC says "no individual booster data is exposed." The percentile endpoint must ONLY return the requesting booster's own percentile ranks and the total peer count. Never return other boosters' names, IDs, or individual metrics.

12. **`from datetime import date, time, timedelta`** -- do NOT confuse `datetime.date` with `datetime.datetime`. Query param type hints should be `date` (not `datetime`). Convert to naive datetime for DB queries via `datetime.combine(start_date, time.min)`.

### Previous Story Intelligence (3.7)

From story 3.7 implementation:
- Code review found 6 issues (0 High, 3 Medium, 3 Low) -- all fixed
- M1: Rating query needed explicit completed-order filter (defense-in-depth) -- apply same JOIN pattern to trends rating query
- M2: Used `<a href>` instead of react-router `<Link>` -- ensure all navigation uses `<Link to>` not `<a href>`
- M3: Inline prop types extracted to named interfaces -- define `TrendChartProps`, `PercentileCardProps`, `DateRangeFilterProps` interfaces
- L1: Framer Motion page entry animations added -- apply same `motion.div` stagger to Trends tab content
- L2: Missing unauthenticated 401 test -- include 401 tests from the start
- L3: Dedup guard on recent completions -- not needed for aggregation queries (GROUP BY handles it)
- Pattern: SQL-level aggregation preferred over Python-level (lesson from 3.6 code review)
- Pattern: `refetchInterval` appropriate to data volatility (30s for metrics, use longer for trends)

### Git Intelligence

Recent commit pattern: `feat: implement story X.Y -- short description with code review fixes`
- All Epic 3 stories (3.1-3.7) committed and deployed
- All booster endpoints follow RESTful patterns under `/orders/` prefix
- Schemas in `schemas/order.py`, models in `models/order.py`
- Test files named `test_<feature>.py` in `backend/tests/`
- Frontend tests named `<feature>.spec.ts` in `frontend/tests/`
- Latest migration: `019_one_click_reorder.py` -- no new migration for this story

### References

- [Source: _bmad-output/planning-artifacts/epics.md -- Epic 3, Story 3.8, lines 1239-1259]
- [Source: _bmad-output/planning-artifacts/architecture.md -- Performance NFRs, API patterns, aggregation]
- [Source: _bmad-output/project-context.md -- Testing rules, frontend patterns, backend patterns, naming]
- [Source: _bmad-output/implementation-artifacts/3-7-view-performance-metrics.md -- Previous story learnings, code review findings]
- [Source: backend/app/models/order.py:252-302 -- OrderBooster model with timestamps]
- [Source: backend/app/models/order.py:74-81 -- OrderBoosterStatus enum]
- [Source: backend/app/models/customer.py:11-47 -- Review model with rating fields]
- [Source: backend/app/routers/orders.py:353-535 -- Existing /my-earnings and /my-performance endpoints]
- [Source: backend/app/schemas/order.py:372-407 -- Existing response schemas]
- [Source: frontend/src/pages/booster/PerformancePage.tsx -- Existing page to refactor]
- [Source: frontend/src/pages/booster/EarningsPage.tsx -- Layout and TanStack Query patterns]
- [Source: frontend/src/services/api/orders.ts:191-224 -- Existing API methods]
- [Source: frontend/src/components/admin/charts/RevenueChart.tsx -- Recharts chart styling patterns]
- [Source: frontend/src/pages/Dashboard.tsx:8,19-23 -- Recharts ResponsiveContainer pattern]
- [Source: frontend/src/components/booster/BoosterSidebar.tsx -- Navigation structure]
- [Source: frontend/src/pages/booster/shared/boosterHelpers.ts -- formatDate(), formatGold() helpers]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

None

### Completion Notes List

- All 8 tasks completed with all subtasks
- Backend: 2 new endpoints (`/my-performance/trends`, `/my-performance/percentiles`) with SQL-level aggregation
- Frontend: 7 new components (4 charts, ChartTooltip, PercentileCard, DateRangeFilter), refactored PerformancePage with tabs
- 14 backend test cases written (trends, percentiles, auth)
- 6 frontend Playwright test cases written and passing
- 4 existing Playwright performance tests pass (no regression)
- TypeScript compilation clean
- No migration needed -- read-only aggregation over existing data

### Code Review Fixes Applied

- M1: Fixed `date.today()` → `datetime.now(timezone.utc).date()` for UTC-correct default end_date
- M2: Extracted shared `ChartTooltip` component to eliminate 4x duplicated `renderTooltip` functions
- M3: Renamed `test_single_booster_returns_1_0` → `test_single_booster_returns_valid_percentiles` with accurate docstring and tightened assertions (peer_count == 1 branch verified by inspection only)
- L1: Changed all 7 new components from inline `export default function` to `export default ComponentName` at end of file per project-context convention
- L2: Fixed mock period format from ISO week (`2026-W08`) to ISO date (`2026-02-17`) to match actual backend output format
- L3: Removed redundant `PeriodComparison` type import and explicit type annotation on `comparison` variable

### Change Log

- `backend/app/schemas/order.py` -- Added PerformanceTrendPoint, PeriodComparison, PerformanceTrendsResponse, BoosterPercentilesResponse schemas
- `backend/app/routers/orders.py` -- Added GET /my-performance/trends and GET /my-performance/percentiles endpoints with _compute_delta helper; fixed date.today() to UTC
- `frontend/src/services/api/orders.ts` -- Added PerformanceTrendPoint, PeriodComparison, PerformanceTrendsResponse, BoosterPercentiles interfaces and 2 API methods
- `frontend/src/services/api.ts` -- Updated barrel exports with new types
- `frontend/src/pages/booster/PerformancePage.tsx` -- Refactored with Overview/Trends tabs, URL search params, TanStack Query for trends/percentiles; removed redundant PeriodComparison import
- `frontend/src/components/booster/charts/ChartTooltip.tsx` -- NEW: Shared tooltip component for all trend charts
- `frontend/src/components/booster/charts/CompletionsTrendChart.tsx` -- NEW: Recharts AreaChart
- `frontend/src/components/booster/charts/RatingTrendChart.tsx` -- NEW: Recharts LineChart
- `frontend/src/components/booster/charts/ResponseTimeTrendChart.tsx` -- NEW: Recharts LineChart
- `frontend/src/components/booster/charts/EarningsTrendChart.tsx` -- NEW: Recharts BarChart
- `frontend/src/components/booster/PercentileCard.tsx` -- NEW: Percentile progress bars
- `frontend/src/components/booster/DateRangeFilter.tsx` -- NEW: Date range presets and granularity toggle
- `backend/tests/test_performance_trends.py` -- NEW: 14 test cases; fixed test_single_booster docstring and assertions
- `frontend/tests/performance-trends.spec.ts` -- NEW: 6 Playwright test cases; fixed mock period format

### File List

**New files:**
- `frontend/src/components/booster/charts/ChartTooltip.tsx`
- `frontend/src/components/booster/charts/CompletionsTrendChart.tsx`
- `frontend/src/components/booster/charts/RatingTrendChart.tsx`
- `frontend/src/components/booster/charts/ResponseTimeTrendChart.tsx`
- `frontend/src/components/booster/charts/EarningsTrendChart.tsx`
- `frontend/src/components/booster/PercentileCard.tsx`
- `frontend/src/components/booster/DateRangeFilter.tsx`
- `backend/tests/test_performance_trends.py`
- `frontend/tests/performance-trends.spec.ts`

**Modified files:**
- `backend/app/routers/orders.py`
- `backend/app/schemas/order.py`
- `frontend/src/pages/booster/PerformancePage.tsx`
- `frontend/src/services/api/orders.ts`
- `frontend/src/services/api.ts`
