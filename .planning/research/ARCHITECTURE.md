# Architecture Patterns: Admin Dashboard Redesign

**Domain:** React SPA admin dashboard restructure (tab navigation -> sidebar + URL routing)
**Researched:** 2026-02-05
**Confidence:** HIGH (verified against existing codebase + react-router v7 documentation)

---

## Executive Summary

The current admin dashboard is a single-route shell (`/admin`) that manages 14 tab components through `useState`. This architecture has scaling issues: no shareable URLs per section, no browser back/forward navigation between tabs, and all 14 tab components are imported eagerly by the shell. The redesign replaces this with react-router v7 nested routes under an `AdminLayout` component that provides sidebar navigation, a top bar, and an `<Outlet />` content area. Each tab becomes a lazy-loaded routed page. Shared UI components (DataTable, SlidePanel, ConfirmAction) replace the duplicated table/modal patterns found across all 14 current tab files.

---

## Current Architecture (As-Is)

### Component Hierarchy

```
App.tsx
  <Routes>
    <Route path="/" element={<Layout />}>       // Layout.tsx: header + footer + <Outlet />
      <Route path="admin" element={<AdminDashboard />} />  // single route
    </Route>
  </Routes>

AdminDashboard.tsx (173 lines)
  useState<AdminTab>('orders')     // client-side tab state
  useQuery(['admin-stats'])        // stats always fetched
  {activeTab === 'orders' && <OrdersTab />}     // conditional render (14x)
  {activeTab === 'services' && <ServicesTab />}
  ... (12 more)
```

### Current File Structure

```
frontend/src/
  pages/
    AdminDashboard.tsx              # shell (173 lines)
    admin/
      tabs/
        OrdersTab.tsx               # 487 lines, 5 mutations, 2 modals
        ServicesTab.tsx              # 973 lines, 10 mutations, 5 modals
        TransactionsTab.tsx         # 161 lines, read-only
        BoosterPaysTab.tsx          # 616 lines, 6 mutations, 2 modals
        AdvertiserPaysTab.tsx       # 281 lines, 3 mutations, 1 modal
        ApplicationsTab.tsx         # ~300 lines, 2 mutations, 1 modal
        ReviewsTab.tsx              # ~200 lines, read-only
        AnalyticsTab.tsx            # 340 lines, read-only
        OperationsTab.tsx           # ~500 lines, multiple sections
        AuditLogTab.tsx             # ~100 lines, pagination
        WebhooksTab.tsx             # ~200 lines, CRUD
        BulkImportTab.tsx           # ~100 lines, file upload
        UsersTab.tsx                # 255 lines, 3 mutations, 1 modal
        StatsTab.tsx                # 49 lines (receives props from parent)
```

### Problems with Current Architecture

| Problem | Impact |
|---------|--------|
| No URL routing per section | Cannot bookmark, share, or link to specific admin pages |
| No browser navigation | Back/forward buttons do not work between tabs |
| All tabs eagerly loaded | AdminDashboard imports all 14 tabs, defeating code splitting |
| Duplicated table markup | 9 of 14 tabs contain hand-written `<table>` with identical patterns |
| Duplicated modal patterns | 13 modal dialogs across tabs, all with similar overlay + card + form structure |
| StatsTab prop drilling | StatsTab receives `statsData` and `isLoading` props from parent shell |
| No shared detail view pattern | Some tabs use modals for details, some use inline expansion |
| Auth guard duplicated | Every tab checks `isAuthenticated && user?.role === 'admin'` in its queries |

---

## Recommended Architecture (To-Be)

### Routing Structure

Using react-router v7 nested `<Route>` declarations (matching the existing declarative pattern in `App.tsx`, NOT `createBrowserRouter`):

```tsx
// App.tsx - modified admin section
<Route path="admin" element={<AdminLayout />}>
  <Route index element={<CommandCenter />} />
  <Route path="orders" element={<OrdersPage />} />
  <Route path="users" element={<UsersPage />} />
  <Route path="services" element={<ServicesPage />} />
  <Route path="transactions" element={<TransactionsPage />} />
  <Route path="payments">
    <Route path="booster" element={<BoosterPaysPage />} />
    <Route path="advertiser" element={<AdvertiserPaysPage />} />
  </Route>
  <Route path="applications" element={<ApplicationsPage />} />
  <Route path="reviews" element={<ReviewsPage />} />
  <Route path="analytics" element={<AnalyticsPage />} />
  <Route path="operations" element={<OperationsPage />} />
  <Route path="audit" element={<AuditLogPage />} />
  <Route path="webhooks" element={<WebhooksPage />} />
  <Route path="import" element={<BulkImportPage />} />
  <Route path="stats" element={<StatsPage />} />
</Route>
```

**Key decisions:**

