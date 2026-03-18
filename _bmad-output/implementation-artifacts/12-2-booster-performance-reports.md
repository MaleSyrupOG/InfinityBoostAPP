# Story 12.2: Booster Performance Reports

Status: ready-for-dev

## Story

As an admin,
I want to view booster performance reports including response times, completion rates, and ratings,
so that I can identify top performers and boosters who need support or intervention.

## Context: What Already Exists

**Backend booster performance (self-view, `backend/app/routers/orders.py`):**
- `GET /orders/my-performance` — total_completions, average_rating, review_count, avg_response_time_minutes, acceptance_rate, recent_completions (booster's own data only)
- `GET /orders/my-performance/trends` — time-series: completions, avg_rating, avg_response_minutes, earnings per period (week/month granularity)
- `GET /orders/my-performance/percentiles` — PERCENT_RANK() across all boosters for each metric
- Performance computed on-demand from OrderBooster + Review tables (no caching table)

**Backend admin booster listing (`backend/app/routers/admin.py`):**
- `GET /admin/boosters` — paginated list with UserResponse (includes total_completed, average_rating, is_available). No performance metrics like response time or acceptance rate.

**Frontend admin DataTable (`frontend/src/components/admin/shared/DataTable.tsx`):**
- Sortable columns (client-side), search (debounced), pagination (25/50/100), CSV export
- Already supports `searchKeys`, column definitions, sort by any column

**Model fields on User:**
- `total_completed` (int), `average_rating` (float|null), `is_available` (bool), `booster_specialties` (str|null)

**Gaps to fill:**
1. No admin endpoint that returns performance metrics for ALL boosters at once (response time, acceptance rate)
2. No admin UI table showing all boosters' performance side-by-side
3. No booster detail drill-down with trend charts from admin view
4. Export already exists in DataTable — just need to wire it

## Acceptance Criteria

1. **Given** admin navigates to booster performance reports **When** the report loads **Then** a table displays all active boosters with: name, total completions, average rating, avg response time, acceptance rate, and active orders
2. **Given** admin views booster performance **When** they sort by any column **Then** the table re-sorts accordingly **And** top and bottom performers are easily identifiable
3. **Given** admin clicks on a specific booster **When** the booster detail opens **Then** historical trend charts are displayed: completions over time, rating trend, and response time trend
4. **Given** admin wants to export performance data **When** they click "Export" **Then** a CSV is generated with the current dataset

## Tasks / Subtasks

- [ ] Task 1: Add admin booster performance endpoint (AC: #1)
  - [ ] 1.1 Add `GET /analytics/booster-performance` endpoint — returns all boosters with performance metrics
  - [ ] 1.2 Add `get_all_booster_performance(db)` to `analytics_service.py` — queries User (boosters), OrderBooster for response time + acceptance rate, and active order count per booster
  - [ ] 1.3 Response: `[{id, name, avatar, total_completed, average_rating, avg_response_minutes, acceptance_rate, active_orders, specialties, is_available}]`

- [ ] Task 2: Add admin booster trend endpoint (AC: #3)
  - [ ] 2.1 Add `GET /analytics/booster-performance/{booster_id}/trends` — reuse existing trends logic from `/orders/my-performance/trends` but scoped to any booster (admin only)
  - [ ] 2.2 Parameters: start_date, end_date, granularity (week/month)

- [ ] Task 3: Add frontend booster performance table (AC: #1, #2, #4)
  - [ ] 3.1 Add `getBoosterPerformance()` and `getBoosterTrends(id, params)` to `analyticsApi`
  - [ ] 3.2 Add "Booster Performance" section to AnalyticsTab (or new sub-tab) with DataTable
  - [ ] 3.3 Columns: Name, Completions, Avg Rating, Response Time, Acceptance Rate, Active Orders, Status
  - [ ] 3.4 DataTable provides sorting + search + CSV export (AC #2 + #4 built-in)

- [ ] Task 4: Add booster detail drill-down with trend charts (AC: #3)
  - [ ] 4.1 Click a booster row → open SlidePanel with trend charts
  - [ ] 4.2 Show 3 line charts: completions/period, rating trend, response time trend
  - [ ] 4.3 Reuse Recharts LineChart pattern from existing chart components

## Dev Notes

### Backend Performance Query
Reuse the logic from `GET /orders/my-performance` but for all boosters:

```python
# For each booster with role "booster":
# 1. total_completed, average_rating — from User model (denormalized)
# 2. avg_response_time — AVG(accepted_at - invited_at) from OrderBooster where status='ACCEPTED'
# 3. acceptance_rate — COUNT(ACCEPTED) / COUNT(*) from OrderBooster (excluding reassigned)
# 4. active_orders — COUNT(*) from Order where booster_id=user.id AND status IN ('IN_PROGRESS', 'CONFIRMED')
```

Use SQL aggregation with subqueries or lateral joins — don't load all OrderBooster rows into Python.

### Admin Trends Endpoint
The existing `/orders/my-performance/trends` is scoped to the requesting booster via `current_user`. Create an admin version that takes `booster_id` as path param and uses `require_permission(MANAGE_ORDERS)`.

### Frontend DataTable Integration
The existing `DataTable` component already supports:
- `columns` definition with `key`, `label`, `sortable`, `render`
- `searchKeys` for filtering
- `exportFilename` for CSV export
- Pagination with configurable page sizes

### Key Files
- `backend/app/services/analytics_service.py` — add `get_all_booster_performance()`
- `backend/app/routers/analytics.py` — add 2 endpoints
- `frontend/src/services/api/analytics.ts` — add types + API calls
- `frontend/src/pages/admin/tabs/AnalyticsTab.tsx` — add booster performance section
- `frontend/src/components/admin/shared/DataTable.tsx` — existing, reuse as-is

### Existing Patterns
- `require_permission(MANAGE_ORDERS)` for analytics endpoints
- SQL aggregation preferred over Python-side processing
- `hasRole(user, 'admin')` for frontend gating
- SlidePanel component available for detail drill-downs

## Dev Agent Record

### Agent Model Used

### Debug Log References

### Completion Notes List

### File List
