# Phase 5: Frontend Dependencies (Safe) - Research

**Researched:** 2026-02-04
**Domain:** Frontend npm dependency upgrades (minor/patch within semver)
**Confidence:** HIGH

## Summary

This phase covers upgrading frontend dependencies without behavioral changes. The critical finding is that **most packages are already at or very close to their latest versions** thanks to caret (`^`) ranges in `package.json` and a recent `npm install`. The `npm outdated` audit reveals only small patch bumps within the current semver ranges for most packages, with one major version jump (`@vitejs/plugin-react` 4.x to 5.x) being the only significant upgrade requiring analysis.

The codebase already uses TanStack Query v5 API patterns correctly (single-object signatures, `useMutation` callbacks). TypeScript is already at 5.9.3 (the current latest stable). The `onSuccess`/`onError` callbacks found throughout the codebase are all on `useMutation` -- which is valid in v5, unlike `useQuery` where they were removed.

**Primary recommendation:** This phase is a low-risk "update lock file" operation for most packages, with `@vitejs/plugin-react` 4.7.0 to 5.1.3 being the one upgrade requiring careful evaluation due to its Node.js engine requirement change and default behavior changes.

## Standard Stack

### Current State (from `npm outdated`)

| Package | Current (lock) | Wanted (semver) | Latest (npm) | Action |
|---------|---------------|-----------------|--------------|--------|
| `@tanstack/react-query` | 5.90.14 | 5.90.20 | 5.90.20 | Patch bump -- trivial |
| `axios` | 1.13.2 | 1.13.4 | 1.13.4 | Patch bump -- trivial |
| `typescript` | 5.9.3 | 5.9.3 | 5.9.3 | **Already at latest** |
| `@vitejs/plugin-react` | 4.7.0 | 4.7.0 | 5.1.3 | **Major version jump** |
| `autoprefixer` | 10.4.23 | 10.4.24 | 10.4.24 | Patch bump -- trivial |
| `postcss` | 8.5.6 | 8.5.6 | 8.5.6 | **Already at latest** |
| `tailwindcss` | 3.4.19 | 3.4.19 | 4.1.18 | **Deferred (v2 scope)** |
| `vite` | 5.4.21 | 5.4.21 | 7.3.1 | **Deferred (v2 scope)** |

### React Ecosystem (Phase 6 -- EXCLUDED)

| Package | Current | Latest | Why Excluded |
|---------|---------|--------|-------------|
| `react` | 18.3.1 | 19.2.4 | Phase 6 React 19 migration |
| `react-dom` | 18.3.1 | 19.2.4 | Phase 6 React 19 migration |
| `react-router-dom` | 6.30.2 | 7.13.0 | Phase 6 (major version, React-entangled) |
| `@types/react` | 18.3.27 | 19.2.11 | Phase 6 (tracks React major) |
| `@types/react-dom` | 18.3.7 | 19.2.3 | Phase 6 (tracks React major) |

### Safe Upgrade Targets

| Package | From | To | Confidence |
|---------|------|----|-----------|
| `@tanstack/react-query` | ^5.14.0 (lock: 5.90.14) | ^5.90.20 (or keep ^5.14.0) | HIGH |
| `axios` | ^1.6.2 (lock: 1.13.2) | ^1.13.4 (or keep ^1.6.2) | HIGH |
| `autoprefixer` | ^10.4.16 (lock: 10.4.23) | ^10.4.24 (or keep ^10.4.16) | HIGH |
| `@vitejs/plugin-react` | ^4.2.1 (lock: 4.7.0) | 5.1.3 (requires version bump) | MEDIUM |

**Installation (if bumping package.json ranges):**
```bash
cd frontend
npm install @tanstack/react-query@latest axios@latest autoprefixer@latest
npm install -D @vitejs/plugin-react@5
```

**Or simply update the lock file without changing package.json:**
```bash
cd frontend
npm update
```

## Architecture Patterns

