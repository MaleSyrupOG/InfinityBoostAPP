# Story 6.5: View Tier Progress and Benefits

Status: done
Created: 2026-03-09
Epic: 6 — Advertiser Commission & Tier System
Priority: High (FR50, Wave 1 — core advertiser-facing tier visibility)

## Story

As an advertiser,
I want to view my current tier, progress toward the next tier, and tier benefits,
so that I understand my status and am motivated to increase my performance.

## Acceptance Criteria

1. **Given** an advertiser navigates to their dashboard
   **When** the TierCard loads
   **Then** it displays: current tier name with colored badge, current commission rate (_display field), and two progress bars (orders in 30 days, completion rate)
   **And** the TierCard uses `role="region"` with `aria-label="Your tier status"`

2. **Given** an advertiser has 12 of 25 orders required for the next tier
   **When** the progress bar renders
   **Then** it shows "12 of 25 orders" with positive framing (not "13 remaining")
   **And** the progress bar uses `role="meter"` with `aria-valuenow`, `aria-valuemin`, `aria-valuemax`

3. **Given** an advertiser's metrics have dipped below their current tier threshold
   **When** a grace period is active
   **Then** an amber warning is displayed with supportive messaging: "X more orders in Y days to maintain Gold"
   **And** the warning uses `role="alert"` for screen reader announcement
   **And** no animation is used on the warning (static display)

4. **Given** an advertiser clicks "View tier history"
   **When** the TierHistory page loads
   **Then** a chronological list of tier changes is displayed with: date, old tier, new tier, reason, and trigger type
   **And** promotions have green left border, demotions amber, overrides purple

5. **Given** the backend `GET /advertiser/tier` endpoint is called
   **When** the response is returned
   **Then** it includes: `current_tier`, `current_tier_display`, `current_rate_bp`, `current_rate_display`, `current_color`, `orders_30d`, `completion_rate`, `next_tier` (or null if max), `next_tier_display`, `next_tier_orders_required`, `next_tier_completion_required`, `orders_progress_pct`, `completion_progress_pct`, `grace_period_active`, `grace_period_message`

6. **Given** the backend `GET /advertiser/tier/history` endpoint is called
   **When** the response is returned
   **Then** it includes paginated `TierHistoryResponse` items with: `old_tier`, `new_tier`, `trigger`, `reason`, `created_at`

## Tasks / Subtasks

- [x] Task 1: Create `GET /advertiser/tier` endpoint (AC: 1, 2, 3, 5)
  - [x]1.1 Add Pydantic response schemas to `backend/app/routers/advertiser.py`:
    - `TierProgressResponse`: `current_tier (AdvertiserTier)`, `current_tier_display (str)`, `current_rate_bp (int)`, `current_rate_display (str)`, `current_color (str)`, `orders_30d (int)`, `completion_rate (float)`, `completion_rate_display (str)`, `next_tier (AdvertiserTier | None)`, `next_tier_display (str | None)`, `next_tier_orders_required (int | None)`, `next_tier_completion_required (float | None)`, `orders_progress_pct (float)`, `completion_progress_pct (float)`, `grace_period_active (bool)`, `grace_period_message (str | None)`, `tier_benefits (list[TierBenefitInfo])`
    - `TierBenefitInfo`: `tier (AdvertiserTier)`, `display_name (str)`, `commission_rate_display (str)`, `color (str)`, `is_current (bool)`, `is_next (bool)`
  - [x]1.2 Add `async get_advertiser_metrics(db, user_id) -> dict` to `tier_service.py`:
    - Queries 30-day order count (completed) and total order count (all statuses)
    - Returns `{completed_orders_30d: int, total_orders_30d: int, completion_rate: float}`
    - Reuses the same query logic from `evaluate_advertiser()` but returns raw metrics instead of tier
  - [x]1.3 Add `GET /advertiser/tier` handler in `advertiser.py`:
    - Auth: `get_current_user` (must have advertiser role or orders as advertiser)
    - Load user's current `advertiser_tier`
    - Call `tier_service.get_active_configs(db)` for all tier configs
    - Call `tier_service.get_advertiser_metrics(db, user.id)` for 30-day metrics
    - Find current tier config and next tier config (next = `sort_order + 1`)
    - Calculate `orders_progress_pct`: `min(100, orders_30d / next_tier.min_orders_30d * 100)` (0 if at max tier)
    - Calculate `completion_progress_pct`: `min(100, completion_rate / next_tier.min_completion_rate * 100)` (0 if at max tier)
    - Grace period detection: if `orders_30d < current_config.min_orders_30d` OR `completion_rate < current_config.min_completion_rate` AND current tier != BRONZE
    - Grace message: "Complete X more orders in the next Y days to maintain {tier}" (Y = days remaining in 30-day window since oldest qualifying order)
    - Build `tier_benefits` list from all active configs
    - Return `TierProgressResponse`