1. **Declarative `<Route>` approach** -- The codebase already uses `<Routes>` + `<Route>` in App.tsx. Do NOT migrate to `createBrowserRouter` in this milestone. That is a separate concern.
2. **`AdminLayout` as layout route** -- Uses `<Outlet />` to render child pages, identical to how `Layout.tsx` already works for the top-level site.
3. **Nested `/payments/booster` and `/payments/advertiser`** -- Groups related payment views under a common prefix without requiring a layout route for the payment group (no shared UI between them).
4. **No `:id` detail routes in initial scope** -- Order detail, user detail etc. will use SlidePanel overlays within their pages. Deep-link routes (`/admin/orders/:id`) can be added in a future milestone.
5. **`index` route for CommandCenter** -- `/admin` renders the command center landing page (stats dashboard).

### Component Hierarchy

```
Layout.tsx (existing, unchanged)
  <Outlet /> renders:
    AdminLayout.tsx (NEW - admin-specific layout)
      AdminSidebar.tsx (NEW)
        SidebarNavGroup (groups: Core, Payments, Operations, System)
        SidebarNavItem (active state via NavLink)
      AdminTopbar.tsx (NEW)
        Page title (derived from route)
        Quick actions (user avatar)
      <main> content area
        <Outlet /> renders:
          CommandCenter.tsx (NEW - /admin index)
          OrdersPage.tsx (RENAMED from OrdersTab.tsx, refactored)
            DataTable (NEW shared component)
            SlidePanel (NEW, replaces modal for order detail)
          UsersPage.tsx (RENAMED from UsersTab.tsx, refactored)
            DataTable
            ConfirmAction (NEW, replaces window.confirm)
          ... (other pages)
```

### Important: AdminLayout sits INSIDE the existing Layout

The existing `Layout.tsx` renders the site header, footer, and site-wide nav. The admin layout is a child of this layout -- the admin sidebar and topbar are additional chrome within the main content area. This means:

- The site header/footer remain visible
- Mobile navigation for the site still works
- Admin-specific navigation is in the sidebar, not the site header

```
+----------------------------------------------------+
| Site Header (Layout.tsx)              [Nav] [User]  |
+----------------------------------------------------+
| AdminTopbar (page title, quick actions)             |
+----------+-----------------------------------------+
| Sidebar  |  Content Area (<Outlet />)               |
| - Orders |                                          |
| - Users  |  <CommandCenter /> or <OrdersPage /> etc |
| - ...    |                                          |
|          |                                          |
+----------+-----------------------------------------+
| Site Footer (Layout.tsx)                            |
+----------------------------------------------------+
```

---

## New Shared Components

### 1. AdminLayout

**Purpose:** Admin-specific layout with sidebar, topbar, and content outlet.
**Location:** `frontend/src/components/admin/AdminLayout.tsx`

```
AdminLayout
  Props: none (uses context/hooks internally)
  Auth: Redirects non-admin users (consolidates auth guard from all tabs)
  Layout: flex row with sidebar + main content
  State: sidebar collapsed/expanded (persisted to localStorage)
```

**API sketch:**

```tsx
function AdminLayout() {
  const { user, isAuthenticated } = useAuth()
  const [sidebarCollapsed, setSidebarCollapsed] = useState(
    () => localStorage.getItem('admin-sidebar-collapsed') === 'true'
  )

  if (!isAuthenticated) return <Navigate to="/" replace />
  if (user?.role !== 'admin') return <Navigate to="/" replace />

  return (
    <div className="flex min-h-[calc(100vh-8rem)]">
      <AdminSidebar collapsed={sidebarCollapsed} onToggle={() => {...}} />
      <div className="flex-1 flex flex-col min-w-0">
        <AdminTopbar onToggleSidebar={() => {...}} />
        <main className="flex-1 p-6 overflow-auto">
          <Suspense fallback={<PageLoader />}>
            <Outlet />
          </Suspense>
        </main>
      </div>
    </div>
  )
}
```

**Auth consolidation:** Currently every single tab component independently checks `isAuthenticated && user?.role === 'admin'` in its `useQuery` enabled flags AND the `AdminDashboard.tsx` shell has its own auth check. With `AdminLayout` as the route element, auth is checked once at the layout level. Child pages can remove their auth checks from query enabled flags since the layout guarantees the user is an authenticated admin.

**`min-h-[calc(100vh-8rem)]`:** The site header is `h-16` (4rem) and the footer adds approximately another 4rem. The admin layout fills the remaining viewport height. This keeps the footer visible on short-content pages while allowing scrolling on long-content pages.

### 2. AdminSidebar

**Purpose:** Persistent sidebar navigation with grouped links and active state.
**Location:** `frontend/src/components/admin/AdminSidebar.tsx`

```
AdminSidebar
  Props:
    collapsed: boolean
    onToggle: () => void
  Features:
    - Navigation groups (Core, Payments, Operations, System)
    - Active route highlighting via NavLink (react-router v7)
    - Collapsible on desktop (240px -> 64px icon-only)
    - Slide-over on mobile (< md breakpoint)
    - Badge counts for pending items (optional future enhancement)
```

**Navigation groups:**

