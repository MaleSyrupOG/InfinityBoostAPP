# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-02-05)

**Core value:** Customers can place boosting orders and get matched with qualified boosters who complete the service and get paid -- reliably, with full visibility for admins.
**Current focus:** Milestone v2.0 COMPLETE

## Current Position

Phase: 14 of 14 (Analytics & Polish) -- COMPLETE
Plan: 3 of 3 in current phase -- COMPLETE
Status: Milestone v2.0 complete
Last activity: 2026-02-06 -- Completed 14-03-PLAN.md (Sidebar Badges), Phase 14 approved, deployed to production

Progress: [████████████████████████████████████████████████] 100% (16/16 plans)

## Performance Metrics

**Previous Milestone (v1.0):**
- Total plans completed: 34
- Average duration: ~4.9 min
- Total execution time: ~2 hours 51.9 min
- Phases: 10/10 complete
- Requirements: 57/57 complete
- Tests: 96 passing

**Current Milestone (v2.0):**
- Total plans estimated: 16 (across 4 phases)
- Plans completed: 16
- 11-01: 4 min (admin layout shell)
- 11-02: 3 min (admin route migration with lazy loading)
- 11-03: 2 min (command center landing page)
- 11-04: ~15 min (build verification, bug fix, VPS deployment, human checkpoint)
- 12-01: 4 min (DataTable generic component + shared admin utilities)
- 12-02: 3 min (ToastProvider, ConfirmAction, CSS animations)
- 12-03: 1 min (SlidePanel component + shared scroll lock)
- 12-04: 3 min (DateRangePicker, barrel index, vite chunk fix, human checkpoint)
- 13-01: 3 min (TransactionsTab + AuditLogTab DataTable + SlidePanel)
- 13-02: 4 min (UsersTab + ApplicationsTab DataTable + SlidePanel + ConfirmAction)
- 13-03: 5 min (BoosterPaysTab + AdvertiserPaysTab unified payment workflow)
- 13-04: 6 min (OrdersTab split-view + OrderDetail full page)
- 13-05: 12 min (remaining 7 pages + final audit + human checkpoint)
- 14-01: 5 min (recharts install, chart theme, RevenueChart, ServicePopularityChart, PeakHoursHeatmap, AnalyticsTab rewrite)
- 14-02: 3 min (trend indicators on stat cards)
- 14-03: 3 min (sidebar notification badges with useActionableCounts hook)
- Average duration: ~4.8 min
- Total execution time: ~76 min
- Phases: 4/4 complete
- Requirements completed: 29/29 (all v2 requirements complete)

## Accumulated Context

### Decisions

Decisions from v1.0 are logged in PROJECT.md Key Decisions table.
v2.0 decisions: recharts (approved in PROJECT.md).

| ID | Decision | Rationale | Plan |
|----|----------|-----------|------|
| D1 | AdminLayout returns null during isLoading | Prevents flash of admin UI before auth resolves | 11-01 |
| D2 | AdminStatsBar shares ['admin-stats'] queryKey | Reuses existing cache from AdminDashboard during migration | 11-01 |
| D3 | Trend arrows are Minus placeholders | Phase 14 will add real trend data | 11-01 |
| D4 | Used .data.orders.length for pending order count | API returns {orders: [...]} wrapper, not flat array | 11-03 |
| D5 | All 4 cards always visible with "All clear" at zero | LOCKED decision from plan -- consistent layout | 11-03 |
| D6 | Admin routes as absolute siblings (path="/admin") | Ensures admin pages render in AdminLayout, not public Layout | 11-02 |
| D7 | StatsTab uses staleTime without refetchInterval | Reads from shared ['admin-stats'] cache populated by AdminStatsBar polling | 11-02 |
| D8 | SLA breach count uses client-side filter | Backend enum has no 'open' value; filter status !== 'resolved' client-side | 11-04 |
| D9-D20 | Phase 12 shared component decisions | See Phase 12 SUMMARYs for details | 12-* |
| D21 | Card-layout pages keep card layout, not DataTable | WebhooksTab, ReviewsTab, ServicesTab are card UIs | 13-05 |
| D22 | OperationsTab breaches/disputes/shifts use DataTable | Tabular data benefits from sort/search/pagination | 13-05 |
| D23-D31 | Phase 13 page refactoring decisions | See Phase 13 SUMMARYs for details | 13-* |
| D32 | TrendIndicator uses double-period subtraction for previous period | Avoids additional API endpoints | 14-02 |
| D33 | Today card compares to daily average over selected period | No historical daily snapshots available | 14-02 |
| D34 | Pending card uses total order trend with inverted polarity | No historical pending count available | 14-02 |
| D35 | Use render functions for recharts v3 tooltip content | TooltipProps v3 omits active/payload; render function pattern avoids type conflicts | 14-01 |
| D36 | CSS grid for heatmap, not recharts | No native recharts heatmap; CSS grid is simpler for fixed 7x24 layout | 14-01 |

