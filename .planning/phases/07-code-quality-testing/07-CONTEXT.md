# Phase 7: Code Quality & Testing - Context

**Gathered:** 2026-02-04
**Status:** Ready for planning

<domain>
## Phase Boundary

Split monolithic frontend components (AdminDashboard.tsx, api.ts) into maintainable modules, establish backend pytest infrastructure against a real PostgreSQL test database, and add critical path test coverage for auth and order lifecycle flows. No new features — this phase reorganizes existing code and adds verification.

</domain>

<decisions>
## Implementation Decisions

### Tab extraction boundaries
- Claude's discretion on data fetching pattern (tabs fetch own data vs parent passes props) — decide based on current AdminDashboard structure
- Claude's discretion on lazy loading vs upfront loading — decide based on tab count and size
- Claude's discretion on shared UI extraction — only extract if duplication warrants it
- Claude's discretion on tab file naming — follow existing codebase naming patterns

### API module grouping
- Claude's discretion on domain grouping — read current api.ts and group by natural boundaries (backend resource mirroring likely, but evaluate)
- Claude's discretion on barrel export vs domain imports — pick based on current import patterns across frontend
- Shared axios instance in `api/client.ts` — all modules import the configured client (user decision)
- Claude's discretion on type colocation vs separate types file — pick based on current type organization

### Test database & fixtures
- Use production VPS PostgreSQL server with a **separate test database/schema** (e.g., `infinityboost_test`) — same server, isolated data
- Claude's discretion on fresh-each-run vs persist — pick based on test isolation needs and Alembic setup
- Claude's discretion on auth approach in tests — factory-minted JWTs vs mock OAuth (pick most practical)
- Tests run **locally** on dev machine, connecting to VPS PostgreSQL remotely (SSH tunnel or direct connection)

### Test scenario priorities
- Auth tests: **prioritize security edge cases** — expired JWT, malformed JWT, wrong signing key, role escalation attempts (user decision)
- Order lifecycle: Claude's discretion — cover most business-critical paths based on actual order model
- Payment flow: Claude's discretion — scope based on what payment logic exists in codebase
- SLA monitoring: Claude's discretion — pick approach based on how SLA monitoring is implemented

### Claude's Discretion
- Tab extraction: data fetching pattern, lazy loading, shared UI extraction, file naming
- API split: domain grouping criteria, export style, type organization
- Test DB: lifecycle (fresh vs persist), auth fixture approach
- Test depth: order lifecycle focus, payment scope, SLA test approach

</decisions>

<specifics>
## Specific Ideas

- User wants auth tests to catch security vulnerabilities (tampered tokens, expired tokens, role escalation) as the top priority
- Shared axios config is important — `api/client.ts` as single source of truth for base URL, interceptors, auth headers
- Test database must be on the same VPS PostgreSQL server as production, but completely separate schema/database
- Tests must run locally (dev machine), not on VPS — needs remote database connectivity

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope

</deferred>

---

*Phase: 07-code-quality-testing*
*Context gathered: 2026-02-04*