### Current Codebase Structure (relevant to upgrades)
```
frontend/
  src/
    main.tsx             # QueryClient setup, providers
    App.tsx              # Routes with lazy loading
    services/api.ts      # Axios instance, interceptors, all API calls
    components/*.tsx      # useQuery / useMutation consumers (27 files)
    pages/*.tsx           # Route-level components
    hooks/*.ts            # useWebSocket (uses queryClient.invalidateQueries)
    context/AuthContext.tsx
  vite.config.ts          # Plugin config, proxy, manual chunks
  postcss.config.js       # Tailwind + autoprefixer
  tsconfig.json           # strict: true, bundler moduleResolution
  tailwind.config.js      # Custom WoW theme
```

### TanStack Query Usage Pattern (already v5-compliant)
```typescript
// All useQuery calls use single-object signature (v5 pattern)
const { data, isLoading } = useQuery({
  queryKey: ['orders', statusFilter],
  queryFn: () => ordersApi.list({ status: statusFilter }),
  enabled: isAuthenticated,
})

// All useMutation calls use onSuccess/onError (valid in v5)
const mutation = useMutation({
  mutationFn: (data) => api.create(data),
  onSuccess: () => {
    queryClient.invalidateQueries({ queryKey: ['orders'] })
  },
  onError: (error: any) => { /* handle error */ },
})

// invalidateQueries uses object signature (v5 pattern)
queryClient.invalidateQueries({ queryKey: ['orders'] })
```

### Axios Usage Pattern (simple, no migration risk)
```typescript
// Single axios instance with interceptors
const api = axios.create({ baseURL: API_URL, headers: { 'Content-Type': 'application/json' } })
api.interceptors.request.use(...)  // Auth token
api.interceptors.response.use(...)  // 401 handler
// All API calls use this single instance -- no direct axios imports elsewhere
```

### Anti-Patterns to Avoid
- **Do not upgrade `@types/react` or `@types/react-dom`** -- these track React major versions and are Phase 6
- **Do not upgrade `tailwindcss` to v4** -- this is a complete rewrite, deferred to v2
- **Do not upgrade `vite` to v6/v7** -- deferred to v2
- **Do not upgrade `react-router-dom` to v7** -- breaking changes, Phase 6 scope

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Version compatibility checking | Manual version matrix | `npm outdated` + `npm ls` | npm resolves peer deps automatically |
| Lock file regeneration | Delete and recreate | `npm update` | Preserves transitive dependency resolutions |
| Deprecation audit | Manual grep | `npm audit` + TypeScript compiler | TS compiler catches type deprecations |
| Build verification | Manual page-by-page testing | `npm run build` + Playwright smoke | Build catches 95% of issues, Playwright catches the rest |

**Key insight:** Because the project uses caret ranges (`^`), most packages are already close to latest. Running `npm update` will bump the lock file to the latest matching versions. The only package requiring a `package.json` change is `@vitejs/plugin-react` (4.x to 5.x is a major version crossing the caret boundary).

## Common Pitfalls

### Pitfall 1: Upgrading @vitejs/plugin-react to v5 without verifying Node.js compatibility
**What goes wrong:** Build fails in Docker with engine mismatch error.
**Why it happens:** `@vitejs/plugin-react@5.x` requires `node ^20.19.0 || >=22.12.0`. The Dockerfile uses `node:20-alpine` which currently resolves to `20.20.0` (satisfies `^20.19.0`). However, if an older cached image is used, it could fail.
**How to avoid:** Verify Docker Node version before upgrading. The current `node:20-alpine` image (20.20.0) satisfies the requirement. Local Node (24.11.0) also satisfies `>=22.12.0`.
**Warning signs:** `npm install` warnings about engine mismatch.

### Pitfall 2: Confusing "already upgraded" with "needs package.json change"
**What goes wrong:** Planning unnecessary work. The lock file already has near-latest versions for most packages because caret ranges resolved to latest matching.
**Why it happens:** The package.json shows old minimum versions (e.g., `^5.14.0` for TanStack Query) but the lock file already has 5.90.14.
**How to avoid:** Use `npm outdated` to see Current vs Wanted vs Latest. Only packages where Wanted != Latest (or Current != Wanted) need attention. Packages where Wanted == Latest but package.json range is old only need a cosmetic bump if desired.
**Warning signs:** Spending time "upgrading" packages that `npm install` already resolved to latest.

