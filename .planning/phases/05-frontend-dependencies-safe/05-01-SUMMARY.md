---
phase: 05-frontend-dependencies-safe
plan: 01
subsystem: frontend
tags: [npm, vite, plugin-react, tanstack-query, axios, autoprefixer, postcss, dependency-upgrade]
requires:
  - phase-04 (stable backend API before frontend changes)
provides:
  - all safe frontend dependencies at latest stable versions
  - @vitejs/plugin-react v5.1.3 (major upgrade from 4.x)
  - verified build toolchain (tsc + vite build + Docker)
  - phase 5 verification script (scripts/verify_phase05.sh)
affects:
  - phase-06 (React 19 migration -- clean dependency baseline established)
tech-stack:
  upgraded:
    - "@vitejs/plugin-react": "4.7.0 -> 5.1.3"
    - "@tanstack/react-query": "5.90.14 -> 5.90.20"
    - "axios": "1.13.2 -> 1.13.4"
    - "autoprefixer": "10.4.23 -> 10.4.24"
    - "react-router-dom": "6.30.2 -> 6.30.3"
  already-current:
    - "typescript": "5.9.3 (already at latest)"
    - "postcss": "8.5.6 (already at latest)"
  excluded:
    - "react/react-dom": "Phase 6"
    - "@types/react/@types/react-dom": "Phase 6"
    - "react-router-dom v7": "Phase 6"
    - "tailwindcss v4": "Deferred to v2"
    - "vite v6/v7": "Deferred to v2"
key-files:
  modified:
    - frontend/package.json
    - frontend/package-lock.json
  created:
    - scripts/verify_phase05.sh
key-decisions:
  - id: "05-01-D1"
    decision: "Caret ranges updated to reflect installed versions for readability"
    context: "package.json showed old minimums (e.g., ^5.14.0 for TanStack Query) while lock file had 5.90.20"
  - id: "05-01-D2"
    decision: "No resolve.dedupe needed after plugin-react v5 upgrade"
    context: "npm ls react confirmed single instance -- flat dependency tree avoids duplicates"
  - id: "05-01-D3"
    decision: "react-router-dom 6.30.3 patch included as safe upgrade"
    context: "Patch within same major, no breaking changes; v7 jump excluded as Phase 6"
  - id: "05-01-D4"
    decision: "esbuild CVE (GHSA-67mh-4wv8-2f99) accepted -- dev-only, fix requires vite v7 (deferred)"
    context: "2 moderate severity vulns in esbuild <=0.24.2 via vite; only affects dev server, not production builds"
  - id: "05-01-D5"
    decision: "Curl-based route smoke test instead of Playwright"
    context: "SPA serves same index.html for all routes; curl validates HTTP 200 for all 18 routes; Playwright adds complexity without proportional value for this phase"
duration: "~6 min"
completed: "2026-02-04"
---

# Phase 5 Plan 1: Safe Frontend Dependency Upgrades Summary

**@vitejs/plugin-react 4.7.0 to 5.1.3, patch bumps for TanStack Query/axios/autoprefixer, zero code changes required**

## Performance

| Metric | Value |
|--------|-------|
| Duration | ~6 min |
| Tasks | 2/2 |
| Commits | 2 |
| Files modified | 2 |
| Files created | 1 |
| Code changes required | 0 (all upgrades API-compatible) |

## Accomplishments

1. **Upgraded @vitejs/plugin-react from 4.7.0 to 5.1.3** (FDEP-03) -- major version with no code changes. Verified no duplicate react instances (v5 removed auto resolve.dedupe, but flat dependency tree avoids the issue).

2. **Bumped all within-range packages via npm update** -- @tanstack/react-query 5.90.14->5.90.20, axios 1.13.2->1.13.4, autoprefixer 10.4.23->10.4.24, react-router-dom 6.30.2->6.30.3. All patch-level, zero API changes.

3. **Updated package.json ranges to reflect installed versions** -- improved readability for future developers. Old minimums like `^5.14.0` for TanStack Query updated to `^5.90.20`.

4. **Confirmed TypeScript 5.9.3 and PostCSS 8.5.6 already at latest** -- FDEP-02 and FDEP-05 (postcss part) were pre-satisfied. No work needed.

5. **Created verification script** (scripts/verify_phase05.sh) with 10 automated checks covering all FDEP requirements, react deduplication, TypeScript compilation, production build, and safe package audit.

6. **Docker build validated** -- node:20-alpine (20.20.0) satisfies plugin-react v5's `^20.19.0` engine requirement. Build produces identical chunk structure.

7. **Route smoke test passed** -- all 18 routes defined in App.tsx return HTTP 200 from the Docker container. Static assets (CSS, JS) load correctly.

## Task Commits

| Task | Name | Commit | Key Changes |
|------|------|--------|-------------|
| 1 | Audit and upgrade all safe frontend dependencies | 3f95b7e | package.json, package-lock.json |
| 2 | Build verification and route smoke test | a8dde30 | scripts/verify_phase05.sh |

## Files Modified

| File | Change |
|------|--------|
| frontend/package.json | Version ranges updated for 6 safe packages |
| frontend/package-lock.json | Lock file regenerated with upgraded transitive deps |
| scripts/verify_phase05.sh | New: 10-check verification script for FDEP-01 through FDEP-05 |

## Decisions Made

| ID | Decision | Rationale |
|----|----------|-----------|
| 05-01-D1 | Caret ranges bumped to installed versions | Readability: `^5.90.20` communicates "we tested with 5.90.20" better than `^5.14.0` |
| 05-01-D2 | No resolve.dedupe config needed | npm ls react shows single instance; flat dependency tree |
| 05-01-D3 | react-router-dom 6.30.3 included as safe | Patch within same major; v7 excluded as Phase 6 |
| 05-01-D4 | esbuild CVE accepted (dev-only) | Fix requires vite v7 (deferred to v2); dev server only, not production |
| 05-01-D5 | Curl smoke test over Playwright | SPA serves same HTML for all routes; curl validates routing; lower complexity |

## Deviations from Plan

None -- plan executed exactly as written.

## Issues Encountered

1. **npm audit shows 2 moderate vulnerabilities** (esbuild <=0.24.2 via vite) -- dev-server-only CVE. Fix requires vite v7 which is deferred to v2 scope. No production impact. Documented as decision 05-01-D4.

2. **Verification script required adjustments for Windows/Git Bash compatibility** -- npm ls output format differences and grep behavior required `tr -d '[:space:]'` and adjusted thresholds. Fixed inline during task 2.

## Next Phase Readiness

Phase 6 (React 19 Migration) prerequisites satisfied:
- All safe dependencies current -- clean baseline for React 19 upgrade
- Zero TypeScript errors -- no pre-existing type issues to complicate React 19 types
- Zero deprecation warnings in build output -- clean state
- vite.config.ts unchanged -- no config complications for React 19
- react-helmet-async compatibility with React 19 remains unconfirmed (flagged in STATE.md blockers)
