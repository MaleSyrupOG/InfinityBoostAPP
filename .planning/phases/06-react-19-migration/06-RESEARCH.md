# Phase 6: React 19 Migration - Research

**Researched:** 2026-02-04
**Domain:** React 19 upgrade, react-router v7, helmet-async replacement, TypeScript type updates
**Confidence:** HIGH

## Summary

This research covers the complete migration path from React 18.3.1 to React 19, react-router-dom v6 to react-router v7, and replacement of react-helmet-async with a React 19-compatible alternative. The codebase is already on React 18.3.1 (upgraded in Phase 5), which eliminates the planned intermediate upgrade step -- the 18.3 deprecation warnings can be checked immediately.

The codebase is in excellent shape for migration: no `forwardRef` usage, no class components, no `defaultProps`, no `propTypes`, no string refs, no legacy context. The React 19 breaking changes that apply are limited to TypeScript type changes (one `useRef` call without argument) and potential third-party library compatibility. The react-router migration is straightforward (18 files with import changes, plus vite.config.ts manual chunks). The helmet-async replacement is the highest-risk item due to the library being unmaintained and not supporting React 19 peer dependencies.

**Primary recommendation:** Replace react-helmet-async with React 19's native metadata support (built-in `<title>`, `<meta>`, `<link>` hoisting). The codebase is an SPA with simple metadata needs (title, description, OG tags, canonical) and only 2 files use the library. Native React 19 metadata is the simplest path with zero additional dependencies.

## Standard Stack

The established libraries/tools for this migration:

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| react | ^19.0.0 (latest 19.2.4) | UI framework | Target upgrade |
| react-dom | ^19.0.0 (latest 19.2.4) | DOM renderer | Must match react version |
| react-router | ^7.0.0 (latest 7.12.0) | Client-side routing | Replaces react-router-dom v6 |
| @types/react | ^19.0.0 (latest 19.2.8) | TypeScript types | Must match react version |
| @types/react-dom | ^19.0.0 | TypeScript types | Must match react-dom version |

### Supporting (Unchanged - Already Compatible)
| Library | Current Version | Purpose | React 19 Status |
|---------|---------|---------|-------------|
| @tanstack/react-query | ^5.90.20 | Data fetching | Compatible (supports React 18+) |
| @vitejs/plugin-react | ^5.1.3 | Vite React plugin | Compatible with React 19 |
| vite | ^5.0.8 | Build tool | Compatible |

### Removed
| Library | Reason |
|---------|--------|
| react-router-dom | Consolidated into `react-router` in v7 |
| react-helmet-async | Unmaintained, no React 19 peer dep support; replaced by native metadata |

### Alternatives Considered (Helmet Replacement)
| Option | Tradeoff | Recommendation |
|--------|----------|----------------|
| React 19 native metadata | Zero dependencies, built-in hoisting to head; no deduplication (last rendered wins) | **USE THIS** -- SPA with simple needs |
| @dr.pogodin/react-helmet v2.0.4 | Drop-in replacement for react-helmet-async; maintained; supports React 19 | Fallback if native metadata proves insufficient |
| @dr.pogodin/react-helmet v3.x | Evolved API, may have breaking changes from v2 | Avoid -- unnecessary complexity |

**Rationale for native metadata over @dr.pogodin/react-helmet:** The codebase uses the SEO component in only 7 pages. Each page renders one `<SEO>` component. There is no nested/competing metadata scenario requiring deduplication. React 19 natively hoists `<title>`, `<meta>`, and `<link>` to `<head>`. The SEO component can be refactored to render these tags directly instead of using `<Helmet>`. This eliminates a dependency entirely.

**Installation:**
```bash
# Remove old packages
npm uninstall react-router-dom react-helmet-async

# Install new packages
npm install react@^19.0.0 react-dom@^19.0.0 react-router@latest

# Install new types
npm install -D @types/react@^19.0.0 @types/react-dom@^19.0.0
```

## Architecture Patterns

