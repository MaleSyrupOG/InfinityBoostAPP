# Story 3.9: Smart Order Recommendations

Status: done

## Story

As a **booster**,
I want the system to recommend orders based on my specialties, rating, workload, and availability,
so that I see the most relevant orders without manually searching the entire queue.

## Acceptance Criteria

### AC1: Recommendations Section for Established Boosters
**Given** a booster with an established profile (>=3 completed orders with reviews/history)
**When** they view the order queue page
**Then** a "Recommended For You" section appears above the general queue
**And** recommendations are ranked by weighted scoring (specialty 30%, rating 25%, workload 20%, availability 15%, response time 10%)
**And** each recommended order shows a match percentage badge (0-100%)

### AC2: Specialty-Based Matching
**Given** a booster has completed orders in specific service categories (e.g., M+ tank, Raids)
**When** a matching order enters the queue
**Then** the order appears in recommendations with relevance tags explaining the match (e.g., "M+ Specialist", "Top Rated")

### AC3: Workload Awareness
**Given** a booster has >=3 active orders (ACCEPTED or ACTIVE status in OrderBooster)
**When** recommendations are generated
**Then** fewer or no orders are recommended (workload_score approaches 0)
**And** the general queue remains fully accessible regardless of workload

### AC4: Fallback for New Boosters
**Given** a booster has <3 completed orders (no established profile)
**When** they view the queue
**Then** no recommendations section is shown
**And** the full general queue displays normally (no layout change)

## Tasks / Subtasks

- [x] Task 1: Backend recommendation scoring service (AC: 1, 2, 3)
  - [x] 1.1 Create `backend/app/services/recommendation_service.py` with pure scoring functions
  - [x] 1.2 Implement `_specialty_score()` — derive booster category affinity from completed order history
  - [x] 1.3 Implement `_rating_score()` — normalize `User.average_rating` (1-5) to 0.0-1.0
  - [x] 1.4 Implement `_workload_score()` — count active OrderBooster records vs threshold
  - [x] 1.5 Implement `_availability_score()` — map `User.is_available` to 0/1
  - [x] 1.6 Implement `_response_time_score()` — avg response time with linear interpolation
  - [x] 1.7 Implement `compute_recommendation_score()` — weighted composite (0.30/0.25/0.20/0.15/0.10)
  - [x] 1.8 Implement `get_recommended_orders()` — orchestrate scoring for all available orders

- [x] Task 2: Backend API endpoint (AC: 1, 2, 3, 4)
  - [x] 2.1 Add `GET /orders/recommended` endpoint in `orders.py` router
  - [x] 2.2 Create `RecommendedOrderResponse` and `RecommendationReason` Pydantic schemas
  - [x] 2.3 Add `?limit=` query param (default 5, max 20)
  - [x] 2.4 Return empty list for boosters with <3 completed orders (AC4 backend guard)

- [x] Task 3: Frontend API client types (AC: 1)
  - [x] 3.1 Add `RecommendedOrder` interface and `getRecommended()` method in `orders.ts`
  - [x] 3.2 Export new types from `api.ts` barrel

- [x] Task 4: Frontend RecommendedOrders component (AC: 1, 2, 4)
  - [x] 4.1 Create `frontend/src/components/booster/RecommendedOrders.tsx`
  - [x] 4.2 Match score badge with color coding (>=80% gold, >=60% green, <60% blue)
  - [x] 4.3 Reason tags for each recommendation (e.g., "M+ Specialist", "Fast Responder")
  - [x] 4.4 Loading skeleton, empty state (no recommendations available)
  - [x] 4.5 Integrate into QueuePage above existing queue list

- [x] Task 5: Backend tests (AC: 1, 2, 3, 4)
  - [x] 5.1 Create `backend/tests/test_recommendations.py`
  - [x] 5.2 Unit tests for each scoring function (specialty, rating, workload, availability, response_time)
  - [x] 5.3 Integration test: endpoint returns sorted recommendations for established booster
  - [x] 5.4 Integration test: endpoint returns empty list for new booster (<3 completions)
  - [x] 5.5 Integration test: workload-heavy booster gets reduced recommendations
  - [x] 5.6 Auth tests: 401 unauthenticated, 403 customer role