```
Core
  - Command Center  (/admin)          [chart icon]
  - Orders          (/admin/orders)   [inbox icon]
  - Users           (/admin/users)    [users icon]
  - Services        (/admin/services) [grid icon]

Payments
  - Transactions    (/admin/transactions)       [receipt icon]
  - Booster Pays    (/admin/payments/booster)   [coins icon]
  - Advertiser Pays (/admin/payments/advertiser) [banknotes icon]

Operations
  - Applications    (/admin/applications) [file icon]
  - Reviews         (/admin/reviews)      [star icon]
  - Analytics       (/admin/analytics)    [chart-bar icon]
  - Operations/SLA  (/admin/operations)   [settings icon]

System
  - Audit Log       (/admin/audit)    [scroll icon]
  - Webhooks        (/admin/webhooks) [link icon]
  - Import          (/admin/import)   [upload icon]
  - Stats           (/admin/stats)    [table icon]
```

**Active state detection using NavLink:** react-router v7 provides `NavLink` with built-in active state handling:

```tsx
import { NavLink } from 'react-router'

<NavLink
  to="/admin/orders"
  end={false}
  className={({ isActive }) =>
    `flex items-center gap-3 px-3 py-2 rounded-lg transition-colors ${
      isActive
        ? 'bg-midnight-purple/40 text-wow-gold border-l-2 border-wow-gold'
        : 'text-gray-400 hover:text-white hover:bg-wow-accent'
    }`
  }
>
  <OrdersIcon className="w-5 h-5" />
  {!collapsed && <span>Orders</span>}
</NavLink>
```

**Special case for Command Center:** The `index` route at `/admin` requires the `end` prop on its NavLink so it only matches when the path is exactly `/admin`, not all `/admin/*` routes:

```tsx
<NavLink to="/admin" end className={...}>
  Command Center
</NavLink>
```

### 3. AdminTopbar

**Purpose:** Page header with title and contextual actions.
**Location:** `frontend/src/components/admin/AdminTopbar.tsx`

```
AdminTopbar
  Props:
    onToggleSidebar: () => void    // hamburger button for mobile
  Features:
    - Page title derived from current route (via useLocation or route metadata)
    - Mobile sidebar toggle button (visible < md)
    - Minimal: just title + toggle. No breadcrumbs in v1 (keep simple).
```

**Route-to-title mapping:**

```tsx
const ROUTE_TITLES: Record<string, string> = {
  '/admin': 'Command Center',
  '/admin/orders': 'Orders',
  '/admin/users': 'Users',
  '/admin/services': 'Services',
  '/admin/transactions': 'Transactions',
  '/admin/payments/booster': 'Booster Payments',
  '/admin/payments/advertiser': 'Advertiser Payments',
  '/admin/applications': 'Applications',
  '/admin/reviews': 'Reviews',
  '/admin/analytics': 'Analytics',
  '/admin/operations': 'Operations',
  '/admin/audit': 'Audit Log',
  '/admin/webhooks': 'Webhooks',
  '/admin/import': 'Bulk Import',
  '/admin/stats': 'Stats',
}
```

### 4. DataTable

**Purpose:** Reusable sortable table replacing 9+ hand-written tables.
**Location:** `frontend/src/components/admin/DataTable.tsx`

**Props:**

```tsx
interface Column<T> {
  key: string
  header: string
  render: (row: T) => ReactNode
  width?: string                    // Tailwind width class (e.g., 'w-32')
  headerClassName?: string          // Additional header styles
}

interface DataTableProps<T> {
  columns: Column<T>[]
  data: T[]
  isLoading?: boolean
  emptyMessage?: string
  onRowClick?: (row: T) => void     // opens SlidePanel or navigates
  rowClassName?: (row: T) => string // conditional row styling (e.g., banned users)
  keyExtractor: (row: T) => string
  // Pagination (optional)
  pagination?: {
    page: number
    pageSize: number
    total: number
    onPageChange: (page: number) => void
  }
}
```

**Rendering behavior:**
- Renders a styled `<table>` matching the existing Tailwind patterns (gray-400 headers, gray-700 borders, gray-800 row borders)
- Loading state shows a centered "Loading..." text (matching current tab patterns)
- Empty state shows `emptyMessage` centered in full-width colspan
- `onRowClick` makes rows clickable with `cursor-pointer` and `hover:bg-wow-accent` styles
- Horizontal scroll on overflow (`overflow-x-auto` wrapper) for mobile

**What DataTable does NOT do:** Client-side sorting, client-side filtering, column visibility toggling, column reordering, drag-and-drop. This is a **presentation component** that receives data and renders rows. Each page owns its own filtering/sorting UI above the table and passes filtered data to DataTable.

**Replaces the duplicated table pattern in:** OrdersTab, UsersTab, TransactionsTab, BoosterPaysTab (2 tables), AdvertiserPaysTab (2 tables), ApplicationsTab, ReviewsTab, AuditLogTab, and OperationsTab.

**Usage example (Orders page):**

