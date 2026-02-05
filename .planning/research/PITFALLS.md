# Domain Pitfalls

**Domain:** Admin dashboard redesign -- flat tabs to sidebar navigation with shared components, URL routing, data tables, and charts
**Project:** Infinity Boost (infinityboost.me)
**Researched:** 2026-02-05

---

## Critical Pitfalls

Mistakes that break production functionality, cause data loss, or require rewrites.

---

### Pitfall 1: Big-Bang Route Migration Breaks the Live Admin Dashboard

**What goes wrong:** All 14 tabs are converted to URL-routed pages in a single deploy. The admin opens the dashboard and discovers broken navigation, missing pages, or lost in-progress work (e.g., a half-filled payment form disappears when the URL changes unexpectedly). Since this is a single-admin platform used daily for order management, any period of dashboard downtime directly blocks business operations.

**Why it happens:** The current system uses `useState<AdminTab>('orders')` to switch between 14 conditional renders. Converting all 14 to `<Route>` children under `/admin/*` in one shot requires touching every tab component, the route config in `App.tsx`, and the new `AdminLayout` simultaneously. Any missed import, broken route path, or stale link renders the dashboard unusable.

**Consequences:** Admin cannot manage orders, confirm payments, assign boosters, or process payouts. Every hour of downtime is lost revenue. There is no fallback because the old tab system has been replaced.

**Prevention:**
1. Keep the existing `AdminDashboard.tsx` with its tab system fully functional throughout the migration. Do not delete or modify it until the new system is proven.
2. Migrate in phases: first build the `AdminLayout` with sidebar and verify it renders correctly with a single page (e.g., Orders). Then migrate one tab at a time: copy the tab component into a new route page, verify it works under the new layout, then add it to the sidebar nav.
3. Use a feature flag or a parallel route: mount the new admin layout at `/admin2/*` during development. The admin can test the new layout while the old `/admin` route remains functional. Once all 14 pages work correctly under `/admin2`, swap the routes.
4. Verify every mutation and query still fires correctly after each page migration before moving to the next.

**Detection:** After deploying, immediately navigate to every admin page and perform one action on each (filter orders, edit a service, confirm a payment). If any action fails or page is blank, the migration has a gap.

**Which phase should address it:** Phase 1 (Layout foundation) must establish the parallel route approach. Each subsequent phase migrates specific tabs incrementally.

---

### Pitfall 2: Query Cache Isolation Breaks Cross-Page Data Freshness

**What goes wrong:** With tabs, all queries exist in the same React tree and `invalidateQueries` calls in one tab's mutation correctly refresh data visible in other tabs. After migration to URL routes, navigating away from a page unmounts its component, and the query cache behavior changes: stale queries may not refetch when returning to a page, or cross-page invalidations may fire for queries that are not currently subscribed (observer count drops to zero).

**Why it happens:** The current codebase has extensive cross-tab invalidation patterns. For example, `BoosterPaysTab` mutations invalidate `['admin-transactions']` and `['admin-transaction-stats']` (owned by `TransactionsTab`). When these are separate route pages, `TransactionsTab` is unmounted when `BoosterPaysTab` is active, so the invalidation marks the cache as stale but no active observer triggers a refetch. When the admin navigates to Transactions, they may see stale data until the `staleTime` expires -- or they may see the old data if `gcTime` has not elapsed.

**Specific danger in this codebase:** There are approximately 37 unique query keys and 51 `invalidateQueries` calls across the 14 tabs. At least 5 cross-tab invalidation dependencies exist:
- `BoosterPaysTab` invalidates `admin-transactions` and `admin-transaction-stats`
- `OrdersTab` invalidates `admin-stats` (used by the top-level stats cards and `StatsTab`)
- `BulkImportTab` invalidates `admin-orders`
- `ServicesTab` invalidates `services` (used by public-facing pages)
- `BoosterPaysTab` invalidates `admin-booster-earnings` and `admin-booster-payments` bidirectionally

