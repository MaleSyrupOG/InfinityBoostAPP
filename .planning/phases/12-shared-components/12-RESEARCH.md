# Phase 12: Shared Components - Research

**Researched:** 2026-02-06
**Domain:** React 19 reusable UI components (DataTable, SlidePanel, ConfirmAction, useToast, DateRangePicker)
**Confidence:** HIGH

## Summary

Phase 12 builds six reusable shared components that Phase 13 will consume to refactor all admin pages. The codebase currently has 11 admin tab pages with manually built tables (no sorting, no pagination except AuditLogTab), 8 `window.confirm()` calls, 23+ `alert()` calls, and "Loading..." text instead of skeleton states. All components will be hand-built with Tailwind CSS -- no external component libraries needed since the scope is well-defined and the existing dark/gold theme is heavily customized.

The current stack (React 19.2.4, TanStack Query v5, Tailwind CSS 3.4, TypeScript strict, lucide-react) provides everything needed. No new dependencies are required. The components follow established patterns: context providers (AuthContext), hooks (useWebSocket, useReferral), and `components/admin/` directory structure from Phase 11.

**Primary recommendation:** Build all 6 components as zero-dependency TypeScript modules in `src/components/admin/shared/`, using React Context for toast state, `createPortal` for modals/panels, and pure client-side logic for DataTable sorting/filtering/pagination. Extract shared utilities (`formatDate`, `formatGold`, `statusConfig`) into a shared utils module.

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions

**DataTable behavior:**
- Numbered page pagination (1, 2, 3... with prev/next arrows), page size options 25/50/100
- Illustration + message for empty/no-results state ("No results found" with suggestion to adjust filters)
- CSV export downloads the current filtered/searched view only, not all data
- Fixed-width columns that auto-size to content, no drag-to-resize
- Click column header to toggle sort (asc/desc) with visual sort indicator

**SlidePanel UX:**
- Responsive width (~1/3 of viewport), adapts to screen size
- Dismiss via backdrop click AND Escape key
- Full-screen takeover on mobile viewports with close button
- Sticky header (title + close button) and sticky footer (action buttons), content scrolls between
- Smooth slide-in animation from right edge

**Feedback patterns - Toasts:**
- Position: top-right corner
- Success toasts auto-dismiss after 3 seconds
- Error toasts auto-dismiss after ~8 seconds (longer visibility)
- Stack up to 3 toasts max, oldest dismissed first

**Feedback patterns - Confirmations:**
- Modal dialog style (centered overlay with backdrop) for destructive actions
- Entity-specific messages showing what's about to happen (e.g., "Cancel order #1234 -- this cannot be undone")
- Type-to-confirm required for permanent deletes (type entity name), but NOT for non-permanent actions like cancellations
- Red outline confirm button (not solid red) for destructive actions

**Date & filtering:**
- Quick preset ranges included: Today, Last 7 days, Last 30 days, This month, All time
- Text search and date range compose with AND logic (both apply simultaneously)
- Active filters display as removable chips/tags above the table with X buttons

### Claude's Discretion

- Date picker visual style (calendar dropdown vs text inputs with calendar popup)
- Search debounce timing
- Exact skeleton loading patterns for each component
- Toast animation style (slide vs fade)
- Sort indicator icons (arrows vs chevrons)
- Exact spacing, typography, and color values within the existing dark/gold theme

### Deferred Ideas (OUT OF SCOPE)

None -- discussion stayed within phase scope.
</user_constraints>

## Standard Stack

### Core (Already Installed -- No New Dependencies)
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| React | 19.2.4 | Component framework | Already installed, provides createPortal, useContext, useCallback |
| TypeScript | 5.9.3 | Type safety | Already installed, strict mode enabled |
| Tailwind CSS | 3.4.0 | Styling | Already installed, project's styling system |
| lucide-react | 0.563.0 | Icons | Already installed, used across all admin pages |
| TanStack Query | 5.90.20 | Data fetching | Already installed, used by all admin tabs |

