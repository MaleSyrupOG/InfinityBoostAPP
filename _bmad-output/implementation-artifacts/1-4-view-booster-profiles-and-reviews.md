# Story 1.4: View Booster Profiles and Reviews

Status: done

## Story

As a customer,
I want to view booster profiles with ratings, completion counts, and specialties, and read verified reviews from completed orders,
So that I can choose a trusted booster for my service.

## Acceptance Criteria

1. **Given** a customer navigates to a booster profile, **When** the profile loads, **Then** it displays the booster's username, avatar, star rating, total completion count, specialties, and response time, **And** all ratings are derived from verified completed orders only.

2. **Given** a customer views a booster profile, **When** they scroll to the reviews section, **Then** verified reviews are displayed with star rating, review text, service type, and date, **And** reviews are paginated or lazy-loaded to maintain performance.

3. **Given** a booster has no completed orders, **When** a customer views their profile, **Then** the profile shows "New Booster" status with zero completions, **And** the reviews section shows an appropriate empty state.

## Tasks / Subtasks

- [x] Task 1: Add backend endpoint for booster-specific reviews (AC: #2)
  - [x] 1.1: Add `GET /customer/boosters/{booster_id}/reviews` — paginated reviews for a specific booster, public access, `is_public=True` filter
  - [x] 1.2: Accept `page` (default 1) and `page_size` (default 10, max 50) query params
  - [x] 1.3: Return total count in response for frontend pagination (use response header or wrapper object)
  - [x] 1.4: Include `customer_name`, `service_name`, `rating`, `comment`, `created_at`, detailed ratings
  - [x] 1.5: Order reviews by `created_at DESC`
  - [x] 1.6: Redis cache with key `booster:reviews:{booster_id}:{page}:{page_size}`, TTL 300s

- [x] Task 2: Add frontend booster profile page (AC: #1, #2, #3)
  - [x] 2.1: Create `frontend/src/pages/BoosterProfile.tsx` with route `/boosters/:id`
  - [x] 2.2: Add route to `App.tsx`: `<Route path="/boosters/:id" element={<BoosterProfile />} />`
  - [x] 2.3: Use `useParams<{ id: string }>()` to get booster ID
  - [x] 2.4: Fetch booster profile with `useQuery({ queryKey: ['booster', id], queryFn: () => customerApi.getBooster(id) })`
  - [x] 2.5: Fetch reviews with `useQuery({ queryKey: ['booster-reviews', id, page], queryFn: ... })` (paginated)
  - [x] 2.6: Add `<SEO>` component with booster-specific meta tags

- [x] Task 3: Booster profile header section (AC: #1, #3)
  - [x] 3.1: Display avatar (Discord CDN or fallback emoji), username, availability badge (green/gray dot)
  - [x] 3.2: Star rating with numeric value (e.g., "4.8 ★") — or "New Booster" badge if `total_completed === 0`
  - [x] 3.3: Total completions count, specialties as tag chips
  - [x] 3.4: Response time display — use existing data or show "N/A" if not tracked
  - [x] 3.5: Bio section if `booster_bio` is not null
  - [x] 3.6: Two-column layout on desktop (profile card left, stats right), stacked on mobile

- [x] Task 4: Reviews section with pagination (AC: #2, #3)
  - [x] 4.1: Display review cards with: star rating (visual stars), customer name, service type, date, comment
  - [x] 4.2: Show detailed ratings (communication, speed, skill) if present
  - [x] 4.3: "Would recommend" indicator if present
  - [x] 4.4: Pagination controls at bottom — previous/next with page numbers
  - [x] 4.5: URL-driven pagination: `?page=1` via `useSearchParams`
  - [x] 4.6: Empty state: "No reviews yet — this booster is just getting started!" when `total_completed === 0`
  - [x] 4.7: Empty reviews but has completions: "No reviews yet for this booster."

- [x] Task 5: Add booster profile link from existing components (AC: #1)
  - [x] 5.1: Update `BoosterProfiles.tsx` cards to link to `/boosters/{id}` (if not already linked)
  - [x] 5.2: Add booster name link on `Reviews.tsx` review cards to link to booster profile

- [x] Task 6: Add `getBoosterReviews` to frontend API module (AC: #2)
  - [x] 6.1: Add `getBoosterReviews: (boosterId: string, page?: number, pageSize?: number) => api.get(...)` to `customerApi`
  - [x] 6.2: Add `BoosterReviewsResponse` interface with `reviews: Review[]`, `total: number`, `page: number`, `page_size: number`
  - [x] 6.3: Export new types from barrel `api.ts`

- [x] Task 7: Backend tests (AC: #1, #2, #3)
  - [x] 7.1: Test `GET /customer/boosters/{id}/reviews` returns paginated reviews
  - [x] 7.2: Test pagination: `?page=2&page_size=5` returns correct slice
  - [x] 7.3: Test only `is_public=True` reviews are returned
  - [x] 7.4: Test non-existent booster returns 404
  - [x] 7.5: Test booster with no reviews returns empty list with total=0
  - [x] 7.6: Test reviews ordered by `created_at DESC`

- [x] Task 8: Frontend E2E tests (AC: #1, #2, #3)
  - [x] 8.1: Test booster profile page loads with mocked data
  - [x] 8.2: Test "New Booster" state displays correctly
  - [x] 8.3: Test reviews section renders with star ratings
  - [x] 8.4: Test pagination controls work and update URL
  - [x] 8.5: Test empty reviews state message
  - [x] 8.6: Test mobile layout (375px viewport)

## Dev Notes

### Existing Implementation (CRITICAL — Build On, Do Not Reinvent)

**Backend booster profile endpoints ALREADY EXIST at `backend/app/routers/customer.py`:**
```python
@router.get("/boosters", response_model=list[BoosterProfileResponse])
async def get_boosters(
    available_only: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db)
):
    """Get list of booster profiles (paginated, no auth required)."""

@router.get("/boosters/{booster_id}", response_model=BoosterProfileResponse)
async def get_booster_profile(
    booster_id: UUID,
    db: AsyncSession = Depends(get_db)
):
    """Get a specific booster's profile (no auth required)."""
```

**Backend review endpoints ALREADY EXIST:**
```python
@router.get("/reviews", response_model=list[ReviewResponse])
async def get_public_reviews(
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db)
):
    """Get public reviews (no auth required)."""
```

**What's MISSING on backend:** `GET /customer/boosters/{booster_id}/reviews` — reviews filtered by booster, paginated with total count. The existing `/reviews` endpoint returns all public reviews without booster filtering.

**Frontend API module ALREADY EXISTS at `frontend/src/services/api/customer.ts`:**
```typescript
export interface BoosterProfile {
  id: string
  discord_username: string
  discord_avatar: string | null
  booster_bio: string | null
  booster_specialties: string[]
  total_completed: number
  average_rating: number | null
  is_available: boolean
}

export interface Review {
  id: string
  order_id: string
  rating: number
  comment: string | null
  is_public: boolean
  customer_name: string
  booster_name: string | null
  service_name: string
  created_at: string
  communication_rating: number | null
  speed_rating: number | null
  skill_rating: number | null
  would_recommend: boolean | null
}

export const customerApi = {
  getBoosters: (availableOnly?: boolean) =>
    api.get('/customer/boosters', { params: { available_only: availableOnly } }),
  getBooster: (id: string) => api.get(`/customer/boosters/${id}`),
  getPublicReviews: (limit?: number) => api.get('/customer/reviews', { params: { limit } }),
}
```

**Frontend components ALREADY EXIST:**
- `frontend/src/components/BoosterProfiles.tsx` (104 lines) — Grid of booster cards with avatar, rating, bio, specialties, completed count. **Reuse patterns, do NOT duplicate.**
- `frontend/src/components/Reviews.tsx` (77 lines) — Review cards with star rating, customer name, comment. **Reuse StarRating pattern.**

**What's MISSING on frontend:** A dedicated `/boosters/:id` page that shows the full booster profile with their reviews. Currently no route for this.

### Data Model Reference

**User model booster fields** (`backend/app/models/user.py`):
```python
booster_bio: Mapped[str | None] = mapped_column(Text, nullable=True)
booster_specialties: Mapped[str | None] = mapped_column(String(255), nullable=True)  # Comma-separated
total_completed: Mapped[int] = mapped_column(Integer, default=0)
average_rating: Mapped[float | None] = mapped_column(nullable=True)
is_available: Mapped[bool] = mapped_column(default=False)
discord_avatar: Mapped[str | None] = mapped_column(String(255), nullable=True)
```

**Review model** (`backend/app/models/customer.py`):
```python
class Review(Base):
    __tablename__ = "reviews"
    id, order_id, customer_id, booster_id, rating (1-5),
    communication_rating, speed_rating, skill_rating (all 1-5, nullable),
    comment, is_public, would_recommend, created_at
    # Relationships: order, customer, booster
```

**BoosterProfileResponse schema** (`backend/app/routers/customer.py`):
```python
class BoosterProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    discord_username: str
    discord_avatar: str | None
    booster_bio: str | None
    booster_specialties: list[str]
    total_completed: int
    average_rating: float | None
    is_available: bool
```

**ReviewResponse schema** (`backend/app/routers/customer.py`):
```python
class ReviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    order_id: UUID
    rating: int
    comment: str | None
    is_public: bool
    customer_name: str
    booster_name: str | None
    service_name: str
    created_at: datetime
    communication_rating: int | None = None
    speed_rating: int | None = None
    skill_rating: int | None = None
    would_recommend: bool | None = None
```

### AC #1 Note: "Response Time"

The AC mentions displaying "response time" but there is no `response_time` field on the User model or BoosterProfileResponse. Options:
1. **Skip it** — show "N/A" with a tooltip "Response time tracking coming soon"
2. **Calculate it** — average time between order assignment and first status update (complex, requires order timestamps)

Recommendation: Option 1 for this story. Add a placeholder that shows "N/A" and note it for a future story. Do NOT add a new column or complex calculation — that's scope creep.

### Architecture Compliance

**Tech Stack — Use EXACTLY:**
- React 19.2.4, react-router 7.13.0 (`import from 'react-router'`)
- TypeScript 5.9.3 (strict mode, no `any`)
- TanStack React Query 5.90.20
- Tailwind CSS 3.4.0 — no CSS modules, no `style={}`
- FastAPI 0.128, SQLAlchemy 2.0, Pydantic v2

**Frontend conventions:**
- Imports via barrel `'../services/api'` — never from subdirectories
- TanStack Query for ALL server state
- `useSearchParams` for pagination state (URL = source of truth)
- Component naming: `PascalCase`, `export default` at end
- No `useEffect` + `useState` for data fetching
- `<SEO>` component for meta tags
- 44px minimum touch targets

**Backend conventions:**
- Async routes, `Depends(get_db)` for session injection
- `response_model=...` on the endpoint
- Redis cache try/except for graceful degradation
- `scan_iter()` NOT `KEYS` for cache key enumeration
- Enum values UPPERCASE in API responses

### Library & Framework Requirements

**TanStack Query patterns for this story:**
```typescript
// Booster profile
useQuery({
  queryKey: ['booster', id],
  queryFn: () => customerApi.getBooster(id!),
  enabled: !!id,
})

// Booster reviews (paginated)
useQuery({
  queryKey: ['booster-reviews', id, page],
  queryFn: () => customerApi.getBoosterReviews(id!, page),
  enabled: !!id,
})
```

**react-router v7 patterns:**
```typescript
import { useParams, useSearchParams } from 'react-router'
const { id } = useParams<{ id: string }>()
const [searchParams, setSearchParams] = useSearchParams()
const page = Number(searchParams.get('page') || '1')
```

### File Structure Requirements

**Files to MODIFY (extending existing code):**
- `frontend/src/App.tsx` — Add route for `/boosters/:id`
- `frontend/src/services/api/customer.ts` — Add `getBoosterReviews()` method and `BoosterReviewsResponse` interface
- `frontend/src/services/api.ts` — Export new types from barrel
- `frontend/src/components/BoosterProfiles.tsx` — Add links to booster profile pages
- `frontend/src/components/Reviews.tsx` — Add booster name links
- `backend/app/routers/customer.py` — Add `GET /customer/boosters/{booster_id}/reviews` endpoint

**Files to CREATE:**
- `frontend/src/pages/BoosterProfile.tsx` — Dedicated booster profile page
- `frontend/tests/booster-profile.spec.ts` — Playwright E2E tests
- `backend/tests/test_booster_profile.py` — Backend tests for new reviews endpoint

**Files to NOT TOUCH:**
- `backend/app/models/user.py` — No model changes
- `backend/app/models/customer.py` — No model changes
- `backend/app/schemas/user.py` — No schema changes
- `docker-compose.yml` — No infrastructure changes

### Testing Requirements

**Backend tests (pytest + pytest-asyncio) — `backend/tests/test_booster_profile.py`:**
- Use existing `conftest.py` fixtures (`client`, `db_session`)
- `base_url="http://localhost"` for httpx ASGITransport
- Create test booster user + test reviews in fixtures
- Test paginated reviews endpoint: page/page_size, total count, ordering
- Test empty state: booster with no reviews
- Test 404: non-existent booster_id
- Test only public reviews returned
- NullPool isolation, schema reset per session

**Frontend tests (Playwright 1.58.1) — `frontend/tests/booster-profile.spec.ts`:**
- Use `page.route()` to mock API responses — URL predicate pattern from Story 1.3:
  ```typescript
  await page.route((url) => {
    return url.hostname === 'api.infinityboost.me' || url.pathname.startsWith('/api/');
  }, handler);
  ```
- Mock `GET /customer/boosters/{id}` with full booster profile data
- Mock `GET /customer/boosters/{id}/reviews` with paginated review data
- Test profile header renders (avatar, name, rating, specialties)
- Test "New Booster" state
- Test reviews section with star ratings
- Test pagination controls and URL sync
- Test mobile responsive layout at 375px

### Previous Story Intelligence (Stories 1.1, 1.2, 1.3)

**Patterns established that MUST be followed:**
- URL state via `useSearchParams` — pagination state reflected in URL
- `useParams` for route params (used in ServiceDetail.tsx pattern)
- Two-column layout pattern from ServiceDetail/BundleDetail pages
- `<SEO>` component for meta tags on detail pages
- InfinityLoader for loading states
- Fallback emoji for missing avatars (established in BoosterProfiles.tsx)
- Star rating component already exists in Reviews.tsx and BoosterProfiles.tsx — REUSE, don't recreate
- 44px touch targets on all interactive elements

**Code review findings from 1.1, 1.2, 1.3 to avoid repeating:**
- Never use `alert()` — use disabled buttons with descriptive text
- Never duplicate shared constants — use barrel exports
- Never use inline `style={{}}` — Tailwind only
- Playwright route mocking: use URL predicate, NOT glob patterns (they intercept Vite module imports)
- Validate all URL params at runtime, don't use `as` type assertions
- Guard against `NaN` from `Number()` on URL params

### Git Intelligence

**Recent commits:**
1. `258a95e` feat: implement story 1.3 — filter and search services
2. `d25b4d2` fix: remove hard redirect on 401 that broke public pages for stale tokens
3. `aa32aa1` feat: implement story 1.2 — view service details with code review fixes
4. `f135cce` feat: implement story 1.1 — browse services by category

### Performance Guardrails

| Metric | Target | Approach |
|--------|--------|----------|
| Profile page LCP | <2.5s | Single API call for profile, separate for reviews |
| Reviews API p95 | <500ms | Paginated query with index on (booster_id, is_public, created_at) |
| No full page reload | Yes | TanStack Query refetch on page change |
| Cache efficiency | TTL 300s | Redis cache per booster+page combo |

### Security Checklist

- Booster profile is public — no auth required
- Reviews endpoint is public — only `is_public=True` reviews shown
- Customer names in reviews are already sanitized by ReviewResponse schema
- Discord avatar URLs sanitized by BoosterProfileResponse validator (strips user ID from CDN URL)
- Pagination params: validate as integers on backend (`int` type annotation)
- UUID booster_id: FastAPI validates UUID format automatically

### Project Structure Notes

- New page at `frontend/src/pages/BoosterProfile.tsx` — follows existing pattern of `ServiceDetail.tsx`
- No new components directory needed — reuse existing `StarRating` from BoosterProfiles.tsx or Reviews.tsx
- If StarRating is needed in multiple places, consider extracting to `components/StarRating.tsx` (only if duplicated >2 times)
- Backend endpoint added to existing `customer.py` router — no new router file

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Story 1.4] — AC, user story
- [Source: _bmad-output/planning-artifacts/architecture.md] — Tech stack, API patterns, performance NFRs
- [Source: _bmad-output/project-context.md] — Implementation rules, anti-patterns
- [Source: _bmad-output/implementation-artifacts/1-3-filter-and-search-services.md] — Previous story patterns, Playwright mock patterns
- [Source: backend/app/routers/customer.py] — Existing booster + review endpoints
- [Source: frontend/src/components/BoosterProfiles.tsx] — Existing booster card component
- [Source: frontend/src/components/Reviews.tsx] — Existing review card component
- [Source: frontend/src/services/api/customer.ts] — Existing API module with types

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
- Playwright strict mode violations fixed: `getByText('4.8')` resolved to 2 elements (profile card + stats grid), `getByText('Communication:')` resolved to 2 elements (two review cards), `getByText('Mythic+')` resolved to 2 elements (specialty tag + review service name). Fixed with `.first()` and `{ exact: true }`.

### Completion Notes List
- Added `GET /customer/boosters/{booster_id}/reviews` endpoint with pagination, public-only filter, Redis cache (300s TTL)
- Added `PaginatedReviewsResponse` Pydantic schema wrapping reviews list with total/page/page_size
- Added `booster_id` field to `ReviewResponse` schema to enable frontend linking from review cards to booster profiles
- Created `BoosterProfile.tsx` page with profile header (avatar, username, rating, specialties, bio, stats grid) and reviews section (star ratings, detailed ratings, pagination controls, empty states)
- Used `useSearchParams` for URL-driven pagination (page state in URL, NaN guard)
- Response time shows "N/A" as per Dev Notes recommendation (no data model support yet)
- Three-column layout: profile card (lg:col-span-1), stats grid (lg:col-span-2), stacked on mobile
- Added `Link` wrapper to BoosterProfiles.tsx cards for navigation to `/boosters/:id`
- Added booster name link in Reviews.tsx review cards (links to `/boosters/{booster_id}`)
- 6 backend tests: paginated reviews, pagination params, public-only filter, 404, empty state, ordering
- 6 Playwright E2E tests: profile load, New Booster state, reviews with stars, pagination URL sync, empty reviews, mobile layout
- TypeScript compiles cleanly (no errors)
- All 6 Playwright tests pass; 6 pre-existing test failures unrelated to this story

### Senior Developer Review (AI)

**Reviewer:** MaleSyrup | **Date:** 2026-02-28 | **Outcome:** Changes Requested (6 fixes applied)

**Issues Found:** 2 High, 4 Medium, 3 Low

| ID | Severity | Description | Resolution |
|----|----------|-------------|------------|
| H1 | HIGH | N+1 query in `get_booster_reviews` — up to 150 extra DB queries per request | Fixed: batch-load with IN clauses (3 queries max) |
| H2 | HIGH | Missing composite index on reviews(booster_id, is_public, created_at DESC) | Fixed: migration 009_review_booster_index created |
| M1 | MEDIUM | Redis cache not invalidated on new review creation | Fixed: scan_iter + delete in create_review |
| M2 | MEDIUM | Error logging missing exc_info=True | Fixed: added to both Redis error logs |
| M3 | MEDIUM | StarRating component duplicated 3 times | Fixed: extracted to components/StarRating.tsx |
| M4 | MEDIUM | Falsy check on nullable ratings treats 0 as missing | Fixed: changed to !== null checks |
| L1 | LOW | Import at bottom of test file | Fixed: moved to top |
| L2 | LOW | would_recommend=false renders empty DOM element | Fixed: only render when true |
| L3 | LOW | Component name collision requires type alias | Not fixed (cosmetic) |

### Change Log
- 2026-02-28: Story 1.4 implementation complete — booster profile page with reviews, backend endpoint, tests
- 2026-02-28: Code review fixes — N+1 batch query, composite index migration, cache invalidation, StarRating extraction, null checks

### File List

**New files:**
- `frontend/src/pages/BoosterProfile.tsx` — Booster profile page with header, stats, reviews, pagination
- `frontend/src/components/StarRating.tsx` — Shared star rating component (visual + numeric variants)
- `frontend/tests/booster-profile.spec.ts` — 6 Playwright E2E tests
- `backend/tests/test_booster_profile.py` — 6 backend integration tests
- `backend/alembic/versions/009_review_booster_index.py` — Composite index on reviews for booster queries

**Modified files:**
- `backend/app/routers/customer.py` — Added `PaginatedReviewsResponse` schema, `booster_id` to `ReviewResponse`, `GET /customer/boosters/{booster_id}/reviews` endpoint, batch queries, cache invalidation, exc_info logging
- `frontend/src/App.tsx` — Added lazy import and route for `/boosters/:id`
- `frontend/src/services/api/customer.ts` — Added `BoosterReviewsResponse` interface, `booster_id` to `Review`, `getBoosterReviews` method
- `frontend/src/services/api.ts` — Added `BoosterReviewsResponse` to barrel export
- `frontend/src/components/BoosterProfiles.tsx` — Wrapped booster cards in `Link`, use shared StarRating
- `frontend/src/components/Reviews.tsx` — Added booster name link, use shared StarRating
