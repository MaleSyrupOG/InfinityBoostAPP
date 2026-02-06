# Phase 14: Analytics & Polish - Context

**Gathered:** 2026-02-06
**Status:** Ready for planning

<domain>
## Phase Boundary

Replace CSS div bar charts with interactive recharts visualizations, add trend indicators to stat cards with period comparison, and surface actionable counts as sidebar notification badges. Frontend-only. No backend changes. recharts is the only new dependency.

</domain>

<decisions>
## Implementation Decisions

### Chart visual style
- Chart type for revenue trend: Claude's discretion (area or line based on data fit)
- Gold accents only on dark backgrounds -- subtle and professional, not gold-dominant
- Tooltips show value + comparison vs previous period (e.g. "Jan 15: 45,230g (+12% vs prev)")
- Service popularity bar chart scope: Claude's discretion (top N vs all based on typical service count)

### Trend indicators
- Comparison period: user-selectable dropdown (week vs month)
- Display: arrow + percentage (up arrow +12% green, down arrow -5% red)
- Neutral changes (0% or below threshold): gray/muted color -- only significant changes draw attention
- Polarity semantics: Claude's discretion on whether "Pending Orders up" = red or green (context-aware vs always-directional)

### Sidebar badges
- Badge on actionable items only: Pending Orders, Open Applications, Unpaid Boosters
- Style: numeric count (exact number in badge circle)
- Real-time count -- badge reflects current API state, disappears only when items are actually resolved (no "clear on visit")
- Share existing AdminStatsBar 10s polling -- reuse cached query data, no extra API calls

### Heatmap design
- Color scale: gold gradient (dark = low, bright gold = high) matching wow-gold theme
- Cell hover: tooltip with count (e.g. "Monday 2PM: 14 orders")
- Time zone: server time (UTC) -- consistent for all admins
- Column headers: 24-hour format (00, 01, 02 ... 23)

### Claude's Discretion
- Revenue chart type (area vs line)
- Service popularity bar chart scope (top N vs all)
- Trend polarity semantics (context-aware vs always-directional)
- Chart animation/transition choices
- Exact spacing, typography, and responsive breakpoints for chart containers

</decisions>

<specifics>
## Specific Ideas

- Tooltips with comparison context -- user wants to see relative change on hover, not just raw values
- Gold accents only -- explicitly not a gold-dominant design; professional, dark-first aesthetic
- Badges share existing 10s polling from AdminStatsBar -- no new polling infrastructure
- 24-hour UTC for heatmap -- admin-facing tool, not customer-facing

</specifics>

<deferred>
## Deferred Ideas

None -- discussion stayed within phase scope

</deferred>

---

*Phase: 14-analytics-polish*
*Context gathered: 2026-02-06*
