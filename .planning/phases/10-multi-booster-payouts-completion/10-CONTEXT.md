# Phase 10: Multi-Booster Payouts & Completion - Context

**Gathered:** 2026-02-05
**Status:** Ready for planning

<domain>
## Phase Boundary

Multi-booster orders complete with equal payout splits and full visibility in admin dashboard and frontend. Single-booster orders use the same formula with n=1 and render through the same group UI. All historical orders display in the new format.

</domain>

<decisions>
## Implementation Decisions

### Payout Calculation
- Formula: `floor((total_gold * 0.65) / num_boosters)` for all orders
- Strictly equal split — no lead booster premium
- Remainder gold from floor rounding stays with the platform (not redistributed)
- Payout amounts locked at order start (when assembly is approved), not at completion
- Single-booster orders use the same formula with n=1 (unified code path)
- If a booster leaves mid-order, the order returns to recruitment to fill the vacancy — payout split is always based on full required booster count

### Admin Payout Display
- Per-booster payment tracking — each OrderBooster has its own payment_status field
- Both "Pay All" bulk action and individual "Mark Paid" buttons per booster
- Payout amounts are admin-only information — never shown to customers

### Frontend Group View
- Slot grid layout for group composition (like a WoW party frame)
- Each slot shows: booster display name, role badge (Lead/Member), and status (Active/Accepted/Invited)
- Real-time assembly progress visible to customers — slots fill as boosters accept
- All orders (including single-booster and historical) render through the group UI as 1/1, 2/2, 4/4 etc.
- Boosters see full group composition on their order view (team awareness)

### Claude's Discretion
- Admin payout layout choice (inline in member list vs separate section)
- Whether to show a total payout summary breakdown in admin view
- Exact slot grid styling and status indicator design
- Loading/error states for group composition component

</decisions>

<specifics>
## Specific Ideas

- Slot grid should feel like a WoW party frame — visual slots that fill up
- Customer watches assembly progress in real-time (builds confidence order is being handled)
- Historical orders before multi-booster migration display as 1/1 in the new UI (no legacy rendering path)
- Unified payout formula across all order types reduces code paths and maintenance

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope

</deferred>

---

*Phase: 10-multi-booster-payouts-completion*
*Context gathered: 2026-02-05*