### Recommended Migration Order
```
1. Check 18.3 deprecation warnings (already on 18.3.1)
2. Run TypeScript codemods for React 19 types
3. Upgrade react + react-dom to 19
4. Upgrade @types/react + @types/react-dom to 19
5. Fix TypeScript compilation errors
6. Replace react-helmet-async with native metadata
7. Migrate react-router-dom to react-router v7
8. Update vite.config.ts manual chunks
9. Verify build, types, and runtime
10. Write Playwright verification tests
```

### Pattern 1: React 19 Native Metadata (Replacing Helmet)
**What:** Use React 19's built-in document metadata hoisting instead of react-helmet-async.
**When to use:** SPA with simple per-page metadata, no server-side rendering needs.

Current SEO component (react-helmet-async):
```typescript
// BEFORE: frontend/src/components/SEO.tsx
import { Helmet } from 'react-helmet-async';

export function SEO({ title, description, keywords, canonical, ogImage, noIndex }: SEOProps) {
  return (
    <Helmet>
      <title>{fullTitle}</title>
      <meta name="description" content={description} />
      <meta property="og:title" content={fullTitle} />
      {/* ... more meta tags ... */}
    </Helmet>
  );
}
```

Migrated SEO component (React 19 native):
```typescript
// AFTER: frontend/src/components/SEO.tsx
// No imports needed -- title, meta, link are native JSX elements in React 19

export function SEO({ title, description, keywords, canonical, ogImage, noIndex }: SEOProps) {
  const fullTitle = title.includes('Infinity Boost') ? title : `${title} | Infinity Boost`;
  const canonicalUrl = canonical || `${BASE_URL}${window.location.pathname}`;

  return (
    <>
      <title>{fullTitle}</title>
      <meta name="description" content={description} />
      <meta name="keywords" content={keywords} />
      <meta name="robots" content={noIndex ? "noindex, nofollow" : "index, follow"} />
      <link rel="canonical" href={canonicalUrl} />
      <meta property="og:type" content="website" />
      <meta property="og:url" content={canonicalUrl} />
      <meta property="og:title" content={fullTitle} />
      <meta property="og:description" content={description} />
      <meta property="og:image" content={ogImage} />
      <meta name="twitter:card" content="summary_large_image" />
      <meta name="twitter:url" content={canonicalUrl} />
      <meta name="twitter:title" content={fullTitle} />
      <meta name="twitter:description" content={description} />
      <meta name="twitter:image" content={ogImage} />
    </>
  );
}
```

Also remove from `main.tsx`:
```typescript
// REMOVE: HelmetProvider wrapper
// import { HelmetProvider } from 'react-helmet-async'
// <HelmetProvider> ... </HelmetProvider>
```

### Pattern 2: react-router v7 Import Migration
**What:** Bulk rename all imports from `react-router-dom` to `react-router`.
**When to use:** All 18 source files that import from react-router-dom.

```typescript
// BEFORE
import { BrowserRouter } from 'react-router-dom'
import { Routes, Route } from 'react-router-dom'
import { Link, Outlet, useNavigate, useSearchParams } from 'react-router-dom'
import { Navigate } from 'react-router-dom'
import { useParams } from 'react-router-dom'

// AFTER -- all from 'react-router'
import { BrowserRouter } from 'react-router'
import { Routes, Route } from 'react-router'
import { Link, Outlet, useNavigate, useSearchParams } from 'react-router'
import { Navigate } from 'react-router'
import { useParams } from 'react-router'
```

**Batch command (PowerShell for Windows):**
```powershell
Get-ChildItem -Path frontend/src -Recurse -Include *.tsx,*.ts | ForEach-Object {
  (Get-Content $_.FullName) -replace "from 'react-router-dom'", "from 'react-router'" -replace 'from "react-router-dom"', 'from "react-router"' | Set-Content $_.FullName
}
```

### Pattern 3: vite.config.ts Manual Chunks Update
**What:** Update the Rollup manual chunks configuration.
```typescript
// BEFORE
manualChunks: {
  'vendor-react': ['react', 'react-dom', 'react-router-dom'],
}

// AFTER
manualChunks: {
  'vendor-react': ['react', 'react-dom', 'react-router'],
}
```

