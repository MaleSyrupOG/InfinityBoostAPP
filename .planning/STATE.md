# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-02-05)

**Core value:** Customers can place boosting orders and get matched with qualified boosters who complete the service and get paid -- reliably, with full visibility for admins.
**Current focus:** Phase 13 -- Page Refactoring

## Current Position

Phase: 13 of 14 (Page Refactoring)
Plan: 4 of 5 in current phase
Status: In progress
Last activity: 2026-02-06 -- Completed 13-04-PLAN.md (OrdersTab split-view + OrderDetail full page)

Progress: [██████████████████████████████░░░░░░░░░░░░░] 75% (12/16 plans)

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
- Plans completed: 12
- 11-01: 4 min (admin layout shell)
- 11-02: 3 min (admin route migration with lazy loading)
- 11-03: 2 min (command center landing page)
- 11-04: ~15 min (build verification, bug fix, VPS deployment, human checkpoint)
- 12-01: 4 min (DataTable generic component + shared admin utilities)
- 12-02: 3 min (ToastProvider, ConfirmAction, CSS animations)
- 12-03: 1 min (SlidePanel component + shared scroll lock)
- 12-04: 3 min (DateRangePicker, barrel index, vite chunk fix, human checkpoint)
- 13-01: 3 min (TransactionsTab + AuditLogTab DataTable + SlidePanel refactoring)
- 13-02: 4 min (UsersTab + ApplicationsTab DataTable + SlidePanel + ConfirmAction refactoring)
- 13-03: 5 min (BoosterPaysTab + AdvertiserPaysTab DataTable + SlidePanel + useToast refactoring)
- 13-04: 6 min (OrdersTab split-view + OrderDetail full page)
- Requirements completed: 16/29 (NAV-01 through NAV-05, CMD-01, CMD-02, COMP-01 through COMP-09)

## Accumulated Context

### Decisions

Decisions from v1.0 are logged in PROJECT.md Key Decisions table.
v2.0 pending decisions: recharts (approved in PROJECT.md).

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
| D9 | ChevronLeft/ChevronRight for DataTable pagination nav | Consistent with lucide-react icon set used elsewhere | 12-01 |
| D10 | Skeleton widths are fixed array not random | Deterministic rendering for snapshot compatibility | 12-01 |
| D11 | Actions column uses stopPropagation | Prevents onRowClick from firing on action button clicks | 12-01 |
| D12 | Toast portal at z-[100], modal at z-[90-91] | Toasts always visible over modals | 12-02 |
| D13 | Max 3 toasts with FIFO eviction | Oldest dismissed first to prevent screen clutter | 12-02 |
| D14 | Confirm button red outline not solid red | border-2 border-red-500 per locked design spec | 12-02 |
| D15 | Slide-panel-in CSS pre-added in 12-02 | Avoids index.css conflict with Plan 12-03 | 12-02 |
| D16 | Shared scrollLock.ts ref counter for body overflow | Prevents scroll restore race between stacked overlays | 12-03 |
| D17 | SlidePanel z-[80] below ConfirmAction z-[91] | Confirm dialog handles Escape first when stacked | 12-03 |
| D18 | Native date input for DateRangePicker custom ranges | No calendar library needed, native picker sufficient | 12-04 |
| D19 | Barrel index exports lockScroll/unlockScroll | Available for future overlay components | 12-04 |
| D20 | Function-based manualChunks for node_modules only | File-based entries caused circular chunk (admin -> customer -> vendor-react) | 12-04 |
| D21 | Stats cards get dedicated StatsCardSkeleton component | DataTable handles its own skeleton; stats cards above need separate loading state | 13-01 |
| D22 | AuditLogTab fetches limit=500 with client-side pagination | Server-side pagination removed; DataTable handles client-side pagination/sort/search | 13-01 |
| D23 | TransactionDetail and AuditLogDetail as local components | Keeps SlidePanel content organized without separate files for simple detail views | 13-01 |
| D24 | Ban dialog is custom modal, not ConfirmAction | ConfirmAction only supports type-to-confirm; ban needs textarea for reason | 13-02 |
| D25 | Admin notes textarea in SlidePanel footer for application review | Groups action controls together in footer for review workflow | 13-02 |
| D26 | Stats cards show skeleton during loading instead of conditional render | Prevents layout shift when stats load; better UX | 13-02 |
| D27 | Removed recordPayoutMutation (legacy payout modal replaced by payment code flow) | Payment code workflow via SlidePanel replaces direct payout modal | 13-03 |
| D28 | Replaced inline SVG clipboard icon with lucide-react Copy/Check | Consistent with project's lucide-react icon set | 13-03 |
| D29 | Expand button in panel body top-right navigates to /admin/orders/:id | SlidePanel has no headerExtra prop; placing expand next to status badge is natural | 13-04 |
| D30 | OrderDetail uses 3-column grid layout | Timeline, Details+Financials, Composition+Payments for full-page width utilization | 13-04 |
| D31 | Inline forms over modals for payment/assign | Payment and assign forms appear inline in both SlidePanel and full page | 13-04 |

