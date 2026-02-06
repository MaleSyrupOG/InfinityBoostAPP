# Phase 13: Page Refactoring - Context

**Gathered:** 2026-02-06
**Status:** Ready for planning

<domain>
## Phase Boundary

Migrate all admin pages to use shared components (DataTable, SlidePanel, ConfirmAction, useToast) with consistent UX patterns. Orders get a split-view with detail panel. Payment pages share a unified workflow. All `window.confirm()` and `alert()` calls are eliminated. Skeleton loading replaces all "Loading..." text.

No new backend endpoints. No new npm dependencies. Frontend-only refactoring of existing pages to adopt Phase 12 shared components.

</domain>

<decisions>
## Implementation Decisions

### Order split-view detail
- Claude's discretion on panel header layout (status + customer vs status + financial)
- Vertical timeline showing status history (created, assigned, in progress, completed) with timestamps -- always visible, not collapsed
- Claude's discretion on GroupComposition placement (inline vs tabbed) based on panel space
- Full admin actions available in panel footer (assign booster, change status, confirm payment, cancel)
- Panel stays open after mutation, data refreshes in-place so admin sees changes immediately
- Per-booster payment breakdown visible: each booster's name, earnings amount, and paid/unpaid badge
- Claude's discretion on cross-linking to customer/booster profiles
- Expand button in panel header to navigate to dedicated `/admin/orders/:id` full page view

### Payment page workflow
- Claude's discretion on column layouts (identical vs shared core with unique extras per page)
- Single click + toast for payment confirmation (no ConfirmAction dialog needed)
- No bulk actions -- each payment requires code-based verification from both sides (admin/booster, admin/advertiser)
- DateRangePicker filter on both payment pages for filtering by date
- Unified badge colors across both pages: green=paid, yellow=pending, red=overdue
- Verification code status shown inline as column or badge per payment row
- Default sort: unpaid first, then pending, then paid (actionable items surface first)
- Claude's discretion on summary bar above table (total unpaid, total paid today, etc.)

### Table column priorities
- Orders table columns: ID, Service, Customer, Status, Booster, Date (price/payment details move to SlidePanel)
- Comfortable row density across all tables (standard padding, balanced readability)
- Panel-only actions -- no inline action buttons in table rows. Rows are clickable to open detail.
- Read-only pages (Transactions, Audit Log, Webhooks) also have clickable rows opening SlidePanel for full detail

### Mutation feedback flow
- Optimistic updates for all mutations (UI updates immediately, rolls back on server rejection)
- Destructive actions (cancel order, delete user) use ConfirmAction dialog with danger variant + type-to-confirm
- Error feedback via red error toast that auto-dismisses (not persistent)
- Cross-page cache invalidation: mutations on one page invalidate related caches on other pages (e.g., confirming payment invalidates Transactions cache)

### Claude's Discretion
- Panel header layout choice (status+customer vs status+financial)
- GroupComposition placement in order panel (inline vs tabbed)
- Cross-linking to user profiles from order panel
- Payment page column layout (identical vs shared+unique)
- Payment page summary bar (include or skip)
- Exact skeleton loading patterns per page
- Page-specific DataTable search field placeholders

</decisions>

<specifics>
## Specific Ideas

- Payment verification is code-based from both sides -- this rules out bulk confirm and means the confirm action is just "single click + toast" (the code verification flow handles the actual confirmation logic)
- Unpaid-first default sort on payment pages surfaces actionable items
- "Comfortable" density was explicitly chosen over compact -- this is a daily-use admin tool, not a data-dense monitoring dashboard
- Order panel stays open after mutations to support sequential admin actions without re-opening

</specifics>

<deferred>
## Deferred Ideas

None -- discussion stayed within phase scope

</deferred>

---

*Phase: 13-page-refactoring*
*Context gathered: 2026-02-06*