### Pattern 4: TypeScript useRef Fix
**What:** Fix `useRef()` calls that lack an argument (TypeScript error in @types/react@19).
```typescript
// BEFORE (line 26 in useWebSocket.ts) -- TS error in React 19 types
const reconnectTimeoutRef = useRef<ReturnType<typeof setTimeout>>()

// AFTER -- explicitly pass undefined
const reconnectTimeoutRef = useRef<ReturnType<typeof setTimeout>>(undefined)
```

### Anti-Patterns to Avoid
- **Do not use `--legacy-peer-deps` or `--force`**: If npm install fails due to peer deps, fix the root cause (remove/replace incompatible packages first).
- **Do not fork react-helmet-async**: The library is unmaintained and React 19 has native alternatives.
- **Do not use `react-router/dom` for BrowserRouter**: In v7, `BrowserRouter` exports from `react-router` directly. The `/dom` subpath is only for `RouterProvider` with `flushSync` wiring.
- **Do not enable future flags on v6 before upgrading**: The codebase does not use data routers, loaders, fetchers, or splat routes. No future flags need to be enabled because none of the affected features are used.

## Don't Hand-Roll

Problems that look simple but have existing solutions:

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| TypeScript type migration | Manual type fixes one-by-one | `npx types-react-codemod@latest preset-19 ./frontend/src` | Handles useRef changes, deprecated types, scoped JSX, ref callback returns automatically |
| Import path bulk rename | Manual file-by-file editing | PowerShell/sed batch replace | 18 files with identical text substitution |
| React 19 migration codemods | Manual code inspection | `npx codemod@latest react/19/migration-recipe` | Catches edge cases in defaultProps, string refs, etc. |

**Key insight:** The codebase is clean enough that codemods may produce zero changes (no forwardRef, no class components, no defaultProps, no propTypes). But run them anyway as a safety net -- they take seconds and catch things humans miss.

## Common Pitfalls

### Pitfall 1: npm Peer Dependency Conflicts
**What goes wrong:** `npm install react@19` fails because react-helmet-async requires `react@^16.6.0 || ^17.0.0 || ^18.0.0`.
**Why it happens:** react-helmet-async has a strict peer dependency that excludes React 19.
**How to avoid:** Remove react-helmet-async BEFORE upgrading React. Sequence: (1) refactor SEO component to use native metadata, (2) remove react-helmet-async, (3) remove HelmetProvider from main.tsx, (4) then upgrade React.
**Warning signs:** npm error about "unable to resolve dependency tree."

### Pitfall 2: vite.config.ts Manual Chunks Referencing Old Package
**What goes wrong:** Build fails or produces incorrect chunks because `react-router-dom` is still referenced in `manualChunks` but the package no longer exists.
**Why it happens:** vite.config.ts is outside `src/` so it is easy to miss in import renames.
**How to avoid:** Update `vite.config.ts` `manualChunks` from `react-router-dom` to `react-router` as part of the router migration step.
**Warning signs:** Build warning about unresolved module or chunk splitting not working.

### Pitfall 3: useRef TypeScript Errors After Type Upgrade
**What goes wrong:** `useRef<T>()` without an argument becomes a TypeScript error.
**Why it happens:** React 19 types require an explicit argument to `useRef`. `useRef<T>()` must become `useRef<T>(undefined)` or `useRef<T>(null)`.
**How to avoid:** Run `npx types-react-codemod@latest preset-19 ./frontend/src` which fixes this automatically. In this codebase, only one instance exists: `useWebSocket.ts` line 26.
**Warning signs:** TypeScript error "Expected 1 arguments, but got 0."

### Pitfall 4: React 19 Native Metadata Title Duplication
**What goes wrong:** Multiple `<title>` tags appear in `<head>` because React 19 does not deduplicate them.
**Why it happens:** React 19 native metadata hoists ALL `<title>` tags, unlike react-helmet which keeps only the last one.
**How to avoid:** Ensure only one `<title>` renders at a time. In this SPA, each route renders one SEO component with one title -- no issue expected. The Layout component does not render its own title, so there is no parent-child title conflict.
**Warning signs:** Multiple `<title>` elements in devtools `<head>` inspection.

