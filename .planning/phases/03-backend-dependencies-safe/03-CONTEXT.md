# Phase 3: Backend Dependencies (Safe) - Context

**Gathered:** 2026-02-04
**Status:** Ready for planning

<domain>
## Phase Boundary

Upgrade 6 backend dependencies (SQLAlchemy, asyncpg, Alembic, discord.py, aiohttp, websockets) to their latest compatible versions without behavioral changes to the running platform. No new features, no new APIs, no schema changes beyond what the upgrades require.

</domain>

<decisions>
## Implementation Decisions

### Upgrade sequencing
- Claude decides grouping based on dependency relationships and risk (roadmap currently shows two plans: 03-01 for DB stack, 03-02 for network stack)
- One plan per wave, not per library
- Behavioral changes evaluated case by case — preserve old behavior when it matters for correctness, accept new defaults when they're the library's recommended approach

### Version targeting
- Claude decides target versions based on changelog analysis and safety assessment
- "Safe" means no breaking API changes that cascade through the codebase — major version bumps are acceptable if the migration path is mechanical

### Migration & schema baseline
- Stamp-current approach for Alembic: generate a migration matching the current schema, stamp it as applied without running DDL
- Stamp-only migrations can auto-apply; real DDL migrations need review (but auto-apply is acceptable if stamp-only)
- No staging or dev database — production only. Extra caution required for any DDL
- Model changes from SQLAlchemy upgrade: Claude decides per-case whether to do mechanical-only translation or include light cleanup of deprecated patterns

### Discord bot transition
- Bot runs 24/7 in production, single server (one guild)
- Single bot token, no dev/test bot — all testing happens on live bot
- Auto-sync slash commands on startup (current behavior)
- No known fragile areas — bot generally works after restart
- Cog loading pattern and advanced feature usage (DynamicItem, hybrid commands) unknown — Claude should inspect code during research
- aiohttp + discord.py coupling: Claude decides upgrade order based on version constraints

### Verification approach
- Primary verification is log monitoring (structured logging from Phase 2)
- Create permanent verification scripts in a scripts/ or tools/ directory — hit health endpoint, check DB connectivity, verify bot gateway connection
- Soak period: a few hours of monitoring after deploy before moving on
- Rollback strategy: git revert + redeploy

### Claude's Discretion
- Exact dependency grouping into waves
- Target version for each library (latest stable vs latest minor)
- aiohttp/discord.py upgrade ordering
- Whether model changes during SQLAlchemy upgrade include light cleanup
- Verification script scope and location

</decisions>

<specifics>
## Specific Ideas

- Production-only environment (no staging DB, no test bot) means every change deploys directly — plan should account for this risk profile
- Verification scripts should be kept permanently for ongoing deploy verification, not throwaway
- STATE.md notes: "Production database schema baseline must be verified against model definitions during Phase 1 (potential drift)" — this is directly relevant to the Alembic baseline step

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope

</deferred>

---

*Phase: 03-backend-dependencies-safe*
*Context gathered: 2026-02-04*
