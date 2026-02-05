---
phase: 11-layout-foundation-routing
plan: 02
subsystem: ui
tags: [react-router, lazy-loading, code-splitting, admin-routes, tanstack-query]

# Dependency graph
requires:
  - phase: 11-01
    provides: AdminLayout, AdminSidebar, AdminStatsBar, AdminBreadcrumb, PageSkeleton
provides:
  - URL-based nested admin routes under /admin with 15 lazy-loaded pages
  - Self-contained StatsTab with shared TanStack Query cache
  - Updated Vite manual chunks for AdminLayout entry point
affects: [11-03, 11-04, 12-admin-features, 13-admin-features]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "React.lazy for all admin page components (code-split per route)"
    - "Sibling route trees: public Layout vs admin AdminLayout"
    - "Shared queryKey ['admin-stats'] across AdminStatsBar and StatsTab"

key-files:
  created: []
  modified:
    - frontend/src/App.tsx
    - frontend/src/pages/admin/tabs/StatsTab.tsx
    - frontend/vite.config.ts
    - frontend/src/pages/AdminDashboard.tsx

key-decisions:
  - "D4: Admin routes are absolute siblings (/admin) not relative children (admin) of public Layout"
  - "D5: StatsTab uses staleTime: 5_000 without refetchInterval (reads from shared cache populated by AdminStatsBar polling)"

patterns-established:
  - "Admin page as route: each tab is a standalone component with own data fetching, rendered via Route element"
  - "Lazy import convention: const TabName = lazy(() => import('./pages/admin/tabs/TabName'))"

# Metrics
duration: 3min
completed: 2026-02-05
---

# Phase 11 Plan 02: Admin Route Migration Summary

**Nested URL-based admin routes with 15 lazy-loaded pages under AdminLayout, self-contained StatsTab via shared TanStack Query cache**

## Performance

- **Duration:** 3 min
- **Started:** 2026-02-05T22:54:15Z
- **Completed:** 2026-02-05T22:57:41Z
- **Tasks:** 2
- **Files modified:** 4

## Accomplishments
- Migrated monolithic AdminDashboard tab-switching to 15 URL-based nested routes under /admin
- All 14 existing tab components + CommandCenter lazy-loaded via React.lazy for automatic code-splitting
- Admin route tree is sibling of public Layout -- admin pages render in AdminLayout (sidebar), not public shell (header/footer)
- StatsTab refactored to self-contained component with own useQuery sharing ['admin-stats'] cache
- Vite manual chunks updated from AdminDashboard.tsx to AdminLayout.tsx

## Task Commits

Each task was committed atomically:

1. **Task 1: Migrate App.tsx to nested admin routes with lazy loading** - `2194140` (feat)
2. **Task 2: Refactor StatsTab to self-contained useQuery and update Vite manual chunks** - `3173942` (feat)

## Files Created/Modified
- `frontend/src/App.tsx` - 16 lazy admin imports, nested route tree under /admin as sibling of public Layout
- `frontend/src/pages/admin/tabs/StatsTab.tsx` - Removed props, added useQuery with ['admin-stats'] queryKey
- `frontend/vite.config.ts` - Admin chunk entry changed from AdminDashboard.tsx to AdminLayout.tsx
- `frontend/src/pages/AdminDashboard.tsx` - Updated StatsTab usage (no props) and removed unused statsLoading variable

## Decisions Made
- **D4: Admin routes as absolute siblings** - Used `path="/admin"` (absolute) as sibling of `path="/"` Layout, not `path="admin"` (relative child). This ensures admin pages render inside AdminLayout with sidebar, not inside public Layout with header/footer.
- **D5: StatsTab cache sharing without polling** - StatsTab uses `staleTime: 5_000` but no `refetchInterval`. AdminStatsBar already polls every 10s with the same `['admin-stats']` queryKey, so StatsTab reads from the shared cache without duplicate network requests.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Fixed orphaned AdminDashboard.tsx type errors**
- **Found during:** Task 2 (StatsTab refactor verification)
- **Issue:** After removing StatsTabProps, AdminDashboard.tsx (line 166) still passed `statsData` and `isLoading` props to StatsTab, causing TS2322. Additionally, `statsLoading` variable became unused (TS6133).
- **Fix:** Changed `<StatsTab statsData={stats} isLoading={statsLoading} />` to `<StatsTab />` and removed `isLoading: statsLoading` destructuring from useQuery result.
- **Files modified:** frontend/src/pages/AdminDashboard.tsx
- **Verification:** `npx tsc --noEmit` passes with zero errors
- **Committed in:** 3173942 (part of Task 2 commit)

---

**Total deviations:** 1 auto-fixed (1 blocking)
**Impact on plan:** Fix was necessary for TypeScript compilation. AdminDashboard.tsx is orphaned (not imported anywhere) but TSC still type-checks all project files. No scope creep.

## Issues Encountered
None beyond the deviation noted above.

## User Setup Required
None - no external service configuration required.

## Next Phase Readiness
- All 15 admin routes are registered and lazy-loaded
- CommandCenter (created by parallel Plan 11-03) is wired as index route
- Ready for Plan 11-04 (AdminDashboard deletion and final cleanup)
- AdminDashboard.tsx is now orphaned and can be safely removed in Plan 11-04

## Self-Check: PASSED

---
*Phase: 11-layout-foundation-routing*
*Completed: 2026-02-05*
