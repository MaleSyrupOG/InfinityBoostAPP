---
phase: 10
plan: 04
subsystem: frontend-admin
tags: [admin-dashboard, payment-tracking, multi-booster, group-composition]
depends_on:
  requires: ["10-01", "10-02", "10-03"]
  provides: ["Admin per-booster payment tracking UI", "Admin multi-booster order display"]
  affects: []
tech-stack:
  added: []
  patterns: ["TanStack Query mutations for payment actions", "Expandable table rows for group composition"]
key-files:
  created: []
  modified:
    - frontend/src/pages/admin/tabs/BoosterPaysTab.tsx
    - frontend/src/pages/admin/tabs/OrdersTab.tsx
    - backend/app/routers/admin.py
decisions:
  - id: "10-04-D1"
    summary: "order_booster_id added to backend earnings response (required for Mark Paid API calls)"
  - id: "10-04-D2"
    summary: "required_boosters added to backend earnings response (required for multi-booster UI indicators)"
  - id: "10-04-D3"
    summary: "Expandable rows (click to toggle) for multi-booster group composition in OrdersTab"
  - id: "10-04-D4"
    summary: "Pay All button shown on every row of a multi-booster order with unpaid entries (single action marks all)"
metrics:
  duration: "~5.2 min"
  completed: "2026-02-05"
---

# Phase 10 Plan 04: Admin Dashboard Multi-Booster Display Summary

**One-liner:** Admin BoosterPaysTab with per-booster Mark Paid/Unpaid/Pay All actions and OrdersTab with expandable multi-booster group composition.

## What Was Done

### Task 1: BoosterPaysTab per-booster payment tracking with actions

Updated the admin BoosterPaysTab to display per-booster payment status and provide payment management actions.

**Changes to `frontend/src/pages/admin/tabs/BoosterPaysTab.tsx`:**
- Added typed interfaces (`EarningEntry`, `BoosterTotal`, `EarningsResponse`) replacing untyped `any` state
- Added `payment_status` badge column (green "Paid" / red "Unpaid") per earning entry
- Added "Mark Paid" button for unpaid boosters (calls `PATCH /admin/order-boosters/{id}/payment-status`)
- Added "Mark Unpaid" button for paid boosters (correction flow)
- Added "Pay All" button for multi-booster orders with unpaid entries (calls `POST /admin/orders/{id}/pay-all`)
- Added multi-booster count indicator in order column ("4 boosters")
- Added error banner with dismiss for mutation failures
- TanStack Query `useMutation` with `queryClient.invalidateQueries` for cache refresh
- Grouped earnings by `order_id` to detect which orders have unpaid entries for Pay All

**Changes to `backend/app/routers/admin.py`:**
- Added `order_booster_id` field to booster-earnings response (multi-booster path: `str(ob.id)`, legacy path: `None`)
- Added `required_boosters` field to booster-earnings response (multi-booster path: `order.required_boosters`, legacy path: `1`)

### Task 2: OrdersTab multi-booster display

Updated the admin OrdersTab to show multi-booster information with expandable group composition.

**Changes to `frontend/src/pages/admin/tabs/OrdersTab.tsx`:**
- Imported `GroupComposition` component
- Added `assemblyStatusConfig` for assembly status badges (Assembling/Ready/In Progress/Completed)
- Added helper functions: `isMultiBoosterOrder()`, `getFilledBoosterCount()`
- Multi-booster orders show purple badge "2/4 boosters" with expand/collapse chevron
- Expanded view renders `GroupComposition` with `showPayouts={true}` (admin sees payout amounts)
- Assembly status badge displayed below order status badge
- Single-booster orders continue showing booster name from `boosterMap` (unchanged)
- Added `expandedOrderId` state for toggle behavior
- Added `align-top` to table cells for proper vertical alignment when expanded

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Added order_booster_id and required_boosters to backend earnings response**
- **Found during:** Task 1
- **Issue:** The frontend needs `order_booster_id` to call `PATCH /admin/order-boosters/{id}/payment-status`, but the backend `GET /admin/booster-earnings` response did not include this field. Similarly, `required_boosters` was missing for the multi-booster count display.
- **Fix:** Added both fields to the earnings response in `backend/app/routers/admin.py` for both multi-booster and legacy order paths.
- **Files modified:** `backend/app/routers/admin.py`
- **Commit:** 1316266

## Decisions Made

| ID | Decision | Rationale |
|----|----------|-----------|
| 10-04-D1 | Add `order_booster_id` to earnings response | Frontend cannot call Mark Paid endpoint without the OrderBooster record ID |
| 10-04-D2 | Add `required_boosters` to earnings response | Needed for "N boosters" count in earnings table |
| 10-04-D3 | Expandable rows for group composition | Better than modal -- keeps context in table, click to toggle detail |
| 10-04-D4 | Pay All button on every unpaid row of multi-booster order | Single click convenience; deduplication via API (idempotent bulk update) |

## Verification

- [x] `npx tsc --noEmit` passes
- [x] `npm run build` succeeds (157KB admin bundle, 26KB gzipped)
- [x] BoosterPaysTab renders payment_status badges (Paid/Unpaid)
- [x] Mark Paid and Mark Unpaid buttons present with mutation handlers
- [x] Pay All button present for multi-booster orders
- [x] OrdersTab shows booster count for multi-booster orders
- [x] Assembly status badges display correctly
- [x] GroupComposition renders with `showPayouts={true}` in OrdersTab
- [x] Single-booster orders display unchanged in both tabs

## Commits

| Hash | Message |
|------|---------|
| 1316266 | feat(10-04): BoosterPaysTab per-booster payment tracking with actions |
| 4e391bb | feat(10-04): OrdersTab multi-booster display with group composition |

## Next Phase Readiness

Phase 10 is now complete (4/4 plans). All multi-booster payouts and completion features are implemented:
- Plan 01: Backend data model (payment_status, payout calculation, eager loading)
- Plan 02: Admin payment endpoints (mark paid, pay all, earnings refactor)
- Plan 03: Frontend types and GroupComposition component
- Plan 04: Admin dashboard integration (this plan)

**Remaining production tasks:**
- Migration 004_payment_status needs to be applied to production
- Integration tests should be run against production DB