```tsx
const columns: Column<Order>[] = [
  {
    key: 'order_number',
    header: 'Order',
    render: (order) => <span className="font-mono">{order.order_number}</span>,
  },
  {
    key: 'customer',
    header: 'Customer',
    render: (order) => (
      <div className="flex items-center space-x-2">
        {order.customer_discord_avatar && (
          <img src={order.customer_discord_avatar} className="w-6 h-6 rounded-full" />
        )}
        <span>{order.customer_discord_username || 'Unknown'}</span>
      </div>
    ),
  },
  // ... more columns
]

<DataTable
  columns={columns}
  data={orders}
  isLoading={ordersLoading}
  emptyMessage="No orders found"
  keyExtractor={(order) => order.id}
  onRowClick={(order) => setSelectedOrder(order)}
/>
```

### 5. SlidePanel

**Purpose:** Right-sliding panel for detail views, replacing modals for entity inspection.
**Location:** `frontend/src/components/admin/SlidePanel.tsx`

**Props:**

```tsx
interface SlidePanelProps {
  open: boolean
  onClose: () => void
  title: string
  subtitle?: string
  width?: 'sm' | 'md' | 'lg' | 'xl'  // default 'md'
  children: ReactNode
  footer?: ReactNode                     // sticky bottom actions bar
}

// Width mapping:
// sm = 'max-w-sm'  (384px)
// md = 'max-w-md'  (448px)
// lg = 'max-w-lg'  (512px)
// xl = 'max-w-xl'  (576px)
```

**Behavior:**
- Slides in from right edge using `transform: translateX(100%) -> translateX(0)`
- Semi-transparent overlay (`bg-black/50`) dims content behind
- Closes on overlay click, Escape key press
- Focus trapped inside panel (use `onKeyDown` for Escape, overlay `onClick` for backdrop)
- Header is sticky at top with title + close button
- Footer is sticky at bottom (for save/cancel buttons)
- Body scrolls independently
- CSS transition: `transition-transform duration-300 ease-in-out`

**Rendering approach:**

```tsx
function SlidePanel({ open, onClose, title, subtitle, width = 'md', children, footer }: SlidePanelProps) {
  if (!open) return null

  const widthClass = { sm: 'max-w-sm', md: 'max-w-md', lg: 'max-w-lg', xl: 'max-w-xl' }[width]

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      {/* Backdrop */}
      <div className="absolute inset-0 bg-black/50" onClick={onClose} />

      {/* Panel */}
      <div className={`relative ${widthClass} w-full bg-wow-card border-l border-midnight-purple/30 flex flex-col animate-slide-in-right`}>
        {/* Header */}
        <div className="flex items-center justify-between p-4 border-b border-midnight-purple/20">
          <div>
            <h2 className="text-lg font-bold">{title}</h2>
            {subtitle && <p className="text-sm text-gray-400">{subtitle}</p>}
          </div>
          <button onClick={onClose} className="p-2 hover:bg-wow-accent rounded">
            {/* X icon */}
          </button>
        </div>

        {/* Body (scrollable) */}
        <div className="flex-1 overflow-y-auto p-4">
          {children}
        </div>

        {/* Footer (optional, sticky) */}
        {footer && (
          <div className="p-4 border-t border-midnight-purple/20">
            {footer}
          </div>
        )}
      </div>
    </div>
  )
}
```

**New CSS animation needed in `index.css`:**

```css
@keyframes slide-in-right {
  from { transform: translateX(100%); }
  to { transform: translateX(0); }
}
.animate-slide-in-right {
  animation: slide-in-right 0.3s ease-out forwards;
}
```

**When to use SlidePanel vs keep existing Modal:**
- **SlidePanel:** Viewing order details (order info + timeline + booster assignment + payment history), viewing user profile details, webhook delivery log
- **Keep as Modal:** "Confirm Payment" form (focused single action), "Ban User" confirmation (destructive action), "Assign Booster" picker (single selection), "Set Price" form (single field)

The decision is based on content complexity: if the detail view has multiple sections or scrollable content, use SlidePanel. If it is a focused single-action form, keep a modal.

### 6. ConfirmAction

**Purpose:** Replaces `window.confirm()` calls with a styled confirmation dialog.
**Location:** `frontend/src/components/admin/ConfirmAction.tsx`

**Props:**

```tsx
interface ConfirmActionProps {
  open: boolean
  onConfirm: () => void
  onCancel: () => void
  title: string
  message: string
  confirmLabel?: string               // default "Confirm"
  confirmVariant?: 'danger' | 'primary'  // default 'primary'
  isLoading?: boolean
}
```

**Replaces:** The 4 instances of `window.confirm()`:
- `UsersTab.tsx` line 182: delete user confirmation
- `ServicesTab.tsx` line 308: delete service confirmation
- `ServicesTab.tsx` line ~400: delete bundle confirmation (similar pattern)

**This is a small component (~40 lines).** It renders a centered modal with title, message, and two buttons (Cancel + Confirm). The `danger` variant uses `bg-red-600` for the confirm button.

### 7. CommandCenter

**Purpose:** Admin landing page at `/admin` with key metrics and quick actions.
**Location:** `frontend/src/pages/admin/CommandCenter.tsx`