### Pending Todos

None.

### Blockers/Concerns

- esbuild CVE (GHSA-67mh-4wv8-2f99) in dev server -- requires vite v7 to fix (deferred)
- websockets 16.0 (via uvicorn) -- monitor for proxy detection issues
- Production enum values are UPPERCASE (see deployment-lessons.md)
- Query cache staleness risk during tab-to-route migration (research Pitfall 2 -- test cross-page invalidation in Phase 13)

### Refactored Pages (Phase 13):
- `frontend/src/pages/admin/tabs/TransactionsTab.tsx` - DataTable + SlidePanel, stats cards with skeleton loading (13-01)
- `frontend/src/pages/admin/tabs/AuditLogTab.tsx` - DataTable + SlidePanel, action/resource dropdown filters (13-01)
- `frontend/src/pages/admin/tabs/UsersTab.tsx` - DataTable + SlidePanel + ConfirmAction, role filter, ban dialog, toast feedback (13-02)
- `frontend/src/pages/admin/tabs/ApplicationsTab.tsx` - 2x DataTable + 2x SlidePanel + 2x ConfirmAction, stats skeleton, toast feedback (13-02)
- `frontend/src/pages/admin/tabs/BoosterPaysTab.tsx` - DataTable + SlidePanel + useToast, summary bar, DateRangePicker, skeleton, unified badges (13-03)
- `frontend/src/pages/admin/tabs/AdvertiserPaysTab.tsx` - DataTable + SlidePanel + useToast, summary bar, DateRangePicker, unified badges (13-03)
- `frontend/src/pages/admin/tabs/OrdersTab.tsx` - DataTable + SlidePanel split-view, vertical timeline, GroupComposition, per-booster payments, ConfirmAction cancel, cross-page invalidation (13-04)
- `frontend/src/pages/admin/OrderDetail.tsx` - Full-page order detail at /admin/orders/:id, 3-column grid, same mutations (13-04)

## Key Source Files

### Admin Layout Components (Phase 11):
- `frontend/src/components/admin/AdminLayout.tsx` - Auth-guarded layout shell, wraps ToastProvider
- `frontend/src/components/admin/AdminSidebar.tsx` - 6-section nav with 15 items, collapse, mobile drawer
- `frontend/src/components/admin/AdminStatsBar.tsx` - 4 stat cards with 10s polling
- `frontend/src/components/admin/AdminBreadcrumb.tsx` - 15-route breadcrumb map
- `frontend/src/components/admin/PageSkeleton.tsx` - Suspense fallback skeleton

### Admin Pages (Phase 11 + 13):
- `frontend/src/pages/admin/CommandCenter.tsx` - Admin landing page with 4 action item cards
- `frontend/src/pages/admin/OrderDetail.tsx` - Full-page order detail at /admin/orders/:id

### Route Configuration (Phase 11):
- `frontend/src/App.tsx` - 17 lazy imports, nested /admin route tree (orders/:id added in 13-04)

### Shared Components (Phase 12):
- `frontend/src/components/admin/shared/DataTable.tsx` - Generic sortable/paginated/searchable table with CSV export (426 lines)
- `frontend/src/components/admin/shared/ToastProvider.tsx` - Toast context provider with createPortal, FIFO queue, auto-dismiss
- `frontend/src/components/admin/shared/useToast.ts` - Toast hook with provider guard
- `frontend/src/components/admin/shared/ConfirmAction.tsx` - Confirmation modal with type-to-confirm and danger/warning variants
- `frontend/src/components/admin/shared/SlidePanel.tsx` - Right-sliding detail panel, responsive width, sticky header/footer
- `frontend/src/components/admin/shared/DateRangePicker.tsx` - Date range filter with 5 presets and custom inputs
- `frontend/src/components/admin/shared/scrollLock.ts` - Ref-counted body scroll lock
- `frontend/src/components/admin/shared/index.ts` - Barrel re-exports for all shared components
- `frontend/src/utils/admin.ts` - Shared formatDate, formatGold, statusConfig, assemblyStatusConfig

## Session Continuity

Last session: 2026-02-06
Stopped at: Completed 13-04-PLAN.md (OrdersTab split-view + OrderDetail full page)
Resume file: None