- [x] Task 2: Create `GET /advertiser/tier/history` endpoint (AC: 4, 6)
  - [x]2.1 Add `TierHistoryItemResponse` schema (reuse shape from admin's `TierHistoryResponse` but without `user_name` field since it's self-service):
    - `id (UUID)`, `old_tier (AdvertiserTier)`, `new_tier (AdvertiserTier)`, `trigger (TierChangeTrigger)`, `reason (str | None)`, `created_at (datetime)`
  - [x]2.2 Add `TierHistoryPageResponse` for advertiser (same pagination pattern as admin):
    - `items: list[TierHistoryItemResponse]`, `total_count: int`, `page: int`, `page_size: int`
  - [x]2.3 Add `GET /advertiser/tier/history` handler in `advertiser.py`:
    - Auth: `get_current_user`
    - Query `TierHistory` WHERE `user_id == current_user.id` ORDER BY `created_at DESC`
    - Paginate: `page` (default 1), `page_size` (default 20, max 50)
    - Return `TierHistoryPageResponse`

- [x] Task 3: Create frontend API module for tier endpoints (AC: 1, 4)
  - [x]3.1 Add tier types and API calls to `frontend/src/services/api/advertiser.ts`:
    - `TierProgressResponse` interface matching backend schema
    - `TierHistoryItem` interface
    - `TierHistoryPage` interface
    - `getTierProgress: () => api.get<TierProgressResponse>('/advertiser/tier')`
    - `getTierHistory: (page?: number) => api.get<TierHistoryPage>('/advertiser/tier/history', { params: { page } })`

- [x] Task 4: Create TierBadge component (AC: 1)
  - [x]4.1 Create `frontend/src/components/advertiser/TierBadge.tsx`:
    - Props: `tier: string`, `color: string`, `size?: 'sm' | 'md' | 'lg'`
    - Renders tier name with colored background/border using the `color` from API (not hardcoded)
    - Uses `role="status"` for screen reader
    - Shield icon (from lucide-react) alongside tier name
    - Size variants: sm (inline badge), md (card header), lg (standalone display)

- [x] Task 5: Create TierProgressBar component (AC: 2, 3)
  - [x]5.1 Create `frontend/src/components/advertiser/TierProgressBar.tsx`:
    - Props: `label: string`, `current: number`, `target: number`, `percentage: float`, `color: string`
    - Renders accessible progress bar with `role="meter"`, `aria-valuenow={current}`, `aria-valuemin={0}`, `aria-valuemax={target}`
    - Displays "{current} of {target} {label}" text (positive framing)
    - Bar fill uses tier color, background uses `wow-card` dark
    - Near-threshold (>80%): subtle pulse animation on fill
    - At max tier (no target): display "Maximum tier reached" with full bar

- [x] Task 6: Create TierCard component (AC: 1, 2, 3)
  - [x]6.1 Create `frontend/src/components/advertiser/TierCard.tsx`:
    - Fetches `GET /advertiser/tier` via TanStack Query (`queryKey: ['advertiser-tier']`)
    - Uses `role="region"` with `aria-label="Your tier status"`
    - Layout: flex-col md:flex-row
    - Left section: TierBadge (lg) + commission rate display
    - Right section: Two TierProgressBar instances (orders, completion rate)
    - Grace period warning: amber border, static display (NO animation), `role="alert"`, supportive message text
    - States: Loading (skeleton), Error (retry button), Normal, Grace period
    - "View tier history" link at bottom → navigates to `/advertiser/tier/history`
    - "View all tiers" expandable section showing tier_benefits list (all tiers with current/next markers)
    - Refetch interval: 30000ms (30s, less frequent than earnings which is 10s)

- [x] Task 7: Create TierHistory page (AC: 4)
  - [x]7.1 Create `frontend/src/pages/advertiser/TierHistoryPage.tsx`:
    - Fetches `GET /advertiser/tier/history` via TanStack Query (`queryKey: ['advertiser-tier-history']`)
    - Uses `role="list"` for the timeline
    - Each entry: date (formatted), old tier → new tier with badges, trigger type label, reason text
    - Left border color: green (promotion), amber (demotion), purple (admin override), gray (system)
    - Promotion = `new_tier.sort_order > old_tier.sort_order`
    - Pagination: "Load more" button if more pages available
    - Empty state: "No tier changes yet. Keep completing orders to advance!"

