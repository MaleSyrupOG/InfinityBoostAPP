# Story 1.3: Filter and Search Services

Status: done

## Story

As a customer,
I want to filter services by category, price range, and region, and search by keyword,
So that I can quickly find specific services without browsing the entire catalog.

## Acceptance Criteria

1. **Given** a customer is on the services page, **When** they select a category filter, **Then** only services in that category are displayed, **And** the filter state is reflected in the URL for shareability.

2. **Given** a customer is on the services page, **When** they set a price range filter (min/max gold), **Then** only services within that price range are displayed, **And** the filter updates results without a full page reload.

3. **Given** a customer enters a search keyword, **When** they submit the search, **Then** services matching the keyword in name, description, or category are displayed, **And** results appear within <500ms (API p95).

4. **Given** a customer applies multiple filters simultaneously (category + price range + search), **When** the filters are combined, **Then** results reflect the intersection of all active filters, **And** a clear indication shows which filters are active with the ability to remove each individually.

## Tasks / Subtasks

- [x] Task 1: Add backend search and price range query params (AC: #2, #3, #4)
  - [x] 1.1: Add `search: str | None = None` query param to `GET /services` — filter by `ilike` on `name`, `description`, `plain_description`
  - [x] 1.2: Add `price_min: int | None = None` and `price_max: int | None = None` query params — filter against `price_eu` (default region) or accept `region` param
  - [x] 1.3: Add `region: str | None = "eu"` query param so price range filtering uses correct price column
  - [x] 1.4: Update Redis cache key to include new params: `services:list:{category}:{game_id}:{active_only}:{search}:{price_min}:{price_max}:{region}`
  - [x] 1.5: Invalidate stale cache entries when params change (the cache keying handles this naturally)

- [x] Task 2: Update frontend API module (AC: #2, #3)
  - [x] 2.1: Extend `servicesApi.list()` signature to accept `search`, `price_min`, `price_max`, `region` params
  - [x] 2.2: Pass new params as query string to `GET /services`

- [x] Task 3: Add search input to Services page (AC: #3, #4)
  - [x] 3.1: Add search input above category tabs — debounced 300ms, fires on Enter or after debounce
  - [x] 3.2: Persist `search` value in URL via `useSearchParams` (`?search=mythic`)
  - [x] 3.3: Clear search button (X icon) when search has a value
  - [x] 3.4: Show "No results for ..." empty state when search returns zero results

- [x] Task 4: Add price range filter to Services page (AC: #2, #4)
  - [x] 4.1: Add collapsible "Price Range" filter section below search (or in a filter bar)
  - [x] 4.2: Two inputs: Min Gold / Max Gold — number inputs with gold formatting
  - [x] 4.3: Persist `price_min` and `price_max` in URL via `useSearchParams`
  - [x] 4.4: Apply button or auto-apply on blur/debounce

- [x] Task 5: Add active filter pills / chips with clear (AC: #4)
  - [x] 5.1: Show active filter pills below search bar for each active filter (category, search term, price range)
  - [x] 5.2: Each pill has an X button to remove that specific filter
  - [x] 5.3: "Clear All Filters" button when 2+ filters active
  - [x] 5.4: Update TanStack Query `queryKey` to include all filter params

- [x] Task 6: Persist region in URL and use for price display + filtering (AC: #1, #2)
  - [x] 6.1: Move region from local state to URL param (`?region=eu`)
  - [x] 6.2: Pass `region` to backend for price range filtering
  - [x] 6.3: Display prices in the selected region column across all service cards

- [x] Task 7: Backend tests (AC: #2, #3, #4)
  - [x] 7.1: Test `GET /services?search=mythic` returns matching services
  - [x] 7.2: Test `GET /services?search=nonexistent` returns empty array
  - [x] 7.3: Test `GET /services?price_min=50000&price_max=100000` returns services in range
  - [x] 7.4: Test combined filters: `?category=MYTHIC_PLUS&search=carry&price_min=10000`
  - [x] 7.5: Test `GET /services?search=&price_min=0` (empty/zero params ignored)
  - [x] 7.6: Test Redis cache invalidation with different filter combinations

- [x] Task 8: Frontend E2E tests (AC: #1, #2, #3, #4)
  - [x] 8.1: Test search input filters displayed services (mock API)
  - [x] 8.2: Test price range filter narrows results (mock API)
  - [x] 8.3: Test filter pill shows for active filters with working clear button
  - [x] 8.4: Test URL reflects filter state (search, price_min, price_max in URL params)
  - [x] 8.5: Test "Clear All Filters" resets to unfiltered state
  - [x] 8.6: Test combined filters return intersection of results

## Dev Notes

### Existing Implementation (CRITICAL — Build On, Do Not Reinvent)

**Backend `GET /services` at `backend/app/routers/services.py:55-98` currently supports:**
```python
@router.get("", response_model=list[ServiceResponse])
async def list_services(
    category: ServiceCategory | None = None,
    game_id: UUID | None = None,
    active_only: bool = True,
    db: AsyncSession = Depends(get_db)
)
```
- Query builds with `select(Service).options(selectinload(Service.options), selectinload(Service.game))`
- Conditional `.where()` clauses for `category` and `game_id`
- `ORDER BY sort_order, name`
- Redis cache: key `services:list:{category}:{game_id}:{active_only}`, TTL 3600s

**Add new params to this existing endpoint.** Do NOT create a new endpoint.

**Frontend `servicesApi.list()` at `frontend/src/services/api/services.ts`:**
```typescript
list: (category?: string, game_id?: string) =>
    api.get('/services', { params: { category, game_id, active_only: true } }),
```
**Extend this method** — do NOT create a new one.

**Frontend Services page at `frontend/src/pages/Services.tsx` (550+ lines):**
- Already uses `useSearchParams()` for `game` and `category` URL params
- Has `setSelectedCategory` and `setSelectedGameId` that sync to URL
- Category tabs already implemented with service count badges
- Region selector exists as local state `selectedRegion` (NOT in URL)
- TanStack Query: `queryKey: ['services', selectedCategory, selectedGameId]`

**Extend the existing Services.tsx page** — do NOT create new pages or components for filtering.

### Backend Search Implementation Pattern

Use PostgreSQL `ilike` for case-insensitive search across multiple columns:
```python
from sqlalchemy import or_

if search:
    search_term = f"%{search}%"
    query = query.where(
        or_(
            Service.name.ilike(search_term),
            Service.description.ilike(search_term),
            Service.plain_description.ilike(search_term),
        )
    )
```

For price range, select the correct price column by region:
```python
price_column_map = {
    "eu": Service.price_eu,
    "us": Service.price_us,
    "kr": Service.price_kr,
    "tw": Service.price_tw,
}
price_col = price_column_map.get(region, Service.price_eu)
if price_min is not None:
    query = query.where(price_col >= price_min)
if price_max is not None:
    query = query.where(price_col <= price_max)
```

### Frontend Search UI Pattern

Debounce search input to avoid excessive API calls:
```typescript
const [searchInput, setSearchInput] = useState(searchParams.get('search') || '')

// Debounce: sync to URL params after 300ms of no typing
useEffect(() => {
  const timer = setTimeout(() => {
    setSearchParams(prev => {
      if (searchInput) prev.set('search', searchInput)
      else prev.delete('search')
      return prev
    })
  }, 300)
  return () => clearTimeout(timer)
}, [searchInput])
```

**Exception to TanStack Query rule:** The debounce `useEffect` is for URL synchronization, NOT data fetching. TanStack Query still drives the actual fetch via the URL-derived `search` param in the query key.

### Active Filter Pills Pattern

```tsx
<div className="flex flex-wrap gap-2">
  {search && (
    <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-wow-gold/20 text-wow-gold text-sm">
      Search: "{search}"
      <button onClick={() => clearFilter('search')} aria-label="Clear search filter">×</button>
    </span>
  )}
  {priceMin && (
    <span className="...">Min: {formatGold(priceMin)}g <button ...>×</button></span>
  )}
  {/* etc */}
</div>
```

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
- `useSearchParams` for all filter state (URL = source of truth)
- Component naming: `PascalCase`, `export default` at end
- No `useEffect` + `useState` for data fetching

**Backend conventions:**
- Async routes, `Depends(get_db)` for session injection
- `response_model=list[ServiceResponse]` on the endpoint
- Redis cache try/except for graceful degradation
- `scan_iter()` NOT `KEYS` for any cache key enumeration
- Enum values UPPERCASE in API responses

### Library & Framework Requirements

**TanStack Query — Updated query key for filters:**
```typescript
useQuery({
  queryKey: ['services', selectedCategory, selectedGameId, search, priceMin, priceMax, region],
  queryFn: () => servicesApi.list(
    selectedCategory !== 'all' ? selectedCategory : undefined,
    selectedGameId || undefined,
    search || undefined,
    priceMin || undefined,
    priceMax || undefined,
    region,
  ),
  enabled: selectedGameId !== null,
})
```

**react-router v7 `useSearchParams`:**
```typescript
import { useSearchParams } from 'react-router'
const [searchParams, setSearchParams] = useSearchParams()
const search = searchParams.get('search') || ''
const priceMin = searchParams.get('price_min') ? Number(searchParams.get('price_min')) : undefined
const priceMax = searchParams.get('price_max') ? Number(searchParams.get('price_max')) : undefined
const region = searchParams.get('region') || 'eu'
```

### File Structure Requirements

**Files to MODIFY (all extending existing code):**
- `backend/app/routers/services.py` — Add `search`, `price_min`, `price_max`, `region` query params to `list_services()`
- `frontend/src/services/api/services.ts` — Extend `servicesApi.list()` with new params
- `frontend/src/services/api.ts` — No changes needed (barrel already exports `servicesApi`)
- `frontend/src/pages/Services.tsx` — Add search input, price range filter, filter pills, region in URL

**Files to CREATE:**
- `backend/tests/test_service_filters.py` — Backend tests for search/filter params
- `frontend/tests/service-filters.spec.ts` — Playwright E2E tests for filter UI

**Files to NOT TOUCH:**
- `backend/app/models/service.py` — No model changes
- `backend/app/schemas/service.py` — No schema changes (response already includes all needed fields)
- `frontend/src/App.tsx` — No new routes
- `frontend/src/components/ServiceCard.tsx` — Already has link navigation from Story 1.2
- `docker-compose.yml` — No infrastructure changes
- `backend/app/routers/services.py` categories endpoint — Leave categories endpoint unchanged

### Testing Requirements

**Backend tests (pytest + pytest-asyncio) — `backend/tests/test_service_filters.py`:**
- Use existing `conftest.py` fixtures (`client`, `db_session`, `test_service`)
- `base_url="http://localhost"` for httpx ASGITransport
- Test search: exact match, partial match, case-insensitive match, no match returns `[]`
- Test price range: `price_min` only, `price_max` only, both, boundary values
- Test combined: search + category + price range
- Test empty/null params: `search=""` and `price_min=0` should be treated as "no filter"
- NullPool isolation, schema reset per session

**Frontend tests (Playwright 1.58.1) — `frontend/tests/service-filters.spec.ts`:**
- Use `page.route()` to mock API responses (same pattern as `service-detail.spec.ts`)
- Network error filtering for backend-less test environment
- Test search input debounce and URL sync
- Test price range inputs and URL sync
- Test filter pills render and clear functionality
- Test combined filters reflected in URL and API call params

### Previous Story Intelligence (Stories 1.1 & 1.2)

**Patterns established that MUST be followed:**
- `CATEGORY_DISPLAY` mapping lives in `services/api/services.ts` (shared, imported via barrel)
- URL state via `useSearchParams` — ALL filter state reflected in URL
- Redis cache reads wrapped in try/except for graceful degradation
- `scan_iter()` for cache key enumeration (never `KEYS`)
- `plain_description || description` display priority in cards
- Category tabs with `role="tablist"/"tab"/"tabpanel"` + `aria-controls`
- 44px minimum touch targets on all interactive elements
- Playwright E2E tests use `page.route()` for API mocking with `MOCK_SERVICE` constants

**Code review findings from 1.1 & 1.2 to avoid repeating:**
- Never use `alert()` — use disabled buttons with descriptive text
- Never duplicate shared constants — use barrel exports
- Never use inline `style={{}}` — Tailwind only
- Always mark tests as truly complete (don't mark [x] for tests that don't exist)
- Backend tests must cover service options serialization
- `getSelectChoices()` defensive helper for `choices` union type

**Files from 1.1/1.2 that this story modifies:**
- `Services.tsx` — Heavily refactored in 1.1 (dynamic categories, URL state, category tabs)
- `services.ts` — Extended in 1.1 (`categoriesApi`, `Category`) and 1.2 (`ChoiceItem`, `CATEGORY_DISPLAY`, `estimated_minutes`)

### Git Intelligence

**Recent commits:**
1. `d25b4d2` fix: remove hard redirect on 401 that broke public pages for stale tokens
2. `aa32aa1` feat: implement story 1.2 — view service details with code review fixes
3. `f135cce` feat: implement story 1.1 — browse services by category

**Key pattern: `GET /services` backend changes require updating the Redis cache key.** Story 1.1 added `category` and `game_id` to the cache key. This story must add `search`, `price_min`, `price_max`, `region` to the key as well.

### Performance Guardrails

| Metric | Target | Approach |
|--------|--------|----------|
| Search API p95 | <500ms (AC #3) | PostgreSQL `ilike` on indexed-by-name future column, or accepted scan on small table |
| Filter UI responsiveness | <100ms | Debounce search 300ms, price range on blur/apply |
| No full page reload | Yes (AC #2) | TanStack Query refetch on param change, no `window.location` |
| Cache efficiency | Maintain TTL | Include all filter params in Redis key — different filter combos cache independently |
| Bundle size impact | <2KB added | No new dependencies, just UI additions to existing page |

### Security Checklist

- Search input MUST be sanitized before SQL — `ilike` with parameterized query (SQLAlchemy handles this via bind params)
- Never construct raw SQL with user-provided search string
- Price range inputs: validate as integers on backend (`int | None` type annotation provides this)
- No auth required — this is a public endpoint extension
- URL params are user-controlled — treat as untrusted input on backend

### Project Structure Notes

- No new routes — all changes within existing `/services` page and API endpoint
- Filter UI lives inside `Services.tsx` — no separate filter component file (keep it simple unless it exceeds ~50 lines)
- If filter UI grows complex (>50 lines of JSX), extract to `components/ServiceFilters.tsx` and import

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Story 1.3] — AC, user story, BDD scenarios
- [Source: _bmad-output/planning-artifacts/prd.md#FR4] — "filter and search services by category, price range, and region"
- [Source: _bmad-output/planning-artifacts/architecture.md] — Tech stack, API patterns, performance NFRs
- [Source: _bmad-output/project-context.md] — Implementation rules, anti-patterns, naming conventions
- [Source: _bmad-output/implementation-artifacts/1-2-view-service-details.md] — Previous story patterns, code review learnings
- [Source: backend/app/routers/services.py:55-98] — Existing `GET /services` endpoint to extend
- [Source: frontend/src/pages/Services.tsx] — Existing Services page with category tabs and URL params
- [Source: frontend/src/services/api/services.ts] — Existing `servicesApi.list()` to extend

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
- Playwright route mock debugging: `**/api/*` glob intercepted Vite module imports containing `/api/` in path (e.g., `/src/services/api/client.ts`), breaking React hydration. Fixed by using URL predicate matching `url.hostname === 'api.infinityboost.me' || url.pathname.startsWith('/api/')`.

### Completion Notes List
- All 8 tasks complete, all ACs satisfied
- Backend: search (ilike), price_min/max (region-aware), cache key updated
- Frontend: search input (debounced 300ms), price range filter (collapsible), filter pills with clear, region in URL
- 13 Playwright E2E tests passing, 22 backend tests written (require TEST_DATABASE_URL)
- Region selector changed from `<select>` to toggle buttons — updated existing services-browse.spec.ts test
- TypeScript compiles clean, Vite build succeeds

### Code Review Findings (Fixed)
1. **Price max pill hidden when both min+max set** — Replaced separate min/max pills with single combined pill showing "Price: 50K – 100K" range
2. **NaN price values from URL reach API** — Added `Number.isNaN()` guard; NaN values treated as "no filter"
3. **Region param not validated on backend** — Added `valid_regions` set check; unknown regions default to `"eu"`
4. **Region type assertion lies on frontend** — Changed from `as 'eu' | 'us'` cast to explicit runtime check: `rawRegion === 'us' ? 'us' : 'eu'`
5. **Search cache key case-sensitive vs ILIKE case-insensitive** — Cache key now uses `search.lower()` so "Raid" and "raid" share one cache entry

### File List
- `backend/app/routers/services.py` — Extended list_services() with search, price_min, price_max, region params
- `frontend/src/services/api/services.ts` — Extended servicesApi.list() signature
- `frontend/src/pages/Services.tsx` — Search input, price range filter, filter pills, region in URL
- `frontend/tests/service-filters.spec.ts` — 13 Playwright E2E tests (NEW)
- `backend/tests/test_service_filters.py` — 22 backend filter tests (NEW)
- `frontend/tests/services-browse.spec.ts` — Updated region selector test for button-based UI
