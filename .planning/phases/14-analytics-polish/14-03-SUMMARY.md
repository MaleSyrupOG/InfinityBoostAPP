---
phase: 14-analytics-polish
plan: 03
status: complete
started: 2026-02-06
completed: 2026-02-06
duration: "~3 min"
subsystem: admin-sidebar
tags: [sidebar-badges, actionable-counts, polling, notification-badges]
dependency-graph:
  requires: [14-01, 14-02]
  provides: [sidebar-badges, actionable-counts-hook]
  affects: []
tech-stack:
  added: []
  patterns: [useQuery-polling-for-badges, route-to-count-mapping]
key-files:
  created:
    - frontend/src/hooks/useActionableCounts.ts
  modified:
    - frontend/src/components/admin/AdminSidebar.tsx
decisions: []
metrics:
  duration: "3 min"
  completed: "2026-02-06"
  tasks: 1/1
  commits: 1
  files-created: 1
  files-modified: 1
---

# Phase 14 Plan 03: Sidebar Notification Badges Summary

Red numeric badge counts on sidebar navigation items for actionable admin work (pending orders, open applications, unpaid boosters), updating via 10s TanStack Query polling.

## What Was Done

### Task 1: Create useActionableCounts hook and add sidebar badges

**useActionableCounts hook** (`frontend/src/hooks/useActionableCounts.ts`):
- Returns `{ pendingOrders, openApplications, unpaidBoosters }` interface
- Three `useQuery` calls with `refetchInterval: 10_000` and `staleTime: 30_000`:
  - `['admin-pending-orders']` -> `ordersApi.list({ status: 'pending' })` -> `.data.orders.length`
  - `['admin-application-stats']` -> `boosterApplicationsApi.getStats()` -> `.data.pending`
  - `['admin-booster-earnings']` -> `adminApi.getBoosterEarnings()` -> filter `total_unpaid > 0`
- Uses `useQuery` (not `getQueryData`) per pitfall #4 to ensure component subscribes to cache updates
- Query keys match CommandCenter.tsx for TanStack Query deduplication

**AdminSidebar modifications:**
- Extended `NavItem` interface with optional `badge?: number`
- `BADGE_ROUTE_MAP` maps 3 routes to count keys:
  - `/admin/orders` -> `pendingOrders`
  - `/admin/people/applications` -> `openApplications`
  - `/admin/payments/booster` -> `unpaidBoosters`
- `Badge` component with two modes:
  - Expanded: `ml-auto` red circle with white text to right of label
  - Collapsed: `absolute -top-1 -right-1` overlay on icon
- Cap at 99+ for large numbers via `formatBadge()`
- `NavContent` accepts `sections` prop instead of reading static `NAV_SECTIONS`
- Both desktop and mobile drawer pass badge-enhanced sections

**Commit:** `7b5b447`

## Deviations from Plan

None -- plan executed exactly as written.

## Decisions Made

No new decisions. All implementation choices were locked in the plan.

## Task Commits

| Task | Commit | Description |
|------|--------|-------------|
| 1 | 7b5b447 | feat(14-03): add sidebar notification badges with useActionableCounts hook |

## Verification Results

1. `npm run build` -- production build succeeds
2. `npx tsc --noEmit` -- no TypeScript errors
3. useActionableCounts uses `useQuery` with `refetchInterval` (not `getQueryData`)
4. AdminSidebar renders badges in expanded, collapsed, and mobile drawer modes
5. Badge counts match CommandCenter's computation logic exactly
6. Human verification: approved after production deployment

## Human Checkpoint

Phase 14 deliverables verified on production VPS (91.98.234.106):
- Charts: recharts area/bar charts + CSS heatmap on /admin/analytics/revenue
- Trends: stat card trend indicators with period selector
- Badges: red numeric badges on All Orders, Applications, Booster Pays

**Result: APPROVED**

## Self-Check: PASSED
