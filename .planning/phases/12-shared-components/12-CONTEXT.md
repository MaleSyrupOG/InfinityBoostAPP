# Phase 12: Shared Components - Context

**Gathered:** 2026-02-06
**Status:** Ready for planning

<domain>
## Phase Boundary

Reusable UI components that all admin pages will consume in Phase 13: DataTable (sorting, pagination, search, CSV export), SlidePanel (right-side detail panel), ConfirmAction (destructive action confirmation), useToast (success/error feedback), DateRangePicker (date filtering), and shared utility extraction. These are building blocks only -- page adoption happens in Phase 13.

</domain>

<decisions>
## Implementation Decisions

### DataTable behavior
- Numbered page pagination (1, 2, 3... with prev/next arrows), page size options 25/50/100
- Illustration + message for empty/no-results state ("No results found" with suggestion to adjust filters)
- CSV export downloads the current filtered/searched view only, not all data
- Fixed-width columns that auto-size to content, no drag-to-resize
- Click column header to toggle sort (asc/desc) with visual sort indicator

### SlidePanel UX
- Responsive width (~1/3 of viewport), adapts to screen size
- Dismiss via backdrop click AND Escape key
- Full-screen takeover on mobile viewports with close button
- Sticky header (title + close button) and sticky footer (action buttons), content scrolls between
- Smooth slide-in animation from right edge

### Feedback patterns - Toasts
- Position: top-right corner
- Success toasts auto-dismiss after 3 seconds
- Error toasts auto-dismiss after ~8 seconds (longer visibility)
- Stack up to 3 toasts max, oldest dismissed first

### Feedback patterns - Confirmations
- Modal dialog style (centered overlay with backdrop) for destructive actions
- Entity-specific messages showing what's about to happen (e.g., "Cancel order #1234 -- this cannot be undone")
- Type-to-confirm required for permanent deletes (type entity name), but NOT for non-permanent actions like cancellations
- Red outline confirm button (not solid red) for destructive actions

### Date & filtering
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

</decisions>

<specifics>
## Specific Ideas

No specific references -- open to standard approaches that fit the existing wow-gold/midnight admin theme (dark backgrounds, gold accents).

</specifics>

<deferred>
## Deferred Ideas

None -- discussion stayed within phase scope.

</deferred>

---

*Phase: 12-shared-components*
*Context gathered: 2026-02-06*