**Consequences:** Admin sees stale payment data, stale order counts, or stale transaction history. This can lead to double payments, missed assignments, or incorrect financial reporting.

**Prevention:**
1. Audit every `invalidateQueries` call and map cross-page dependencies before migrating any tab.
2. Set `staleTime: 0` (already done on some queries like `admin-services`) or use `refetchOnMount: 'always'` on queries that are targets of cross-page invalidation. This ensures a refetch when navigating back to the page.
3. For the stats cards in `AdminDashboard.tsx` (the `admin-stats` query), these should live in the persistent `AdminLayout` component, not in any individual page. This keeps the observer alive across all page navigations.
4. Consider extracting cross-page query invalidation logic into shared mutation hooks (e.g., `useCompleteOrder` that handles both the mutation and all related invalidations) so the invalidation map is centralized rather than scattered across 14 files.

**Detection:** After migrating a tab to a route page: perform a mutation on Page A that should invalidate data on Page B. Navigate to Page B and verify the data is fresh (not stale cached data from before the mutation).

**Which phase should address it:** Phase 1 must audit and document the full invalidation dependency graph. Each migration phase must verify cross-page freshness for the specific tab being migrated.

---

### Pitfall 3: Stats Overview Cards Disappear When Navigating Between Admin Pages

**What goes wrong:** The current `AdminDashboard.tsx` renders a stats overview (4 cards: Total Orders, Today, Pending, Server Revenue) at the top of every admin view. These stats are queried once and remain visible regardless of which tab is active. When migrating to route-based pages, these cards are either lost entirely (they lived in the parent component that is now replaced by `AdminLayout`), or they re-render and re-fetch on every page navigation, causing layout shifts and flicker.

**Why it happens:** In the current code, the `admin-stats` query lives in `AdminDashboard.tsx` (lines 78-82) and the 4 stat cards render above the tab content (lines 112-133). When the component is refactored into `AdminLayout` + `<Outlet />`, the stats query and cards must be explicitly placed in the layout, not in any child page. If forgotten, they vanish.

**Consequences:** Admin loses at-a-glance KPI visibility. If the stats are accidentally placed in a child page, they disappear when navigating to other pages. If duplicated across pages, they cause redundant API calls and inconsistent display.

**Prevention:**
1. The `AdminLayout` component must own the `admin-stats` query and render the 4 KPI cards above the `<Outlet />`. This preserves the persistent overview behavior.
2. Ensure the `StatsTab` (which also displays stats) uses the same query key to benefit from cache sharing, but renders additional detail views.
3. Test that navigating between any two admin pages does not cause the stats cards to unmount and remount (check for layout shift in the browser).

**Detection:** Navigate between admin pages rapidly. The stats cards should remain stable without flickering or re-fetching. Open browser DevTools Network tab and verify `admin-stats` is not called on every page navigation.

**Which phase should address it:** Phase 1 (AdminLayout creation). The layout must include the stats cards from the start.

---

### Pitfall 4: Losing Modal State During Navigation

**What goes wrong:** The admin opens a modal (e.g., "Confirm Payment" on OrdersTab, "Assign Booster" modal, or "Edit Service" modal), then accidentally clicks a sidebar link or uses browser back. The modal closes, all entered form data is lost, and the mutation was never submitted. In the current tab system, switching tabs does not close modals because the parent component stays mounted.

**Why it happens:** Modals are controlled by local state (`useState<Order | null>(null)` for `selectedOrder`, `useState<Order | null>(null)` for `assigningOrder`, etc.). When the route changes, the page component unmounts, destroying all local state including modal visibility and form data. This is a fundamental behavioral change from the tab system where all tabs shared a single parent render tree.

**Specific risk in this codebase:** There are at least 12 modal dialogs across the admin tabs:
- OrdersTab: Payment modal, Assign Booster modal
- ServicesTab: Create Service, Edit Service, Import Services, Create Bundle, Edit Bundle (5 modals)
- OperationsTab: Create SLA, Edit SLA, Resolve Dispute
- UsersTab: Ban User modal
- BoosterPaysTab: Initiate Payment, Payout Order
- ApplicationsTab: Review Application (booster and advertiser)