### Pitfall 5: React.StrictMode Double-Invoking Ref Callbacks
**What goes wrong:** Ref callbacks fire twice in development mode (not production).
**Why it happens:** React 19 StrictMode now double-invokes ref callbacks to simulate mount/unmount/remount for Suspense compatibility.
**How to avoid:** This is expected behavior in dev. The codebase uses `useRef` objects (not ref callbacks), so this does not apply. No ref callback patterns (`ref={el => ...}`) found in the codebase.
**Warning signs:** Seeing ref-related code run twice in dev console.

### Pitfall 6: AuthCallback useRef(false) Pattern in StrictMode
**What goes wrong:** The `hasRun = useRef(false)` pattern in AuthCallback.tsx is specifically designed to prevent double-execution in React 18 StrictMode. React 19 StrictMode behavior changes could interact with this.
**Why it happens:** StrictMode double-renders components. The hasRun ref prevents the OAuth callback exchange from running twice.
**How to avoid:** This pattern still works correctly in React 19. The ref persists across StrictMode re-renders. No changes needed.
**Warning signs:** OAuth callback failing or executing twice.

## Code Examples

### Complete main.tsx After Migration
```typescript
// Source: Derived from current main.tsx + React 19 migration requirements
import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import App from './App'
import { AuthProvider } from './context/AuthContext'
import './index.css'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
})

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AuthProvider>
          <App />
        </AuthProvider>
      </BrowserRouter>
    </QueryClientProvider>
  </React.StrictMode>,
)

// Service worker registration unchanged
```

Changes from current:
- Removed `HelmetProvider` import and wrapper
- Changed `BrowserRouter` import from `react-router-dom` to `react-router`

### Playwright Test Structure for Route Verification
```typescript
// Source: Playwright best practices + route list from App.tsx
import { test, expect } from '@playwright/test';

const PUBLIC_ROUTES = [
  '/',
  '/services',
  '/lookup',
  '/join-team',
  '/become-advertiser',
  '/bundles',
  '/affiliate',
  '/terms',
  '/privacy',
  '/legal',
];

// Auth-required routes will redirect or show login prompt
const AUTH_ROUTES = [
  '/dashboard',
  '/booster',
  '/advertiser',
  '/admin',
  '/disputes',
  '/settings',
];

// Parameterized routes need test data
const PARAM_ROUTES = [
  '/bundle/test-bundle-id',
];

// OAuth callback route -- tested separately
const OAUTH_ROUTE = '/auth/callback';

for (const route of PUBLIC_ROUTES) {
  test(`${route} renders without console errors`, async ({ page }) => {
    const errors: string[] = [];
    page.on('console', msg => {
      if (msg.type() === 'error') errors.push(msg.text());
    });

    await page.goto(route);
    await page.waitForLoadState('networkidle');

    expect(errors).toEqual([]);
  });
}
```

## Codebase Analysis

### Investigation Results (from CONTEXT.md questions)

**OAuth callback route:** The `/auth/callback` route is a standard lazy-loaded page component (AuthCallback.tsx). It receives Discord OAuth `code` parameter via URL search params, exchanges it for a token, and navigates to the dashboard. No special routing behavior -- it is a regular `<Route>` inside the main `<Routes>`. Migration impact: only the import path change from `react-router-dom` to `react-router`.

**Lazy-loaded routes:** YES -- all 17 page components are lazy-loaded via `React.lazy()` at module scope in App.tsx. This is correct placement for React 19 compatibility (lazy calls must be at module scope, not inside components). No changes needed.

**Route guards:** NO explicit route guard components exist (no `ProtectedRoute`, `PrivateRoute`, etc.). Auth protection is handled inline: `AdminDashboard` and `Dashboard` use `<Navigate to="/" replace />` for unauthorized access. The `Layout` component conditionally renders a "Discord Membership Required" screen for non-guild members. This pattern works identically in react-router v7.

**SSR status:** This is a pure SPA. No server-side rendering. `main.tsx` uses `ReactDOM.createRoot` (client-only). No `hydrateRoot`, no SSR framework. This means React 19's native metadata is sufficient -- no SSR head extraction needed.