### Supporting (Already Available)
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| react-dom | 19.2.4 | createPortal | Rendering modals/panels/toasts outside component tree |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| Custom DataTable | @tanstack/react-table | Overkill for fixed columns, adds 15KB, harder to theme |
| Custom DatePicker | react-datepicker | 25KB, difficult to style to dark theme, calendar overkill when presets suffice |
| Custom Toast | react-hot-toast / sonner | External dependency for simple feature, harder to match theme |
| Custom SlidePanel | @radix-ui/dialog | Extra dependency, most of the UX is custom anyway |

**Installation:** None required. All dependencies already present.

## Architecture Patterns

### Recommended Project Structure
```
src/
├── components/
│   └── admin/
│       ├── shared/
│       │   ├── DataTable.tsx          # COMP-03, 04, 05, 06, 07
│       │   ├── ConfirmAction.tsx      # COMP-01
│       │   ├── SlidePanel.tsx         # COMP-08
│       │   ├── DateRangePicker.tsx    # COMP-09
│       │   ├── ToastProvider.tsx      # COMP-02 (context + renderer)
│       │   ├── useToast.ts           # COMP-02 (hook)
│       │   └── index.ts             # Re-exports
│       ├── AdminLayout.tsx           # Existing
│       ├── AdminSidebar.tsx          # Existing
│       ├── AdminStatsBar.tsx         # Existing
│       ├── AdminBreadcrumb.tsx       # Existing
│       └── PageSkeleton.tsx          # Existing
├── utils/
│   └── admin.ts                      # formatDate, formatGold, statusConfig extractions
└── ...
```

### Pattern 1: Toast via React Context + createPortal

**What:** Global toast state managed by React Context, rendered via createPortal to a root-level DOM node. Each component calls `useToast()` to show toasts without prop-drilling.

**When to use:** Any mutation that needs user feedback (success/error).

**Example:**
```typescript
// ToastProvider.tsx - wraps the app (inside AdminLayout or main.tsx)
interface Toast {
  id: string;
  type: 'success' | 'error';
  title: string;
  message?: string;
}

const ToastContext = createContext<{
  addToast: (toast: Omit<Toast, 'id'>) => void;
} | null>(null);

// useToast.ts - consumed by components
export function useToast() {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error('useToast must be used within ToastProvider');
  return ctx;
}
```

**Why this pattern:** The existing codebase already uses `AuthContext` with the same provider + hook pattern. Toast state is inherently global (displayed in top-right corner regardless of which component triggered it). createPortal ensures toasts render above all other content including modals.

### Pattern 2: DataTable with Generic Column Definitions

**What:** A generic `DataTable<T>` component that accepts typed column definitions and data arrays. Sorting, pagination, and search are handled internally with client-side state.

**When to use:** Any admin page displaying tabular data (8 pages currently).

**Example:**
```typescript
interface Column<T> {
  key: string;
  header: string;
  sortable?: boolean;
  render?: (row: T) => ReactNode;
  csvValue?: (row: T) => string;
  width?: string;
}

interface DataTableProps<T> {
  columns: Column<T>[];
  data: T[];
  isLoading?: boolean;
  searchPlaceholder?: string;
  searchKeys?: (keyof T)[];
  onRowClick?: (row: T) => void;
  emptyMessage?: string;
  emptyDescription?: string;
  exportFilename?: string;
  actions?: (row: T) => ReactNode;
}
```

**Why this pattern:** All 8 table-based admin pages share identical structure: header row, data rows, status badges, action buttons. The column definition approach allows each page to define its own columns while the DataTable handles sorting/pagination/search/skeleton/export consistently.

### Pattern 3: SlidePanel with Portal + Focus Trap

**What:** A right-sliding panel rendered via createPortal, with keyboard dismiss (Escape), backdrop click dismiss, and scroll lock on the body.

**When to use:** Viewing order details, user profiles, or any complex entity detail without navigating away from the list.

