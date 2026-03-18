# Story 12.1: Order Volume and Revenue Analytics — Enhancement

Status: review

## Story

As an admin,
I want to view order volume trends, completion rates, and revenue analytics,
so that I can understand business performance and make data-driven operational decisions.

## Context: What Already Exists

**Backend (`backend/app/services/analytics_service.py`):**
- `get_dashboard_summary()` — today/week/month orders+revenue, active orders
- `get_revenue_analytics(days)` — total_revenue, total_orders, avg_order_value, revenue_change_percent, daily/weekly/monthly breakdowns (completed orders only)
- `get_service_popularity(days)` — per-service orders, revenue, conversion rates, by-category
- `get_peak_hours_analysis(days)` — hourly/daily order patterns, heatmap
- `get_customer_retention(days)` — return rate, LTV, churn, segments, cohorts

**Frontend (`frontend/src/pages/admin/tabs/AnalyticsTab.tsx`):**
- Date range selector (7d, 30d, 90d, 6mo, 1yr)
- Revenue Overview: 4 KPI cards (Total Revenue, Orders, Avg Order Value, % Change)
- Daily Revenue Chart (RevenueChart component using Recharts AreaChart)
- Service Popularity: top services by revenue, category breakdown bars
- Peak Hours: heatmap + busiest hour/day
- Customer Retention: total customers, return rate, LTV, churn, segments, cohort table

## Acceptance Criteria

1. **Given** admin navigates to analytics **When** order analytics loads **Then** charts display: daily order volume (bar chart), completion rate over time (line chart), and total gold revenue trends (existing)
2. **Given** admin views order analytics **When** they select a date range **Then** all charts and KPIs update for that period **And** comparison to previous equivalent period is shown
3. **Given** analytics dashboard loads **When** summary KPIs display **Then** key metrics shown: total orders, completion rate (%), total gold revenue, avg order value, cancellation rate (%)
4. **Given** admin views revenue analytics **When** gold amounts display **Then** all values in gold with thousands separators (already the case)

## Tasks / Subtasks

- [x] Task 1: Enhance backend analytics with order volume + rates (AC: #1, #2, #3)
  - [x] 1.1 Add `get_order_volume_analytics(db, days)` to `analytics_service.py` — returns daily order counts (all statuses), completion count, cancellation count, completion rate, cancellation rate, period comparison
  - [x] 1.2 Add daily breakdown: `[{date, total, completed, cancelled}]` via SQL date_trunc aggregation
  - [x] 1.3 Add period-over-period comparison: orders_change_percent, completion_rate_change
  - [x] 1.4 Add `GET /analytics/orders` endpoint in `analytics.py` router

- [x] Task 2: Add order volume + rates to frontend AnalyticsTab (AC: #1, #2, #3)
  - [x] 2.1 Add `getOrderVolume(days)` + `OrderVolumeAnalytics` type to `frontend/src/services/api/analytics.ts`
  - [x] 2.2 Add Order Volume section to AnalyticsTab with 5 KPI cards: Total Orders, Completion Rate (%), Cancellation Rate (%), Orders Change %, Completion Rate Change %
  - [x] 2.3 Add daily order volume stacked bar chart (Recharts BarChart — completed/in-progress/cancelled)
  - [x] 2.4 Chart uses existing chart theme (CHART_COLORS, CHART_MARGINS, TOOLTIP_STYLE)

## Dev Notes

### Backend
- SQL-first aggregation: `func.count()`, `func.date_trunc()`, `case()` — no loading all rows
- Completion rate = completed / (completed + cancelled) — excludes in-progress orders
- Cancellation rate = cancelled / total — includes all orders
- Period comparison: queries same date range shifted back by `days`
- Fill missing days with zero counts for complete daily chart data

### Frontend
- New `OrderVolumeChart` component using Recharts stacked BarChart
- Three stacked segments: completed (green), in-progress (blue), cancelled (red)
- Custom tooltip showing breakdown per day
- Section placed above Revenue Overview in AnalyticsTab

### Key Files
- `backend/app/services/analytics_service.py` — added `get_order_volume_analytics()`
- `backend/app/routers/analytics.py` — added `GET /analytics/orders`
- `frontend/src/services/api/analytics.ts` — added `OrderVolumeAnalytics` type + `getOrderVolume()`
- `frontend/src/services/api.ts` — added `OrderVolumeAnalytics` re-export
- `frontend/src/components/admin/charts/OrderVolumeChart.tsx` — NEW stacked bar chart
- `frontend/src/pages/admin/tabs/AnalyticsTab.tsx` — added Order Volume section

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6 (1M context)

### Debug Log References

### Completion Notes List
- Added `get_order_volume_analytics()` with SQL-first aggregation (date_trunc + case)
- Added `GET /analytics/orders` endpoint with `require_permission(MANAGE_ORDERS)`
- Created `OrderVolumeChart` component with stacked bars (completed/in-progress/cancelled)
- Added 5 KPI cards: Total Orders, Completion Rate, Cancellation Rate, Orders Change %, Completion Rate Change %
- Both builds pass (frontend TS + backend syntax)

### File List
- backend/app/services/analytics_service.py (modified)
- backend/app/routers/analytics.py (modified)
- frontend/src/services/api/analytics.ts (modified)
- frontend/src/services/api.ts (modified)
- frontend/src/components/admin/charts/OrderVolumeChart.tsx (new)
- frontend/src/pages/admin/tabs/AnalyticsTab.tsx (modified)
