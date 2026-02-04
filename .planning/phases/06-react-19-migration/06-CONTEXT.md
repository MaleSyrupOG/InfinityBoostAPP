# Phase 6: React 19 Migration - Context

**Gathered:** 2026-02-04
**Status:** Ready for planning

<domain>
## Phase Boundary

Upgrade React 18 to React 19, react-router-dom v6 to react-router v7, update TypeScript types, and resolve react-helmet-async compatibility. All existing pages and functionality must continue working identically. No new features or capabilities.

</domain>

<decisions>
## Implementation Decisions

### Migration strategy
- Two-step approach: React 18.3 intermediate upgrade first, then React 19
- React 18.3 is a local verification step only — do NOT deploy separately. Use it to surface deprecation warnings, fix them, then continue to React 19
- Modernize during migration: when touching files for React 19 compatibility, also adopt new patterns (remove forwardRef wrappers, use ref as prop, etc.)
- Adopt new React 19 APIs where natural: if a file is already being modified, use new APIs (e.g., `use()`) where they simplify the code. Don't rewrite files just to adopt new APIs.

### react-router v7 approach
- Automated find-replace for import path changes (`react-router-dom` → `react-router`)
- OAuth callback route implementation needs investigation during research (user unsure of special routing behavior)
- Lazy-loaded routes and route guards need investigation during research (user unsure if present)

### Helmet-async replacement
- SEO matters — proper meta descriptions, OG tags, and titles are required
- SSR vs SPA status needs investigation during research (user unsure)
- If helmet-async doesn't work with React 19: replace with an alternative (React 19 built-in metadata or maintained library)
- If helmet-async does work with React 19: keep or replace based on maintenance health assessment

### Console error tolerance
- Deprecation warnings are acceptable temporarily after migration
- Console errors (red) must be zero — all errors resolved before shipping

### Incompatible dependencies
- If a third-party component doesn't support React 19: find a replacement, not patch/fork

### Verification approach
- Automated browser tests (Playwright) covering all page renders — every route renders without console errors
- This is in addition to build success and TypeScript zero-error compilation

### Claude's Discretion
- react-router v7: compat mode vs full migration (assess codebase complexity and pick safest path)
- Helmet-async: replacement library choice if needed (assess what codebase actually needs — SSR? deduplication? just titles?)
- Helmet-async: keep vs replace if it works on React 19 (assess maintenance health)
- Which new React 19 APIs to adopt in modified files (judge whether it simplifies or adds risk)

</decisions>

<specifics>
## Specific Ideas

- Automated import renaming for react-router package change (bulk find-replace, not file-by-file)
- Playwright tests should cover every route, not just critical paths — verify zero console errors across the board
- React 18.3 step is diagnostic only, folded into the same deploy as React 19

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope

</deferred>

---

*Phase: 06-react-19-migration*
*Context gathered: 2026-02-04*