- [x] Task 6: Frontend Playwright tests (AC: 1, 2, 3, 4)
  - [x] 6.1 Create `frontend/tests/recommendations.spec.ts`
  - [x] 6.2 Test: recommendations section renders with match badges for established booster
  - [x] 6.3 Test: reason tags display correctly
  - [x] 6.4 Test: no recommendations section for new booster (empty response)
  - [x] 6.5 Test: loading skeleton during fetch

## Dev Notes

### Scoring Algorithm Design

**Weighted composite score (FR30 from PRD):**

| Factor | Weight | Source | Score Range |
|--------|--------|--------|-------------|
| Specialty match | 0.30 | Derived from completed order history by `Service.category` | 0.0-1.0 |
| Rating | 0.25 | `User.average_rating` normalized (1-5 → 0.0-1.0) | 0.0-1.0 |
| Workload | 0.20 | Active OrderBooster count vs `HIGH_WORKLOAD_THRESHOLD` | 0.0-1.0 |
| Availability | 0.15 | `User.is_available` boolean | 0.0 or 1.0 |
| Response time | 0.10 | Avg minutes from `invited_at` to `accepted_at` | 0.0-1.0 |

**Specialty matching — derive from history, not manual config:**
- Query `OrderBooster` JOIN `Order` JOIN `Service` WHERE booster completed orders
- Group by `Service.category`, count completions per category
- For each available order: `specialty_score = booster_completions_in_category / booster_total_completions`
- If booster has 0 completions in category: score = 0.0
- Also check `User.booster_specialties` (comma-separated) and `User.wow_roles` (JSONB) if set, as secondary signal

**Rating score normalization:**
- `(average_rating - 1.0) / 4.0` → maps 1.0→0.0, 5.0→1.0
- If `average_rating` is NULL: default to 0.5 (neutral)

**Workload score:**
- Count `OrderBooster` WHERE `booster_id = X` AND `status IN ('ACCEPTED', 'ACTIVE')`
- `workload_score = max(0.0, 1.0 - (active_count / HIGH_WORKLOAD_THRESHOLD))`
- `HIGH_WORKLOAD_THRESHOLD = 3` (configurable constant)

**Availability score:**
- `is_available = True` → 1.0, `False` → 0.0

**Response time score:**
- Compute avg response time in minutes from `OrderBooster` records
- `FAST_RESPONSE_MINUTES = 5`, `SLOW_RESPONSE_MINUTES = 60`
- Linear interpolation: `1.0 - clamp((avg_minutes - FAST) / (SLOW - FAST), 0.0, 1.0)`
- No history → default 0.5

**Composite:**
```python
score = (0.30 * specialty) + (0.25 * rating) + (0.20 * workload) + (0.15 * availability) + (0.10 * response_time)
```

**Reason tags — top 2 factors that scored highest:**
- Map each factor to a display label: "M+ Specialist", "Top Rated", "Low Workload", "Available Now", "Fast Responder"
- Include service category name in specialty reason

### Critical Implementation Constraints

**NO migration needed.** All data exists in current schema:
- `users.average_rating`, `users.total_completed`, `users.is_available`, `users.booster_specialties`, `users.wow_roles`
- `order_boosters.status`, `order_boosters.invited_at`, `order_boosters.accepted_at`, `order_boosters.completed_at`
- `orders.service_id` → `services.category`

**Endpoint placement:** Add to `backend/app/routers/orders.py` between the existing `/orders/queue` and `/orders/assigned` endpoints. Use `get_booster_or_admin` dependency (same as other booster endpoints).

**Query pattern for available orders:** Reuse the same WHERE clause from the existing `GET /orders/queue` endpoint (status == CONFIRMED, not fully assigned). Do NOT duplicate the query logic — extract a shared helper or call the existing query and post-process with scores.