**Example:**
```typescript
interface SlidePanelProps {
  isOpen: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  footer?: ReactNode;
  width?: 'md' | 'lg' | 'xl'; // maps to w-1/3, w-2/5, w-1/2
}
```

### Pattern 4: ConfirmAction as Controlled Modal

**What:** A modal dialog component that renders centered with backdrop, accepts entity-specific messages, and optionally requires type-to-confirm for permanent deletes.

**When to use:** Any destructive action (delete user, cancel order, delete service, delete webhook).

**Example:**
```typescript
interface ConfirmActionProps {
  isOpen: boolean;
  onConfirm: () => void;
  onCancel: () => void;
  title: string;
  message: string;
  confirmLabel?: string;
  variant?: 'danger' | 'warning';
  requireConfirmText?: string; // If set, user must type this to enable confirm button
  isPending?: boolean;
}
```

### Pattern 5: DateRangePicker with Presets

**What:** A date filtering component with quick preset buttons (Today, Last 7d, Last 30d, This Month, All Time) and optional custom date inputs.

**When to use:** TransactionsTab, AnalyticsTab, AuditLogTab -- any time-based data filtering.

**Example:**
```typescript
interface DateRange {
  from: Date | null;
  to: Date | null;
  preset?: string;
}

interface DateRangePickerProps {
  value: DateRange;
  onChange: (range: DateRange) => void;
  presets?: Array<{ label: string; getValue: () => DateRange }>;
}
```

### Anti-Patterns to Avoid
- **Overengineering the DataTable:** Don't add virtual scrolling, column reordering, or inline editing. Phase scope is display + sort + paginate + search + export.
- **Coupling toast to TanStack Query mutations:** The `useToast` hook should be called manually in `onSuccess`/`onError` callbacks, not automatically wrapped around every mutation. This gives fine-grained control over messaging.
- **Building a calendar widget:** The DateRangePicker uses native `<input type="date">` for custom ranges plus preset buttons. A full calendar dropdown is unnecessary for this admin use case.
- **Server-side pagination in DataTable:** All current admin tabs fetch full datasets (page_size: 100 or no pagination). The DataTable does client-side pagination of the fetched data. Server-side pagination is a Phase 13+ concern if data volumes grow.

## Don't Hand-Roll

Problems that look simple but have existing solutions:

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Unique toast IDs | Custom UUID | `crypto.randomUUID()` | Built into all modern browsers, available in ES2020 target |
| Portal mount point | Manual DOM manipulation | `createPortal` from react-dom | Standard React pattern, already in the bundle |
| Scroll lock when panel open | CSS hacks | `document.body.style.overflow = 'hidden'` | Simple, well-known pattern; restore on unmount via useEffect cleanup |
| CSV generation | Manual string building | Standard CSV escaping function | Need to handle commas in values, quotes, newlines -- small utility function |
| Debounced search | Custom timeout management | Simple useState + useEffect with setTimeout | No library needed for a single debounced input |

**Key insight:** All these components are fundamentally simple React patterns (context, portal, controlled state). The complexity is in the UX polish (animations, keyboard handling, accessibility), not in the architecture. No external libraries are needed because the scope is well-defined.

## Common Pitfalls

### Pitfall 1: Toast Memory Leak from Stale Closures
**What goes wrong:** Toast auto-dismiss timers hold stale references to state, causing removed toasts to reappear or state updates on unmounted components.
**Why it happens:** `setTimeout` callbacks capture the toast array state at creation time. If the component re-renders before the timer fires, the callback uses stale state.
**How to avoid:** Use `useCallback` with functional state updates (`setToasts(prev => prev.filter(...))`). Clear all timers on unmount. Use a `Map<string, NodeJS.Timeout>` for timer tracking.
**Warning signs:** Toast count exceeds max (3) or toasts reappear after dismissal.

