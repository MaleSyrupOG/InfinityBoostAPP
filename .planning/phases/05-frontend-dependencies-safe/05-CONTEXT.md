# Phase 5: Frontend Dependencies (Safe) - Context

**Gathered:** 2026-02-04
**Status:** Ready for planning

<domain>
## Phase Boundary

Upgrade frontend dependencies (TanStack Query, TypeScript, Vite plugin, axios, PostCSS, and any other safe upgrades discovered via npm outdated audit) without behavioral changes. React ecosystem packages (react, react-dom, react-router-dom, react-helmet-async, @types/react) are excluded — those are Phase 6.

</domain>

<decisions>
## Implementation Decisions

### Upgrade Sequencing
- Single plan (05-01) covering all packages — no multi-plan split
- Claude determines commit order based on dependency relationships between packages
- Full npm outdated audit to discover all safe upgrades, not just the 5 listed in roadmap
- Claude determines which packages are safe vs React-entangled based on peer dependency analysis — exclude React ecosystem packages

### Verification Approach
- Build must pass (`npm run build`) with zero errors
- TypeScript compilation must be clean (zero type errors)
- Playwright smoke tests covering full navigation — every route loads without console errors
- Tests run against live backend (Docker compose up required)
- Follows the verification script pattern established in backend phases

### Breaking Change Tolerance
- Claude decides version pinning strategy per package (exact vs caret) based on stability and risk
- Fix all deprecation warnings during upgrade — clean slate going into Phase 6
- Claude inspects current TanStack Query version and determines safest upgrade target
- Fix all new TypeScript strict mode errors — do not loosen strict config

### Rollback Strategy
- Git revert for rollback if a package causes issues post-deploy
- Commit package-lock.json for fully reproducible installs
- No backup files — git history is the safety net
- Direct deploy to production after local Playwright verification — consistent with backend phase workflow

### Claude's Discretion
- Commit grouping order (which packages upgrade together, which get isolated commits)
- Exact version targets for each package based on compatibility analysis
- Which packages from npm outdated qualify as "safe" vs React-entangled
- TanStack Query major version decision (stay on current major or upgrade)
- Version pinning strategy (exact vs caret) per package

</decisions>

<specifics>
## Specific Ideas

- Follow the same pattern as backend dependency phases: audit, upgrade, verify, deploy
- Playwright tests should cover all routes, not just key pages — full navigation smoke test
- "If it builds and all routes load without console errors, it ships"

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope

</deferred>

---

*Phase: 05-frontend-dependencies-safe*
*Context gathered: 2026-02-04*
