# Phase 4: Backend Dependencies (Breaking) - Context

**Gathered:** 2026-02-04
**Status:** Ready for planning

<domain>
## Phase Boundary

Upgrade FastAPI, Pydantic, pydantic-settings, uvicorn, httpx to latest versions. Replace python-jose with PyJWT. Upgrade aiofiles, pywebpush, and python-multipart. All upgrades involve breaking API changes requiring code modifications across backend schemas, auth, and middleware.

</domain>

<decisions>
## Implementation Decisions

### JWT migration (python-jose to PyJWT)
- Force re-login is acceptable — no need for backward-compatible token validation
- Backend is the sole JWT consumer — no external systems validate tokens
- Algorithm choice: Claude's discretion based on current usage
- Claims structure: Claude's discretion — propose changes only if clearly beneficial

### Pydantic v2 migration approach
- Migration style: Claude's discretion — pick clean break vs gradual based on schema count and complexity
- Method renames (.dict() -> .model_dump(), etc.): Claude's discretion based on call site count
- ORM mode usage: Unknown — Claude must inventory during research
- Custom validators: Unknown — Claude must inventory validators during research
- Full audit of all schemas for Optional field handling (explicit = None defaults)

### Deployment & rollback
- Brief downtime is acceptable for this upgrade
- Rollback strategy: Tag pre-upgrade Docker image for instant rollback
- Deployment cadence (separate vs bundled releases): Claude's discretion based on dependency coupling
- Verification: Automated verification script (same pattern as Phase 3)

### Validation strictness
- Use Pydantic v2 strict mode (no silent type coercion)
- If strict mode breaks frontend calls, fix the frontend in this phase (not deferred)
- Full schema audit for Optional field and None default changes
- Response serialization (exclude_unset behavior): Claude's discretion based on frontend expectations

### Claude's Discretion
- JWT signing algorithm selection (keep current or change)
- JWT claims structure changes
- Pydantic migration approach (clean break vs gradual compat layer)
- Method rename strategy (update all call sites vs compat config)
- Deployment cadence (per-plan releases vs single bundle)
- FastAPI response_model serialization behavior

</decisions>

<specifics>
## Specific Ideas

- Verification script should follow the Phase 3 pattern (automated endpoint checks, status code validation)
- Pre-upgrade Docker image must be tagged before deployment for instant rollback
- Frontend fixes are in-scope when strict validation reveals type mismatches — don't defer to Phase 5

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope

</deferred>

---

*Phase: 04-backend-dependencies-breaking*
*Context gathered: 2026-02-04*