### Pitfall 2: Escape Key Conflicts Between Stacked Modals
**What goes wrong:** Pressing Escape closes the wrong modal when a ConfirmAction is open on top of a SlidePanel.
**Why it happens:** Both components add `keydown` event listeners for Escape, and the wrong one fires first.
**How to avoid:** Only the topmost modal should handle Escape. Use a stack-based approach: the most recently mounted modal handles Escape first. Simple solution: each component checks if it's the topmost by using a CSS `z-index` convention, or use a modal manager context.
**Warning signs:** Pressing Escape closes the SlidePanel behind the ConfirmAction.

### Pitfall 3: createPortal and Tailwind CSS Scope
**What goes wrong:** Components rendered via createPortal lose Tailwind CSS styles because the portal target is outside the Tailwind-scoped root.
**Why it happens:** If Tailwind's `content` config doesn't cover the portal target, or if the portal is appended outside the main app div.
**How to avoid:** Portal into `document.body` or a `<div id="portal-root">` in `index.html`. Tailwind styles are global (not CSS Modules), so they apply to any DOM node as long as the CSS is loaded. This should work out of the box with the current Tailwind setup.
**Warning signs:** Portal-rendered components appear unstyled.

### Pitfall 4: Body Scroll Lock Stacking
**What goes wrong:** Opening SlidePanel sets `overflow: hidden` on body. Opening ConfirmAction on top also sets it. Closing ConfirmAction removes the lock, but SlidePanel is still open -- body scrolls behind the panel.
**Why it happens:** Both components independently manage body scroll lock.
**How to avoid:** Use a ref counter: increment on mount, decrement on unmount, only set `overflow: hidden` when counter > 0 and restore when counter reaches 0. A simple `scrollLockCount` global variable or shared context works.
**Warning signs:** Background scrolls when a modal/panel is still open.

### Pitfall 5: DataTable Sort Stability
**What goes wrong:** Sorting by a column with duplicate values causes rows to jump positions on re-render.
**Why it happens:** JavaScript's `Array.sort()` is not guaranteed to be stable in all engines (though modern V8 is stable since 2019).
**How to avoid:** Always include a tiebreaker in the sort comparator (e.g., row index or unique ID). This ensures deterministic ordering when primary sort values are equal.
**Warning signs:** Rows with the same value in the sorted column swap positions on re-sort.

### Pitfall 6: CSV Export with Special Characters
**What goes wrong:** Gold amounts with commas (e.g., "1,234g") break CSV column alignment. Names with quotes or newlines corrupt the file.
**Why it happens:** CSV requires escaping commas within values by quoting the field, and escaping quotes by doubling them.
**How to avoid:** Use proper CSV escaping: wrap fields containing commas, quotes, or newlines in double quotes. Double any internal double quotes. Provide a small utility function.
**Warning signs:** Opening exported CSV in Excel shows misaligned columns.

### Pitfall 7: Path Alias @/ Not Configured in Vite
**What goes wrong:** TypeScript resolves `@/` imports during type checking, but Vite fails at build time with "Cannot resolve module."
**Why it happens:** tsconfig.json has `"@/*": ["src/*"]` path alias, but `vite.config.ts` does not have a corresponding `resolve.alias` entry.
**How to avoid:** Either add `resolve: { alias: { '@': path.resolve(__dirname, './src') } }` to vite.config.ts, OR use relative imports (which is the current codebase convention -- every file uses relative `../../` paths). The research recommends continuing with relative imports to match existing patterns and avoid introducing a new convention mid-project.
**Warning signs:** `tsc` passes but `vite build` fails on `@/` imports.

## Code Examples