**Consequences:** Lost form data, frustrated admin, risk of incomplete operations (e.g., admin enters payment details but navigates away before confirming).

**Prevention:**
1. Implement a navigation guard: when a modal is open (local state is non-null), intercept navigation with `useBlocker` from react-router v7 to warn the admin before losing unsaved data.
2. Alternatively, render modals as SlidePanel overlays that are controlled by URL search params (e.g., `?action=edit-service&id=xyz`). This makes modal state URL-persistent and avoids accidental loss.
3. At minimum, do not add click handlers to sidebar nav items that use `navigate()` -- use `<Link>` elements so the browser's native navigation behavior applies and standard navigation guards work.

**Detection:** Open any modal with form data, then click a sidebar link. If the form data is lost without warning, the pitfall has been hit.

**Which phase should address it:** The SlidePanel component phase (likely Phase 2 or 3). Navigation guards should be considered during Phase 1 layout work.

---

## Moderate Pitfalls

Mistakes that cause delays, rework, or degraded UX but do not break production.

---

### Pitfall 5: Duplicated Utilities Across Migrated Pages Create Maintenance Burden

**What goes wrong:** Each migrated page carries its own copies of `formatDate`, `formatGold`, `statusConfig`, `categoryOptions`, and other utilities. The codebase currently has 5 duplicate `formatDate` implementations, 3+ `formatGold` implementations, 2 `statusConfig` definitions, and 2 `categoryOptions` arrays -- all within the admin tabs alone. Migrating tabs to pages without first extracting shared utilities means 14 pages each carry redundant code, and any formatting change requires updating multiple files.

**Why it happens:** The original tabs were built independently as self-contained components (which was appropriate at the time). The redesign provides a natural opportunity to extract shared utilities, but if migration is done as a pure "move tab to route page" operation without refactoring, the duplication persists and worsens as new features add more formatting needs.

**Consequences:** Inconsistent formatting (e.g., one page formats dates as "Jan 5, 2:30 PM" while another uses "1/5/2026 14:30:00"). Bug fixes must be applied to multiple files. New developers are confused by which copy to import.

**Prevention:**
1. Before migrating any tabs, extract shared utilities into a `utils/` directory:
   - `utils/formatters.ts` -- `formatDate()`, `formatGold()`, `formatOrderPrice()`
   - `utils/constants.ts` -- `statusConfig`, `assemblyStatusConfig`, `categoryOptions`
2. Update existing tab components to import from shared utils as a prerequisite step. This can be done before any route migration and verified independently.
3. The shared DataTable component should accept formatters as props or column definitions, not embed formatting logic.

**Detection:** Search for `const formatDate`, `const formatGold`, `statusConfig` across the admin pages. If duplicates exist after migration, the refactoring step was skipped.

**Which phase should address it:** Phase 1 or a dedicated prerequisite phase before any tab migration begins. This is low-risk refactoring that pays dividends immediately.

---

### Pitfall 6: DataTable Component Becomes a God Component

**What goes wrong:** A generic `DataTable` component is built to serve all 14 admin pages, but each page has unique requirements: OrdersTab needs expandable rows for multi-booster orders, ServicesTab uses a card grid (not a table at all), BoosterPaysTab has nested booster totals, AnalyticsTab renders charts not tables. The DataTable gets overloaded with props, conditional rendering branches, and special cases until it is harder to maintain than the original per-tab tables.

