# Story 9.7: Self-Service Admin Onboarding

Status: review

## Story

As a new admin,
I want to operate the platform from the dashboard without external documentation or training beyond a brief walkthrough,
so that I can become productive quickly and independently.

## Acceptance Criteria

1. **Given** a new admin logs in for the first time **When** the dashboard loads **Then** an optional guided walkthrough highlights key sections: command center, order management, payments, users, and settings
2. **Given** a new admin encounters a feature **When** they hover over or click help indicators **Then** contextual tooltips explain the feature's purpose and common actions
3. **Given** a new admin performs common operations **When** they follow the UI flow **Then** the interface is self-explanatory with clear labels, logical grouping, and consistent patterns **And** no external documentation is required for standard workflows
4. **Given** a new admin dismisses the walkthrough **When** they want to revisit it **Then** they can re-trigger the walkthrough from the settings or help menu

## Tasks / Subtasks

- [x] Task 1: Create walkthrough state management (AC: #1, #4)
  - [x] 1.1 Add `has_seen_walkthrough` boolean field to User model with `server_default=sa.false()`
  - [x] 1.2 Create Alembic migration `041_admin_walkthrough_flag` adding the column
  - [x] 1.3 Add `PATCH /admin/me/walkthrough` endpoint — sets `has_seen_walkthrough=True` for current user
  - [x] 1.4 Add `POST /admin/me/walkthrough/reset` endpoint — resets flag to `False` (re-trigger)
  - [x] 1.5 Ensure `/auth/me` response includes `has_seen_walkthrough` field

- [x] Task 2: Build guided walkthrough overlay component (AC: #1, #4)
  - [x] 2.1 Create `frontend/src/components/admin/AdminWalkthrough.tsx` using a step-based spotlight/highlight approach
  - [x] 2.2 Define walkthrough steps targeting existing DOM elements: (1) CommandCenter action cards, (2) AdminSidebar navigation sections, (3) AdminStatsBar KPI cards, (4) AdminHeader profile/notifications area
  - [x] 2.3 Each step: spotlight the target element with a dark overlay around it, show a popover with title + description + step counter + Next/Skip buttons
  - [x] 2.4 Use Framer Motion for smooth transitions between steps (fade overlay, slide popover)
  - [x] 2.5 On completion or skip: call `PATCH /admin/me/walkthrough` to persist dismissal
  - [x] 2.6 Auto-trigger on CommandCenter mount when `user.has_seen_walkthrough === false`

- [x] Task 3: Add contextual help tooltips to admin dashboard (AC: #2, #3)
  - [x] 3.1 Create `frontend/src/components/admin/shared/HelpTooltip.tsx` — small `?` icon that shows tooltip on hover/click
  - [x] 3.2 Add HelpTooltip to CommandCenter action cards: explain what each card tracks and what actions to take
  - [x] 3.3 Add HelpTooltip to AdminStatsBar KPI cards: explain what each metric means and how trends work
  - [x] 3.4 Add HelpTooltip to AdminSidebar section headers: explain what each section contains
  - [x] 3.5 Style: consistent with existing UI — `wow-bg` background, `wow-gold` border, small `HelpCircle` icon from lucide-react

- [x] Task 4: Add help menu with walkthrough re-trigger (AC: #4)
  - [x] 4.1 Add "Help & Guide" item to AdminHeader profile dropdown menu (below Settings, above Logout)
  - [x] 4.2 Clicking "Help & Guide" calls `POST /admin/me/walkthrough/reset` then triggers walkthrough
  - [x] 4.3 Use `BookOpen` icon from lucide-react for the menu item

- [x] Task 5: Improve UI self-documentation (AC: #3)
  - [x] 5.1 Audit AdminSidebar section titles — ensure every section has a clear, descriptive title (already done: DASHBOARD, ORDERS, PAYMENTS, PEOPLE, ANALYTICS, CATALOG, SYSTEM)
  - [x] 5.2 Audit AdminBreadcrumb — ensure all routes have human-readable titles in `ROUTE_MAP` (already mapped for all 15 routes)
  - [x] 5.3 Review empty state messages in DataTable for clarity — ensure each tab has a contextual `emptyMessage` and `emptyDescription` that guides the admin on what to do

- [x] Task 6: Write tests (AC: #1, #4)
  - [x] 6.1 Backend: test `PATCH /admin/me/walkthrough` sets flag to True
  - [x] 6.2 Backend: test `POST /admin/me/walkthrough/reset` resets flag to False
  - [x] 6.3 Backend: test `/auth/me` returns `has_seen_walkthrough` field
  - [x] 6.4 Backend: test non-admin users get 403 on walkthrough endpoints

## Dev Notes

### Architecture: Walkthrough Component Design

Build a **custom lightweight walkthrough** rather than importing a third-party library (react-joyride, shepherd.js, etc.). Rationale:
- The walkthrough has only 4-5 steps — a full tour library is overkill
- The project already uses Framer Motion for animations
- Avoids adding a new dependency and its bundle size impact
- Full control over styling to match the dark `wow-bg` (#080812) theme

**Spotlight approach:**
1. Render a full-screen overlay (fixed, inset-0, z-50)
2. Use CSS `clip-path` or a transparent "hole" via `mix-blend-mode` to spotlight the target element
3. Position a popover near the spotlighted element using `getBoundingClientRect()`
4. Step through targets sequentially with Next/Back/Skip controls

**Step definitions** (hardcoded array, not dynamic):
```typescript
const WALKTHROUGH_STEPS = [
  {
    target: '[data-walkthrough="command-center"]',
    title: 'Command Center',
    description: 'Your at-a-glance overview. Yellow means action needed — click any card to jump directly to that section.',
  },
  {
    target: '[data-walkthrough="sidebar"]',
    title: 'Navigation',
    description: 'All platform sections organized by category. Badge numbers show items needing attention.',
  },
  {
    target: '[data-walkthrough="stats-bar"]',
    title: 'Key Metrics',
    description: 'Real-time platform stats with trend comparisons. Green arrows = improvement, red = declining.',
  },
  {
    target: '[data-walkthrough="header-profile"]',
    title: 'Your Profile & Help',
    description: 'Access your settings, view disputes, or re-open this guide anytime from the menu.',
  },
];
```

Add `data-walkthrough` attributes to the corresponding wrapper elements in:
- `CommandCenter.tsx` — wrapper div around the action cards grid
- `AdminSidebar.tsx` — the `<nav>` element
- `AdminStatsBar.tsx` — the stats container div
- `AdminHeader.tsx` — the profile dropdown trigger area

### Backend: Minimal Schema Change

Add one boolean column to the existing User model. This is the lightest approach — no separate onboarding_state table needed for a single flag.

```python
# In models/user.py
has_seen_walkthrough: Mapped[bool] = mapped_column(
    sa.Boolean, server_default=sa.false(), nullable=False
)
```

Migration: simple `ALTER TABLE users ADD COLUMN has_seen_walkthrough BOOLEAN NOT NULL DEFAULT FALSE`.

### Endpoints

Two new endpoints in `backend/app/routers/admin.py`:

```
PATCH /admin/me/walkthrough    → sets has_seen_walkthrough=True
POST  /admin/me/walkthrough/reset → sets has_seen_walkthrough=False
```

Both require admin authentication (use `get_admin_user` dependency — no specific permission needed since admins are managing their own onboarding state).

The existing `GET /auth/me` already returns the full User model via Pydantic — just ensure `has_seen_walkthrough` is included in the response schema.

### HelpTooltip Component Design

```typescript
// Simple reusable component
interface HelpTooltipProps {
  content: string;
  position?: 'top' | 'bottom' | 'left' | 'right';
}
```

- Render a small `HelpCircle` icon (16px, text-gray-500)
- On hover: show tooltip with dark background, light text, subtle border
- On mobile: show on tap, dismiss on tap-outside
- Use existing Tailwind classes — no new dependencies needed
- Position with absolute positioning relative to parent

### Key Files to Modify

| File | Change |
|------|--------|
| `backend/app/models/user.py` | Add `has_seen_walkthrough` column |
| `backend/app/routers/admin.py` | Add 2 walkthrough endpoints |
| `backend/app/schemas/` | Ensure user response includes new field |
| `frontend/src/components/admin/AdminWalkthrough.tsx` | **NEW** — walkthrough overlay |
| `frontend/src/components/admin/shared/HelpTooltip.tsx` | **NEW** — reusable tooltip |
| `frontend/src/components/admin/AdminLayout.tsx` | Mount `<AdminWalkthrough />` |
| `frontend/src/components/admin/AdminSidebar.tsx` | Add `data-walkthrough` attr + HelpTooltips on section headers |
| `frontend/src/components/admin/AdminHeader.tsx` | Add "Help & Guide" menu item + `data-walkthrough` attr |
| `frontend/src/components/admin/AdminStatsBar.tsx` | Add `data-walkthrough` attr + HelpTooltips on stat cards |
| `frontend/src/pages/admin/CommandCenter.tsx` | Add `data-walkthrough` attr + HelpTooltips on action cards |

### Previous Story Intelligence (9.6)

Story 9.6 established:
- **Permission system** via JSONB `admin_permissions` on User model — walkthrough endpoints don't need granular permission checks (they only affect the calling user's own flag)
- **`require_permission()` dependency** pattern — NOT needed here since these are self-service endpoints
- **Sidebar permission gating** via `hasPermission()` — walkthrough must only highlight sections the admin can actually see
- **Migration naming**: `040_admin_permissions` was the last migration, so next is `041_admin_walkthrough_flag`
- **UsersTab.tsx** has permission checkbox UI — walkthrough should reference this for the "Users" step if admin has MANAGE_USERS

### Critical Guardrails

1. **Walkthrough must respect permissions**: Only spotlight sections the admin has permission to access. Filter `WALKTHROUGH_STEPS` based on `user.admin_permissions` before rendering.
2. **No third-party tour libraries**: Build custom with Framer Motion + CSS.
3. **Naive UTC datetimes**: Any timestamps must use `datetime.utcnow()` without timezone info (asyncpg strict datetime requirement).
4. **Migration ID <=32 chars**: Keep Alembic revision ID within varchar(32) limit.
5. **Service functions must not commit**: Walkthrough endpoints can call `db.commit()` in the router, not in a service function.
6. **Bundle size**: No new npm dependencies. Use existing lucide-react icons (`HelpCircle`, `BookOpen`, `X`, `ChevronRight`, `ChevronLeft`).
7. **`npm run build` before push**: TS strict mode (`noUnusedLocals`) only enforced during build.

### Project Structure Notes

- Frontend admin components: `frontend/src/components/admin/`
- Shared components: `frontend/src/components/admin/shared/`
- Admin pages: `frontend/src/pages/admin/`
- Backend models: `backend/app/models/`
- Backend routers: `backend/app/routers/admin.py`
- Migrations: `backend/alembic/versions/`

### References

- [Source: _bmad-output/planning-artifacts/epics.md — Story 9.7, lines 2398-2422]
- [Source: _bmad-output/implementation-artifacts/9-6-role-based-admin-access.md — permission system context]
- [Source: frontend/src/components/admin/AdminSidebar.tsx — sidebar navigation with permission gating]
- [Source: frontend/src/components/admin/AdminLayout.tsx — admin layout shell]
- [Source: frontend/src/components/admin/AdminHeader.tsx — header with profile dropdown]
- [Source: frontend/src/components/admin/AdminStatsBar.tsx — KPI stat cards]
- [Source: frontend/src/pages/admin/CommandCenter.tsx — home dashboard with 6 action cards]
- [Source: frontend/src/components/admin/shared/DataTable.tsx — empty state pattern (FileX icon)]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6 (1M context)

### Debug Log References

- conftest.py seed data fix: added `roles` field to all seed users to align with 9.8 multi-role support (has_role() now checks `user.roles` instead of `user.role`)

### Completion Notes List

- Backend: Added `has_seen_walkthrough` boolean column to User model with `server_default="false"`
- Backend: Created migration `041_admin_walkthrough` (adds column to users table)
- Backend: Added `PATCH /admin/me/walkthrough` and `POST /admin/me/walkthrough/reset` endpoints
- Backend: Added `has_seen_walkthrough` to UserResponse schema
- Frontend: Created `AdminWalkthrough.tsx` — 4-step spotlight walkthrough with Framer Motion animations, clip-path overlay, and auto-positioning popover
- Frontend: Created `HelpTooltip.tsx` — reusable `?` icon with hover/click tooltip
- Frontend: Added `data-walkthrough` attributes to CommandCenter, AdminSidebar, AdminStatsBar, AdminHeader
- Frontend: Added HelpTooltips to all 6 CommandCenter action cards, all 4 stats cards, and all 7 sidebar section headers
- Frontend: Added "Help & Guide" menu item with BookOpen icon to AdminHeader profile dropdown
- Frontend: Mounted AdminWalkthrough in AdminLayout with forceShow prop for re-trigger
- Frontend: Added `has_seen_walkthrough` to User interface and walkthrough API methods to adminApi
- Tests: 5 backend tests (mark seen, reset, auth/me field, customer 403, booster 403) — all passing
- Frontend: `npm run build` passes clean (no TS errors)
- conftest.py: Added `roles` field to all seed users for 9.8 multi-role compat

### Change Log

- 2026-03-17: Story 9.7 implementation complete — self-service admin onboarding with guided walkthrough, contextual tooltips, and help menu

### File List

- backend/app/models/user.py (modified — added has_seen_walkthrough column)
- backend/app/schemas/user.py (modified — added has_seen_walkthrough to UserResponse)
- backend/app/routers/admin.py (modified — added 2 walkthrough endpoints)
- backend/alembic/versions/041_admin_walkthrough.py (new — migration)
- backend/tests/test_walkthrough.py (new — 5 tests)
- backend/tests/conftest.py (modified — added roles field to seed users)
- frontend/src/services/api/auth.ts (modified — added has_seen_walkthrough to User interface)
- frontend/src/services/api/admin.ts (modified — added walkthrough API methods)
- frontend/src/components/admin/AdminWalkthrough.tsx (new — walkthrough overlay component)
- frontend/src/components/admin/shared/HelpTooltip.tsx (new — reusable tooltip component)
- frontend/src/components/admin/AdminLayout.tsx (modified — mounted AdminWalkthrough, added forceShow state)
- frontend/src/components/admin/AdminHeader.tsx (modified — added Help & Guide menu item, data-walkthrough attr, onStartWalkthrough prop)
- frontend/src/components/admin/AdminStatsBar.tsx (modified — added HelpTooltips, data-walkthrough attr)
- frontend/src/components/admin/AdminSidebar.tsx (modified — added HelpTooltips on section headers, data-walkthrough attr)
- frontend/src/pages/admin/CommandCenter.tsx (modified — added HelpTooltips on action cards, data-walkthrough attr)