**Content:**
- Stats grid (moved from current AdminDashboard.tsx lines 112-133: Total Orders, Today, Pending, Server Revenue)
- Quick action cards linking to key sections (Pending Orders, Open Applications, Unpaid Boosters)
- The `useQuery(['admin-stats'])` call moves from AdminDashboard.tsx into CommandCenter

**Absorbs:** The stats query and stats grid currently in `AdminDashboard.tsx`. The separate `StatsPage` (renamed from StatsTab) becomes a detailed stats breakdown page. CommandCenter shows high-level KPIs only.

---

## Data Flow Changes

### Before (Tab Architecture)

```
AdminDashboard.tsx
  - Fetches admin-stats (useQuery)
  - Passes statsData to StatsTab as props
  - All other tabs fetch their own data independently
  - Each tab checks auth in useQuery enabled flag
  - Modal state managed per-tab with useState
```

### After (Page Architecture)

```
AdminLayout.tsx
  - Auth check (once, at layout level)
  - AdminSidebar reads useLocation() for active state
  - <Outlet /> renders current page

CommandCenter.tsx (/admin)
  - Fetches admin-stats (moved from shell)
  - Self-contained, no prop drilling

OrdersPage.tsx (/admin/orders)
  - Fetches admin-orders (same useQuery as before)
  - Removes enabled: isAuthenticated && user?.role === 'admin' from queries
  - Uses DataTable instead of inline <table>
  - SlidePanel for order detail view

StatsPage.tsx (/admin/stats)
  - Fetches own stats data (no more prop drilling from parent)
  - Self-contained
```

### Query Key Strategy (Unchanged)

The existing `queryKey` patterns and `invalidateQueries` calls work correctly after migration because:
- TanStack Query's `QueryClient` is global (provided above the router in `main.tsx`)
- Query keys like `['admin-orders']` are string-based, not component-bound
- Cross-page invalidation (e.g., completing an order invalidates `['admin-stats']`) works because both pages share the same `QueryClient`

No changes needed to the query/mutation layer. This is a UI structure change, not a data layer change.

### Auth Guard Consolidation

**Before:** 14 tabs each contain `enabled: isAuthenticated && user?.role === 'admin'` on every query (approximately 40+ instances).

**After:** `AdminLayout` guards the entire admin section. Child page queries simplify:

```tsx
// Before (in every tab):
const { data } = useQuery({
  queryKey: ['admin-orders'],
  queryFn: () => ordersApi.list(...),
  enabled: isAuthenticated && user?.role === 'admin',  // duplicated everywhere
})

// After (in routed pages, AdminLayout guarantees admin access):
const { data } = useQuery({
  queryKey: ['admin-orders'],
  queryFn: () => ordersApi.list(...),
  // No enabled guard needed
})
```

Recommendation: remove the auth checks from `enabled` during page migration to keep code clean. The AdminLayout redirect is the canonical auth boundary.

---

## File/Directory Structure (Proposed)

```
frontend/src/
  components/
    admin/                          # NEW directory for admin-specific shared components
      AdminLayout.tsx               # Layout with sidebar + topbar + outlet
      AdminSidebar.tsx              # Sidebar navigation
      AdminTopbar.tsx               # Page title + quick actions
      DataTable.tsx                 # Reusable table component
      SlidePanel.tsx                # Slide-in detail panel
      ConfirmAction.tsx             # Confirmation dialog
    Layout.tsx                      # UNCHANGED (site-wide layout)
    GroupComposition.tsx            # UNCHANGED (used by OrdersPage)
    ... (other existing components)

  pages/
    admin/
      CommandCenter.tsx             # NEW - /admin index page
      OrdersPage.tsx                # MIGRATED from tabs/OrdersTab.tsx
      UsersPage.tsx                 # MIGRATED from tabs/UsersTab.tsx
      ServicesPage.tsx              # MIGRATED from tabs/ServicesTab.tsx
      TransactionsPage.tsx          # MIGRATED from tabs/TransactionsTab.tsx
      BoosterPaysPage.tsx           # MIGRATED from tabs/BoosterPaysTab.tsx
      AdvertiserPaysPage.tsx        # MIGRATED from tabs/AdvertiserPaysTab.tsx
      ApplicationsPage.tsx          # MIGRATED from tabs/ApplicationsTab.tsx
      ReviewsPage.tsx               # MIGRATED from tabs/ReviewsTab.tsx
      AnalyticsPage.tsx             # MIGRATED from tabs/AnalyticsTab.tsx
      OperationsPage.tsx            # MIGRATED from tabs/OperationsTab.tsx
      AuditLogPage.tsx              # MIGRATED from tabs/AuditLogTab.tsx
      WebhooksPage.tsx              # MIGRATED from tabs/WebhooksTab.tsx
      BulkImportPage.tsx            # MIGRATED from tabs/BulkImportTab.tsx
      StatsPage.tsx                 # MIGRATED from tabs/StatsTab.tsx (now self-contained)
      tabs/                         # DELETED after migration complete
    AdminDashboard.tsx              # DELETED (replaced by AdminLayout + CommandCenter)
```

