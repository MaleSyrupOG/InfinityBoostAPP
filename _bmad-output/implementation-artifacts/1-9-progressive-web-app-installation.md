# Story 1.9: Progressive Web App Installation

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a mobile user,
I want to install the platform as a PWA on my device,
so that I can access services quickly without opening a browser.

## Acceptance Criteria

1. **PWA Install Prompt (AC #1):**
   - Given a user visits the platform on a supported mobile browser
   - When PWA installation criteria are met (HTTPS, service worker, manifest)
   - Then the browser displays an install prompt or the app offers a custom install banner

2. **Standalone Mode (AC #2):**
   - Given a user installs the PWA
   - When they launch it from their home screen
   - Then the app opens in standalone mode without browser chrome
   - And all platform features function identically to the browser version

3. **Offline Fallback (AC #3):**
   - Given the user is offline
   - When they open the PWA
   - Then a meaningful offline page is displayed indicating connectivity is required
   - And the app does not display stale or incorrect data

4. **Auto-Update (AC #4):**
   - Given the PWA is installed
   - When the platform is updated
   - Then the service worker fetches updated assets on next launch
   - And the user sees the latest version without manual cache clearing

## Tasks / Subtasks

- [x] Task 1: Generate and add missing PNG icon assets (AC: #1, #2)
  - [x] 1.1: Generate `pwa-192x192.png` from existing `icons/icon.svg` — 192x192px PNG with the gold "IB" on dark gradient
  - [x] 1.2: Generate `pwa-512x512.png` from existing `icons/icon.svg` — 512x512px PNG
  - [x] 1.3: Generate `apple-touch-icon.png` — 180x180px PNG (iOS requires PNG, not SVG)
  - [x] 1.4: Generate `favicon.ico` — multi-size ICO file (16x16, 32x32, 48x48)
  - [x] 1.5: Copy `icons/icon-maskable.svg` to `masked-icon.svg` at public root (referenced by vite.config.ts `includeAssets`)
  - [x] 1.6: All generated files placed in `frontend/public/`

- [x] Task 2: Resolve manifest configuration conflict (AC: #1, #2)
  - [x] 2.1: Consolidate `public/manifest.json` and `vite.config.ts` manifest — choose ONE source of truth
  - [x] 2.2: Recommended approach: use `public/manifest.json` as the authoritative manifest, update vite.config.ts to set `manifest: false` so VitePWA does not generate a competing `manifest.webmanifest`
  - [x] 2.3: Update `public/manifest.json` to include the new PNG icons alongside SVG icons (PNG for broad compatibility, SVG for modern browsers)
  - [x] 2.4: Ensure `index.html` `<link rel="manifest">` points to `/manifest.json` (already correct)
  - [x] 2.5: Update `apple-touch-icon` link in `index.html` from SVG to PNG path (`/apple-touch-icon.png`)

- [x] Task 3: Fix VitePWA and service worker configuration (AC: #3, #4)
  - [x] 3.1: Verify `registerType: 'autoUpdate'` in vite.config.ts correctly auto-updates the service worker (AC #4)
  - [x] 3.2: Resolve potential conflict: `main.tsx` manually registers `/sw.js` (lines 41-50) AND VitePWA's `injectRegister: 'auto'` generates its own `registerSW.js` — must use only one registration path
  - [x] 3.3: Recommended: keep `public/sw.js` as the custom service worker, configure VitePWA with `injectRegister: false` and `strategies: 'injectManifest'` to use the custom SW, OR remove `public/sw.js` entirely and let VitePWA generate everything with `strategies: 'generateSW'` plus workbox runtime caching rules
  - [x] 3.4: Whichever path chosen, ensure offline fallback (`/offline.html`) is served for navigation requests when offline (AC #3)
  - [x] 3.5: Ensure API requests (`/api/*` and `api.infinityboost.me`) are NEVER cached (server-authoritative data, per UX spec)

- [x] Task 4: Verify and polish InstallPrompt component (AC: #1)
  - [x] 4.1: Verify `InstallPrompt.tsx` is rendered in `Layout.tsx` and functions on Android/Chrome (beforeinstallprompt event)
  - [x] 4.2: Verify iOS path shows "Add to Home Screen" instructions correctly
  - [x] 4.3: Add dismissal timeout — currently permanent via `localStorage('pwa-install-dismissed')`. Add 7-day expiry (re-show after 7 days, matching NotificationPrompt pattern)
  - [x] 4.4: Do NOT show install prompt when already in standalone mode (`display-mode: standalone` media query check — already present)

- [x] Task 5: Write Playwright E2E tests (AC: #1, #2, #3, #4)
  - [x] 5.1: Test manifest.json is served and contains required fields (name, short_name, start_url, display: standalone, icons with PNG)
  - [x] 5.2: Test service worker registers successfully in production build (verify `/sw.js` or VitePWA-generated SW responds)
  - [x] 5.3: Test offline fallback — mock network failure on navigation, verify offline.html content is shown
  - [x] 5.4: Test InstallPrompt component renders after 2s delay (mock beforeinstallprompt event)
  - [x] 5.5: Test InstallPrompt dismissal persists in localStorage
  - [x] 5.6: Test PWA meta tags present in index.html (theme-color, apple-mobile-web-app-capable, etc.)

## Dev Notes

### Current State Analysis

The PWA infrastructure is **~80% implemented** — this story is about fixing gaps and ensuring production readiness:

**Already in place (no changes needed):**
- `offline.html` — styled offline page with retry button, matching brand colors
- `InstallPrompt.tsx` — handles both Android (beforeinstallprompt) and iOS ("Add to Home") flows, rendered in Layout.tsx
- `NotificationPrompt.tsx` + `pushNotifications.ts` — push notification system with VAPID (separate from this story)
- PWA meta tags in `index.html` — theme-color, apple-mobile-web-app-capable, apple-mobile-web-app-status-bar-style, etc.
- `sw.js` — custom service worker with network-first navigation, cache-first assets, API bypass, push handlers

**Broken/missing (must fix):**
1. **Missing icon files**: `vite.config.ts` references `pwa-192x192.png`, `pwa-512x512.png`, `favicon.ico`, `apple-touch-icon.png`, `masked-icon.svg` — NONE of these exist in `public/`
2. **Manifest conflict**: `public/manifest.json` (SVG icons) vs VitePWA-generated `manifest.webmanifest` (PNG icons that don't exist) — two competing manifests
3. **Dual SW registration**: `main.tsx` manually registers `/sw.js` AND VitePWA injects `registerSW.js` — potential race condition
4. **Apple touch icon is SVG**: `index.html` line 58 points to `/icons/icon.svg` — iOS requires PNG for home screen icon

### Key Architectural Decisions

1. **Icon generation strategy**: Since SVG source icons already exist (`icons/icon.svg`, `icons/icon-maskable.svg`), generate PNGs at build time or as static assets. Static PNG files in `public/` are simplest — use a one-time conversion script or manual export.

2. **Manifest source of truth**: The `public/manifest.json` is more complete (shortcuts, categories, orientation) than the vite.config.ts inline manifest. Recommended: keep `public/manifest.json` as authoritative, disable VitePWA manifest generation.

3. **Service worker strategy**: Two valid approaches:
   - **Option A (simpler)**: Keep custom `public/sw.js`, set VitePWA to `injectManifest` mode so it injects the Workbox precache manifest into the custom SW, disable auto-registration
   - **Option B (standard)**: Remove `public/sw.js`, let VitePWA generate SW with `generateSW` and configure runtime caching via workbox options in vite.config.ts
   - **Recommendation**: Option A — the custom SW has sophisticated push notification handlers that VitePWA's generateSW cannot replicate. Use `injectManifest` to get precaching while keeping custom logic.

4. **No offline data caching**: Per UX spec, tier/order data is server-authoritative. The SW must NEVER serve stale API data. Only cache static assets and navigation shell.

### Project Structure Notes

**Files to create/generate:**
- `frontend/public/pwa-192x192.png` — generated from icon.svg
- `frontend/public/pwa-512x512.png` — generated from icon.svg
- `frontend/public/apple-touch-icon.png` — 180x180 generated from icon.svg
- `frontend/public/favicon.ico` — multi-size ICO
- `frontend/public/masked-icon.svg` — copy of icons/icon-maskable.svg
- `frontend/tests/pwa-installation.spec.ts` — Playwright E2E tests

**Files to modify:**
- `frontend/vite.config.ts` — update VitePWA config (manifest: false or injectManifest)
- `frontend/public/manifest.json` — add PNG icons alongside SVG
- `frontend/index.html` — update apple-touch-icon href to PNG
- `frontend/src/main.tsx` — resolve dual SW registration (remove manual if using VitePWA inject)
- `frontend/src/components/InstallPrompt.tsx` — add 7-day dismissal expiry

**Files that stay unchanged:**
- `frontend/public/offline.html` — already complete
- `frontend/public/sw.js` — already complete (may get Workbox injection point added)
- `frontend/src/components/NotificationPrompt.tsx` — separate concern
- `frontend/src/services/pushNotifications.ts` — separate concern

### Testing Standards

- Playwright E2E tests with mock handlers (same pattern as `region-catalogs.spec.ts`)
- PWA tests are limited in Playwright (no real install prompt trigger, no real offline testing in dev mode) — focus on verifiable aspects: manifest content, SW registration, meta tags, component rendering
- TypeScript strict mode — all types must compile cleanly

### Previous Story Intelligence (1.8)

- `useRegion` hook pattern: URL param + localStorage for persistence — similar pattern used by `InstallPrompt.tsx` localStorage dismissal
- Playwright mock pattern: use `url.hostname === 'api.infinityboost.me'` for API route mocking
- Admin tests need self-contained mock setup with `addInitScript` for localStorage
- RegionSelector buttons need individual `aria-label` attributes — same accessibility standard applies to InstallPrompt buttons

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Story 1.9: Progressive Web App Installation]
- [Source: _bmad-output/planning-artifacts/prd.md#NFR45 — PWA as mobile strategy]
- [Source: _bmad-output/planning-artifacts/prd.md#Line 331 — mobile-first CSS, PWA is mobile strategy]
- [Source: _bmad-output/planning-artifacts/architecture.md#Line 135 — PWA plugin in build tooling]
- [Source: _bmad-output/planning-artifacts/ux-design-specification.md#Line 85-87 — PWA as transparent shell, no offline data]
- [Source: frontend/vite.config.ts — VitePWA plugin configuration]
- [Source: frontend/public/manifest.json — current manifest with SVG icons]
- [Source: frontend/public/sw.js — custom service worker with caching strategies]
- [Source: frontend/public/offline.html — offline fallback page]
- [Source: frontend/src/components/InstallPrompt.tsx — install prompt component]
- [Source: frontend/src/main.tsx#41-50 — manual SW registration]
- [Source: frontend/index.html#44-62 — PWA meta tags]
- [Source: _bmad-output/implementation-artifacts/1-8-region-specific-service-catalogs.md — previous story patterns]

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
- Build initially failed due to 2.79MB OG image exceeding Workbox default 2MB precache limit — fixed by setting `maximumFileSizeToCacheInBytes: 3 * 1024 * 1024`
- VitePWA `injectManifest` with `srcDir: 'public'` does not bundle ES module imports — moved SW source to `src/sw.js` where Vite processes it through the build pipeline
- Two Dismiss buttons in DOM (InstallPrompt + NotificationPrompt) — gave unique `aria-label="Dismiss install prompt"` to differentiate
- Pre-existing `functional_flow.spec.ts` test checked `/manifest.webmanifest` (old VitePWA-generated path) — updated to `/manifest.json`

### Completion Notes List
- **Task 1**: Generated all 5 missing icon files using `sharp` and `png-to-ico` (one-time script, cleaned up after). Files: `pwa-192x192.png` (5.6KB), `pwa-512x512.png` (21.5KB), `apple-touch-icon.png` (5.2KB), `favicon.ico` (15KB multi-size), `masked-icon.svg` (876B copy).
- **Task 2**: Consolidated to `public/manifest.json` as sole manifest source. Set `manifest: false` in VitePWA config. Added PNG icons to manifest alongside existing SVGs. Updated `index.html` apple-touch-icon from SVG to PNG.
- **Task 3**: Implemented Option A — moved custom SW from `public/sw.js` to `src/sw.js` with Workbox precaching (`precacheAndRoute`, `NavigationRoute`, `setCatchHandler`). VitePWA `injectManifest` mode bundles Workbox at build time. Precaches 112 entries. SPA navigation fallback via `createHandlerBoundToURL('/index.html')`. Offline fallback to `/offline.html` via `setCatchHandler`. API excluded via `denylist`. Push notification handlers preserved. `skipWaiting()` + `clientsClaim()` for auto-update.
- **Task 4**: Verified InstallPrompt renders in Layout.tsx. Verified iOS/Android paths. Added 7-day dismissal expiry matching `NotificationPrompt` pattern (ISO timestamp in localStorage, checked on mount). Added `aria-label` to Install button.
- **Task 5**: Created 20 Playwright E2E tests across 6 describe blocks: manifest validation (4), service worker (2), offline fallback (2), InstallPrompt behavior (5), PWA meta tags (7). All 20 pass.
- **Regression**: 91 of 102 existing tests pass. 11 pre-existing failures in flash-sales.spec.ts (5), service-detail.spec.ts (3), routes.spec.ts (1), functional_flow.spec.ts (2) — none caused by this story's changes.

### File List
**New files:**
- `frontend/public/pwa-192x192.png` — 192x192 PNG icon from icon.svg
- `frontend/public/pwa-512x512.png` — 512x512 PNG icon from icon.svg
- `frontend/public/apple-touch-icon.png` — 180x180 PNG for iOS
- `frontend/public/favicon.ico` — multi-size ICO (16/32/48)
- `frontend/public/masked-icon.svg` — copy of icons/icon-maskable.svg
- `frontend/src/sw.js` — Workbox-based service worker with precaching and push handlers
- `frontend/tests/pwa-installation.spec.ts` — 20 Playwright E2E tests

**Modified files:**
- `frontend/vite.config.ts` — VitePWA: manifest: false, injectRegister: false, strategies: injectManifest, srcDir: src
- `frontend/public/manifest.json` — added PNG icon entries alongside SVGs, short_name corrected to 12-char limit
- `frontend/index.html` — apple-touch-icon href changed from SVG to PNG
- `frontend/src/components/InstallPrompt.tsx` — 7-day dismissal expiry, unique aria-labels
- `frontend/src/main.tsx` — SW registration catch handler: empty catch replaced with console.warn
- `frontend/tests/functional_flow.spec.ts` — manifest URL fix (/manifest.webmanifest -> /manifest.json)
- `frontend/tests/pwa-installation.spec.ts` — test names corrected to reflect actual behavior, short_name assertion updated
- `frontend/package-lock.json` — undici-types transitive dev dependency added
- `_bmad-output/implementation-artifacts/sprint-status.yaml` — status updated

**Deleted files:**
- `frontend/public/sw.js` — replaced by `frontend/src/sw.js` (processed by Vite build pipeline)

## Change Log
- 2026-03-01: Implemented story 1.9 — PWA installation. Generated missing PNG/ICO icon assets. Consolidated manifest to single source (`manifest.json`). Migrated service worker to Workbox-based `injectManifest` with precaching (112 entries), SPA navigation fallback, and push notification handlers. Added 7-day install prompt dismissal expiry. Created 20 Playwright E2E tests. All 4 ACs satisfied.
- 2026-03-01: Code review fixes — H1: SW catch handler logs errors instead of swallowing. H2: Removed no-op registerType from VitePWA config. H3: Offline fallback uses matchPrecache instead of caches.match. H4: File List updated with missing entries. M1/M2: Test names corrected to reflect actual behavior. M3: manifest short_name shortened to 8 chars for home screen compatibility.