- [x] Task 8: Wire routing and navigation (AC: 1, 4)
  - [x]8.1 Add route `/advertiser/tier/history` → `TierHistoryPage` in router config
  - [x]8.2 Embed `TierCard` in advertiser dashboard content area (above or replacing current tier section in `AdvertiserStatsBar`)
  - [x]8.3 Update `AdvertiserSidebar.tsx`: add "Tier Progress" nav item under EARNINGS section (Shield icon) → `/advertiser/tier/history`

- [x] Task 9: Update AdvertiserStatsBar to use new tier data (AC: 1)
  - [x]9.1 Replace gold-based tier progress in `AdvertiserStatsBar.tsx` with order-volume-based progress:
    - Remove `gold_to_next_tier` display and gold-based progress bar
    - Add compact TierBadge (sm) showing current tier in the stats grid
    - The detailed tier view is in TierCard (separate component, not duplicated)

- [x] Task 10: Write backend tests (AC: 1, 2, 3, 4, 5, 6)
  - [x]10.1 Add tests to `backend/tests/test_advertiser.py`:
    - `test_get_tier_progress_bronze_default`: New advertiser returns Bronze tier, 0 orders, 0% progress, next tier = Silver
    - `test_get_tier_progress_with_orders`: Advertiser with orders returns correct 30-day metrics and progress percentages
    - `test_get_tier_progress_max_tier`: Platinum advertiser returns null next_tier, tier_benefits list includes all tiers
    - `test_get_tier_progress_grace_period`: Advertiser below current tier threshold returns grace warning
    - `test_get_tier_history_empty`: New advertiser returns empty list
    - `test_get_tier_history_with_entries`: Advertiser with tier changes returns chronological entries
    - `test_get_tier_history_pagination`: Correct pagination behavior with page/page_size params
    - `test_get_tier_progress_unauthenticated`: Returns 401 without token

## Dev Notes

### Existing Infrastructure — DO NOT Rebuild

**TierService (tier_service.py):**
- `evaluate_advertiser(db, user_id)` — already queries 30-day metrics. Extract the metrics query into a reusable `get_advertiser_metrics()` function rather than duplicating the SQL.
- `get_active_configs(db)` — returns all active TierConfig objects ordered by sort_order. Reuse directly.
- `assign_tier()` — not needed in this story (read-only endpoints).

**TierConfig model (marketing.py):**
- Has `commission_rate_display` property that formats basis points → "25.00%"
- Has `color` field (hex string like "#CD7F32")
- Has `sort_order` for ordering tiers

**ADVERTISER_TIERS dict (marketing.py:40-71):**
- Still used by `AdvertiserStatsBar` via `/advertiser/earnings` endpoint for `current_tier` label and color
- The `/advertiser/tier` endpoint should read from `tier_configs` table (primary source), NOT from this dict
- The dict remains as fallback for legacy endpoints until they're migrated

**AdvertiserStatsBar (AdvertiserStatsBar.tsx):**
- Currently displays tier progress based on gold thresholds (`gold_to_next_tier`, `progress_percentage`)
- This story replaces that with order-volume progress via TierCard
- DO NOT remove the earnings query — it's still needed for financial stats (total_earnings, unpaid, etc.)

**advertiser.ts API module:**
- Already has `getEarnings()` and `getCommissionPipeline()`
- Add `getTierProgress()` and `getTierHistory()` to the same `advertiserApi` object

### Key Design Decisions

1. **Two new endpoints, not modifying existing ones**: The `/advertiser/earnings` endpoint remains unchanged for backward compatibility. The new `/advertiser/tier` endpoint provides order-volume-based tier progress. This avoids breaking the existing `AdvertiserStatsBar` while the TierCard is being built.

2. **Grace period is advisory-only in this story**: Grace period detection (metrics below current tier threshold) shows a warning but does NOT trigger demotion. Story 6.6 implements the actual demotion logic with background tasks and 7-day grace windows.

3. **Grace period calculation**: Compare advertiser's current 30-day metrics against their current tier's `min_orders_30d` and `min_completion_rate`. If below either threshold AND tier != BRONZE, `grace_period_active = True`. The message uses the current tier's thresholds to show how many more orders are needed.

