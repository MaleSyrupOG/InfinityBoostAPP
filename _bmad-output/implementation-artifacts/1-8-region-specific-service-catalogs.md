# Story 1.8: Region-Specific Service Catalogs

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a customer,
I want to see services and pricing specific to my region (EU, US, KR, TW),
so that I receive relevant offerings and correct gold pricing for my game server.

## Acceptance Criteria

1. **Region Detection & Selection (AC #1):**
   - Given a customer visits the platform
   - When their region is detected or selected
   - Then the catalog displays only services available in their region
   - And pricing reflects region-specific gold amounts

2. **Admin Region Configuration (AC #2):**
   - Given an admin creates or edits a service listing
   - When they configure region availability
   - Then they can set different pricing per region (EU, US, KR, TW)
   - And services with price=0 in a region are treated as unavailable in that region

3. **Region Switching (AC #3):**
   - Given a customer switches their region selector
   - When the region changes
   - Then the catalog updates to show region-appropriate services and pricing
   - And any active filters are maintained across the region switch
   - And the selected region persists across page navigation (via URL param and localStorage)

4. **Region Filtering (AC #4):**
   - Given a service is available in only one region (price > 0 only for that region)
   - When a customer from another region browses services
   - Then the service does not appear in their results

## Tasks / Subtasks

- [x] Task 1: Create shared region context and type definitions (AC: #1, #3)
  - [x] 1.1: Define `Region` type as `'eu' | 'us' | 'kr' | 'tw'` in a shared types file (`src/types/region.ts`) — export `Region`, `REGIONS`, `REGION_LABELS`, and `getRegionPrice()`
  - [x] 1.2: Create `useRegion()` hook that reads region from URL `?region=` param, falls back to `localStorage('preferred_region')`, falls back to `'eu'` — returns `[region, setRegion]` where `setRegion` updates both URL param and localStorage
  - [x] 1.3: Update `Services.tsx` to use `useRegion()` instead of inline `searchParams.get('region')` logic
  - [x] 1.4: Update `ServiceDetail.tsx` to use `useRegion()` instead of local `useState<'eu' | 'us'>`
  - [x] 1.5: Update `BundleDetail.tsx` to use `useRegion()` instead of local `useState<'eu' | 'us'>`

- [x] Task 2: Expand region selector UI from EU/US to all 4 regions (AC: #1, #3)
  - [x] 2.1: Create `RegionSelector` component that renders region buttons from `REGIONS` constant — accepts `value: Region` and `onChange: (r: Region) => void` props, includes per-button `aria-label` for accessibility
  - [x] 2.2: Replace inline EU/US buttons in `Services.tsx` with `<RegionSelector>`
  - [x] 2.3: Replace inline EU/US buttons in `ServiceDetail.tsx` with `<RegionSelector>`
  - [x] 2.4: Replace inline EU/US buttons in `BundleDetail.tsx` with `<RegionSelector>`

- [x] Task 3: Update price display to support all 4 regions (AC: #1, #3)
  - [x] 3.1: `getRegionPrice()` utility colocated in `src/types/region.ts` — maps region to the correct `price_*` field via switch statement
  - [x] 3.2: Update `Services.tsx` — replaced all `region === 'eu' ? service.price_eu : service.price_us` patterns with `getRegionPrice()`
  - [x] 3.3: Update `ServiceDetail.tsx` — replaced `originalPrice` calculation with `getRegionPrice()`
  - [x] 3.4: Update `OrderModal.tsx` — changed `region` prop type from `'eu' | 'us'` to `Region`, updated `basePrice` to use `getRegionPrice()`
  - [x] 3.5: Update `BundleDetail.tsx` — replaced all price calculations with `getRegionPrice()`

- [x] Task 4: Implement region-based service filtering (AC: #4)
  - [x] 4.1: In `Services.tsx` — filter out services where `getRegionPrice(service, selectedRegion) === 0` from displayed list (applied to both category grid and fallback flat grid)
  - [x] 4.2: Backend services router already supports `region` param — verified frontend passes region to API call
  - [x] 4.3: On ServiceDetail page — if `getRegionPrice(service, region) === 0`, shows "not available in this region" message instead of the order form

- [x] Task 5: Update admin display to show all region prices (AC: #2)
  - [x] 5.1: In `ServicesTab.tsx` service cards — show prices for all regions with non-zero values joined with `|`
  - [x] 5.2: In `ServicesTab.tsx` bundle cards — show prices for all regions with non-zero values joined with `|`
  - [x] 5.3: Verified admin create/edit forms already have all 4 region price inputs — no changes needed

- [x] Task 6: Update FlashSaleBanner and flash sale pricing for region awareness (AC: #1)
  - [x] 6.1: FlashSaleBanner does not display per-service prices — no changes needed (banner shows sale name/discount only)
  - [x] 6.2: In `Services.tsx` — `getDiscountedPrice()` already calls `getPrice()` which now uses `getRegionPrice()`, so flash sale discounts are region-aware
  - [x] 6.3: In `ServiceDetail.tsx` — flash sale discount computation uses `getRegionPrice()` for the base price

- [x] Task 7: Write Playwright E2E tests (AC: #1, #3, #4)
  - [x] 7.1: Test region selector renders all 4 regions on Services page
  - [x] 7.2: Test switching region updates displayed prices (EU → US price change verified)
  - [x] 7.3: Test region persists via URL param (navigating with `?region=us` selects US)
  - [x] 7.4: Test services with price=0 in selected region are filtered out (KR region hides Mythic+10)
  - [x] 7.5: Test admin service cards show multi-region prices (standalone test with self-contained auth)

## Dev Notes

### Current State Analysis

The region infrastructure is **largely in place** — this story is primarily a UI expansion to surface existing data:

**Backend (complete — no changes needed):**
- `Service` model has `price_eu`, `price_us`, `price_kr`, `price_tw` columns (BigInteger)
- `Service.get_price(region)` helper method maps region string to correct column
- Services router already validates region param (`eu|us|kr|tw`), defaults to `eu`
- Region-aware cache keys already in place
- Services API passes region for price-range filtering

**Frontend (gaps to fill):**
- TypeScript types currently hardcoded to `'eu' | 'us'` in 5+ files
- Region selectors only show EU/US (2 buttons)
- No shared region hook — each page manages region independently
- No region persistence across navigation (Services.tsx uses URL param, ServiceDetail.tsx uses local state)
- Admin forms already support all 4 regions for create/edit (ServicesTab.tsx lines 993-1009)
- Admin display cards only show EU price

### Key Architectural Decisions

1. **Region persistence strategy**: URL `?region=` param is primary (shareable links), with `localStorage` fallback for cross-page persistence. The `useRegion()` hook encapsulates this.
2. **No backend changes**: All 4 region prices already exist in DB schema and API responses. The backend already handles region filtering.
3. **Unavailability signal**: `price === 0` in a region means the service is unavailable there. No new DB column needed.
4. **Shared components**: Extract `RegionSelector` and `getRegionPrice()` to eliminate duplicated region logic across 4+ pages.

### Project Structure Notes

- New file: `src/types/region.ts` — shared Region type, constants
- New file: `src/hooks/useRegion.ts` — region persistence hook
- New file: `src/components/RegionSelector.tsx` — reusable region toggle
- New file: `src/utils/pricing.ts` — `getRegionPrice()` utility
- Modified: `Services.tsx`, `ServiceDetail.tsx`, `BundleDetail.tsx`, `OrderModal.tsx`
- Modified: `ServicesTab.tsx` (admin price display only)
- Modified: `FlashSaleBanner.tsx` (optional region prop)
- New test file: `tests/region-catalogs.spec.ts`

### Testing Standards

- Playwright E2E tests with mock API handlers (same pattern as `flash-sales.spec.ts`)
- No backend tests needed (no backend changes)
- TypeScript strict mode — all region types must compile cleanly

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Story 1.8: Region-Specific Service Catalogs]
- [Source: _bmad-output/planning-artifacts/prd.md#FR10 — region-specific catalogs]
- [Source: _bmad-output/planning-artifacts/architecture.md — single backend, region as data dimension]
- [Source: backend/app/models/service.py#get_price — existing region→price mapping]
- [Source: backend/app/routers/services.py — region param validation and filtering]
- [Source: frontend/src/pages/Services.tsx — current EU/US-only region logic]
- [Source: frontend/src/pages/admin/tabs/ServicesTab.tsx — admin already has 4-region price inputs]
- [Source: _bmad-output/implementation-artifacts/1-7-admin-create-flash-sales.md — previous story patterns]

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
None — no production debugging required.

### Completion Notes List
- `getRegionPrice()` colocated in `region.ts` rather than separate `utils/pricing.ts` — simpler, avoids circular imports
- Services.tsx had a bug in the fallback flat grid path (line ~1001) that used unfiltered `services` array instead of `regionAvailableServices` — fixed during Task 4.1
- Playwright admin test requires self-contained mock setup (no `beforeEach` dependency) because `addInitScript` + `route` registration must happen before first navigation
- Playwright mock must match `api.infinityboost.me` hostname (production `.env`), not `localhost:8000`
- RegionSelector buttons need individual `aria-label` attributes (`{LABEL} region`) to match existing test accessibility selectors

### Code Review Fixes (Opus 4.6 adversarial review)
- **[H1]** Custom Order form in Services.tsx had inline EU/US-only buttons — replaced with `<RegionSelector>` component
- **[M1]** Custom Order mutation used inline `'eu' | 'us' | 'kr' | 'tw'` type — replaced with `Region` import from `types/region.ts`
- **[M2]** Admin bundle service picker in ServicesTab.tsx showed only EU price — updated to multi-region display matching service cards
- **[M3]** Admin bundle card price display used inconsistent `?.` optional chaining — removed to match service card pattern (the `> 0` guard already handles undefined)

### File List
**New files:**
- `frontend/src/types/region.ts` — Region type, REGIONS, REGION_LABELS, getRegionPrice()
- `frontend/src/hooks/useRegion.ts` — URL param + localStorage region persistence hook
- `frontend/src/components/RegionSelector.tsx` — Reusable 4-region toggle component
- `frontend/tests/region-catalogs.spec.ts` — 5 Playwright E2E tests

**Modified files:**
- `frontend/src/pages/Services.tsx` — useRegion hook, RegionSelector, getRegionPrice, region filtering
- `frontend/src/pages/ServiceDetail.tsx` — useRegion hook, RegionSelector, getRegionPrice, unavailability check
- `frontend/src/pages/BundleDetail.tsx` — useRegion hook, RegionSelector, Region type
- `frontend/src/components/OrderModal.tsx` — Region type import, getRegionPrice for basePrice
- `frontend/src/pages/admin/tabs/ServicesTab.tsx` — Multi-region price display for service and bundle cards
