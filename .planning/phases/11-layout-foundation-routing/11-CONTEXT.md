# Phase 11: Layout Foundation & Routing - Context

**Gathered:** 2026-02-05
**Status:** Ready for planning

<domain>
## Phase Boundary

Replace the current 14-tab horizontal admin dashboard with a sidebar-based layout featuring URL routing, auth guard, command center landing page, and persistent stats cards. Frontend-only -- no backend changes.

</domain>

<decisions>
## Implementation Decisions

### Sidebar design
- Full dark theme -- both sidebar and content area use dark backgrounds with gold accents
- Section grouping: Claude's discretion on grouped headers vs flat dividers based on item count
- Icons: Claude's discretion on icons + text vs icons only (must work in collapsed mode)
- Active state: Gold left border accent bar + subtle background highlight on the active item
- Collapses to icon-only on desktop, slide-over drawer on mobile (per roadmap requirement)

### Command center content
- Action items displayed as cards in a responsive grid (2x2 or responsive)
- Which action items to surface: Claude's discretion based on existing API data (roadmap mentions pending orders, unpaid boosters, open applications, SLA breaches)
- Always show all cards including zero-count items -- admin sees "all clear" state
- No greeting or welcome header -- straight to action items, business-first

### Stats cards placement
- All four stats persist across every admin page: Total Orders, Today's Orders, Pending, Revenue
- Position: Claude's discretion (top bar above content or sidebar footer)
- Cards include number + small trend arrow indicator (slot for Phase 14 to fill with period comparison)
- Polling interval: 10 seconds via TanStack Query refetchInterval

### Page transition behavior
- Nested URL structure: /admin/payments/booster, /admin/payments/advertiser, etc.
- Skeleton placeholders while lazy-loaded pages are loading (matching expected page layout)
- Page title + breadcrumb at top of content area (e.g., "Payments > Booster Pays")
- Auth guard: non-admin users redirected to / (home) -- don't reveal admin exists, no flash of admin UI

### Claude's Discretion
- Sidebar section grouping style (headers vs dividers)
- Icon treatment (icons + text vs icons only with tooltips)
- Stats cards position (top bar vs sidebar footer)
- Which action items the command center surfaces (based on available API endpoints)
- Skeleton placeholder shapes per page type

</decisions>

<specifics>
## Specific Ideas

- Stats cards should feel near real-time with 10s polling -- admin doesn't want to manually refresh
- Action item cards always visible even at zero -- admin should see the "all clear" state as confirmation, not absence
- Auth guard must redirect to home (/) not login -- don't reveal admin route structure exists

</specifics>

<deferred>
## Deferred Ideas

- Real-time WebSocket updates for stats cards -- would require new WebSocket infrastructure, currently approximated with 10s polling
- Detailed trend comparison (period vs period) on stats cards -- Phase 14 scope (ANLT-04, CMD-03)

</deferred>

---

*Phase: 11-layout-foundation-routing*
*Context gathered: 2026-02-05*