### Pitfall 3: @vitejs/plugin-react v5 default exclude change
**What goes wrong:** Files in `node_modules` that were previously excluded by default might now be processed, or vice versa.
**Why it happens:** v5 changed the default `exclude` to `[/\/node_modules\//]` to allow processing files in node_modules directory. The wording is confusing -- it means the default exclude list now explicitly includes node_modules, whereas before it was implicit.
**How to avoid:** This project's `vite.config.ts` does not set a custom `exclude`. After upgrading, verify the build succeeds and HMR works correctly.
**Warning signs:** Longer build times, unexpected Babel transforms on vendor code.

### Pitfall 4: @vitejs/plugin-react v5 removes auto resolve.dedupe for react/react-dom
**What goes wrong:** Multiple React instances loaded if dependency tree has duplicates.
**Why it happens:** v4.x automatically added `react` and `react-dom` to `resolve.dedupe`. v5 no longer does this.
**How to avoid:** Check `npm ls react` and `npm ls react-dom` to verify single instances. This project is small and uses a flat dependency tree, so this is unlikely to be an issue. If needed, add `resolve: { dedupe: ['react', 'react-dom'] }` to `vite.config.ts`.
**Warning signs:** React "Invalid hook call" errors at runtime, multiple React copies in bundle.

### Pitfall 5: TypeScript already at latest -- no-op upgrade
**What goes wrong:** No issue, but wasted planning effort.
**Why it happens:** TypeScript 5.9.3 is already the latest stable. package.json has `^5.9.3` and lock file has `5.9.3`.
**How to avoid:** Acknowledge TypeScript is already current. No upgrade needed. The FDEP-02 requirement is already satisfied.
**Warning signs:** None -- just skip it.

### Pitfall 6: PostCSS already at latest -- no-op upgrade
**What goes wrong:** Same as TypeScript.
**Why it happens:** PostCSS 8.5.6 is the latest. package.json has `^8.4.32`, lock resolves to `8.5.6`.
**How to avoid:** Running `npm update` already has this at latest. FDEP-05 (postcss part) is already satisfied.
**Warning signs:** None.

## Code Examples

### Verifying actual installed versions
```bash
# Check what npm outdated reports
cd frontend && npm outdated

# Check installed vs wanted vs latest
npm ls @tanstack/react-query axios @vitejs/plugin-react autoprefixer postcss typescript

# Check for duplicate React instances (important for plugin-react v5)
npm ls react
npm ls react-dom
```

### Upgrading @vitejs/plugin-react to v5 (the only significant change)
```bash
# Install new major version
npm install -D @vitejs/plugin-react@5

# Verify build still works
npm run build

# Verify dev server starts
npm run dev
```

### Updating lock file for within-range patches
```bash
# This bumps all packages to their latest version within the caret range
npm update

# Verify lock file changed
git diff package-lock.json
```