### Migration Path for Each Tab -> Page

Each tab becomes a page with minimal changes in the first pass:

1. **Copy** file from `tabs/OrdersTab.tsx` to `admin/OrdersPage.tsx`
2. **Rename** exported function from `OrdersTab` to `OrdersPage` (default export)
3. **Remove** auth-related `enabled` flags from queries
4. **Fix** relative imports (depth changes from `../../../` to `../../`)
5. **Verify** it renders correctly under the new route
6. **Done** -- functional parity achieved

DataTable adoption and SlidePanel integration happen in subsequent passes after all pages are routed and verified.

---

## Build Order (Dependency Chain)

This is the critical path -- what must exist before what.

### Phase 1: Layout Foundation (Must Be First)

```
1. AdminLayout.tsx      -- the layout shell (sidebar + topbar + outlet)
2. AdminSidebar.tsx     -- navigation component
3. AdminTopbar.tsx      -- page header
4. CommandCenter.tsx    -- index page (absorbs stats from old shell)
5. App.tsx route changes -- nested routes under <AdminLayout />
6. Tab-to-Page renames  -- all 14 tabs moved to pages/admin/ as *Page.tsx
```

**Why first:** Nothing else works without the layout and routing. All other changes depend on this being in place.

**Atomic migration strategy:** Steps 1-6 must be done together. The old `AdminDashboard.tsx` is deleted and replaced by `AdminLayout` + `CommandCenter` + 14 routed pages. To avoid a broken state:

1. Build AdminLayout, AdminSidebar, AdminTopbar as new files
2. Build CommandCenter as a new file
3. Copy all 14 tabs to new page files with minimal changes (rename export, fix imports)
4. Update App.tsx routing in a single commit
5. Delete AdminDashboard.tsx and tabs/ directory

**All lazy loaded:** Continue the existing pattern from App.tsx:

```tsx
const AdminLayout = lazy(() => import('./components/admin/AdminLayout'))
const CommandCenter = lazy(() => import('./pages/admin/CommandCenter'))
const OrdersPage = lazy(() => import('./pages/admin/OrdersPage'))
// ... etc
```

### Phase 2: Shared Components

```
7. DataTable.tsx        -- reusable table
8. SlidePanel.tsx       -- slide-in detail panel
9. ConfirmAction.tsx    -- confirmation dialog
10. CSS additions       -- slide-in-right animation in index.css
```

**Why second:** These are consumed by the page refactors in Phase 3. They are pure UI components with no routing dependencies, but they must exist before pages can adopt them.

### Phase 3: Page Refactoring (Incremental, Per-Page)

Adopt shared components into each page. Order by complexity and impact:

```
11. TransactionsPage    -- simplest (read-only, single table) -- validate DataTable pattern
12. ReviewsPage         -- simple (read-only, single table)
13. AuditLogPage        -- simple (read-only, pagination)
14. BulkImportPage      -- simple (no table)
15. StatsPage           -- simple (make self-contained, remove prop dependency)
16. WebhooksPage        -- moderate (CRUD, DataTable + modal)
17. UsersPage           -- moderate (DataTable + ConfirmAction for delete)
18. AdvertiserPaysPage  -- moderate (2 tables -> 2 DataTables)
19. ApplicationsPage    -- moderate (2 sections: booster + advertiser)
20. BoosterPaysPage     -- complex (3 sections, 6 mutations, SlidePanel for payment)
21. OrdersPage          -- complex (DataTable + SlidePanel for detail + modals)
22. OperationsPage      -- complex (SLA + disputes + shifts, multiple sections)
23. AnalyticsPage       -- complex (charts, may skip DataTable, keep as-is)
24. ServicesPage        -- most complex (973 lines, grid layout, not table-based)
```

**Why this order:** Start with the simplest read-only pages to validate the DataTable component works correctly, then progress to pages with mutations and modals. ServicesPage is last because it uses a card grid layout (not a table), so DataTable does not apply directly.

### Phase 4: Cleanup

```
25. Delete empty tabs/ directory
26. Remove AdminDashboard.tsx
27. Verify all lazy imports resolve correctly
28. Verify no dead code remains
```

---

## Responsive Design Strategy

### Desktop (>= 1024px / lg breakpoint)

```
+----------+------------------------------------------+
| Sidebar  |  Content (DataTable, forms, charts)       |
| 240px    |  flex-1                                   |
| expanded |                                          |
+----------+------------------------------------------+
```

Sidebar is 240px expanded, collapsible to 64px (icon-only) via user toggle. Collapsed state persisted to `localStorage`.

### Tablet (768px - 1023px / md breakpoint)

```
+------+----------------------------------------------+
| 64px |  Content                                      |
| icons|  (sidebar collapsed by default)               |
| only |                                              |
+------+----------------------------------------------+
```

Sidebar auto-collapses to icon-only on medium screens. Hover or click to temporarily expand.