**react-router v7 compat mode assessment:** NOT NEEDED. The codebase uses only basic routing APIs: `BrowserRouter`, `Routes`, `Route`, `Link`, `Navigate`, `Outlet`, `useNavigate`, `useSearchParams`, `useParams`. It does NOT use: data routers (`createBrowserRouter`), loaders, actions, fetchers, `json()`, `defer()`, `formMethod`, splat routes (`*`), or any features that require future flags. A direct migration (import rename + package swap) is the safest and simplest path.

### Files Requiring Changes

**Import path changes (react-router-dom -> react-router):** 18 files
1. `src/App.tsx` - Routes, Route
2. `src/main.tsx` - BrowserRouter
3. `src/components/Layout.tsx` - Link, Outlet, useNavigate, useSearchParams
4. `src/components/BundleCard.tsx` - Link
5. `src/components/HiringBanner.tsx` - Link
6. `src/components/FlashSaleBanner.tsx` - Link
7. `src/components/NotificationBell.tsx` - Link
8. `src/components/SeasonalEventBanner.tsx` - Link
9. `src/pages/AdminDashboard.tsx` - Navigate
10. `src/pages/AuthCallback.tsx` - useNavigate, useSearchParams
11. `src/pages/BundleDetail.tsx` - useParams, Link, useNavigate
12. `src/pages/Dashboard.tsx` - Link, Navigate
13. `src/pages/DisputesPage.tsx` - useSearchParams
14. `src/pages/Home.tsx` - Link
15. `src/pages/JoinTeam.tsx` - Link
16. `src/pages/OrderLookup.tsx` - useSearchParams
17. `src/pages/Services.tsx` - useNavigate
18. `src/hooks/useReferral.ts` - useSearchParams

**Helmet removal (2 files):**
1. `src/main.tsx` - Remove HelmetProvider import and wrapper
2. `src/components/SEO.tsx` - Replace Helmet with native JSX metadata tags

**TypeScript fixes (1 file):**
1. `src/hooks/useWebSocket.ts` - Add `undefined` argument to `useRef<ReturnType<typeof setTimeout>>()`

**Build config (1 file):**
1. `vite.config.ts` - Change `react-router-dom` to `react-router` in manualChunks

**package.json:**
1. Remove `react-router-dom`, `react-helmet-async` from dependencies
2. Add `react-router` to dependencies
3. Update `react`, `react-dom` to `^19.0.0`
4. Update `@types/react`, `@types/react-dom` to `^19.0.0`

### Complete Route List for Verification
| Route | Component | Auth Required | SEO Component Used |
|-------|-----------|--------------|-------------------|
| `/` | Home | No | No |
| `/services` | Services | No | Yes |
| `/lookup` | OrderLookup | No | Yes |
| `/join-team` | JoinTeam | No | Yes |
| `/become-advertiser` | BecomeAdvertiser | No | Yes |
| `/bundles` | Bundles | No | Yes |
| `/bundle/:id` | BundleDetail | No | No |
| `/affiliate` | Affiliate | No | Yes |
| `/disputes` | DisputesPage | Inline check | No |
| `/settings` | Settings | Inline check | No |
| `/dashboard` | Dashboard | Yes (Navigate redirect) | No |
| `/booster` | BoosterDashboard | Inline check | No |
| `/advertiser` | AdvertiserDashboard | Inline check | No |
| `/admin` | AdminDashboard | Yes (Navigate redirect) | No |
| `/auth/callback` | AuthCallback | No (receives OAuth code) | No |
| `/terms` | TermsOfService | No | No |
| `/privacy` | PrivacyPolicy | No | No |
| `/legal` | LegalNotice | No | No |

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| react-helmet-async for metadata | React 19 native `<title>`, `<meta>`, `<link>` hoisting | React 19 (Dec 2024) | No library needed for simple SPA metadata |
| `forwardRef` wrapper for ref forwarding | `ref` as a regular prop | React 19 (Dec 2024) | Simpler code, fewer wrappers (N/A for this codebase -- no forwardRef used) |
| `react-router-dom` package | `react-router` single package | react-router v7 (Late 2024) | Package consolidation, simpler imports |
| `useRef<T>()` no argument | `useRef<T>(undefined)` required | @types/react 19 | TypeScript strictness improvement |
| `ReactElement["props"]` is `any` | `ReactElement["props"]` is `unknown` | @types/react 19 | Type safety improvement |
| `MutableRefObject<T>` | All refs are mutable, type deprecated | @types/react 19 | Simplified ref types |

