# Phase 8: Multi-Booster Data Model - Context

**Gathered:** 2026-02-05
**Status:** Ready for planning

<domain>
## Phase Boundary

Database schema and backend logic to support orders that require multiple boosters (Mythic+ dungeons, 3v3 arena, raids) while keeping existing single-booster flows (leveling, achievements, 2v2) working unchanged. Includes: OrderBooster junction table, service booster count configuration, group assembly state machine, and dual-write for backward compatibility. Does NOT include: recruitment UI, Discord invitation flow, payout calculations, or frontend display changes.

</domain>

<decisions>
## Implementation Decisions

### Junction Table Design
- OrderBooster junction table with per-booster records
- Booster roles are WoW-specific: `tank`, `healer`, `mdps` (melee DPS), `rdps` (ranged DPS), plus `lead` as a management role
- OrderBooster status lifecycle: `invited` -> `accepted` -> `active` -> `completed`, with `declined` as terminal from `invited`
- Each OrderBooster record stores: order_id, booster_id, role (WoW role), status, payout_amount

### Service Booster Counts & Role Templates
- Services define `default_boosters_required`: 4 for Mythic+ dungeons, 2 for PvP 3v3, 1 for single-booster services
- Raids also require multi-booster but with variable, admin-set count per order
- Each service has a role template defining composition (e.g., Mythic+ = 1 tank, 1 healer, 2 DPS)
- Raid role composition is admin-configurable per order (not service-level template)
- Customers cannot override booster count -- service default applies, admin overrides for raids only

### Booster Profiles
- Boosters have a profile field listing WoW roles they can play (e.g., tank + mdps)
- Used for recruitment filtering in Phase 9

### Group Assembly State Machine
- Multi-booster orders use assembly states: `assembling` -> `ready` -> `in_progress` -> `completed`
- Assembly begins after roll winner (lead booster) is assigned
- Single-booster orders skip assembly entirely -- keep current direct flow
- Configurable assembly timeout with admin notification on expiry
- Timeout resolution is manual (admin decides: extend, replace lead, or cancel)
- Lead or admin can remove accepted members; group reverts to `assembling` if under required count
- Admin approves transition from `ready` to `in_progress` (checkpoint after assembly)
- Order completes as a unit -- no per-booster partial completion

### Dual-Write Strategy
- Both assignment paths (Discord bot roll and admin dashboard) must dual-write
- Roll system picks lead booster only; lead recruits rest via Phase 9 invitation flow
- Single Alembic migration for all schema changes (junction table, service fields, booster profiles)

### Claude's Discretion
- Whether lead booster gets an OrderBooster record or is tracked separately (optimize for query simplicity)
- Role template storage format (JSON field on service vs. separate table)
- Backfill strategy for existing orders into junction table
- Whether booster_id column is kept permanently or marked for deprecation
- Read compatibility: whether multi-booster orders populate booster_id with lead
- API design: same endpoint dual-write vs. new endpoints for multi-booster
- Deployment safety approach for migration

</decisions>

<specifics>
## Specific Ideas

- WoW role split includes melee DPS and ranged DPS as distinct roles (not just generic "DPS") for better Mythic+ composition control
- Raid support needs flexible booster counts that admins set per order, unlike dungeons/arena which use fixed service defaults
- Existing bot roll system and admin override dashboard both need dual-write coverage
- Assembly timeout should be configurable (not hardcoded) to handle different service types and admin preferences

</specifics>

<deferred>
## Deferred Ideas

None -- discussion stayed within phase scope

</deferred>

---

*Phase: 08-multi-booster-data-model*
*Context gathered: 2026-02-05*