### Mobile (< 768px / sm breakpoint)

```
+------------------------------------------------+
| [=] Command Center                              |
+------------------------------------------------+
| Content (full width)                            |
| DataTable scrolls horizontally                  |
+------------------------------------------------+

Sidebar: slide-over overlay, triggered by hamburger [=]
```

- Sidebar is hidden by default
- Hamburger button in AdminTopbar reveals sidebar as a slide-over with `z-50`
- Backdrop overlay behind sidebar
- Sidebar closes on navigation (click a link) or backdrop click
- DataTable wraps in `overflow-x-auto` for horizontal scrolling

**Implementation:** AdminLayout manages `mobileSidebarOpen` state. AdminSidebar receives `mobile` prop to control fixed positioning vs static layout.

---

## Patterns to Follow

### Pattern 1: Layout Route with Outlet (Existing Pattern)

The codebase already uses this pattern. `Layout.tsx` renders `<Outlet />` for child routes. `AdminLayout.tsx` does the same thing one level deeper.

```tsx
// App.tsx
<Route path="/" element={<Layout />}>
  <Route path="admin" element={<AdminLayout />}>
    <Route index element={<CommandCenter />} />
    <Route path="orders" element={<OrdersPage />} />
  </Route>
</Route>
```

### Pattern 2: NavLink for Active State (react-router v7)

Use `NavLink` instead of `Link` + manual `useLocation()` matching:

```tsx
import { NavLink } from 'react-router'

<NavLink
  to="/admin/orders"
  className={({ isActive }) =>
    isActive ? 'bg-midnight-purple/40 text-wow-gold' : 'text-gray-400 hover:text-white'
  }
>
  Orders
</NavLink>
```

`NavLink` is exported from `react-router` (not `react-router-dom`) in v7, consistent with how the existing codebase imports `Link`, `Outlet`, `Navigate`, `useNavigate`, and `useSearchParams` from `react-router`.

### Pattern 3: Lazy Loading Pages (Existing Pattern)

The existing App.tsx already uses `lazy()` for all pages. Continue this pattern:

```tsx
const CommandCenter = lazy(() => import('./pages/admin/CommandCenter'))
const OrdersPage = lazy(() => import('./pages/admin/OrdersPage'))
```

This achieves what the current architecture fails to do: code splitting per admin section. Currently all 14 tab components are eagerly imported by `AdminDashboard.tsx`.

### Pattern 4: Consistent Page Structure

Every admin page should follow the same layout convention:

```tsx
export default function OrdersPage() {
  // 1. Hooks (queries, mutations, local state)
  const { data, isLoading } = useQuery(...)
  const [selectedOrder, setSelectedOrder] = useState<Order | null>(null)

  // 2. Derived data
  const orders = data?.data?.orders || []

  // 3. Render
  return (
    <div className="space-y-6">
      {/* Page header with title + filter controls */}
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Orders</h1>
        <div className="flex gap-2">{/* filters, action buttons */}</div>
      </div>

      {/* Main content */}
      <DataTable columns={...} data={orders} isLoading={isLoading} />

      {/* Overlays (SlidePanel, modals) */}
      <SlidePanel open={!!selectedOrder} onClose={() => setSelectedOrder(null)}>
        {/* order detail content */}
      </SlidePanel>
    </div>
  )
}
```

### Pattern 5: SVG Icons as Components

The sidebar needs icons. Instead of adding an icon library dependency, define small SVG icon components:

```tsx
// components/admin/icons.tsx
export function OrdersIcon({ className }: { className?: string }) {
  return (
    <svg className={className} fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M2.25 13.5h3.86a2.25 ..." />
    </svg>
  )
}
```

This avoids adding a new dependency (like `lucide-react` or `heroicons`) to the project. The existing codebase uses inline SVGs throughout. If a future milestone adds an icon library, these can be swapped.

---

## Anti-Patterns to Avoid

### Anti-Pattern 1: Admin Context Provider

**Do NOT create an `AdminContext` that wraps all admin pages.** The queries already work through TanStack Query's global QueryClient. Adding a context that fetches admin-wide data (stats, user list, etc.) and passes it down creates unnecessary coupling and re-render cascading.

**Instead:** Each page fetches what it needs. Shared data (like the booster list used by both OrdersPage and OperationsPage) uses the same `queryKey` and TanStack Query deduplicates automatically.

### Anti-Pattern 2: Replacing All Modals with SlidePanel

**Do NOT convert every modal to a SlidePanel.** Modals are correct for:
- Confirmation dialogs (delete, ban, cancel)
- Quick single-form interactions (record payment, assign booster)
- The `window.confirm()` replacements (use ConfirmAction)

SlidePanel is for:
- Comprehensive entity views (order detail with timeline, customer history)
- Multi-section edit forms
- List-within-list views (webhook deliveries)

### Anti-Pattern 3: createBrowserRouter Migration

**Do NOT switch from declarative `<Routes>` to `createBrowserRouter` in this milestone.** The entire codebase uses the declarative approach. Mixing paradigms creates confusion. If `createBrowserRouter` is desired, it is a separate milestone that touches ALL routes, not just admin.