### DataTable Skeleton Loading State
```typescript
// Matches existing PageSkeleton.tsx pattern (wow-accent with animate-pulse)
function TableSkeleton({ columns, rows = 8 }: { columns: number; rows?: number }) {
  return (
    <div className="space-y-2">
      {/* Header skeleton */}
      <div className="flex gap-4 py-3 border-b border-gray-700">
        {Array.from({ length: columns }).map((_, i) => (
          <div key={i} className="h-4 bg-wow-accent/70 animate-pulse rounded flex-1" />
        ))}
      </div>
      {/* Row skeletons with varying widths for visual interest */}
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="flex gap-4 py-3">
          {Array.from({ length: columns }).map((_, j) => (
            <div
              key={j}
              className="h-4 bg-wow-accent/50 animate-pulse rounded flex-1"
              style={{ maxWidth: `${85 + Math.random() * 15}%` }}
            />
          ))}
        </div>
      ))}
    </div>
  );
}
```

### CSV Export Utility
```typescript
function escapeCsvValue(value: unknown): string {
  const str = String(value ?? '');
  if (str.includes(',') || str.includes('"') || str.includes('\n')) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

function exportToCsv<T>(
  filename: string,
  columns: Array<{ header: string; csvValue?: (row: T) => string; key: string }>,
  data: T[]
): void {
  const header = columns.map(c => escapeCsvValue(c.header)).join(',');
  const rows = data.map(row =>
    columns.map(col => {
      const value = col.csvValue ? col.csvValue(row) : (row as Record<string, unknown>)[col.key];
      return escapeCsvValue(value);
    }).join(',')
  );
  const csv = [header, ...rows].join('\n');
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}
```

### Toast Animation CSS (index.css addition)
```css
/* Toast slide-in from right */
@keyframes toast-in {
  from {
    transform: translateX(100%);
    opacity: 0;
  }
  to {
    transform: translateX(0);
    opacity: 1;
  }
}

@keyframes toast-out {
  from {
    transform: translateX(0);
    opacity: 1;
  }
  to {
    transform: translateX(100%);
    opacity: 0;
  }
}

.animate-toast-in {
  animation: toast-in 0.3s ease-out forwards;
}

.animate-toast-out {
  animation: toast-out 0.2s ease-in forwards;
}
```

### SlidePanel Animation CSS
```css
/* Slide panel from right */
@keyframes slide-panel-in {
  from { transform: translateX(100%); }
  to { transform: translateX(0); }
}

@keyframes slide-panel-out {
  from { transform: translateX(0); }
  to { transform: translateX(100%); }
}

.animate-slide-panel-in {
  animation: slide-panel-in 0.3s ease-out forwards;
}
```

### Shared Utility Extractions
```typescript
// src/utils/admin.ts -- extracted from duplicated code across 6+ tabs

export function formatDate(dateString: string): string {
  return new Date(dateString).toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function formatGold(amount: number): string {
  return amount.toLocaleString();
}

export const statusConfig: Record<string, { label: string; color: string; bg: string }> = {
  pending: { label: 'Pending', color: 'text-yellow-400', bg: 'bg-yellow-400/20' },
  confirmed: { label: 'Confirmed', color: 'text-green-400', bg: 'bg-green-400/20' },
  rolling: { label: 'Rolling', color: 'text-purple-400', bg: 'bg-purple-400/20' },
  in_progress: { label: 'In Progress', color: 'text-blue-400', bg: 'bg-blue-400/20' },
  completed: { label: 'Completed', color: 'text-wow-gold', bg: 'bg-wow-gold/20' },
  cancelled: { label: 'Cancelled', color: 'text-red-400', bg: 'bg-red-400/20' },
};
```

## Discretion Recommendations

For areas marked as Claude's discretion in CONTEXT.md:

### Date Picker Visual Style
**Recommendation:** Text inputs with native `<input type="date">` for custom range, plus prominent preset buttons above. Calendar dropdown adds visual complexity without value for an admin tool where presets cover 90% of use cases. The native date picker provides platform-appropriate UX for the rare custom date selection.

### Search Debounce Timing
**Recommendation:** 300ms debounce. This is the industry standard -- fast enough to feel responsive, slow enough to avoid excessive re-filtering on every keystroke. Implemented with `setTimeout` in a `useEffect`.