4. **tier_benefits list**: Returns ALL active tier configs so the frontend can show a "tier ladder" — each tier with its rate, color, and whether it's the current or next tier. This enables a compact benefits overview without a separate API call.

5. **TierCard is a standalone component, not embedded in AdvertiserStatsBar**: The stats bar keeps its financial summary role. TierCard is placed in the dashboard content area above the commission pipeline. This follows architecture spec: "TierCard embedded in advertiser dashboard content area (not sidebar nav)."

6. **Frontend uses API colors, not hardcoded**: The `color` field comes from `tier_configs` table via the API response. The frontend TierBadge and TierProgressBar use this dynamic color instead of hardcoded Tailwind classes. This enables admins to change tier colors without frontend redeployment. Exception: Tailwind classes for tier text colors in AdvertiserStatsBar can remain for backward compat until the component is migrated.

### Architecture Compliance

- No new router files — extend existing `advertiser.py` [Source: architecture.md#File Naming]
- `_display` fields: every rate/percentage response returns both raw field AND computed `_display` field [Source: architecture.md#API Design]
- Integer arithmetic for all commission calculations [Source: architecture.md#D1: Basis Points]
- Naive UTC datetimes only (asyncpg requirement)
- Service functions MUST NOT commit — use `db.flush()` only
- Frontend: TanStack Query for all server state, no local state for API data
- ARIA: TierBadge `role="status"`, TierCard `role="region"`, TierProgressBar `role="meter"`, TierHistory `role="list"` [Source: architecture.md#UX: Accessibility]
- WCAG 2.1 AA: color never conveys info alone, numeric labels on all progress bars
- Responsive: `flex-col md:flex-row` for TierCard [Source: architecture.md#UX: Responsive]

### File Structure Requirements

**Files to CREATE:**
- `frontend/src/components/advertiser/TierBadge.tsx` — Reusable tier badge with color and icon
- `frontend/src/components/advertiser/TierProgressBar.tsx` — Accessible progress bar with meter role
- `frontend/src/components/advertiser/TierCard.tsx` — Main tier status display component
- `frontend/src/pages/advertiser/TierHistoryPage.tsx` — Tier change timeline page

**Files to MODIFY:**
- `backend/app/routers/advertiser.py` — Add `GET /advertiser/tier` and `GET /advertiser/tier/history` endpoints + schemas
- `backend/app/services/tier_service.py` — Add `get_advertiser_metrics()` function
- `frontend/src/services/api/advertiser.ts` — Add tier types and API calls
- `frontend/src/components/advertiser/AdvertiserStatsBar.tsx` — Replace gold-based progress with compact TierBadge
- `frontend/src/components/advertiser/AdvertiserSidebar.tsx` — Add "Tier Progress" nav item
- `frontend/src/App.tsx` (or router config) — Add `/advertiser/tier/history` route
- `backend/tests/test_advertiser.py` — Add tier progress and history tests

**Files to REFERENCE (read-only):**
- `backend/app/models/marketing.py` — TierConfig, TierHistory, AdvertiserTier, ADVERTISER_TIERS
- `backend/app/models/user.py` — User model with `advertiser_tier`
- `backend/app/services/commission_service.py` — `format_rate_display()` for `_display` fields
- `backend/tests/conftest.py` — Test fixtures: `advertiser_user`, `advertiser_token`
- `frontend/src/pages/advertiser/CommissionPipelinePage.tsx` — Reference for layout patterns
- `frontend/src/components/advertiser/AdvertiserStatsBar.tsx` — Current tier display to update

### Testing Requirements

| Test | What It Validates | File |
|---|---|---|
| `test_get_tier_progress_bronze_default` | New advertiser → Bronze, 0 orders, next=Silver | test_advertiser.py |
| `test_get_tier_progress_with_orders` | Correct 30-day metrics and progress pcts | test_advertiser.py |
| `test_get_tier_progress_max_tier` | Platinum → null next_tier, full benefits list | test_advertiser.py |
| `test_get_tier_progress_grace_period` | Below threshold → grace warning active | test_advertiser.py |
| `test_get_tier_history_empty` | New advertiser → empty list | test_advertiser.py |
| `test_get_tier_history_with_entries` | Tier changes returned chronologically | test_advertiser.py |
| `test_get_tier_history_pagination` | Page/page_size params work correctly | test_advertiser.py |
| `test_get_tier_progress_unauthenticated` | 401 without token | test_advertiser.py |

Test infrastructure: Use existing `advertiser_user`, `advertiser_token`, `admin_user`, `admin_token` fixtures from `conftest.py`. Tests run against real PostgreSQL via SSH tunnel with NullPool isolation. Use `tier_service.assign_tier()` in test setup to create tier history entries.

### Previous Story Intelligence

**From Story 6.4 (tier configs + evaluation):**
- TierConfig model has `commission_rate_display` property — reuse in API response, don't recompute
- TierHistory model has `old_tier`, `new_tier`, `trigger`, `reason`, `created_at` — map directly to response schema
- `evaluate_advertiser()` queries 30-day orders and calculates completion rate — extract metrics portion into `get_advertiser_metrics()` to avoid query duplication
- `get_active_configs(db)` returns configs ordered by `sort_order` — use this to build tier_benefits list and find next tier
- Admin tier endpoints already use `TierHistoryResponse` and `TierHistoryPageResponse` patterns — reuse pagination pattern for advertiser endpoint
- Code review fixed: same-tier assignment guard, completion_rate monotonicity, paginated history with total_count

**From Story 6.3 (commission pipeline):**
- `CommissionPipelinePage` layout pattern: header with tier/rate, expandable sections
- SQL aggregation with `func.count`, `func.sum` — same approach for 30-day order metrics
- ENTRIES_CAP=50 pattern for bounded result sets
- TanStack Query pattern: `useQuery({ queryKey: [...], queryFn: ... })`

**From Story 6.2 (commission service):**
- `format_rate_display(rate_bp)` available for `_display` fields
- `commission_service.py` is pure — no DB access, reuse for formatting only

**From Epic 5 retrospective:**
- Service functions MUST NOT commit — use `db.flush()` only
- SQL-first aggregation — never load all rows
- `await db.flush()` before `db.refresh()` when reading back changes

### Library & Framework Requirements

| Technology | Version | Usage in This Story |
|---|---|---|
| FastAPI | 0.128.0 | Advertiser tier progress + history endpoints |
| SQLAlchemy | 2.0.46 | TierConfig + TierHistory queries, 30-day metric aggregation |
| Pydantic | 2.12 | TierProgressResponse, TierHistoryItemResponse schemas |
| React | 19.2.4 | TierBadge, TierProgressBar, TierCard, TierHistoryPage components |
| TanStack Query | v5 | Query hooks for tier data (advertiser-tier, advertiser-tier-history keys) |
| Framer Motion | 12.x | Progress bar fill animations, near-threshold pulse |
| lucide-react | latest | Shield icon for TierBadge |
| Tailwind CSS | 3.4 | Tier color tokens, responsive layout, dark theme |

### Scope Boundaries

**IN SCOPE (Story 6.5):**
- `GET /advertiser/tier` endpoint with order-volume-based progress
- `GET /advertiser/tier/history` endpoint (self-service, user's own history)
- `get_advertiser_metrics()` in tier_service.py
- TierBadge, TierProgressBar, TierCard components
- TierHistoryPage with timeline display
- Grace period advisory warning (display only)
- Route wiring and sidebar navigation
- AdvertiserStatsBar update (remove gold progress, add compact badge)
- Backend tests for new endpoints

**OUT OF SCOPE (later stories):**
- Story 6.6: Automatic tier promotion/demotion triggers (background task, on-order-completion hook)
- Story 6.6: Grace period enforcement with 7-day window and actual demotion
- Story 6.6: Sonner toast notifications for promotions/demotions
- Story 6.6: TierBadge Framer Motion scale spring animation on promotion
- Story 6.6: Refactoring `_process_advertiser_tier()` in orders.py
- Story 6.7: Leaderboard
- Story 6.8: Referral tracking
- Admin tier management UI (already covered by admin endpoints from 6.4)

### Project Structure Notes

- Alignment with architecture spec: TierCard in content area, TierBadge reusable, TierProgressBar accessible
- New frontend route `/advertiser/tier/history` follows existing pattern (`/advertiser/commissions`, `/advertiser/earnings`)
- Sidebar nav addition follows existing grouping: "Tier Progress" under EARNINGS alongside Commissions and Payments
- No new API module file — extend existing `advertiser.ts` (consistent with architecture: no new router files on backend, same principle on frontend)

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Story 6.5]
- [Source: _bmad-output/planning-artifacts/architecture.md#D6: API Namespace — Split by Audience]
- [Source: _bmad-output/planning-artifacts/architecture.md#UX: Accessibility]
- [Source: _bmad-output/planning-artifacts/architecture.md#UX: Component Design]
- [Source: _bmad-output/planning-artifacts/architecture.md#UX: Animations & Interactions]
- [Source: _bmad-output/planning-artifacts/architecture.md#File Naming]
- [Source: _bmad-output/planning-artifacts/architecture.md#FR-3.x: Tier Dashboard & Visibility]
- [Source: _bmad-output/implementation-artifacts/6-4-tier-assignment-by-order-volume-with-dynamic-rates.md]
- [Source: _bmad-output/implementation-artifacts/6-3-view-commission-pipeline-in-real-time.md]
- [Source: backend/app/services/tier_service.py#evaluate_advertiser, get_active_configs]
- [Source: backend/app/models/marketing.py#TierConfig, TierHistory, AdvertiserTier]
- [Source: backend/app/routers/advertiser.py#get_my_earnings, get_commission_pipeline]
- [Source: frontend/src/components/advertiser/AdvertiserStatsBar.tsx#TIER_COLORS]
- [Source: frontend/src/services/api/advertiser.ts#AdvertiserEarnings interface]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

None — clean implementation, all tests passed on first run.

### Completion Notes List

- Task 1: Added `get_advertiser_metrics()` to tier_service.py, Pydantic schemas (TierProgressResponse, TierBenefitInfo), and `GET /advertiser/tier` endpoint with grace period detection, progress calculation, and tier benefits list
- Task 2: Added `GET /advertiser/tier/history` endpoint with TierHistoryItemResponse/TierHistoryPageResponse schemas, paginated self-service tier history
- Task 3: Added TierProgressResponse, TierHistoryItem, TierHistoryPage interfaces and getTierProgress/getTierHistory API calls to advertiser.ts, updated barrel export
- Task 4: Created TierBadge component with Shield icon, dynamic color from API, sm/md/lg size variants, role="status"
- Task 5: Created TierProgressBar with role="meter", aria attributes, Framer Motion animated fill, max-tier handling
- Task 6: Created TierCard with TanStack Query (30s refetch), loading/error/grace states, expandable tier benefits, "View tier history" link
- Task 7: Created TierHistoryPage with chronological timeline, color-coded borders (green=promotion, amber=demotion, purple=override), "Load more" pagination
- Task 8: Added /advertiser/tier/history route in App.tsx, embedded TierCard in AdvertiserLayout above Outlet, added "Tier Progress" nav item with Shield icon to AdvertiserSidebar
- Task 9: Replaced gold-based progress bar in AdvertiserStatsBar with compact TierBadge (sm) using API color, removed TIER_COLORS/TIER_BAR_COLORS/TrendingUp, added tier query
- Task 10: Added 8 new tests (9 selected including pre-existing): bronze default, with orders, max tier, grace period, empty history, history with entries, pagination, unauthenticated — all pass

### Change Log

- 2026-03-09: Story 6.5 implementation complete — 2 new backend endpoints, 4 new frontend components, 9 passing tests
- 2026-03-09: Code review fixes (7 issues: 2H, 4M, 1L) — grace period message handles completion-rate-only case, evaluate_advertiser() refactored to use get_advertiser_metrics(), TierHistoryPage uses Previous/Next pagination instead of broken "Load more", tier colors from API instead of hardcoded, completion rate progress bar shows % unit, test_get_tier_progress_with_orders completes orders before asserting, AdvertiserEarnings TS interface adds current_rate_display

### File List

**Created:**
- frontend/src/components/advertiser/TierBadge.tsx
- frontend/src/components/advertiser/TierProgressBar.tsx
- frontend/src/components/advertiser/TierCard.tsx
- frontend/src/pages/advertiser/TierHistoryPage.tsx

**Modified:**
- backend/app/services/tier_service.py (added get_advertiser_metrics)
- backend/app/routers/advertiser.py (added schemas + GET /advertiser/tier + GET /advertiser/tier/history)
- backend/tests/test_advertiser.py (added 8 Story 6.5 tests)
- frontend/src/services/api/advertiser.ts (added tier types + API calls)
- frontend/src/services/api.ts (updated barrel exports)
- frontend/src/App.tsx (added TierHistoryPage lazy import + route)
- frontend/src/components/advertiser/AdvertiserLayout.tsx (embedded TierCard)
- frontend/src/components/advertiser/AdvertiserSidebar.tsx (added Tier Progress nav item)
- frontend/src/components/advertiser/AdvertiserStatsBar.tsx (replaced gold progress with compact TierBadge)
