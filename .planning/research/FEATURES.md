# Feature Landscape: Admin Dashboard Redesign

**Domain:** Service marketplace admin dashboard -- order, payment, user, and analytics management
**Researched:** 2026-02-05
**Confidence:** HIGH (codebase analysis HIGH, UX patterns HIGH, dashboard design best practices MEDIUM-HIGH)

---

## Current State Analysis

### Existing Dashboard Structure

The admin dashboard currently has **14 tabs** managed as a flat tab bar with `useState<AdminTab>` in `AdminDashboard.tsx` (172 lines). Each tab is a separate component under `pages/admin/tabs/`. The top-level dashboard shows 4 stat cards (total orders, today's orders, pending orders, server revenue).

### Identified UX Gaps (Audited from Codebase)

| Gap | Location | Impact |
|-----|----------|--------|
| No at-a-glance action items | AdminDashboard.tsx top section | Admin must click through tabs to find pending work |
| No global search | AdminDashboard.tsx | Cannot quickly find an order, user, or transaction by ID/name |
| No column sorting | All table tabs | Cannot sort orders by date, gold amount, status |
| `window.confirm()` for destructive actions | ApplicationsTab.tsx L172, L275; UsersTab.tsx L182; OperationsTab.tsx L193 | Browser-native dialog is jarring, provides no context, not styleable |
| No pagination on most tables | OrdersTab (hardcoded page_size=100), BoosterPaysTab, TransactionsTab, ReviewsTab | Performance degrades with data growth; no navigation for large datasets |
| CSS-only charts | AnalyticsTab.tsx (div-based bar charts) | No interactivity, no tooltips on mobile, limited visual fidelity |
| No toast/feedback system | All mutation actions | Mutations succeed silently; only error states show inline banners |
| 14 flat tabs with no grouping | AdminDashboard.tsx TAB_ORDER | Cognitive overload; no visual hierarchy for tab importance |
| No keyboard navigation | All tabs | Admin must click through UI for every action |
| UsersTab has search but others do not | Only UsersTab.tsx has `userSearch` state | Inconsistent search UX across tabs |
| No URL state for active tab | `useState('orders')` | Refreshing page loses tab position; cannot share deep links |
| Audit log details truncated | AuditLogTab.tsx L110 | Details shown as `JSON.stringify().substring(0,50)...` with title tooltip only |
| No date range filtering on transactions | TransactionsTab.tsx | Cannot filter transactions by date range |
| Orders fetched with hardcoded `page_size: 100` | OrdersTab.tsx L51 | Will break with scale; no indication of total records |

### Tab Functionality Assessment

| Tab | Has Filter | Has Search | Has Pagination | Has Sort | Confirmation Pattern |
|-----|-----------|-----------|----------------|----------|---------------------|
| Orders | Status dropdown | No | No (page_size=100) | No | None (Cancel is unconfirmed) |
| Booster Pays | No | No | No | No | None |
| Advertiser Pays | No | No | No | No | None |
| Users | Role dropdown | Text search | No | No | `window.confirm()` for delete |
| Applications | Status dropdown | No | No | No | `window.confirm()` for delete |
| Reviews | No | No | No | No | None |
| Services | -- | -- | -- | -- | -- |
| Transactions | No | No | No | No | None |
| Analytics | Time period select | No | N/A | N/A | None |
| Operations | Time period, status | No | No | No | `window.confirm()` for SLA delete |
| Audit Log | Action, resource type | No | Yes (25/page) | No | None |
| Webhooks | -- | -- | -- | -- | -- |
| Bulk Import | -- | -- | -- | -- | -- |
| Stats | N/A | N/A | N/A | N/A | N/A |

**Key insight:** Only AuditLogTab has proper pagination. Only UsersTab has text search. No tab has column sorting. Three tabs use `window.confirm()`. Zero tabs provide success feedback after mutations.

---

## Table Stakes

Features users expect from any modern admin dashboard. Missing these makes the dashboard feel unfinished or frustrating.

### TS-1: Confirmation Dialog Component (Replace window.confirm)

| Attribute | Value |
|-----------|-------|
| **Why Expected** | `window.confirm()` is unstyled, provides no context, blocks the thread, and is inconsistent with the app's dark theme. Every modern admin panel uses styled confirmation modals. |
| **Complexity** | Low |
| **Existing Deps** | ApplicationsTab (2 uses), UsersTab (1 use), OperationsTab (1 use), OrdersTab Cancel button (0 confirmation currently -- worse) |
| **UX Pattern** | Red-tinted destructive button with specific action label ("Delete Application" not "OK"), optional reason field for bans/deletes. For reversible actions (status changes), consider undo-toast instead of modal. |
| **Confidence** | HIGH |

**Implementation:** Single reusable `ConfirmDialog` component. Props: `title`, `description`, `confirmLabel`, `variant` (danger/warning), `onConfirm`, `onCancel`. Replaces all `window.confirm()` calls and adds confirmation to currently unprotected destructive actions (Order Cancel).

**Sources:** [NN/g Confirmation Dialogs](https://www.nngroup.com/articles/confirmation-dialog/), [Smashing Magazine: Dangerous Actions](https://www.smashingmagazine.com/2024/09/how-manage-dangerous-actions-user-interfaces/), [UX Psychology: Destructive Modals](https://uxpsychology.substack.com/p/how-to-design-better-destructive)

---

### TS-2: Toast Notification System

| Attribute | Value |
|-----------|-------|
| **Why Expected** | Mutations (assign booster, cancel order, approve application, mark paid) succeed silently. Admin gets no visual confirmation that an action worked. This is the most common UX complaint for admin dashboards. |
| **Complexity** | Low |
| **Existing Deps** | All mutation hooks across all tabs |
| **UX Pattern** | Non-blocking toast at bottom-right. Success (green), error (red), warning (yellow). Auto-dismiss after 4-5 seconds. Stack up to 3. |
| **Confidence** | HIGH |

**Recommendation:** Use `sonner` (2.4KB, zero-config, supports dark mode). Alternatives: `react-hot-toast` (lightweight) or `react-toastify` (feature-rich). For this project's scale, `sonner` is optimal -- minimal bundle impact, excellent defaults, and the author (Emil Kowalski) is the shadcn/ui ecosystem standard.

**Sources:** [LogRocket: React Toast Libraries 2025](https://blog.logrocket.com/react-toast-libraries-compared-2025/), [react-hot-toast](https://react-hot-toast.com/)

---

### TS-3: Data Table Sorting

| Attribute | Value |
|-----------|-------|
| **Why Expected** | Admin cannot sort orders by date, gold amount, or status. Cannot sort transactions by amount. Cannot sort users by join date. Sorting is the most fundamental data table interaction. |
| **Complexity** | Medium |
| **Existing Deps** | OrdersTab, TransactionsTab, UsersTab, BoosterPaysTab, ApplicationsTab |
| **UX Pattern** | Clickable column headers. Click once for ascending, again for descending, third click clears sort. Visual indicator (arrow icon) on active sort column. Bold headers as scan anchor. |
| **Confidence** | HIGH |

**Implementation approach:** Two options:
1. **Client-side sort** (simpler): Sort the fetched array in the component. Works well for datasets under ~500 rows. Already fetching all data in most tabs.
2. **Server-side sort** (scalable): Pass `sort_by` and `sort_order` query params to backend. Required when pagination is server-side.

**Recommendation:** Start with client-side sorting since most tabs already load all data. When pagination is added (TS-4), transition high-volume tabs (Orders, Transactions, Audit Log) to server-side sort.

**Sources:** [Pencil & Paper: Data Table UX Patterns](https://www.pencilandpaper.io/articles/ux-pattern-analysis-enterprise-data-tables), [NN/g: Data Tables User Tasks](https://www.nngroup.com/articles/data-tables/)

---

### TS-4: Pagination on All Data Tables

| Attribute | Value |
|-----------|-------|
| **Why Expected** | OrdersTab hardcodes `page_size: 100`. TransactionsTab hardcodes `page_size: 100`. As the platform grows, loading 100+ records without pagination causes slow renders and makes locating specific records difficult. |
| **Complexity** | Medium |
| **Existing Deps** | AuditLogTab already has pagination (25/page with Previous/Next). Backend already supports `limit`/`offset` params on most list endpoints. |
| **UX Pattern** | Default 25 rows per page. Show "1-25 of 142" indicator. Previous/Next buttons. Optional page size selector (10, 25, 50). Avoid infinite scroll -- admin needs deterministic record location. |
| **Confidence** | HIGH |

**Implementation:** Extract a reusable `Pagination` component from AuditLogTab's existing implementation. Apply to OrdersTab, TransactionsTab, BoosterPaysTab, ApplicationsTab, and UsersTab. Backend endpoints already support `limit`/`offset` -- just need to wire them up.

**Sources:** [Pencil & Paper: Data Table UX](https://www.pencilandpaper.io/articles/ux-pattern-analysis-enterprise-data-tables), [Data Table UX: 5 Rules of Thumb](https://mannhowie.com/data-table-ux)

---

### TS-5: URL-Persisted Tab State

| Attribute | Value |
|-----------|-------|
| **Why Expected** | Refreshing the page always resets to the Orders tab. Admin cannot bookmark or share a link to a specific tab. Browser back/forward does not navigate between tabs. |
| **Complexity** | Low |
| **Existing Deps** | AdminDashboard.tsx `useState<AdminTab>('orders')` |
| **UX Pattern** | Reflect active tab in URL: `/admin/orders`, `/admin/users`, `/admin/analytics`. Use `react-router` route params or search params. Browser back button returns to previous tab. |
| **Confidence** | HIGH |

**Implementation:** Two approaches:
1. **Route-based:** Define child routes under `/admin/:tab`. Simplest with react-router v7. Each tab becomes a route.
2. **Search-param-based:** `/admin?tab=orders`. Lower migration effort, tabs remain as components within a single route.

**Recommendation:** Route-based (`/admin/orders`) because it enables code-splitting per tab (lazy loading), proper browser navigation, and better bookmarkability. react-router v7 supports this natively with `<Outlet>` and nested routes.

---

### TS-6: Tab Search / Filtering Per Table

| Attribute | Value |
|-----------|-------|
| **Why Expected** | Only UsersTab has text search. Admin cannot search for an order by order number, a transaction by character name, or an application by Discord username. For any table with more than 20 rows, search is essential. |
| **Complexity** | Medium |
| **Existing Deps** | UsersTab already implements client-side search pattern |
| **UX Pattern** | Text input above each table. Filters visible rows in real-time. Placeholder text indicates searchable fields: "Search by order number, customer, character..." |
| **Confidence** | HIGH |

**Priority tables for search:**
1. **OrdersTab** -- Search by order number, customer name, character name, booster name
2. **TransactionsTab** -- Search by order number, character, realm
3. **ApplicationsTab** -- Search by Discord username, character name
4. **BoosterPaysTab** -- Search by booster name, order number

---

### TS-7: Action Items / Pending Work Summary

| Attribute | Value |
|-----------|-------|
| **Why Expected** | The dashboard's 4 stat cards (total orders, today, pending, revenue) show counts but do not surface actionable items. Admin must click into each tab to discover what needs attention. The whole point of a dashboard is answering "What do I need to do right now?" |
| **Complexity** | Medium |
| **Existing Deps** | Backend already returns order counts by status, application stats (pending count), dispute stats (open count), booster earnings (unpaid totals) |
| **UX Pattern** | Replace or augment the stat cards section with an "Action Items" or "Needs Attention" widget. Group by urgency. Each item is clickable and navigates to the relevant tab with the right filter applied. |
| **Confidence** | HIGH |

**Recommended action items to surface:**
- Pending orders awaiting confirmation (count + link to Orders tab filtered by pending)
- Unassigned orders (orders without a booster)
- Pending booster/advertiser applications (count + link to Applications tab filtered by pending)
- Unpaid booster earnings (total gold + link to Booster Pays tab)
- Open disputes (count + link to Operations tab)
- Active SLA breaches (count + link to Operations tab)
- Awaiting-confirmation booster payments (count + link to Booster Pays)

**Implementation:** Single new component `ActionItems` rendered above or alongside the stat cards. Consumes data already fetched by existing queries (admin-stats, application-stats, dispute-stats, booster-earnings). Each item shows a count badge and navigates to the relevant tab on click.

**Sources:** [Pencil & Paper: Dashboard UX Patterns](https://www.pencilandpaper.io/articles/ux-pattern-analysis-data-dashboards), [PatternFly: Notification Badge](https://www.patternfly.org/components/notification-badge/design-guidelines/)

---

### TS-8: Tab Badge Counts

| Attribute | Value |
|-----------|-------|
| **Why Expected** | The tab bar shows 14 plain text labels. Admin cannot see which tabs need attention without clicking each one. A badge count on "Applications (3)" immediately communicates 3 pending reviews. |
| **Complexity** | Low |
| **Existing Deps** | Backend already returns counts for most entities via existing stats queries |
| **UX Pattern** | Small numeric badge next to tab labels for tabs with pending/actionable items. Only show badges for non-zero counts. Use attention color (red/orange) for urgent items, neutral for informational. |
| **Confidence** | HIGH |

**Tabs that benefit from badges:**
- Applications: count of `pending` status
- Booster Pays: count of boosters with unpaid > 0
- Advertiser Pays: count of pending payments
- Operations: count of open disputes + active SLA breaches
- Orders: count of pending + unassigned orders

---

## Differentiators

Features that go beyond basic expectations. These optimize admin workflow speed and make the dashboard a competitive advantage.

### D-1: Global Search / Command Palette (Cmd+K)

| Attribute | Value |
|-----------|-------|
| **Value Proposition** | Admin presses Cmd+K, types "WOW-0042" and immediately jumps to that order. Types "ShadowBlade" and finds the booster/user. Types "applications" and navigates to the tab. Saves 5-10 clicks per lookup. |
| **Complexity** | High |
| **UX Pattern** | Modal overlay triggered by Cmd+K (Mac) or Ctrl+K (Windows). Searches across orders (by number), users (by name/discord ID), transactions (by order number), and tab navigation. Results grouped by category. |
| **Confidence** | MEDIUM |

**Implementation considerations:**
- Requires a unified search endpoint on the backend, or multiple parallel queries from the frontend.
- `cmdk` library (by Pacos, used in shadcn/ui) is the standard React command palette component.
- For a single-admin platform, client-side search across already-fetched data may suffice initially. Upgrade to server-side when data grows.

**Sources:** [Apache Superset Omnibar PR](https://github.com/apache/superset/pull/6745), [Command Palette UX Patterns](https://medium.com/design-bootcamp/command-palette-ux-patterns-1-d6b6e68f30c1)

---

### D-2: Tab Grouping / Sidebar Navigation

| Attribute | Value |
|-----------|-------|
| **Value Proposition** | 14 flat tabs is too many. Grouping them into logical categories (Operations, Finance, People, System) reduces cognitive load and makes the dashboard feel organized. |
| **Complexity** | Medium |
| **UX Pattern** | Two approaches: (a) Grouped tab bar with section dividers, or (b) Left sidebar with collapsible sections. Sidebar is the standard pattern for 10+ navigation items. |
| **Confidence** | HIGH |

**Recommended grouping:**

| Group | Tabs | Rationale |
|-------|------|-----------|
| **Operations** | Orders, Operations (SLA/Disputes/Shifts) | Day-to-day workflow |
| **Finance** | Booster Pays, Advertiser Pays, Transactions | Money flow |
| **People** | Users, Applications, Reviews | Human management |
| **Intelligence** | Analytics, Stats | Data and insights |
| **System** | Services, Webhooks, Audit Log, Bulk Import | Configuration and logging |

**Recommendation:** Use sidebar navigation for the admin dashboard. This is the dominant pattern in every major admin framework (Laravel Nova, Django Admin, Retool, Supabase Dashboard, Vercel Dashboard). The current horizontal tab bar does not scale well past 7-8 items, and at 14 items it wraps or scrolls on most screen sizes.

---

### D-3: Proper Charting Library

| Attribute | Value |
|-----------|-------|
| **Value Proposition** | AnalyticsTab currently renders bar charts as CSS `div` elements with calculated heights. No tooltips on mobile, no axis labels, no line charts, no interactivity. A proper charting library enables zoom, hover details, responsive sizing, and additional chart types. |
| **Complexity** | Medium |
| **UX Pattern** | Interactive charts with hover tooltips, axis labels, responsive sizing. Line charts for revenue trends, bar charts for distributions, area charts for volume over time. |
| **Confidence** | HIGH |

**Library recommendation:** `recharts` -- React-native, composable, lightweight (45KB gzipped), declarative API, excellent dark mode support with custom themes. Alternatives: `chart.js` via `react-chartjs-2` (more features, heavier), `nivo` (beautiful defaults, heavier), `visx` (low-level, more control). For this project's needs, `recharts` hits the sweet spot of simplicity and capability.

---

### D-4: Inline Editing for Quick Updates

| Attribute | Value |
|-----------|-------|
| **Value Proposition** | Currently, changing an order's status requires finding the order row, clicking a specific action button for the desired status transition. For simple field updates (notes, status, role), inline editing (click to edit, press Enter to save) is 2-3x faster. |
| **Complexity** | Medium |
| **UX Pattern** | Double-click or click an edit icon on a table cell. Cell transforms into an input. Enter saves, Escape cancels. Optimistic update with rollback on error. |
| **Confidence** | MEDIUM |

**Best candidates for inline editing:**
- User role changes (currently requires 3-dot menu > click > confirm)
- Order notes/custom fields
- Service pricing adjustments
- SLA configuration values

**Not suitable for inline editing:** Any action that requires additional input (payment recording, application review) or has cascading effects (order status changes that trigger webhooks).

---

### D-5: Keyboard Shortcuts

| Attribute | Value |
|-----------|-------|
| **Value Proposition** | Single admin user means power-user optimization has outsized impact. Keyboard shortcuts for common actions (navigate tabs, open search, confirm modals) reduce mouse dependency. |
| **Complexity** | Low-Medium |
| **UX Pattern** | `?` opens shortcut help overlay. `1-9` for tab navigation. `Cmd+K` for search. `Esc` closes modals. `Enter` confirms focused action. |
| **Confidence** | HIGH |

**Recommended shortcuts:**
- `Cmd/Ctrl + K` -- Open global search / command palette
- `1` through `9`, `0` -- Navigate to tabs (by group or position)
- `Esc` -- Close any open modal or dropdown
- `?` -- Show keyboard shortcut cheat sheet

---

### D-6: Date Range Picker for Time-Filtered Views

| Attribute | Value |
|-----------|-------|
| **Value Proposition** | TransactionsTab has no date filtering at all. AnalyticsTab uses preset dropdowns (7d, 30d, 90d). A date range picker enables "show me transactions from Jan 15-20" for reconciliation and auditing. |
| **Complexity** | Low-Medium |
| **UX Pattern** | Date picker component with preset ranges (Today, Last 7 Days, Last 30 Days, This Month, Custom Range). Applied as a filter above the table. |
| **Confidence** | HIGH |

**Library recommendation:** Use a lightweight date picker. Options: native HTML `<input type="date">` (zero bundle cost, limited UX), `react-day-picker` (11KB, excellent a11y), or build on top of headless UI patterns. For an admin dashboard, `react-day-picker` with preset range buttons is the recommended approach.

---

### D-7: Export / Download Data

| Attribute | Value |
|-----------|-------|
| **Value Proposition** | Admin cannot export order data, transaction history, or analytics to CSV/Excel for external analysis or record-keeping. Export is expected for any business-critical dashboard. |
| **Complexity** | Low |
| **UX Pattern** | "Export CSV" button above tables. Exports currently filtered/visible data. For analytics, export the chart's underlying data. |
| **Confidence** | HIGH |

**Implementation:** Client-side CSV generation from the fetched data. No backend changes needed. Libraries like `papaparse` (5KB) handle CSV formatting. Trigger browser download via `URL.createObjectURL()`.

---

### D-8: Responsive Stat Cards with Trend Indicators

| Attribute | Value |
|-----------|-------|
| **Value Proposition** | Current stat cards show absolute numbers only. "Total Orders: 47" tells admin nothing about trajectory. Adding a trend indicator ("47 orders, +12% vs last week") adds context without requiring navigation to Analytics. |
| **Complexity** | Low |
| **UX Pattern** | Each stat card shows current value + trend arrow (up/down) + percentage change vs. previous period. Green for positive trends, red for negative (context-dependent -- more cancellations is bad, more orders is good). |
| **Confidence** | HIGH |

**Backend requirement:** The `/admin/stats` endpoint currently returns `total_orders`, `orders_today`, `orders_by_status`, `total_gold_earned`. Would need to add comparison data (previous period counts). Alternatively, the Analytics revenue endpoint already returns `revenue_change_percent` -- could be surfaced at the dashboard level.

---

## Anti-Features

Features to deliberately NOT build. These are common traps for admin dashboards, especially for a single-admin platform.

| Anti-Feature | Why Avoid | What to Do Instead |
|--------------|-----------|-------------------|
| **Role-based dashboard customization** | Single admin user. Building RBAC for dashboards, widget permissions, and role-specific views is pure overhead for a one-person operation. | One admin, one view. If multiple admins are ever needed, revisit. |
| **Drag-and-drop widget layout** | Customizable dashboards are seductive but expensive. They require persistent layout state, responsive grid calculations, and default-reset capability. For one admin, a well-designed fixed layout is always better than a mediocre customizable one. | Design one excellent layout. Use the D-2 sidebar grouping to organize. |
| **Real-time WebSocket data streaming** | The dashboard currently polls with TanStack Query (10s intervals on payment tabs). WebSocket adds connection management, reconnection logic, and state synchronization complexity. For a single admin with <100 concurrent orders, polling is fine. | Keep TanStack Query polling. Reduce interval to 5s for high-priority tabs (Orders, Pays) if needed. |
| **Notification center / inbox** | Building a persistent notification system (bell icon, notification drawer, read/unread state, notification preferences) is a full feature. The platform already has Discord notifications for all important events. | Continue using Discord for notifications. The Action Items widget (TS-7) replaces the need for an in-app notification center. |
| **Multi-tab synchronization** | Syncing state across browser tabs (admin has Orders open in one tab, Payments in another) requires SharedWorker or BroadcastChannel. Marginal value for one admin. | TanStack Query's `refetchOnWindowFocus: true` already handles stale-tab refresh when the admin switches back. |
| **AI-powered insights/suggestions** | 2026 dashboard trends push AI recommendations ("You should pay Booster X, they have 3 unpaid orders"). For a ~50 order/week platform, the admin already knows this. AI adds complexity and inference costs for marginal value. | Surface raw data clearly. The admin's domain knowledge exceeds any AI model's for this scale. |
| **Mobile-first admin redesign** | While the current dashboard has basic mobile responsiveness (responsive grids, scrollable tab bar), investing in a mobile-optimized admin experience with swipe gestures, bottom sheets, and mobile-specific layouts is not worth the effort. Admin work happens at a desk. | Keep the existing responsive breakpoints. Ensure tables scroll horizontally on mobile. Do not redesign for mobile-first. |
| **Dark/light theme toggle** | The platform uses a WoW-themed dark design consistently. Building a theme system with CSS custom properties, theme context, and per-component theming is pure overhead. | Keep the dark theme. It matches the WoW aesthetic and the admin's preference. |
| **Undo/redo for all actions** | Implementing a generic undo/redo system requires command pattern architecture, state snapshots, and rollback logic for every mutation. Massive engineering cost. | Use confirmation dialogs for destructive actions. For truly irreversible actions (delete user), require confirmation with typed input. |

---

## Feature Dependencies

```
TS-1 (Confirm Dialog) -- standalone, no deps
TS-2 (Toast System) -- standalone, no deps
TS-5 (URL Tab State) -- standalone, no deps

TS-3 (Sorting) + TS-4 (Pagination)
  These should be built together as a reusable DataTable component.
  Sorting needs to work with pagination (sort before paginate).

TS-6 (Per-Table Search) depends on TS-4 (Pagination)
  Search should filter before pagination, not just the current page.

TS-7 (Action Items) depends on TS-5 (URL Tab State)
  Action items link to specific tabs with filters. URL state enables this.

TS-8 (Tab Badges) depends on TS-5 (URL Tab State)
  Badges need to render on navigation items.

D-1 (Command Palette) depends on TS-5 (URL Tab State)
  Navigation commands need URL routing.

D-2 (Sidebar Nav) depends on TS-5 (URL Tab State)
  Sidebar is the navigation structure that replaces the tab bar.
  Must work with URL-based routing.

D-3 (Charting Library) -- standalone, no deps
D-4 (Inline Editing) depends on TS-2 (Toast System) for feedback
D-5 (Keyboard Shortcuts) depends on D-1 (Command Palette) partially
D-6 (Date Range Picker) -- standalone, no deps
D-7 (Export CSV) -- standalone, no deps
D-8 (Trend Indicators) -- standalone (backend may need changes)
```

### Dependency Graph (Simplified)

```
                    TS-5 (URL Tab State)
                   /    |    \        \
                  /     |     \        \
           TS-7   TS-8   D-2   D-1
           (Action)  (Badges) (Sidebar) (Cmd+K)
                                   \      /
                                    D-5
                                 (Shortcuts)

TS-3 (Sort) + TS-4 (Pagination) --> Reusable DataTable
                       |
                    TS-6 (Search)

TS-1 (Confirm) -- independent
TS-2 (Toast) -- independent, consumed by all mutation actions
D-3 (Charts) -- independent
D-6 (Date Picker) -- independent
D-7 (Export) -- independent
D-8 (Trends) -- independent
```

---

## MVP Recommendation

### Phase 1: Foundation Components

Build the reusable components that all subsequent work depends on.

1. **TS-1:** Confirmation Dialog component
2. **TS-2:** Toast notification system
3. **TS-5:** URL-persisted tab state (route-based navigation)

**Rationale:** These are standalone, low-complexity, and immediately improve every tab. TS-5 is the foundation for navigation improvements later.

### Phase 2: Data Table Infrastructure

Build the reusable data table patterns and apply across all tabs.

4. **TS-3 + TS-4:** Sortable, paginated data table component
5. **TS-6:** Per-table text search
6. **D-6:** Date range picker for time-filtered views

**Rationale:** The majority of admin time is spent in data tables. Making them sortable, searchable, and paginated has the highest ROI of any feature group.

### Phase 3: Navigation and Action Surface

Restructure how the admin finds things and knows what needs attention.

7. **D-2:** Sidebar navigation with tab grouping
8. **TS-7:** Action Items / pending work summary
9. **TS-8:** Tab badge counts

**Rationale:** Once individual tabs are functional (Phase 2), improve how the admin navigates between them and discovers pending work.

### Phase 4: Polish and Productivity

10. **D-3:** Replace CSS charts with recharts
11. **D-1:** Command palette (Cmd+K)
12. **D-7:** CSV export
13. **D-8:** Trend indicators on stat cards
14. **D-5:** Keyboard shortcuts

**Rationale:** These are all nice-to-have productivity boosters. None are blocking, but collectively they elevate the dashboard from "functional" to "excellent."

### Defer to Later Milestone

- **D-4** (Inline Editing): Medium complexity, moderate value. Evaluate after Phase 2 reveals which fields are edited most frequently.

---

## Complexity Budget Summary

| Category | Feature Count | Low | Medium | High |
|----------|--------------|-----|--------|------|
| Table Stakes | 8 | 3 (TS-1, TS-2, TS-5) | 4 (TS-3, TS-4, TS-6, TS-7) | 0 |
| Differentiators | 8 | 3 (D-5, D-7, D-8) | 4 (D-2, D-3, D-4, D-6) | 1 (D-1) |
| Anti-Features | 9 | -- | -- | -- |
| **Total buildable** | **16** | **6** | **8** | **1** |

Estimated effort: The 8 table-stakes features represent the MVP. The 8 differentiators can be selectively included based on time constraints.

---

## Sources

### Codebase Analysis (HIGH Confidence)
- `AdminDashboard.tsx` -- 172 lines, 14 tabs, flat structure
- `OrdersTab.tsx` -- 487 lines, status filter only, no search/sort/pagination, no cancel confirmation
- `BoosterPaysTab.tsx` -- 616 lines, no search/sort/pagination
- `UsersTab.tsx` -- 255 lines, has search and role filter (only tab with search)
- `ApplicationsTab.tsx` -- 356 lines, uses `window.confirm()` for deletes
- `AnalyticsTab.tsx` -- 340 lines, CSS-only bar charts, time period selector
- `TransactionsTab.tsx` -- 161 lines, no date filtering, no search
- `OperationsTab.tsx` -- 674 lines, `window.confirm()` for SLA delete
- `AuditLogTab.tsx` -- 146 lines, only tab with pagination (25/page)
- `ReviewsTab.tsx` -- 197 lines, no filtering or search
- `StatsTab.tsx` -- 49 lines, minimal display of order counts

### UX Research (HIGH Confidence)
- [Pencil & Paper: Dashboard UX Patterns](https://www.pencilandpaper.io/articles/ux-pattern-analysis-data-dashboards)
- [Pencil & Paper: Data Table UX Patterns](https://www.pencilandpaper.io/articles/ux-pattern-analysis-enterprise-data-tables)
- [NN/g: Data Tables User Tasks](https://www.nngroup.com/articles/data-tables/)
- [NN/g: Confirmation Dialogs](https://www.nngroup.com/articles/confirmation-dialog/)
- [Smashing Magazine: Dangerous Actions in UIs](https://www.smashingmagazine.com/2024/09/how-manage-dangerous-actions-user-interfaces/)
- [Data Table UX: 5 Rules of Thumb](https://mannhowie.com/data-table-ux)

### Dashboard Design (MEDIUM-HIGH Confidence)
- [DesignStudioUIUX: Dashboard UI Design Guide 2026](https://www.designstudiouiux.com/blog/dashboard-ui-design-guide/)
- [DesignRush: Dashboard Design Principles 2026](https://www.designrush.com/agency/ui-ux-design/dashboard/trends/dashboard-design-principles)
- [UXPin: Dashboard Design Principles 2025](https://www.uxpin.com/studio/blog/dashboard-design-principles/)

### Notification and Interaction Patterns (HIGH Confidence)
- [PatternFly: Notification Badge Guidelines](https://www.patternfly.org/components/notification-badge/design-guidelines/)
- [Carbon Design System: Status Indicators](https://carbondesignsystem.com/patterns/status-indicator-pattern/)
- [LogRocket: React Toast Libraries Compared 2025](https://blog.logrocket.com/react-toast-libraries-compared-2025/)

### Command Palette and Productivity (MEDIUM Confidence)
- [Command Palette UX Patterns](https://medium.com/design-bootcamp/command-palette-ux-patterns-1-d6b6e68f30c1)
- [UX Patterns for Developers: Command Palette](https://uxpatterns.dev/patterns/advanced/command-palette)

---

*Feature research for admin dashboard redesign: 2026-02-05*
