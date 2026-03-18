# Story 12.4: Customer Lifetime Value Reports

Status: done

## Story

As an admin,
I want to view customer lifetime value reports and retention metrics,
so that I can understand customer behavior and optimize acquisition and retention strategies.

## Context: What Already Exists

**Backend (`analytics_service.get_customer_retention(days)`):**
- total_customers, returning_customers, one_time_customers, return_rate
- average_lifetime_value (gold), average_orders_per_customer
- churn_rate_30d, active_customers_30d
- segments: one_time, occasional (2-3), regular (4-10), vip (10+)
- cohorts: monthly cohort with new_customers, returned, retention_rate

**Frontend (AnalyticsTab — Customer Retention section):**
- 4 KPI cards: Total Customers, Return Rate, Avg LTV, 30-Day Churn
- Customer Segments: 4 cards (One-Time, Occasional, Regular, VIP)
- Monthly Cohort Retention table

**Gaps to fill (from AC):**
1. No **retention curve** — % of customers who make 2nd, 3rd, 4th+ order
2. No **average time between orders**
3. No **sortable customer table** (top customers by gold spent, order count, etc.)
4. No **90-day retention rate** (only 30-day churn)

## Acceptance Criteria

1. **Given** admin navigates to customer analytics **When** report loads **Then** summary metrics: avg LTV (gold), avg orders/customer, retention rate (30d + 90d), new vs returning ratio
2. **Given** admin views cohort analysis **When** displayed **Then** customers grouped by signup month with initial size, orders over time, gold spent, retention curve
3. **Given** admin views retention metrics **When** data loads **Then** retention curve chart shows % returning for 2nd, 3rd, 4th+ order **And** avg time between orders displayed
4. **Given** admin wants to identify high-value customers **When** they view customer table **Then** sortable by: total gold spent, order count, avg order value, account age

## Tasks / Subtasks

- [ ] Task 1: Enhance backend customer analytics (AC: #1, #2, #3)
  - [ ] 1.1 Add `get_customer_ltv_report(db, days)` to `analytics_service.py`
  - [ ] 1.2 Compute retention curve: for each order number (1st, 2nd, 3rd...), % of customers who reached that order
  - [ ] 1.3 Compute avg time between orders (in days) from customers with 2+ orders
  - [ ] 1.4 Add 90-day retention rate alongside existing 30-day churn
  - [ ] 1.5 Add top customers list: id, name (anonymized), total_gold_spent, order_count, avg_order_value, first_order_date, last_order_date

- [ ] Task 2: Add backend endpoint (AC: #1, #2, #3, #4)
  - [ ] 2.1 Add `GET /analytics/customer-ltv` with `days` param

- [ ] Task 3: Add frontend customer LTV section (AC: #1, #2, #3, #4)
  - [ ] 3.1 Add `getCustomerLTV(days)` to `analyticsApi` with types
  - [ ] 3.2 Add retention curve chart (Recharts BarChart — x: order number, y: % of customers)
  - [ ] 3.3 Add avg time between orders KPI
  - [ ] 3.4 Add 90-day retention KPI alongside existing 30-day
  - [ ] 3.5 Add top customers DataTable: Name, Gold Spent, Orders, Avg Order, First Order, Last Order

## Dev Notes

### Retention Curve Query
```python
# For each customer, count their orders → get the max order number reached
# Then: % who placed 1 order, % who placed 2+, % who placed 3+, etc.
SELECT order_count, COUNT(*) as customer_count
FROM (
    SELECT customer_id, COUNT(*) as order_count
    FROM orders WHERE created_at >= start_date
    GROUP BY customer_id
) sub
GROUP BY order_count ORDER BY order_count
```

Convert to cumulative: if 100 customers, 60 placed 1 order, 30 placed 2, 10 placed 3 → retention curve: 100%, 40%, 10%.

### Avg Time Between Orders
```python
# For customers with 2+ orders, avg the gap between consecutive orders
# Use window function: LAG(created_at) OVER (PARTITION BY customer_id ORDER BY created_at)
```

### Customer Anonymization
Don't expose discord_username for customers — show first 4 chars + `***` like affiliate dashboard.

### Key Files
- `backend/app/services/analytics_service.py` — add `get_customer_ltv_report()`
- `backend/app/routers/analytics.py` — add endpoint
- `frontend/src/services/api/analytics.ts` — add types
- `frontend/src/pages/admin/tabs/AnalyticsTab.tsx` — add section
- `frontend/src/components/admin/charts/` — may need RetentionCurveChart

### Existing Patterns
- Customer retention section already in AnalyticsTab — extend it, don't duplicate
- DataTable for sortable customer list with CSV export
- `analyticsDays` state drives date filtering
- Anonymization pattern: `name[:4] + "***"` (used in affiliate dashboard)

## Dev Agent Record

### Agent Model Used

### Debug Log References

### Completion Notes List

### File List