### Skeleton Loading Patterns
**Recommendation:** Match existing `PageSkeleton.tsx` pattern (wow-accent bars with animate-pulse) but sized to match actual column widths. The DataTable skeleton should show the correct number of columns and 8 placeholder rows. This maintains visual consistency with the existing Suspense fallback.

### Toast Animation Style
**Recommendation:** Slide-in from right (matching the existing `animate-slide-in` in index.css used by NotificationToast). This is consistent with the established codebase pattern. Toasts slide in, then slide out before removal.

### Sort Indicator Icons
**Recommendation:** ChevronUp/ChevronDown from lucide-react (already installed). Unsorted columns show no indicator. Active sort shows ChevronUp for ascending, ChevronDown for descending. This is visually clean and uses the existing icon library.

### Spacing, Typography, and Color Values
**Recommendation:** Follow existing admin tab patterns exactly:
- Tables: `text-left text-gray-400 border-b border-gray-700` for headers, `border-b border-gray-800` for rows
- Cards: `card p-4 sm:p-6` (existing utility class)
- Buttons: `text-xs bg-{color}-600 hover:bg-{color}-700 px-2 py-1 rounded` for action buttons
- Status badges: `px-2 py-1 rounded text-xs/text-sm` with color-specific bg/text
- Inputs: `input` class (existing utility)
- Modal backdrop: `bg-black/50` or `bg-black/70` (existing pattern)

## Codebase Audit: Current State

### Tables That Will Use DataTable (Phase 13 adoption)
| Tab | Has Sort? | Has Pagination? | Has Search? | Has Skeleton? | Loading Pattern |
|-----|-----------|----------------|-------------|---------------|-----------------|
| OrdersTab | No | No | No | No | "Loading..." text |
| UsersTab | No | No | Yes (client) | No | None (no loading state) |
| TransactionsTab | No | No | No | No | "Loading..." text |
| BoosterPaysTab | No | No | No | No | "Loading..." text |
| AdvertiserPaysTab | No | No | No | No | "Loading..." text |
| ApplicationsTab | No | No | No | No | "Loading..." text |
| AuditLogTab | No | Yes (manual) | No | No | "Loading audit logs..." |
| ReviewsTab | No | No | No | No | "Loading..." text |

### Current `window.confirm()` Calls (8 total, all in admin tabs)
1. `UsersTab.tsx:182` -- Delete user
2. `ServicesTab.tsx:308` -- Delete service
3. `ServicesTab.tsx:397` -- Delete bundle
4. `ApplicationsTab.tsx:172` -- Delete booster application
5. `ApplicationsTab.tsx:275` -- Delete advertiser application
6. `OperationsTab.tsx:193` -- Delete SLA rule
7. `WebhooksTab.tsx:124` -- Delete webhook

### Current `alert()` Calls (23+ total, mix of admin and public)
Admin-specific alerts that will use useToast:
- `ServicesTab.tsx` -- 6 alert() calls (create/update/delete errors, import error, export error)
- `AdvertiserPaysTab.tsx` -- 2 alert() calls (payment initiation/send failures)
- `BulkImportTab.tsx` -- 1 alert() call
- `WebhooksTab.tsx` -- 1 alert() call

Public page alerts (Phase 13+ scope, but useToast will be available):
- `AdvertiserDashboard.tsx` -- 4 alert() calls
- `BundleDetail.tsx` -- 3 alert() calls
- `JoinTeam.tsx` -- 2 alert() calls
- `BecomeAdvertiser.tsx` -- 2 alert() calls
- `OrderFavorites.tsx` -- 1 alert() call