**Established profile check:** `User.total_completed >= MIN_COMPLETIONS_FOR_RECOMMENDATIONS` where `MIN_COMPLETIONS_FOR_RECOMMENDATIONS = 3`. Return empty list (not 404) for new boosters.

**Performance budget:** The endpoint must complete in <500ms. The scoring is O(orders * factors) where factors=5 — for 100 queue orders this is trivial. Use SQL-level aggregation for specialty history and response time (do NOT fetch all OrderBooster records into Python).

**Datetime handling:** Use `_utc_now_naive()` for any timestamp comparisons. All `OrderBooster.invited_at`/`accepted_at` are naive UTC.

### Frontend Integration

**QueuePage modification (`frontend/src/pages/booster/QueuePage.tsx`):**
- Add TanStack Query for `['booster-recommended']` above existing queue query
- Conditionally render `<RecommendedOrders />` when data is non-empty
- `staleTime: 60000` (1 min), `refetchInterval: 30000` (30s, same as queue)

**RecommendedOrders component pattern:**
- Dark card with `bg-wow-accent` background
- Each recommendation card: service name, order number, payout gold, match percentage badge, reason tags
- Match badge color: `>=80` → `text-wow-gold`, `>=60` → `text-green-400`, `<60` → `text-blue-400`
- Reason tags as small pills: `bg-gray-700/50 text-xs px-2 py-0.5 rounded-full`
- Click on recommendation scrolls to / highlights that order in the queue below

**Component file structure:**
```
frontend/src/components/booster/RecommendedOrders.tsx  (NEW)
frontend/src/pages/booster/QueuePage.tsx               (MODIFY — add recommendations section)
frontend/src/services/api/orders.ts                    (MODIFY — add types + method)
frontend/src/services/api.ts                           (MODIFY — export new types)
```

**Export pattern:** `function RecommendedOrders(...) { ... } export default RecommendedOrders` (named export at end of file per project convention).

### Project Structure Notes

- Backend service at `backend/app/services/recommendation_service.py` follows existing `assembly_service.py` pattern (pure functions + async DB helpers)
- Router extension in `backend/app/routers/orders.py` follows existing booster endpoint pattern
- Schemas in `backend/app/schemas/order.py` extend existing order schema section
- Frontend component in `frontend/src/components/booster/` follows existing `PercentileCard.tsx`, `DateRangeFilter.tsx` patterns
- Tests follow existing `test_performance_trends.py` (backend) and `performance-trends.spec.ts` (frontend) patterns

### References

- [Source: _bmad-output/planning-artifacts/prd.md — FR30, FR31] Weighted scoring recommendation engine
- [Source: _bmad-output/planning-artifacts/epics.md — Epic 3, Story 3.9] Acceptance criteria and story definition
- [Source: _bmad-output/planning-artifacts/prd.md — Journey 5] Draven's smart matching user journey
- [Source: _bmad-output/project-context.md — Rules 1-78] Project conventions and anti-patterns
- [Source: backend/app/routers/orders.py:250-294] Existing queue endpoint query pattern to reuse
- [Source: backend/app/models/user.py] User model fields: booster_specialties, wow_roles, average_rating, is_available
- [Source: backend/app/models/order.py] OrderBooster model: status, invited_at, accepted_at, completed_at, role
- [Source: frontend/src/pages/booster/QueuePage.tsx] Existing queue UI layout to extend
- [Source: frontend/src/services/api/orders.ts] API client patterns to follow

### Previous Story Intelligence (from 3.8)

**Patterns established that MUST be followed:**
- SQL-level aggregation only — no Python loops over DB records
- Naive UTC datetimes throughout (`_utc_now_naive()`)
- Pydantic schemas with `ConfigDict(from_attributes=True)` where applicable
- Export pattern: named export at end of file, not inline `export default function`
- TanStack Query with explicit `staleTime` and `refetchInterval`
- Framer Motion `containerVariants`/`itemVariants` for stagger animations
- Loading skeletons with `animate-pulse` for all async data sections
- Recharts `ResponsiveContainer` with explicit parent height