### If resolve.dedupe is needed after plugin-react v5 upgrade
```typescript
// vite.config.ts - only add if npm ls shows multiple react instances
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  resolve: {
    dedupe: ['react', 'react-dom'], // Add only if needed
  },
  // ... rest of config unchanged
})
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| `@vitejs/plugin-react` 4.x with Babel-only transforms | 5.x with Oxc integration for rolldown-vite | 2025 | Not relevant for Vite 5 (Babel still used); future-proofs for Vite 7 |
| `react-refresh` 0.14 | 0.17 (v4.7.0) / 0.18 (v5.x) | 2025 | Internal HMR improvements, no API change |
| Manual `resolve.dedupe` | Was auto in v4.x, manual in v5.x | 2025 | Check needed only if multiple React copies exist |
| TypeScript 5.2-5.8 | TypeScript 5.9.3 | 2025 | Already at latest; includes deferred module evaluation, expandable hovers |

**Deprecated/outdated:**
- `@vitejs/plugin-react-oxc`: Deprecated, functionality merged into `@vitejs/plugin-react@5`
- `isInitialLoading` in TanStack Query v5: Still works but deprecated, use `isLoading` instead (not found in codebase -- no action needed)
- `cacheTime` in TanStack Query v5: Renamed to `gcTime` (not found in codebase -- no action needed)

## Open Questions

1. **Should package.json ranges be bumped cosmetically?**
   - What we know: Lock file already has near-latest for most packages. package.json still shows old minimums (e.g., `^5.14.0` for TanStack Query).
   - What's unclear: Whether the team prefers package.json to reflect "current reality" or just let caret ranges handle it.
   - Recommendation: Bump package.json ranges to match current installed versions for clarity. This is a cosmetic change with no functional impact but improves readability for future developers.

2. **Is @vitejs/plugin-react v5 upgrade safe or should we stay on v4.7.0?**
   - What we know: v5 works with Vite 5, Node 20.19+ (Docker has 20.20.0), same peer dep range as v4. Breaking changes are: (1) Node engine requirement, (2) no auto resolve.dedupe, (3) default exclude change, (4) react-refresh 0.17 to 0.18.
   - What's unclear: Whether the exclude/dedupe changes cause subtle issues in this specific project.
   - Recommendation: **Upgrade to v5.1.3.** The project satisfies all requirements, and staying on 4.x means missing future fixes while the 4.x branch is EOL. The breaking changes are minimal and verifiable with a build + smoke test.

3. **Should `@types/react` 18.x be bumped within major?**
   - What we know: Current is 18.3.27, wanted is 18.3.27 (already at wanted). Latest is 19.x which is Phase 6.
   - What's unclear: Nothing -- this is already at the latest 18.x.
   - Recommendation: No action. Already current within the React 18 line.

## Sources

### Primary (HIGH confidence)
- `npm outdated` output from project (actual installed versions vs available)
- `npm view` for peer dependencies and engine requirements
- `package-lock.json` analysis for actual resolved versions
- Codebase grep for TanStack Query patterns, axios usage, deprecated APIs

### Secondary (MEDIUM confidence)
- [npm: @tanstack/react-query](https://www.npmjs.com/package/@tanstack/react-query) - Latest version 5.90.19+
- [npm: @vitejs/plugin-react](https://www.npmjs.com/package/@vitejs/plugin-react) - Latest 5.1.3, peer deps verified
- [npm: typescript](https://www.npmjs.com/package/typescript) - Latest 5.9.3
- [npm: axios](https://www.npmjs.com/package/axios) - Latest 1.13.2+
- [npm: autoprefixer](https://www.npmjs.com/package/autoprefixer) - Latest 10.4.24
- [npm: postcss](https://www.npmjs.com/package/postcss) - Latest 8.5.6
- [GitHub: vite-plugin-react CHANGELOG](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react/CHANGELOG.md) - v5 breaking changes
- [TanStack Query v5 migration guide](https://tanstack.com/query/v5/docs/react/guides/migrating-to-v5) - Confirmed v5 API compliance
- [TypeScript 5.9 release notes](https://www.typescriptlang.org/docs/handbook/release-notes/typescript-5-9.html) - Breaking changes

### Tertiary (LOW confidence)
- WebSearch results for version compatibility claims (verified with npm view)

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH - Verified against actual npm registry and lock file
- Architecture: HIGH - Direct codebase analysis of all patterns
- Pitfalls: HIGH - Verified breaking changes against official changelogs and package metadata
- @vitejs/plugin-react v5 safety: MEDIUM - Breaking changes are documented but subtle edge cases possible

**Key discovery:** This phase is significantly simpler than initially scoped. Most packages are already at latest within their semver ranges. TypeScript and PostCSS require zero changes. The substantive work is:
1. Bumping `@vitejs/plugin-react` from 4.x to 5.x (the one real upgrade)
2. Running `npm update` to bump lock file for minor patches
3. Verifying build + routes work
4. Optionally bumping package.json ranges for clarity

**Research date:** 2026-02-04
**Valid until:** 2026-03-04 (30 days -- stable ecosystem, no major releases expected)
