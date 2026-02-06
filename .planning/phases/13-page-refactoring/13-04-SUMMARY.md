---
phase: 13
plan: 04
subsystem: admin-frontend
tags: [orders, datatable, slidepanel, split-view, timeline, group-composition, confirm-action, order-detail]
depends_on:
  requires: [13-01, 13-02, 13-03]
  provides: [OrdersTab split-view, OrderDetail full page, /admin/orders/:id route]
  affects: [14-XX future enhancements]
tech-stack:
  added: []
  patterns: [split-view DataTable+SlidePanel, vertical timeline, inline forms, cross-page cache invalidation]
key-files:
  created:
    - frontend/src/pages/admin/OrderDetail.tsx
  modified:
    - frontend/src/pages/admin/tabs/OrdersTab.tsx
    - frontend/src/App.tsx
decisions:
  - id: D29
    decision: "Expand button in panel body top-right navigates to /admin/orders/:id"
    rationale: "SlidePanel has no headerExtra prop; placing expand next to status badge is natural"
  - id: D30
    decision: "OrderDetail uses 3-column grid layout (timeline | details+financials | composition+payments)"
    rationale: "Maximizes use of full-page width; each section gets dedicated card"
  - id: D31
    decision: "Inline payment/assign forms in both SlidePanel and full page (not separate modals)"
    rationale: "Consistent with SlidePanel-first UX; forms appear contextually within the order view"
metrics:
  duration: "6 min"
  completed: "2026-02-06"
---

# Phase 13 Plan 04: OrdersTab Split-View + OrderDetail Summary

Refactored OrdersTab into DataTable + SlidePanel split-view with vertical timeline, GroupComposition, per-booster payment breakdown, and full admin actions. Created /admin/orders/:id full-page order detail route.

## Task Commits

| Task | Name | Commit | Key Changes |
|------|------|--------|-------------|
| 1 | Refactor OrdersTab split-view | 55c654b | OrdersTab.tsx: DataTable + SlidePanel with timeline, GroupComposition, payment breakdown, ConfirmAction cancel |
| 2 | Create OrderDetail + route | 4e863ce | OrderDetail.tsx: full-page 3-column layout; App.tsx: orders/:id route |

## What Changed

### OrdersTab.tsx (664 insertions, 373 deletions)
- Replaced manual HTML table with DataTable (6 columns: ID, Service, Customer, Status, Booster, Date)
- Replaced old modal-based payment/assign UX with SlidePanel detail view
- SlidePanel contains: status row with expand button, vertical timeline (Created->Confirmed->Assigned->In Progress->Completed/Cancelled), order details, financials, GroupComposition for multi-booster, per-booster payment breakdown with paid/unpaid badges
- Inline payment form and assign booster form appear within panel body
- Cancel order uses ConfirmAction dialog with danger variant and type-to-confirm "CANCEL"
- Panel stays open after mutations -- useEffect syncs panelOrder from fresh orders data
- Cross-page cache invalidation: admin-orders, admin-stats, admin-booster-earnings
- Toast feedback on all mutations (success + error)
- Removed local statusConfig, assemblyStatusConfig, formatGold (use shared utils)
- Removed "Loading..." text (DataTable handles skeleton loading)
- Status filter dropdown preserved above DataTable

### OrderDetail.tsx (new, 670 lines)
- Full-page order detail at /admin/orders/:id
- 3-column grid layout: Timeline | Details+Financials | GroupComposition+Payments
- Back button navigates to /admin/orders
- Header with order number, status badge, assembly status, action buttons
- Same mutations and ConfirmAction cancel as SlidePanel
- Skeleton loading state and "Order not found" fallback
- Cross-page cache invalidation on all mutations
- 2-column grid for inline payment form

### App.tsx (+2 lines)
- Added lazy import for OrderDetail
- Added route: `orders/:id` under /admin

## Decisions Made

1. **D29: Expand button placement** -- In panel body top-right next to status badge (SlidePanel has no headerExtra prop)
2. **D30: OrderDetail 3-column grid** -- Timeline | Details+Financials | Composition+Payments for full-page width utilization
3. **D31: Inline forms over modals** -- Payment and assign forms appear inline in both SlidePanel and full page, consistent UX

## Verification Results

- `tsc --noEmit`: passes (0 errors)
- `vite build`: succeeds (OrderDetail-DLbncmll.js code-split chunk)
- OrdersTab uses DataTable with correct 6 columns
- SlidePanel has timeline, GroupComposition, per-booster payments, admin actions
- Cancel uses ConfirmAction with type-to-confirm "CANCEL"
- Panel stays open after mutation (useEffect sync)
- Expand button navigates to /admin/orders/:id
- OrderDetail.tsx exists and is route-registered
- No "Loading..." text in OrdersTab
- No confirm() or alert() calls
- Cross-page invalidation includes admin-orders, admin-stats, admin-booster-earnings

## Deviations from Plan

None -- plan executed exactly as written.

## Self-Check: PASSED