**Problems from 3.8 to avoid:**
- `date.today()` → always use `datetime.now(timezone.utc).date()` for UTC correctness
- `PERCENT_RANK()` returns 0.0 for single-row result sets — handle edge cases
- Playwright `getByText()` strict mode: use `.first()` when text may appear in multiple elements
- Mock data in Playwright tests must match backend output format exactly

**Code review fixes from 3.8 to pre-apply:**
- Extract shared components when 3+ components share identical logic
- Tighten test assertions (verify value ranges, not just existence)
- Remove redundant type imports/annotations when TypeScript can infer

### Git Intelligence

**Recent commit pattern (stories 3.1-3.8):**
- Single commit per story with format: `feat: implement story X.Y — <title> with code review fixes`
- All changes in one commit (backend + frontend + tests + story file + sprint-status)
- Files changed in 3.8: 16 files (backend endpoints, schemas, tests, frontend components, API client, Playwright tests)

**Established file modification pattern:**
- `backend/app/routers/orders.py` — add new endpoint(s) to existing router
- `backend/app/schemas/order.py` — add new Pydantic response schemas
- `frontend/src/services/api/orders.ts` — add TypeScript interfaces + API methods
- `frontend/src/services/api.ts` — update barrel exports

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
- Fixed `decimal.Decimal / float` TypeError in `_get_booster_profile()` — PostgreSQL `func.avg()` returns `Decimal`, needed explicit `float()` cast before division

### Completion Notes List
- Implemented weighted composite scoring engine (5 factors: specialty 30%, rating 25%, workload 20%, availability 15%, response time 10%)
- All scoring functions are pure (testable without DB), with SQL-level aggregation for profile data
- Endpoint placed between `/orders/queue` and `/orders/assigned` per spec, uses same `get_booster_or_admin` dependency
- Frontend RecommendedOrders component renders above the general queue with match % badges (gold/green/blue) and reason tags
- Conditional rendering: section hidden when recommendations list is empty (AC4)
- Clicking a recommendation sets selectedOrderId to highlight that order in the queue below
- 30 backend tests (24 unit + 6 integration), 4 Playwright tests — all passing
- No database migration needed — all data sourced from existing schema
- No regressions: 123 Playwright tests pass, 88/92 backend tests pass (4 pre-existing failures in unrelated order tests)

### Change Log
- 2026-03-03: Implemented story 3.9 — smart order recommendations with weighted scoring engine, API endpoint, frontend component, and comprehensive tests
- 2026-03-03: Code review fixes (9 issues: 2H, 4M, 3L) — added recommendations loading skeleton, extracted shared queue query/response helpers, removed dead RecommendationReason schema, added scroll-to on recommendation click, fixed Playwright skeleton test, removed unused imports and redundant joins

### File List
- `backend/app/services/recommendation_service.py` (NEW) — Scoring engine with pure functions and DB helpers; accepts pre-fetched queue orders
- `backend/app/routers/orders.py` (MODIFIED) — Added GET /orders/recommended endpoint, shared _fetch_queue_orders and _build_queue_fields helpers
- `backend/app/schemas/order.py` (MODIFIED) — Added RecommendedOrderResponse schema
- `backend/tests/test_recommendations.py` (NEW) — 24 unit tests + 6 integration tests
- `frontend/src/components/booster/RecommendedOrders.tsx` (NEW) — Recommendation display component
- `frontend/src/pages/booster/QueuePage.tsx` (MODIFIED) — Added TanStack Query for recommendations with loading skeleton, scroll-to-order behavior, renders RecommendedOrders
- `frontend/src/services/api/orders.ts` (MODIFIED) — Added RecommendedOrder interface and getRecommended() method
- `frontend/src/services/api.ts` (MODIFIED) — Added RecommendedOrder to barrel exports
- `frontend/tests/recommendations.spec.ts` (NEW) — 4 Playwright tests for recommendations UI, including real skeleton assertion
- `_bmad-output/implementation-artifacts/sprint-status.yaml` (MODIFIED) — Story status updated
- `_bmad-output/implementation-artifacts/3-9-smart-order-recommendations.md` (MODIFIED) — Story file updated