**Deprecated/outdated:**
- `react-helmet-async`: Last published 2+ years ago. Peer deps do not include React 19. Not maintained.
- `react-router-dom` as a separate package: Consolidated into `react-router` in v7.
- `React.createFactory`, `ReactDOM.render`, `ReactDOM.findDOMNode`: Removed in React 19 (none used in codebase).

## Open Questions

1. **React 19 native metadata and OG tag deduplication**
   - What we know: React 19 hoists `<meta>` tags to `<head>` automatically. Documentation does not explicitly describe deduplication behavior for `<meta name="...">` or `<meta property="og:...">` tags.
   - What's unclear: If a page unmounts and a new page mounts, do the old meta tags get cleaned up? In an SPA with client-side routing, old metadata from the previous route may persist.
   - Recommendation: Test this during implementation. If old metadata persists across route changes, the SEO component will need to explicitly clean up by using a `useEffect` cleanup or switching to `@dr.pogodin/react-helmet`. LOW risk -- React 19 documentation says tags are hoisted when rendered and should be removed when unmounted.

2. **@tanstack/react-query strict React 19 compatibility**
   - What we know: v5 declares React 18+ as peer dependency and community reports indicate it works with React 19.
   - What's unclear: Whether there are any subtle runtime issues or future compatibility warnings.
   - Recommendation: Verify after upgrade by checking console for warnings. HIGH confidence this works.

## Sources

### Primary (HIGH confidence)
- [React 19 Upgrade Guide](https://react.dev/blog/2024/04/25/react-19-upgrade-guide) - Full breaking changes list, codemods, migration path
- [React v19 Release](https://react.dev/blog/2024/12/05/react-19) - New features, native metadata support, use() hook
- [React Router v6 to v7 Upgrade Guide](https://reactrouter.com/upgrading/v6) - Package changes, import paths, future flags, API compatibility
- [React 19 meta component docs](https://react.dev/reference/react-dom/components/meta) - Native metadata hoisting behavior

### Secondary (MEDIUM confidence)
- [react-helmet-async Issue #239](https://github.com/staylor/react-helmet-async/issues/239) - React 19 incompatibility confirmed, peer dep mismatch
- [react-helmet-async Issue #238](https://github.com/staylor/react-helmet-async/issues/238) - Installation failure with React 19
- [@dr.pogodin/react-helmet docs](https://dr.pogodin.studio/docs/react-helmet) - Drop-in replacement API, HelmetProvider, Helmet component
- [types-react-codemod](https://github.com/eps1lon/types-react-codemod) - TypeScript type migration tooling
- [LogRocket: React 19 Document Metadata](https://blog.logrocket.com/guide-react-19-new-document-metadata-feature/) - Metadata feature analysis

### Tertiary (LOW confidence)
- npm search results for package versions - Verified against npm ls output
- WebSearch community reports on @tanstack/react-query + React 19 - Multiple sources agree

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH - Official docs, verified package versions, npm ls confirms current state
- Architecture (migration pattern): HIGH - Official upgrade guides prescribe this exact approach
- Router migration: HIGH - Official react-router docs, codebase uses only basic APIs
- Helmet replacement: MEDIUM - React 19 native metadata is documented but deduplication behavior across SPA route changes needs runtime verification
- Pitfalls: HIGH - Based on official breaking changes list cross-referenced with codebase grep analysis
- TypeScript changes: HIGH - Official codemod tool handles this, only 1 instance found in codebase

**Research date:** 2026-02-04
**Valid until:** 2026-03-06 (30 days -- stable ecosystem, packages are GA)
