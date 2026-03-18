# Epic 12 Retrospective: Analytics & Reporting

**Date:** 2026-03-18
**Facilitator:** Claude Opus 4.6
**Participant:** Krase

## Epic Summary

**Epic:** 12 — Analytics & Reporting
**Stories:** 4/4 completed (12.1 through 12.4)
**Commits:** 7 (4 feature + 3 review fix)
**Status:** COMPLETE

### Stories Delivered

| Story | Title | Key Deliverable |
|-------|-------|-----------------|
| 12.1 | Order Volume & Revenue Analytics | Daily order volume bar chart (stacked), 5 KPIs (completion rate, cancellation rate, period comparison) |
| 12.2 | Booster Performance Reports | All-boosters performance table (DataTable with sort/search/CSV), SlidePanel drill-down with 3 trend charts |
| 12.3 | Advertiser Conversion Analytics | Per-advertiser table with tier badges, tier-grouped summary cards, commission KPIs |
| 12.4 | Customer Lifetime Value Reports | Retention curve bar chart, avg time between orders, top 50 customers table (anonymized), 30d/90d retention |

### Pre-Existing Analytics (from v1)

The analytics tab already had before Epic 12:
- Revenue overview (total, orders, avg order value, % change)
- Daily revenue area chart
- Service popularity + category breakdown
- Peak hours heatmap
- Customer retention (return rate, LTV, churn, segments, cohorts)

Epic 12 added 4 new sections on top of this existing foundation.

## What Went Well

1. **Existing infrastructure accelerated delivery.** The analytics service, router, chart theme, DataTable, and SlidePanel were already built. Every story extended existing patterns rather than building from scratch.

2. **SQL-first aggregation throughout.** All 4 stories use `func.count()`, `func.sum()`, `case()`, `date_trunc()`, `LAG()` window functions — no loading all rows into Python. This will scale as data grows.

3. **Code review caught real issues in every story:**
   - 12.1: KPI counting `completed_at` vs `created_at` inconsistency
   - 12.2: SQL injection risk via untyped `granularity` param, division by zero on `required_boosters`
   - 12.3: Hardcoded tier rates that would drift from DB-managed config, float division in commission math
   - 12.4: Customer UUID leak in response, self-referential retention denominator, null crash on `total_gold`

4. **DataTable component reuse.** All 3 table-based stories (12.2, 12.3, 12.4) reused the existing DataTable with sorting, search, and CSV export — zero new table code needed.

5. **Consistent chart theming.** All new charts (OrderVolumeChart, BoosterTrendsPanel, retention curve) use the shared `chartTheme.ts` constants for colors, margins, tooltips, and animation duration.

## What Could Be Improved

1. **Story files not marked done initially.** Sprint-status.yaml was updated but individual story `.md` files were left at `ready-for-dev` or `review` status. Fixed after user feedback — now a saved memory/feedback item.

2. **No Pydantic response models on analytics endpoints.** All analytics endpoints return raw dicts. If the service layer changes its return structure, the frontend breaks silently. Pre-existing debt, but new endpoints perpetuated it.

3. **Booster performance is all-time, not date-filtered.** The `analyticsDays` selector doesn't affect the booster performance table (12.2). Every other section respects the date range. UX inconsistency.

4. **8 concurrent API requests on tab load.** The AnalyticsTab now fires 8 `useQuery` hooks in parallel when mounted. Each runs expensive SQL aggregation. Could cause slow initial load with large datasets.

5. **Customer anonymization is weak.** Even with 2-char truncation + `***`, Discord usernames in a small community are likely identifiable. Hash-based ordinals ("Customer #1") would be stronger.

## Lessons Learned

1. **`Literal` type annotation for SQL function parameters.** Using `Literal["week", "month"]` on the FastAPI endpoint eliminates manual validation AND prevents untyped strings from reaching `func.date_trunc()`. Apply this pattern to all enum-like query params.

2. **Retention denominator must be broader than the measurement window.** Measuring "30-day retention" as "active in last 30 days / customers in last 30 days" is always ~100%. The denominator must be all-time (or at least a broader base).

3. **`int(row.total_gold or 0)` is necessary.** SQL `SUM(CASE ... ELSE 0)` can still return `None` in edge cases. Always guard with `or 0` before `int()`.

4. **Don't expose real database IDs in anonymized reports.** Customer UUIDs in a "top customers" report defeats anonymization. Use opaque rank indices instead.

5. **ADVERTISER_TIERS dict is the source of truth for rates.** Never hardcode tier rates — always derive from the dict in `marketing.py`.

## Action Items

| # | Action | Owner | Priority |
|---|--------|-------|----------|
| 1 | Add `days` param to booster performance endpoint for date-range consistency | Krase | Low |
| 2 | Consider lazy-loading analytics sections (accordion or scroll-triggered) | Krase | Low |
| 3 | Add Pydantic response models to analytics endpoints (tech debt) | Krase | Low |

## Metrics

- **Stories completed:** 4/4 (100%)
- **Commits:** 7 (4 feature + 3 review fix)
- **Code review findings fixed:** ~13 across all stories
- **Security issues caught:** 2 (SQL injection risk via granularity, customer UUID leak)
- **Backend endpoints added:** 4 (GET /analytics/orders, /booster-performance, /booster-performance/{id}/trends, /advertiser-performance, /customer-ltv)
- **Frontend components added:** 2 (OrderVolumeChart, BoosterTrendsPanel)
- **Existing components reused:** DataTable (3x), SlidePanel (1x), chart theme (4x)