**Why it happens:** The desire to DRY (Don't Repeat Yourself) leads to premature abstraction. Not all admin "lists" are tables: ServicesTab is a card grid, AnalyticsTab is charts and stats, StatsTab is stat cards, OperationsTab has 4+ sub-sections (SLA configs, breaches, disputes, shifts). Forcing all these into a single DataTable is a category error.

**Consequences:** The DataTable component grows to hundreds of lines with dozens of props. Changes for one page break others. Developers avoid the component and inline tables again, defeating the purpose.

**Prevention:**
1. Build the DataTable for the common case: simple tabular data with sorting, filtering, and pagination. Pages that use it: Orders, Transactions, Users, Audit Log, Applications, Webhooks, Booster Pays, Advertiser Pays (approximately 8 of 14).
2. Do NOT force non-tabular pages to use DataTable: ServicesTab (card grid), AnalyticsTab (charts), StatsTab (stat cards), OperationsTab (mixed sections), ReviewsTab (stat cards + list).
3. Keep the DataTable API narrow: `columns`, `data`, `onSort`, `onFilter`, `pagination`, `rowActions`, `onRowClick`. Avoid props like `renderExpandedRow`, `customCellRenderer`, or `cardMode` -- these indicate the component is absorbing too many responsibilities.
4. If a page needs an expandable row (like OrdersTab's multi-booster detail), handle it in the page component that wraps DataTable, not inside DataTable itself.

**Detection:** If the DataTable component exceeds 300 lines or has more than 15 props, it is becoming a god component. If a page has to pass `renderCustom*` props, the abstraction is wrong for that page.

**Which phase should address it:** The DataTable component phase. Start with 2-3 pages that are genuinely tabular (Orders, Users, Transactions) and resist expanding the component for non-tabular pages.

---

### Pitfall 7: Sidebar Navigation Does Not Reflect Active Page State

**What goes wrong:** The sidebar renders 14+ navigation items but the "active" indicator does not correctly highlight the current page. Common failures: (a) the active state uses exact path matching but the page has sub-routes or query params that break the match, (b) the active state is derived from React state rather than the URL, causing desync after browser back/forward, (c) the sidebar does not scroll the active item into view when the sidebar is collapsible.

**Why it happens:** The current tab system uses local state (`activeTab === 'orders'`) for highlighting. When switching to URL routing, the active state must be derived from `useLocation()` or react-router's `NavLink` component. If the developer forgets to use `NavLink` (which has built-in `isActive` functionality) and instead builds custom active-state logic, edge cases appear.

**Consequences:** Admin clicks "Orders" but the sidebar highlights "Services". Admin loses spatial orientation in the dashboard. Browser back button navigates to the previous page but the sidebar does not update.

**Prevention:**
1. Use react-router's `NavLink` component instead of `Link` for all sidebar items. `NavLink` automatically applies an `aria-current="page"` attribute and supports a `className` callback that receives `{ isActive }`.
2. Define routes with clear, non-overlapping paths: `/admin/orders`, `/admin/services`, etc. Avoid nested routes under these unless necessary (e.g., `/admin/orders/:id` should still highlight the "Orders" nav item).
3. For nested routes, use the `end` prop on `NavLink` only for index routes, and use `useMatch()` for parent-route highlighting when child routes are active.
4. Test browser back/forward: navigate Orders -> Services -> Analytics -> back -> back. The sidebar highlight should match the URL at each step.

**Detection:** Navigate to any admin page via URL bar (not sidebar click). Check if the sidebar correctly highlights the matching item. Use browser back/forward and verify the highlight follows.

**Which phase should address it:** Phase 1 (sidebar component). This must be correct from the start because it affects all subsequent page migrations.

---

### Pitfall 8: Recharts Bundle Size Bloats Initial Admin Page Load

**What goes wrong:** Recharts is imported at the top level of the admin layout or in a page that is eagerly loaded, adding approximately 200-300KB (gzipped: ~80KB) to the admin bundle. Since only 1-2 of the 14 admin pages use charts (Analytics, and possibly a redesigned Stats page), this penalizes the initial load for all admin pages.

**Why it happens:** A developer adds `import { LineChart, BarChart } from 'recharts'` in the Analytics page, which is reasonable. But if the Analytics page is not code-split (lazy loaded), or if chart components are placed in shared modules that are imported by the layout, Recharts ends up in the main admin chunk.

**Consequences:** Admin page initial load becomes noticeably slower. On the current production setup (VPS in Europe, Docker Compose), the additional 80KB gzipped can add 200-500ms to first meaningful paint, especially for a single admin user who may be on a mobile connection.

**Prevention:**
1. Keep chart-using pages lazy-loaded. The current `App.tsx` already uses `lazy()` for `AdminDashboard`. After the redesign, each admin page should be a lazy-loaded route component.
2. Within chart pages, consider further code splitting: `const LineChart = lazy(() => import('recharts').then(m => ({ default: m.LineChart })))`. Or more practically, wrap the chart section of a page in a `Suspense` boundary.
3. Do NOT import recharts in shared admin utilities or the AdminLayout component.
4. Verify bundle impact: run `npx vite-bundle-visualizer` after adding recharts and confirm it is isolated to the Analytics chunk.

**Detection:** Run `npm run build` and check chunk sizes. If the main admin chunk grows by >50KB after adding recharts, the code splitting is not working correctly.

**Which phase should address it:** The phase that introduces recharts (likely the Analytics/Charts enhancement phase). Verify code splitting at that point.

---

### Pitfall 9: SlidePanel Competes with Existing Modals for Z-Index and Scroll Lock

**What goes wrong:** A new `SlidePanel` component (sliding drawer from the right) is introduced alongside the existing `fixed inset-0 bg-black/50 z-50` modal pattern used by all 14 tabs. The SlidePanel and modals compete for z-index stacking, body scroll lock, and escape-key handling. If a modal opens from within a SlidePanel, or if the sidebar and SlidePanel overlap, the UI becomes unusable.

**Why it happens:** The existing codebase uses inline z-index values (`z-50`) on modals. A SlidePanel at `z-40` would appear behind modals (correct) but also behind the sidebar if the sidebar is `z-30` or higher. Getting the stacking order wrong causes visual overlap, trapped focus, or scroll lock conflicts.

**Consequences:** Admin opens a SlidePanel for order details, then clicks "Confirm Payment" which opens a modal. The modal appears behind the SlidePanel. Or the background scroll lock applied by the SlidePanel is not released when the modal closes, leaving the page frozen.

**Prevention:**
1. Define a z-index scale in the Tailwind config or a constants file:
   - Sidebar: `z-30`
   - SlidePanel: `z-40`
   - Modal backdrop: `z-50`
   - Modal content: `z-50`
   - Toast notifications: `z-[60]`
2. Use a single scroll-lock mechanism (e.g., a `useScrollLock` hook) that is reference-counted: each overlay increments a counter, and scroll is only unlocked when the counter returns to zero.
3. Test the compound case: open SlidePanel -> open modal from within SlidePanel -> close modal -> close SlidePanel. All z-indexes and scroll locks should resolve correctly.
4. Consider migrating existing modals to the SlidePanel pattern incrementally, rather than maintaining two overlay systems long-term.

**Detection:** Open any overlay, then trigger another overlay from within it. If either is visually obscured or the page scrolls behind them, the z-index/scroll-lock design is broken.

**Which phase should address it:** The SlidePanel component phase. Must coordinate with existing modal patterns before deployment.

---

### Pitfall 10: URL Routing Exposes Admin Paths to Non-Admin Users

**What goes wrong:** The migration from tabs to routes means admin pages now have distinct URLs (`/admin/orders`, `/admin/users`, `/admin/analytics`). These URLs are visible in the browser history, can be bookmarked, and can be shared. If the auth guard is not properly applied to the nested route layout, non-admin users can see the admin layout structure (sidebar, page titles) even if data queries fail due to the `enabled: isAuthenticated && user?.role === 'admin'` guard on each query.

**Why it happens:** The current auth guard is in `AdminDashboard.tsx` (lines 84-97): it checks auth and role, then renders the tab content. When splitting into `AdminLayout` + child routes, the guard must be in `AdminLayout` or in a route-level guard, not in each individual page. If forgotten or misplaced, the layout renders for unauthorized users (albeit with empty data).

**Consequences:** Non-admin users see an empty admin interface (sidebar, page structure) which leaks information about the dashboard's structure. In the worst case, a page component that does not have the `enabled` guard on its query exposes data.

**Prevention:**
1. Place the auth guard (role check + redirect) in `AdminLayout` at the top, before rendering the sidebar or `<Outlet />`. This is a single point of enforcement.
2. Remove the redundant `isAuthenticated && user?.role === 'admin'` checks from individual page queries -- they add defense-in-depth but the primary guard must be at the layout level.
3. Use react-router's `loader` or a wrapper component pattern to redirect before any admin UI renders.
4. Test: log out, then navigate directly to `/admin/orders` via the URL bar. You should be redirected to the home page, with no flash of admin layout content.

**Detection:** Open an incognito window and navigate to `/admin/orders`. If any admin UI (sidebar, page title, empty table structure) is visible before redirect, the guard is insufficient.

**Which phase should address it:** Phase 1 (AdminLayout). The auth guard must be the first thing implemented in the layout component.

---

## Minor Pitfalls

Mistakes that cause annoyance but are fixable without major rework.

---

### Pitfall 11: Sidebar Collapses on Mobile but Tab Scrolling UX is Lost

**What goes wrong:** The current horizontal tab bar is scrollable on mobile (`overflow-x-auto`), which works surprisingly well for 14 tabs -- the admin can swipe to find the tab they want. Replacing this with a hamburger-menu sidebar on mobile removes the at-a-glance visibility of all sections. The admin now needs two taps (hamburger + page) instead of one (swipe + tap).

**Why it happens:** Sidebar navigation is a desktop-first pattern. On mobile, sidebars become hamburger menus or bottom drawers, which add navigation depth. The project has a single admin user who may use mobile occasionally.

**Consequences:** Slower mobile navigation. Admin complaints about the redesign being "slower to use" on mobile.

**Prevention:**
1. For mobile, consider a bottom navigation bar or a collapsible sidebar that overlays the content (slide-in drawer from left).
2. Group the 14 pages into categories in the sidebar (e.g., "Orders", "Financial", "Operations", "Settings") to reduce the visual list length.
3. Add a command palette or search shortcut (Ctrl+K) that lets the admin jump to any page by typing its name -- this is faster than any navigation UI for power users.
4. Test mobile UX with the actual admin user before committing to the sidebar pattern on small screens.

**Detection:** Open the admin dashboard on a mobile viewport (375px). Count the taps required to navigate from Orders to Analytics. If it is more than 2 taps, the mobile navigation needs refinement.

**Which phase should address it:** Phase 1 (sidebar component). Mobile behavior should be designed alongside the desktop sidebar, not retrofitted.

---

### Pitfall 12: Bookmark and Deep Link Breakage After URL Structure Change

**What goes wrong:** The admin has bookmarked `https://infinityboost.me/admin` which currently loads the full dashboard with the Orders tab. After migration, `/admin` may redirect to `/admin/orders` (or render an index page), and any old bookmarks to `/admin` may show a different default page or a 404 if the route structure changes. Additionally, if the admin has shared dashboard links with anyone (e.g., a link to the admin page in Discord), those links may break.

**Why it happens:** Changing from a single-route tabbed dashboard (`/admin` with client-side tab state) to a multi-route dashboard (`/admin/orders`, `/admin/services`, etc.) fundamentally changes the URL structure. There is no built-in way for the old URL to know which "tab" the user wanted.

**Consequences:** Minor annoyance for the admin. Old bookmarks go to unexpected pages. If the SPA does not have a catch-all route under `/admin/*`, unrecognized paths may render a blank page or the wrong component.

**Prevention:**
1. Add an index route at `/admin` that redirects to `/admin/orders` (the current default tab): `<Route index element={<Navigate to="orders" replace />} />`.
2. Add a catch-all route under `/admin/*` that also redirects to `/admin/orders`: `<Route path="*" element={<Navigate to="/admin/orders" replace />} />`.
3. Since the old system used no URL-based tab state, there are no existing deep links to specific tabs -- so the migration is clean. Just ensure `/admin` itself keeps working.

**Detection:** Navigate to `https://infinityboost.me/admin` (no subpath). Verify it redirects to `/admin/orders` or renders the orders page.

**Which phase should address it:** Phase 1 (route configuration). Simple redirect rule.

---

### Pitfall 13: CSV Export Triggers Browser Memory Issues with Large Datasets

**What goes wrong:** A new CSV export feature is added for tables (Orders, Transactions, Users). The export fetches all records (not just the current page) and builds a CSV string in memory using `Blob` + `URL.createObjectURL`. For large datasets (1000+ orders with nested booster data), this can cause browser tab memory spikes and potential tab crashes, especially on mobile browsers with limited memory.

**Why it happens:** Client-side CSV generation loads the entire dataset into JavaScript memory, serializes it to a string, then creates a Blob. With nested data (orders have order_boosters, booster details, payment history), a single order can serialize to 500+ bytes. 10,000 orders = 5MB+ in memory, plus the Blob copy.

**Consequences:** Browser tab becomes unresponsive during export. On mobile, the tab may crash. The admin retries, making it worse.

**Prevention:**
1. For the initial implementation, add a reasonable row limit to client-side CSV exports (e.g., max 1000 rows with a warning if the dataset is larger).
2. For large exports, implement a backend endpoint that streams CSV: `GET /api/admin/orders/export?format=csv` with `Content-Disposition: attachment`. The backend generates CSV incrementally and the browser handles the download natively without JavaScript memory allocation.
3. Always call `URL.revokeObjectURL()` immediately after the download link is clicked to free the Blob memory.
4. Flatten nested data before CSV export -- do not try to serialize nested objects into CSV cells.

**Detection:** Export a table with 500+ rows and monitor browser memory in DevTools. If memory spikes by more than 20MB, the export needs optimization.

**Which phase should address it:** The CSV export feature phase. Start with client-side for small datasets, plan backend streaming for large datasets.

---

### Pitfall 14: Inconsistent Page Transition Animations Between Old and New Components

**What goes wrong:** Some migrated pages have smooth transitions (fade-in via the route `<Outlet />`), while pages still being migrated have no transitions. Or the sidebar collapse animation conflicts with the page content transition, causing visual jitter. The admin dashboard looks "half-finished" with inconsistent motion.

**Why it happens:** Animations are added ad-hoc during migration rather than as part of the layout system. One developer adds `transition-all duration-200` to the sidebar, another adds `animate-fadeIn` to a page wrapper, and a third adds no animations. Without a motion design system, the result is inconsistent.

**Consequences:** Dashboard feels unpolished. Minor but noticeable during daily use.

**Prevention:**
1. Define page transition behavior once in the `AdminLayout` around the `<Outlet />`: a simple opacity fade or slide-in is sufficient.
2. Define sidebar collapse animation in the sidebar component, and ensure the content area uses `transition-all` to smoothly adjust its width.
3. Do NOT animate individual page components -- the layout handles transitions.
4. Use `will-change: transform` on the sidebar for GPU-accelerated animations.

**Detection:** Navigate between 3 different admin pages rapidly. If some transitions are smooth and others are instant (or jerky), the animation system is inconsistent.

**Which phase should address it:** Phase 1 (layout and sidebar). Define the animation contract early.

---

## Phase-Specific Warnings

| Phase Topic | Likely Pitfall | Severity | Mitigation |
|-------------|---------------|----------|------------|
| AdminLayout + Sidebar (Phase 1) | Auth guard not in layout; sidebar active state broken; stats cards lost | Critical | Place auth guard first, use NavLink, lift stats query to layout |
| Route Migration (Phase 2+) | Big-bang migration; query cache staleness; modal state loss | Critical | Migrate incrementally, audit invalidation graph, add useBlocker |
| Shared Utils Extraction (prereq) | Duplicated formatters persist; inconsistent formatting | Moderate | Extract before migration, not after |
| DataTable Component | God component absorbing all page patterns | Moderate | Build for tabular pages only, keep API narrow |
| SlidePanel Component | Z-index collision with existing modals; scroll lock conflicts | Moderate | Define z-index scale, use reference-counted scroll lock |
| Recharts Integration | Bundle size bloat on non-chart pages | Moderate | Lazy-load chart pages, verify with bundle analyzer |
| CSV Export | Browser memory issues with large datasets | Minor | Row limit + backend streaming fallback |
| Mobile Sidebar | Regression from scrollable tabs UX | Minor | Design mobile nav alongside desktop, not after |

---

## Cross-Cutting Concern: The Invalidation Dependency Graph

This deserves special emphasis because it affects every phase of the migration. Below is the documented cross-page query invalidation map extracted from the current codebase:

```
BoosterPaysTab mutations invalidate:
  -> admin-booster-earnings
  -> admin-booster-payments
  -> admin-transactions (CROSS-PAGE: TransactionsTab)
  -> admin-transaction-stats (CROSS-PAGE: TransactionsTab)

OrdersTab mutations invalidate:
  -> admin-orders
  -> admin-stats (CROSS-PAGE: StatsTab + AdminLayout stats cards)

BulkImportTab mutations invalidate:
  -> admin-orders (CROSS-PAGE: OrdersTab)

ServicesTab mutations invalidate:
  -> admin-services
  -> services (CROSS-PAGE: public Services page)
  -> admin-bundles
  -> bundles (CROSS-PAGE: public Bundles page)

ApplicationsTab mutations invalidate:
  -> admin-applications
  -> admin-application-stats
  -> admin-advertiser-applications
  -> admin-advertiser-application-stats

AdvertiserPaysTab mutations invalidate:
  -> admin-advertiser-payments
  -> admin-advertiser-earnings

OperationsTab mutations invalidate:
  -> sla-configs
  -> disputes
  -> dispute-stats

WebhooksTab mutations invalidate:
  -> webhooks

UsersTab mutations invalidate:
  -> admin-users
```

Pages with no cross-page invalidation concerns (safe to migrate first):
- ReviewsTab (read-only)
- AnalyticsTab (read-only)
- AuditLogTab (read-only)
- WebhooksTab (self-contained invalidation)
- UsersTab (self-contained invalidation)

Pages with cross-page invalidation (migrate with extra care):
- BoosterPaysTab (invalidates TransactionsTab data)
- OrdersTab (invalidates stats)
- BulkImportTab (invalidates OrdersTab data)
- ServicesTab (invalidates public pages)

**Recommendation:** Migrate the read-only and self-contained tabs first (ReviewsTab, AnalyticsTab, AuditLogTab, WebhooksTab, UsersTab). These are lowest risk. Then migrate the cross-page-dependent tabs with explicit freshness testing.

---

## Sources

- [Common Mistakes in React Admin Dashboards](https://dev.to/vaibhavg/common-mistakes-in-react-admin-dashboards-and-how-to-avoid-them-1i70) -- general dashboard pitfalls
- [Pitfalls of React Query](https://nickb.dev/blog/pitfalls-of-react-query/) -- query invalidation timing issues
- [Recharts Performance Guide](https://recharts.github.io/en-US/guide/performance/) -- SVG rendering limitations with large datasets
- [Recharts large data issue #1146](https://github.com/recharts/recharts/issues/1146) -- documented performance problems
- [Incremental vs Big Bang Migration](https://medium.com/@navidbarsalari/%EF%B8%8F-incremental-vs-big-bang-migration-choosing-the-right-path-for-your-product-498521839a4d) -- migration strategy risks
- [React Router v7 Layouts](https://reactrouter.com/start/framework/routing) -- nested layout and Outlet patterns
- Direct codebase analysis of all 14 admin tabs, 37 query keys, 51 invalidateQueries calls, 12+ modals, and 5+ duplicated utility functions
