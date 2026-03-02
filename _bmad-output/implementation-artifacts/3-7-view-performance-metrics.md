# Story 3.7: View Performance Metrics

Status: done

## Story

As a booster,
I want to view my performance metrics including completion count, average rating, and response time,
so that I can understand my standing and improve my service quality.

## Acceptance Criteria

1. **AC1 — Metrics Display**: Given a booster navigates to their performance section, when the metrics load, then the following are displayed: total completions, average star rating, average response time, and acceptance rate.

2. **AC2 — Rating Precision**: Given a booster has completed orders with reviews, when their average rating is calculated, then it reflects only verified reviews from completed orders and the rating is displayed as a star value with one decimal precision (e.g., 4.7).

3. **AC3 — Empty State**: Given a booster has no completed orders, when they view performance metrics, then appropriate empty states are shown with encouraging messaging and no misleading zero values are displayed.

## Tasks / Subtasks

- [x] Task 1: Create backend performance metrics endpoint (AC: #1, #2, #3)
  - [x] 1.1 Add `GET /orders/my-performance` endpoint to `backend/app/routers/orders.py`
  - [x] 1.2 Create `BoosterPerformanceResponse` and `RecentCompletionEntry` Pydantic schemas in `backend/app/schemas/order.py`
  - [x] 1.3 Query `OrderBooster` for acceptance rate: count(ACCEPTED+ACTIVE+COMPLETED) / count(all non-REASSIGNED invitations)
  - [x] 1.4 Query `OrderBooster` for average response time: avg(accepted_at - invited_at) across all accepted invitations
  - [x] 1.5 Query `Review` table for average rating: avg(rating) WHERE booster_id = current user AND order is COMPLETED, with one decimal precision
  - [x] 1.6 Get `total_completed` from `User.total_completed` (denormalized field)
  - [x] 1.7 Return recent completions list (last 20) with order_number, service_name, completed_at, rating received
  - [x] 1.8 Handle empty state: return null for metrics that have no data (not zero)
- [x] Task 2: Add frontend API method and types (AC: #1)
  - [x] 2.1 Add `getMyPerformance()` to `frontend/src/services/api/orders.ts`
  - [x] 2.2 Add `BoosterPerformance` and `RecentCompletion` TypeScript interfaces
  - [x] 2.3 Export through barrel `frontend/src/services/api.ts`
- [x] Task 3: Create PerformancePage component (AC: #1, #2, #3)
  - [x] 3.1 Create `frontend/src/pages/booster/PerformancePage.tsx`
  - [x] 3.2 Four summary metric cards: Total Completions, Average Rating (star display), Avg Response Time, Acceptance Rate
  - [x] 3.3 Recent completions list below summary cards with order number, service, date, and star rating
  - [x] 3.4 TanStack Query with `queryKey: ['booster-performance']`, `refetchInterval: 30000` (30s — metrics are less volatile)
  - [x] 3.5 Empty state when no completed orders — encouraging message, no misleading zeros
  - [x] 3.6 Loading skeleton matching codebase `animate-pulse` pattern
  - [x] 3.7 Error state with retry option
- [x] Task 4: Wire routing and navigation (AC: #1)
  - [x] 4.1 Add lazy import + route in `frontend/src/App.tsx`: `/booster/performance`
  - [x] 4.2 Add "Performance" nav item to `BoosterSidebar.tsx` in a new "STATS" section (below EARNINGS)
- [x] Task 5: Backend tests (AC: #1, #2, #3)
  - [x] 5.1 Happy path: booster with completed orders + reviews sees correct metrics
  - [x] 5.2 Acceptance rate calculation: invited → accepted/declined ratio
  - [x] 5.3 Response time calculation: average of (accepted_at - invited_at) in minutes
  - [x] 5.4 Rating precision: one decimal place, only from completed order reviews
  - [x] 5.5 Empty state: new booster with no orders returns null metrics
  - [x] 5.6 Authorization: customer/admin-only roles get 403
  - [x] 5.7 Multi-booster isolation: only the booster's own metrics are returned
  - [x] 5.8 Recent completions include order_number and service_name
- [x] Task 6: Frontend tests (AC: #1, #2, #3)
  - [x] 6.1 Summary cards render with correct labels and formatted values
  - [x] 6.2 Star rating displays with one decimal precision
  - [x] 6.3 Empty state displays when no completed orders
  - [x] 6.4 Recent completions list renders entries

## Dev Notes

### Critical Context: Data Sources for Each Metric

The performance metrics come from **three different data sources** that must be queried and combined:

| Metric | Source Table | Query Pattern |
|---|---|---|
| Total Completions | `users.total_completed` | Direct field read — denormalized, already updated by `complete_order` endpoint |
| Average Rating | `reviews.rating` WHERE `booster_id = user.id` | SQL `func.avg()` — only include reviews linked to COMPLETED orders |
| Average Response Time | `order_boosters.accepted_at - order_boosters.invited_at` | SQL `func.avg()` of interval — filter on status IN (ACCEPTED, ACTIVE, COMPLETED) |
| Acceptance Rate | `order_boosters` status distribution | Count(ACCEPTED+ACTIVE+COMPLETED) / Count(all except REASSIGNED) — REASSIGNED are admin-forced, exclude from rate |
| Recent Completions | `order_boosters` JOIN `orders` JOIN `services` LEFT JOIN `reviews` | Last 20 by `completed_at DESC` WHERE status = COMPLETED |

### Existing Code to Reuse

| What | Where | Notes |
|---|---|---|
| `User.total_completed` | `backend/app/models/user.py:81` | Denormalized int, updated when order completes — use directly |
| `User.average_rating` | `backend/app/models/user.py:82` | Denormalized float, updated when review created — BUT verify against live Review query for precision |
| `Review` model | `backend/app/models/customer.py:11-47` | Has `rating` (1-5), `communication_rating`, `speed_rating`, `skill_rating`, `would_recommend` |
| `OrderBooster` model | `backend/app/models/order.py:252-303` | Has `invited_at`, `accepted_at`, `completed_at`, `status` — everything needed for response time and acceptance rate |
| `OrderBoosterStatus` enum | `backend/app/models/order.py:74-81` | INVITED, ACCEPTED, ACTIVE, COMPLETED, DECLINED, REASSIGNED |
| `get_booster_or_admin` | `backend/app/services/auth.py:77` | Auth dependency — exact same pattern as `get_my_earnings` |
| `BoosterEarningsResponse` pattern | `backend/app/schemas/order.py` | Follow this schema structure for new response |
| `EarningsPage.tsx` | `frontend/src/pages/booster/EarningsPage.tsx` | Reference for page layout, TanStack Query pattern, card grid |
| `BoosterStatsBar.tsx` | `frontend/src/components/booster/BoosterStatsBar.tsx` | Reference for card styling and Framer Motion animations |
| `formatGold()`, `formatDate()` | `frontend/src/pages/booster/shared/boosterHelpers.ts` | Reuse `formatDate()` for completion timestamps |
| `getStatusColor()` | `frontend/src/pages/booster/shared/boosterHelpers.ts` | Reuse for status badges |

### Backend Endpoint Design

```python
# GET /orders/my-performance
# Auth: booster or admin role (get_booster_or_admin)
# Returns: BoosterPerformanceResponse

# Three separate queries for clarity and correctness:

# 1. Acceptance rate + response time from OrderBooster
agg_result = await db.execute(
    select(
        func.count().filter(
            OrderBooster.status.in_([
                OrderBoosterStatus.ACCEPTED,
                OrderBoosterStatus.ACTIVE,
                OrderBoosterStatus.COMPLETED,
            ])
        ).label("accepted_count"),
        func.count().filter(
            OrderBooster.status != OrderBoosterStatus.REASSIGNED
        ).label("total_invitations"),
        func.avg(
            func.extract('epoch', OrderBooster.accepted_at - OrderBooster.invited_at) / 60.0
        ).filter(
            OrderBooster.accepted_at.isnot(None)
        ).label("avg_response_minutes"),
    )
    .where(OrderBooster.booster_id == user.id)
)

# 2. Average rating from reviews
rating_result = await db.execute(
    select(
        func.avg(Review.rating).label("avg_rating"),
        func.count(Review.id).label("review_count"),
    )
    .where(Review.booster_id == user.id)
)

# 3. Recent completions with ratings
completions_result = await db.execute(
    select(OrderBooster, Order, Service, Review)
    .join(Order, OrderBooster.order_id == Order.id)
    .join(Service, Order.service_id == Service.id, isouter=True)
    .outerjoin(Review, and_(Review.order_id == Order.id, Review.booster_id == user.id))
    .where(
        OrderBooster.booster_id == user.id,
        OrderBooster.status == OrderBoosterStatus.COMPLETED,
    )
    .order_by(OrderBooster.completed_at.desc())
    .limit(20)
)
```

**Response schema:**
```python
class RecentCompletionEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    order_id: str           # UUID as string
    order_number: str       # "WOW-XXXX"
    service_name: str       # Service.name
    completed_at: datetime | None
    rating: int | None      # 1-5 if review exists, None otherwise

class BoosterPerformanceResponse(BaseModel):
    total_completions: int
    average_rating: float | None       # null if no reviews, one decimal precision
    review_count: int                   # number of reviews
    avg_response_time_minutes: float | None  # null if no accepted orders
    acceptance_rate: float | None       # null if no invitations, 0.0-1.0 (frontend displays as %)
    recent_completions: list[RecentCompletionEntry]
```

### Frontend Design

```
┌─────────────────────────────────────────────────┐
│  PERFORMANCE METRICS                             │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐
│  │ Completed│ │  Rating  │ │ Response │ │ Accept  │
│  │   47     │ │  ★ 4.7   │ │  3.2 min │ │  92%    │
│  │ orders   │ │ 23 reviews│ │ avg time │ │ rate    │
│  └──────────┘ └──────────┘ └──────────┘ └──────────┘
│                                                   │
│  Recent Completions                               │
│  ┌─────────────────────────────────────────┐     │
│  │ WOW-1234  M+15 Key    Mar 1   ★★★★★   │     │
│  │ WOW-1230  PvP Rating  Feb 28  ★★★★☆   │     │
│  │ WOW-1228  Raid Clear  Feb 27  (no review)│     │
│  └─────────────────────────────────────────┘     │
└─────────────────────────────────────────────────┘
```

**Empty state (AC3):**
```
┌─────────────────────────────────────────────────┐
│  PERFORMANCE METRICS                             │
│                                                   │
│  ┌─────────────────────────────────────────────┐ │
│  │  📊 No Performance Data Yet                  │ │
│  │                                               │ │
│  │  Complete your first order to start tracking  │ │
│  │  your performance metrics. Head to the        │ │
│  │  Available Queue to find orders!              │ │
│  │                                               │ │
│  │  [Browse Available Orders →]                  │ │
│  └─────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────┘
```

### Project Structure Notes

- New endpoint goes in `backend/app/routers/orders.py` — grouped with `get_my_earnings` and other booster-facing endpoints
- New schemas go in `backend/app/schemas/order.py` — alongside `BoosterEarningsResponse`
- New page: `frontend/src/pages/booster/PerformancePage.tsx`
- Frontend API method in `frontend/src/services/api/orders.ts` — alongside `getMyEarnings()`
- Tests in `backend/tests/test_performance.py` (new file)
- Frontend tests in `frontend/tests/performance.spec.ts` (new file)
- **No new migrations needed** — all required data already exists (OrderBooster timestamps, Review ratings, User.total_completed)
- New route: `/booster/performance` in `App.tsx`
- New sidebar nav item in `BoosterSidebar.tsx`

### Architecture Compliance

- **No float arithmetic for financial values**: This story deals with time (minutes) and ratings (1-5) — float is appropriate here, NOT gold amounts.
- **Naive UTC datetimes**: All `invited_at`, `accepted_at`, `completed_at` are already naive UTC. Response time interval calculation is safe.
- **selectinload for async**: Use explicit joins in the aggregation query — no lazy-loading.
- **TanStack Query**: `useQuery` with `queryKey: ['booster-performance']`, `refetchInterval: 30000`.
- **Barrel imports**: Frontend imports from `'../../services/api'`, never subdirectories.
- **Tailwind only**: Match existing card patterns from `EarningsPage.tsx` and `BoosterStatsBar.tsx`.
- **No `react-helmet-async`**: Use `<title>` and `<meta>` directly in JSX (React 19 native metadata).
- **SQL aggregation preferred**: Use `func.avg()`, `func.count()` with `.filter()` at the SQL level — do not load all rows into Python.
- **`round(value, 1)` for rating display**: The AC specifies "one decimal precision (e.g., 4.7)". Apply `round()` in Python before returning.

### Library & Framework Requirements

| Library | Version | Usage |
|---|---|---|
| FastAPI | 0.128 | Endpoint definition, `Depends(get_booster_or_admin)` |
| SQLAlchemy 2.0 | async | `select()`, `func.avg()`, `func.count()`, `.filter()` |
| Pydantic v2 | BaseModel | Schema definition with `model_config = ConfigDict(from_attributes=True)` |
| TanStack Query v5 | useQuery | Data fetching with 30s refetch |
| Axios | via `api` instance | HTTP client through `ordersApi` |
| lucide-react | icons | `BarChart3` or `TrendingUp` for sidebar icon, `Star` for rating display |

### Testing Requirements

**Backend** (`backend/tests/test_performance.py`):
- Use existing test infrastructure: `client`, `booster_client`, `booster2_client`, `admin_client`, `customer_client` fixtures from `conftest.py`
- Create orders through full lifecycle (create → confirm → roll → accept → advance → complete) to populate `OrderBooster` with timestamps
- Create reviews via `POST /customer/reviews` to populate ratings
- Verify acceptance rate math: e.g., 3 accepted + 1 declined = 75% acceptance rate
- Verify response time: known `invited_at` and `accepted_at` intervals
- Verify rating precision: avg of [4, 5] = 4.5 (one decimal)
- Test authorization: customer role gets 403, unauthenticated gets 401
- Test empty state: new booster with no activity returns null metrics (not zeros)

**Frontend** (`frontend/tests/performance.spec.ts`):
- Use Playwright with mocked API routes (no backend)
- Mock `GET /orders/my-performance` response with known test data
- Verify four summary cards render with correct labels and values
- Verify star rating displays with one decimal (e.g., "4.7")
- Verify response time formatted as minutes (e.g., "3.2 min")
- Verify acceptance rate displayed as percentage (e.g., "92%")
- Verify empty state when response has all null metrics
- Verify recent completions list renders entries with order number and star rating

### Key Pitfalls to Avoid

1. **Do NOT use `User.average_rating` as the sole source for rating display.** It is denormalized and may lag behind the Reviews table. Query `Review` table directly with `func.avg(Review.rating)` for accuracy. The `User.average_rating` field can be used as a fast fallback or cross-check.

2. **Exclude REASSIGNED status from acceptance rate calculation.** `REASSIGNED` is an admin-forced action (booster didn't choose to decline). Including it would penalize boosters unfairly. Formula: `count(ACCEPTED+ACTIVE+COMPLETED) / count(INVITED+ACCEPTED+ACTIVE+COMPLETED+DECLINED)`.

3. **Handle NULL `accepted_at` for response time.** Boosters who were INVITED but never responded (timed out) have `accepted_at = NULL`. The `func.avg()` with `.filter(OrderBooster.accepted_at.isnot(None))` handles this automatically.

4. **Return `null` not `0` for empty metrics (AC3).** The acceptance criteria explicitly say "no misleading zero values". If a booster has no completions, return `average_rating: null`, `avg_response_time_minutes: null`, `acceptance_rate: null`. The frontend checks for null and shows the empty state.

5. **`func.extract('epoch', ...)` for interval arithmetic in PostgreSQL.** SQLAlchemy's `accepted_at - invited_at` produces a PostgreSQL `interval`. Use `func.extract('epoch', interval) / 60.0` to get minutes as a float.

6. **Review.booster_id can be NULL for legacy reviews.** The `booster_id` column on `Review` is nullable. Always filter with `Review.booster_id == user.id` — this naturally excludes NULL booster_id reviews.

7. **The `outerjoin` for Review in recent completions query.** Not all completed orders have reviews. Use LEFT OUTER JOIN so completed orders without reviews still appear in the list (with `rating: None`).

8. **`with_for_update()` is NOT needed** — this is a read-only endpoint.

9. **Do NOT break existing sidebar structure.** Add a new "STATS" section below "EARNINGS" rather than cramming the link into an existing section. This maintains clean visual hierarchy and leaves room for Story 3.8 (detailed dashboards) to add more items later.

10. **Star display in frontend.** Use unicode stars or a simple component — do NOT import a heavy star-rating library. Match existing patterns (the Review display on booster profiles already shows stars).

### Previous Story Intelligence (3.6)

From story 3.6 implementation:
- `GET /orders/my-earnings` endpoint follows the pattern we need — same auth, same query patterns
- Code review found issues with: missing error states (M1), fragile else-catch (M2), Python-level aggregation (M3), test isolation (M4)
- **Apply lessons learned**: Use SQL-level aggregation from the start, include error state in frontend, use explicit status checks (not else), create isolated test booster
- EarningsPage uses `refetchInterval: 10000` (10s) — performance metrics are less volatile, use 30s
- Frontend skeleton pattern: `animate-pulse` divs matching card dimensions
- Response schemas: `model_config = ConfigDict(from_attributes=True)` for ORM compatibility

### Git Intelligence

Recent commit pattern: `feat: implement story X.Y — short description`
- Stories 3.1-3.6 all committed
- All booster endpoints follow RESTful patterns under `/orders/` prefix
- Schemas in `schemas/order.py`, models in `models/order.py`
- Test files named `test_<feature>.py` in `backend/tests/`
- Frontend tests named `<feature>.spec.ts` in `frontend/tests/`
- Latest migration: `019_one_click_reorder.py` — no new migration needed for this story

### References

- [Source: _bmad-output/planning-artifacts/epics.md — Epic 3, Story 3.7, lines 1217-1237]
- [Source: _bmad-output/planning-artifacts/architecture.md — Performance NFRs, aggregation patterns]
- [Source: _bmad-output/project-context.md — Testing rules, frontend patterns, backend patterns]
- [Source: backend/app/models/order.py — OrderBooster model, OrderBoosterStatus enum, timestamps]
- [Source: backend/app/models/customer.py — Review model with rating fields]
- [Source: backend/app/models/user.py:81-82 — total_completed, average_rating denormalized fields]
- [Source: backend/app/routers/orders.py — GET /orders/my-earnings aggregation pattern]
- [Source: backend/app/services/auth.py:77 — get_booster_or_admin dependency]
- [Source: frontend/src/pages/booster/EarningsPage.tsx — Page layout pattern, TanStack Query usage]
- [Source: frontend/src/components/booster/BoosterStatsBar.tsx — Card styling, Framer Motion animations]
- [Source: frontend/src/components/booster/BoosterSidebar.tsx — Navigation structure, NAV_SECTIONS pattern]
- [Source: frontend/src/pages/booster/shared/boosterHelpers.ts — formatDate(), getStatusColor() helpers]
- [Source: _bmad-output/implementation-artifacts/3-6-view-earnings-dashboard.md — Previous story learnings]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6 (claude-opus-4-6)

### Debug Log References

None — no debugging sessions required.

### Completion Notes List

- All 6 tasks implemented and verified with passing tests
- Backend: 8/8 tests pass (test_performance.py) — aggregation, precision, authorization, isolation
- Frontend: 4/4 Playwright tests pass (performance.spec.ts) — cards, stars, empty state, completions list
- Regression: existing earnings tests (9/9) pass, no regressions introduced
- Applied lessons from Story 3.6 code review: SQL-level aggregation, error state in frontend, isolated test boosters
- 2 pre-existing test failures in test_orders.py unrelated to this story

### File List

**New files:**
- `frontend/src/pages/booster/PerformancePage.tsx` — Performance metrics page component
- `backend/tests/test_performance.py` — 8 backend integration tests
- `frontend/tests/performance.spec.ts` — 4 Playwright frontend tests

**Modified files:**
- `backend/app/schemas/order.py` — Added `RecentCompletionEntry`, `BoosterPerformanceResponse` schemas
- `backend/app/routers/orders.py` — Added `GET /orders/my-performance` endpoint, `Review` import, `and_` import
- `frontend/src/services/api/orders.ts` — Added `RecentCompletion`, `BoosterPerformance` interfaces, `getMyPerformance()` method
- `frontend/src/services/api.ts` — Updated barrel exports with new types
- `frontend/src/App.tsx` — Added lazy import and route for PerformancePage
- `frontend/src/components/booster/BoosterSidebar.tsx` — Added "STATS" nav section with Performance link

### Change Log

| Change | File | Reason |
|---|---|---|
| New endpoint `GET /orders/my-performance` | `backend/app/routers/orders.py` | AC1: Metrics aggregation endpoint |
| New schemas `BoosterPerformanceResponse`, `RecentCompletionEntry` | `backend/app/schemas/order.py` | AC1: Response model |
| New page component | `frontend/src/pages/booster/PerformancePage.tsx` | AC1, AC2, AC3: Full metrics UI |
| New API types and method | `frontend/src/services/api/orders.ts` | AC1: Frontend API layer |
| Route `/booster/performance` | `frontend/src/App.tsx` | AC1: Navigation |
| "STATS" sidebar section | `frontend/src/components/booster/BoosterSidebar.tsx` | AC1: Navigation |
| Backend tests (9) | `backend/tests/test_performance.py` | AC1, AC2, AC3: Verification |
| Frontend tests (4) | `frontend/tests/performance.spec.ts` | AC1, AC2, AC3: Verification |

## Senior Developer Review (AI)

**Reviewer:** MaleSyrup on 2026-03-03
**Outcome:** Approved with fixes applied

### Findings (6 total — 0 High, 3 Medium, 3 Low)

**MEDIUM (fixed):**
- M1: Rating query lacked explicit completed-order filter (AC2 defense-in-depth) — added `Order.status == COMPLETED` join
- M2: Empty state used `<a href>` instead of react-router `<Link>` — replaced with `<Link to>`
- M3: Inline prop types on `StarRating` and `MetricCard` — extracted named `interface` declarations

**LOW (fixed):**
- L1: No Framer Motion page entry animations — added `motion.div` stagger animation matching `BoosterStatsBar` pattern
- L2: Missing unauthenticated (401) test case — added `test_unauthenticated_gets_401`
- L3: No deduplication on recent completions query — added `seen_order_ids` set guard against theoretical duplicate Review rows

### Files Changed During Review
- `backend/app/routers/orders.py` — M1 (rating query join), L3 (dedup guard)
- `frontend/src/pages/booster/PerformancePage.tsx` — M2 (Link), M3 (interfaces), L1 (Framer Motion)
- `backend/tests/test_performance.py` — L2 (401 test)