### Anti-Pattern 4: Shared Filter State Across Pages

**Do NOT use URL search params or context to share filter state between admin pages.** Each page is independent. When navigating from Orders to Users and back, each page manages its own filters via `useState`. If URL persistence of filters is desired (e.g., `/admin/orders?status=pending`), implement that per-page with `useSearchParams`, not globally.

### Anti-Pattern 5: Over-Abstracting DataTable

**Do NOT build a DataTable that handles its own data fetching, sorting, filtering, and pagination.** That is a full-featured data grid library (use TanStack Table if needed). Our DataTable is a **presentation component**: it receives data and renders rows. The page component handles fetching, filtering, and pagination.

### Anti-Pattern 6: Rendering Sidebar Outside Layout

**Do NOT render the sidebar at the App.tsx level or inside Layout.tsx.** The sidebar is admin-specific. It belongs inside `AdminLayout.tsx` so it only appears on admin routes. Other dashboards (Booster, Advertiser) have their own layouts.

---

## Integration Points with Existing Code

### Files Modified

| File | Change |
|------|--------|
| `App.tsx` | Replace `<Route path="admin" element={<AdminDashboard />} />` with nested routes under `<AdminLayout />`. Add lazy imports for all admin pages. |
| `index.css` | Add `.animate-slide-in-right` keyframe animation for SlidePanel |

### Files Deleted

| File | Replaced By |
|------|-------------|
| `AdminDashboard.tsx` | `AdminLayout.tsx` + `CommandCenter.tsx` |
| `tabs/OrdersTab.tsx` | `pages/admin/OrdersPage.tsx` |
| `tabs/UsersTab.tsx` | `pages/admin/UsersPage.tsx` |
| ... (all 14 tab files) | ... (corresponding Page files) |

### Files Created

| File | Purpose | Approximate Lines |
|------|---------|-------------------|
| `components/admin/AdminLayout.tsx` | Layout shell | ~60 |
| `components/admin/AdminSidebar.tsx` | Navigation sidebar | ~150 |
| `components/admin/AdminTopbar.tsx` | Page title bar | ~40 |
| `components/admin/DataTable.tsx` | Reusable table | ~80 |
| `components/admin/SlidePanel.tsx` | Slide-in panel | ~60 |
| `components/admin/ConfirmAction.tsx` | Confirmation dialog | ~40 |
| `pages/admin/CommandCenter.tsx` | Admin landing page | ~80 |

### Import Path Changes

Tabs currently import from `'../../../context/AuthContext'` and `'../../../services/api'` (3 levels deep from `pages/admin/tabs/`). When moved to `pages/admin/`, the imports become `'../../context/AuthContext'` and `'../../services/api'` (2 levels deep). This is a mechanical find-and-replace per file.

### No Backend Changes

This milestone is purely frontend. No API changes, no new endpoints, no backend modifications. All existing API calls and query keys remain identical.

---

## Scalability Considerations

| Concern | Now (14 pages) | At 25 pages | At 50 pages |
|---------|----------------|-------------|-------------|
| Sidebar overflow | All items visible | Scrollable sidebar with groups | Collapsible groups, search command palette |
| Code splitting | Lazy load per page | Same | Same (react-router handles it) |
| Route definition | Flat list in App.tsx | Still manageable | Extract to `adminRoutes` config array |
| Shared components | DataTable, SlidePanel, ConfirmAction | Add DataGrid for complex tables | Consider component library extraction |
| DataTable adoption | 9 tables | Column definitions become verbose | Extract column configs to separate files |

---

## Sources

- [React Router v7 Routing Documentation](https://reactrouter.com/start/framework/routing) -- official nested routes documentation
- [React Router v7 Nested Routes Tutorial](https://www.robinwieruch.de/react-router-nested-routes/) -- practical nested route examples
- [React Router v7 Guide](https://blog.logrocket.com/react-router-v7-guide/) -- comprehensive v7 patterns
- [React Router v7 createBrowserRouter API](https://api.reactrouter.com/v7/functions/react_router.createBrowserRouter.html) -- reference (not recommended for this migration)
- [Admin Dashboard Sidebar with React Router + useLocation](https://dev.to/cristiansifuentes/building-a-collapsible-admin-sidebar-with-react-router-uselocation-pro-patterns-7im) -- sidebar active state pattern
- [Slide-out Panels, Modals, and Overlays UX Patterns](https://developer.adobe.com/commerce/admin-developer/pattern-library/containers/slideouts-modals-overlays) -- when to use panels vs modals
- [React Slider Panel Example](https://sinaptia.dev/posts/react-slider-panel) -- slide panel implementation reference
- Verified against existing codebase: `App.tsx` (react-router v7 declarative routing), `Layout.tsx` (Outlet pattern), `AdminDashboard.tsx` (current shell), all 14 tab files, `package.json` (react-router ^7.13.0), `tailwind.config.js` (custom theme tokens)
