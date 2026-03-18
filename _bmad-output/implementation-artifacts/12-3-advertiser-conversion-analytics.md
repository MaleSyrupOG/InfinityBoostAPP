# Story 12.3: Advertiser Conversion Analytics

Status: ready-for-dev

## Story

As an admin,
I want to view advertiser conversion analytics including orders sourced, conversion rate, and commission costs,
so that I can evaluate the ROI of the advertiser program.

## Context: What Already Exists

**Backend:**
- `GET /admin/advertiser-earnings` — per-advertiser: total_earnings, total_paid, unpaid, completed_orders, in_progress_orders, unpaid_order_ids
- `Order` model has `advertiser_id` (UUID|null) and `advertiser_commission_rate_bp` (int|null, basis points snapshot)
- `User` model has `advertiser_tier` (BRONZE/SILVER/GOLD/PLATINUM/DIAMOND), `total_advertised_gold`
- `ADVERTISER_TIERS` dict in marketing.py with rate + threshold per tier
- `AdvertiserPayment` model tracks payout lifecycle

**Frontend:**
- AnalyticsTab has: order volume, revenue, service popularity, peak hours, retention, booster performance
- No advertiser analytics section yet
- DataTable component supports sorting, search, CSV export

**Gaps to fill:**
1. No admin endpoint for advertiser conversion analytics (orders sourced vs completed, conversion rate, commission cost)
2. No tier-grouped summary (aggregate performance per tier level)
3. No date range filtering on advertiser metrics
4. No advertiser section in AnalyticsTab

## Acceptance Criteria

1. **Given** admin navigates to advertiser analytics **When** the report loads **Then** summary KPIs: total advertiser-sourced orders, overall conversion rate, total commissions (gold), avg commission per order
2. **Given** admin views advertiser analytics **When** detail table loads **Then** each advertiser listed with: name, tier, orders sourced, conversion rate, total commission earned, avg order value
3. **Given** admin selects a date range **When** analytics update **Then** all metrics reflect the selected period
4. **Given** admin wants to compare advertiser performance **When** they view analytics **Then** tier-grouped summaries show aggregate performance per tier

## Tasks / Subtasks

- [ ] Task 1: Add backend advertiser analytics endpoint (AC: #1, #2, #3, #4)
  - [ ] 1.1 Add `GET /analytics/advertiser-performance` with `days` query param
  - [ ] 1.2 Add `get_advertiser_analytics(db, days)` to `analytics_service.py`
  - [ ] 1.3 Return summary KPIs: total_sourced_orders, completed_orders, conversion_rate, total_commission_gold, avg_commission_per_order
  - [ ] 1.4 Return per-advertiser list: id, name, tier, orders_sourced, completed, conversion_rate, total_commission, avg_order_value
  - [ ] 1.5 Return tier_summary: per-tier aggregates (advertisers_count, orders, commission, avg_rate_display)

- [ ] Task 2: Add frontend advertiser analytics section (AC: #1, #2, #3, #4)
  - [ ] 2.1 Add `getAdvertiserAnalytics(days)` to `analyticsApi` with types
  - [ ] 2.2 Add Advertiser Analytics section to AnalyticsTab: 4 KPI cards + DataTable + tier summary
  - [ ] 2.3 DataTable columns: Name, Tier (badge), Orders Sourced, Conversion Rate, Commission (gold), Avg Order Value
  - [ ] 2.4 Tier summary: card per tier showing count, total orders, total commission, avg rate

## Dev Notes

### Backend Query Approach
```python
# All orders with advertiser_id in date range
SELECT advertiser_id,
       COUNT(*) as orders_sourced,
       COUNT(*) FILTER (WHERE status = 'COMPLETED') as completed,
       SUM(gold_paid) FILTER (WHERE status = 'COMPLETED') as total_gold,
       SUM(gold_paid * advertiser_commission_rate_bp / 10000) FILTER (WHERE status = 'COMPLETED') as total_commission
FROM orders
WHERE advertiser_id IS NOT NULL AND created_at >= start_date
GROUP BY advertiser_id
```

Commission calculation: `gold_paid * advertiser_commission_rate_bp // 10000` (uses snapshotted rate from order, not current tier rate).

### Tier Summary
Group the per-advertiser results by `user.advertiser_tier` and aggregate:
```python
tier_summary = {
    "BRONZE": {"count": 3, "orders": 15, "commission": 50000, "avg_rate_display": "25.00%"},
    "SILVER": {"count": 1, "orders": 25, "commission": 120000, "avg_rate_display": "30.00%"},
}
```

### Key Files
- `backend/app/services/analytics_service.py` — add `get_advertiser_analytics()`
- `backend/app/routers/analytics.py` — add endpoint
- `frontend/src/services/api/analytics.ts` — add types + API call
- `frontend/src/pages/admin/tabs/AnalyticsTab.tsx` — add section

### Existing Patterns
- Commission stored as basis points on Order (integer math, no floats)
- `advertiser_commission_rate_bp / 100` gives display percentage (e.g., 2500 → "25.00%")
- DataTable with `onRowClick` + SlidePanel for drill-down (same as booster)
- `analyticsDays` state drives all date-filtered sections

## Dev Agent Record

### Agent Model Used

### Debug Log References

### Completion Notes List

### File List