### Pending Todos

None.

### Blockers/Concerns

- esbuild CVE (GHSA-67mh-4wv8-2f99) in dev server -- requires vite v7 to fix (deferred)
- websockets 16.0 (via uvicorn) -- monitor for proxy detection issues
- Production enum values are UPPERCASE (see deployment-lessons.md)

## Key Source Files

### Admin Layout Components (Phase 11):
- `frontend/src/components/admin/AdminLayout.tsx` - Auth-guarded layout shell, wraps ToastProvider
- `frontend/src/components/admin/AdminSidebar.tsx` - 6-section nav with 15 items, collapse, mobile drawer, notification badges
- `frontend/src/components/admin/AdminStatsBar.tsx` - 4 stat cards with 10s polling + TrendIndicator + period selector
- `frontend/src/components/admin/AdminBreadcrumb.tsx` - 15-route breadcrumb map
- `frontend/src/components/admin/PageSkeleton.tsx` - Suspense fallback skeleton

### Admin Pages (Phase 11 + 13):
- `frontend/src/pages/admin/CommandCenter.tsx` - Admin landing page with 4 action item cards
- `frontend/src/pages/admin/OrderDetail.tsx` - Full-page order detail at /admin/orders/:id

### Route Configuration:
- `frontend/src/App.tsx` - 17 lazy imports, nested /admin route tree (orders/:id added in 13-04)

### Chart Components (Phase 14):
- `frontend/src/components/admin/charts/chartTheme.ts` - Shared chart colors, margins, tooltip styles, animation duration
- `frontend/src/components/admin/charts/RevenueChart.tsx` - AreaChart with gold gradient and comparison tooltip
- `frontend/src/components/admin/charts/ServicePopularityChart.tsx` - Horizontal BarChart for top 10 services by revenue
- `frontend/src/components/admin/charts/PeakHoursHeatmap.tsx` - CSS grid 7x24 heatmap with gold intensity scale

### Hooks (Phase 14):
- `frontend/src/hooks/useActionableCounts.ts` - Sidebar badge counts with 10s polling (pending orders, open apps, unpaid boosters)

### Shared Components (Phase 12):
- `frontend/src/components/admin/shared/DataTable.tsx` - Generic sortable/paginated/searchable table with CSV export
- `frontend/src/components/admin/shared/ToastProvider.tsx` - Toast context provider with createPortal, FIFO queue
- `frontend/src/components/admin/shared/useToast.ts` - Toast hook with provider guard
- `frontend/src/components/admin/shared/ConfirmAction.tsx` - Confirmation modal with type-to-confirm
- `frontend/src/components/admin/shared/SlidePanel.tsx` - Right-sliding detail panel, responsive width
- `frontend/src/components/admin/shared/DateRangePicker.tsx` - Date range filter with 5 presets
- `frontend/src/components/admin/shared/scrollLock.ts` - Ref-counted body scroll lock
- `frontend/src/components/admin/shared/index.ts` - Barrel re-exports
- `frontend/src/utils/admin.ts` - Shared formatDate, formatGold, statusConfig, assemblyStatusConfig

## Session Continuity

Last session: 2026-02-06
Stopped at: v2.0 milestone complete -- all 14 phases shipped, deployed to production
Resume file: None