### Duplicate Code to Extract
- `formatDate()` -- duplicated in UsersTab, TransactionsTab, ApplicationsTab, AuditLogTab (4 copies)
- `formatGold()` -- duplicated in AdminStatsBar, OrdersTab (2 copies, inline in others)
- `statusConfig` -- duplicated in OrdersTab (identical maps in OrdersTab, BoosterPaysTab)
- `assemblyStatusConfig` -- OrdersTab only
- Modal patterns -- 12+ modal instances with identical backdrop/centering/card structure

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| `window.confirm()` | Custom modal with entity context | Always been best practice | Better UX, themeable, accessible |
| `alert()` for feedback | Toast notifications | Always been best practice | Non-blocking, auto-dismiss, stackable |
| "Loading..." text | Skeleton loading states | React ecosystem ~2020+ | Better perceived performance, less layout shift |
| Manual table HTML | Reusable DataTable component | Application-specific | DRY, consistent UX across pages |

**Deprecated/outdated:**
- React class components for context (not relevant -- project already uses functional components throughout)
- `ReactDOM.render` for portals (not relevant -- project uses React 19 with `createRoot`)

## Component Interaction Map

```
AdminLayout
  ├── ToastProvider (wraps all admin content)
  │     └── ToastContainer (portal to body, renders toast stack)
  │
  └── <Outlet /> (admin pages)
        ├── OrdersTab
        │     ├── DataTable (sort, paginate, search, skeleton, CSV)
        │     ├── ConfirmAction (cancel order)
        │     └── SlidePanel (order detail -- Phase 13)
        │
        ├── UsersTab
        │     ├── DataTable
        │     └── ConfirmAction (delete user, ban user)
        │
        ├── TransactionsTab
        │     ├── DataTable
        │     └── DateRangePicker
        │
        └── ... (all other tabs follow same pattern)
```

## Open Questions

1. **Portal mount point strategy**
   - What we know: `createPortal` to `document.body` works with Tailwind because styles are global. The existing AdminLayout already handles scroll via `overflow-y-auto` on the main content area.
   - What's unclear: Whether to add a dedicated `<div id="portal-root">` to `index.html` or just use `document.body` directly.
   - Recommendation: Use `document.body` directly. It's simpler and the existing codebase has no portal root. Adding one provides no benefit for this use case.

2. **ToastProvider placement**
   - What we know: It needs to wrap all admin pages. The logical place is inside `AdminLayout.tsx` around the `<Outlet />`.
   - What's unclear: Whether public pages (customer dashboard, etc.) should also have toast support, or if toasts are admin-only for Phase 12.
   - Recommendation: Place `ToastProvider` in `AdminLayout.tsx` for Phase 12. If public pages need toasts later, the provider can be moved to `main.tsx` or `App.tsx`. This keeps the scope minimal.

3. **DataTable generic type constraints**
   - What we know: The component needs to work with Order, User, Transaction, EarningEntry, BoosterApplication, etc. -- all different shapes.
   - What's unclear: Whether to require `{ id: string }` on all data types or keep it fully generic.
   - Recommendation: Require `{ id: string }` via a constraint `<T extends { id: string }>`. All existing admin data types have `id: string`. This enables stable React keys and sort tiebreakers.

## Sources

### Primary (HIGH confidence)
- Codebase analysis: Direct file reading of all 11 admin tabs, 5 admin components, AuthContext, index.css, tailwind.config.js, tsconfig.json, vite.config.ts, package.json
- Pattern analysis: Identified 8 confirm() calls, 23+ alert() calls, 11 "Loading..." text instances, 4 formatDate duplications
- React 19 createPortal: Standard React API, verified in react-dom package already installed

### Secondary (MEDIUM confidence)
- CSV escaping conventions: Standard RFC 4180 CSV format (comma-delimited, quote-escaped)
- Debounce timing: 300ms is widely accepted industry standard for search inputs

### Tertiary (LOW confidence)
- None -- all findings verified against actual codebase

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH -- No new dependencies, everything already installed
- Architecture: HIGH -- Patterns match existing codebase conventions (AuthContext, hooks, admin/ directory)
- Pitfalls: HIGH -- Identified from direct codebase analysis and known React patterns
- Component design: HIGH -- Informed by actual admin tab code that these components will replace

**Research date:** 2026-02-06
**Valid until:** 2026-03-06 (stable -- no external dependencies changing)
