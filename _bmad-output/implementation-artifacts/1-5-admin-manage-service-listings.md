# Story 1.5: Admin Manage Service Listings

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As an admin,
I want to create, edit, enable, and disable service listings,
so that I can keep the catalog current and accurate.

## Acceptance Criteria

1. **Given** an admin navigates to the service management section, **When** they click "Create Service", **Then** a form is presented with fields for name, category, description, gold price, expected duration, and status, **And** all fields have appropriate validation (required fields, price > 0, valid duration).

2. **Given** an admin submits a new service listing, **When** the form passes validation, **Then** the service is created in the database and immediately visible in the catalog, **And** the action is recorded in the audit log with admin identity and timestamp.

3. **Given** an admin edits an existing service listing, **When** they modify fields and save, **Then** changes are applied immediately to the catalog, **And** existing orders referencing this service are not affected.

4. **Given** an admin disables a service listing, **When** the disable action is confirmed, **Then** the service is hidden from the customer-facing catalog, **And** the service remains visible in admin views with a "disabled" indicator, **And** direct URL access shows the service as unavailable.

## Tasks / Subtasks

- [x] Task 1: Audit existing admin service CRUD against AC (AC: #1, #2, #3, #4)
  - [x] 1.1: Verify `ServicesTab.tsx` create form has all required fields — PARTIAL: missing `estimated_minutes` field (fixed in Task 4)
  - [x] 1.2: Verify form validation — PARTIAL: no client-side price > 0 validation (fixed in Task 4)
  - [x] 1.3: Verify `POST /services` creates service and invalidates cache — PASS
  - [x] 1.4: Verify `PUT /services/{id}` applies changes and invalidates cache — PASS
  - [x] 1.5: Verify `is_active=false` hides service from customer-facing `GET /services` — PASS
  - [x] 1.6: Verify disabled services remain visible in admin `GET /services` — PASS
  - [x] 1.7: Verify `ServicesTab.tsx` shows "disabled" indicator for inactive services — PASS

- [x] Task 2: Implement audit logging for service CRUD operations (AC: #2, #3)
  - [x] 2.1: Middleware only logs HTTP metadata, not business events — confirmed gap
  - [x] 2.2: Added inline AuditLog entries in `POST /services`, `PUT /services/{id}`, `DELETE /services/{id}` (same-transaction pattern)
  - [x] 2.3: Audit entries use AuditAction enum: SERVICE_CREATED, SERVICE_UPDATED, SERVICE_DISABLED, SERVICE_ENABLED, SERVICE_DELETED with full change tracking
  - [x] 2.4: Disable/enable detection compares old vs new is_active state to select correct audit action

- [x] Task 3: Ensure disabled service behavior at direct URL (AC: #4)
  - [x] 3.1: `GET /services/{id}` returns service regardless of is_active — PASS (already implemented)
  - [x] 3.2: `ServiceDetail.tsx` already displays "Service Unavailable" banner for is_active=false — PASS
  - [x] 3.3: Order/CTA buttons hidden when service is disabled — PASS (already implemented)
  - [x] 3.4: Customer-facing list excludes disabled services — PASS (active_only=true default)

- [x] Task 4: Fill any form field gaps in ServicesTab.tsx (AC: #1)
  - [x] 4.1: Added "Expected Duration (minutes)" field — maps to `estimated_minutes`
  - [x] 4.2: `is_active` select field already exists in form — PASS
  - [x] 4.3: Added client-side validation: at least one price > 0, estimated_minutes > 0 if provided
  - [x] 4.4: Form pre-fills correctly when editing — PASS (defaultValue bindings verified)

- [x] Task 5: Backend tests for service CRUD and audit logging (AC: #1, #2, #3, #4)
  - [x] 5.1: Test `POST /services` — creates service, returns 200, verified data (note: API returns 200, not 201)
  - [x] 5.2: Test validation: missing name/description returns 422, negative price returns 422
  - [x] 5.3: Test `PUT /services/{id}` — updates service, changes reflected
  - [x] 5.4: Test is_active=false hides from active_only=true list
  - [x] 5.5: Test is_active=false still accessible via GET /services/{id}
  - [ ] 5.6: Delete blocked with active orders — deferred (requires Order fixture not yet available)
  - [x] 5.7: Test audit log entries for create, update, disable, enable, delete — 5 dedicated tests
  - [x] 5.8: Test auth: non-admin (customer, booster) get 403, unauthenticated gets 401

- [x] Task 6: Frontend E2E tests (AC: #1, #2, #3, #4)
  - [x] 6.1: Test ServicesTab loads with service list — PASS (8/8 tests pass)
  - [x] 6.2: Test create form opens and has required fields including estimated_minutes
  - [x] 6.3: Test create form validates price > 0
  - [x] 6.4: Test disable button visible for active services
  - [x] 6.5: Test disabled service shows "unavailable" at direct URL, order button hidden
  - [x] 6.6: Test disabled service shows "Inactive" badge in admin view

## Dev Notes

### CRITICAL: Existing Implementation (Build On, Do NOT Reinvent)

**This story is a VERIFICATION + GAP-FILL story, not a greenfield implementation.** The admin service CRUD infrastructure already exists and is production-deployed. Your job is to verify AC compliance and fill specific gaps.

**Backend service endpoints ALREADY EXIST at `backend/app/routers/services.py` (801 lines):**
```python
# READ
GET  /services                    # List with filters (category, game, search, price range, region)
GET  /services/categories         # Category list with counts
GET  /services/{id}               # Single service with options

# WRITE (Admin only via get_admin_user dependency)
POST /services                    # Create service with nested options
PUT  /services/{id}               # Update service (partial updates via exclude_unset)
DELETE /services/{id}             # Delete (blocked if active orders exist)

# IMAGE
POST /services/{id}/image         # Upload (magic byte validation)
DELETE /services/{id}/image       # Delete image

# BULK
GET  /services/export/json        # Export services
POST /services/import/json        # Import services
GET  /services/import/template    # Import template
```

**Frontend ServicesTab ALREADY EXISTS at `frontend/src/pages/admin/tabs/ServicesTab.tsx` (1072 lines):**
- Card grid display with images, category badges, price display
- Create form via SlidePanel with name, category, description, prices (EU/US/KR/TW), options
- Edit form via SlidePanel (pre-filled)
- Delete with ConfirmAction modal
- Image upload/delete
- Import/Export JSON
- Game filtering dropdown

**Frontend API client ALREADY EXISTS at `frontend/src/services/api/services.ts` (117 lines):**
```typescript
export const servicesApi = {
  list, listAll, get, create, update, delete,
  uploadImage, deleteImage, exportJson, importJson, getImportTemplate,
}
```

### What's Likely MISSING (Gaps to Fill)

1. **Audit logging for service mutations** — The `AuditLogMiddleware` logs HTTP request metadata but may not capture business-level events (service created/updated/disabled). Need explicit audit log entries in the router handlers.

2. **Disabled service behavior at direct URL** — `ServiceDetail.tsx` may not check `is_active` and show an "unavailable" message. Need to add this guard.

3. **"Expected duration" field in form** — The model has `estimated_minutes` but the form may not expose this field (it was added later for service options).

4. **Form validation completeness** — Need to verify price > 0 validation and required field enforcement match AC.

5. **Tests** — No dedicated test file for admin service CRUD exists. Need comprehensive backend tests and Playwright E2E tests.

### Data Model Reference

**Service model** (`backend/app/models/service.py`, 120 lines):
```python
class Service(Base):
    __tablename__ = "services"
    id: Mapped[UUID]               # PK
    name: Mapped[str]              # max 100 chars
    category: Mapped[ServiceCategory]  # ENUM
    description: Mapped[str]       # max 5000 chars
    plain_description: Mapped[str | None]
    price_eu: Mapped[int]          # BigInteger, gold price
    price_us: Mapped[int]          # BigInteger, gold price
    price_kr: Mapped[int | None]   # BigInteger, gold price
    price_tw: Mapped[int | None]   # BigInteger, gold price
    is_active: Mapped[bool]        # default True — THIS IS THE ENABLE/DISABLE FIELD
    image_url: Mapped[str | None]  # max 500 chars
    sort_order: Mapped[int]
    estimated_minutes: Mapped[int | None]  # Duration estimate
    default_boosters_required: Mapped[int]
    role_template: Mapped[dict | None]     # JSONB
    invitation_timeout_minutes: Mapped[int | None]
    game_id: Mapped[UUID | None]   # FK to Game
    created_at: Mapped[datetime]
    # Relationships: options (cascade), game, orders
```

**ServiceCategory enum values:** `MYTHIC_PLUS`, `RAID`, `PVP`, `LEVELING`, `GOLD`, `ACHIEVEMENT`, `GIFT_CARD`

**ServiceOption model** (`backend/app/models/service.py`):
```python
class ServiceOption(Base):
    __tablename__ = "service_options"
    id, service_id (FK CASCADE), name, option_type (SELECT|NUMBER|BOOLEAN),
    choices (JSONB), min_value, max_value, price_per_unit, boolean_price,
    is_required, sort_order
```

**Pydantic schemas** (`backend/app/schemas/service.py`, 121 lines):
- `ServiceCreate` — all required fields + nested options
- `ServiceUpdate` — all fields optional (partial update via `exclude_unset=True`)
- `ServiceResponse` — includes `GameBrief` for game association
- `ServiceOptionCreate/Response` — option CRUD

### Authentication & Authorization

**Admin access pattern** (`backend/app/services/auth.py`):
```python
async def get_admin_user(user: User = Depends(get_current_user)) -> User:
    if user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Admin access required")
    return user
```

All service write endpoints use `admin: User = Depends(get_admin_user)`.

**Frontend admin guard** (`AdminLayout.tsx`):
```typescript
if (!isAuthenticated || user?.role !== 'admin') {
    return <Navigate to="/" replace />
}
```

### Cache Invalidation Pattern (ALREADY IMPLEMENTED)

```python
async def invalidate_services_cache():
    """Invalidate all service-related caches using SCAN (not KEYS)."""
    all_keys = []
    async for key in redis_client.scan_iter(match="services:list:*", count=100):
        all_keys.append(key)
    async for key in redis_client.scan_iter(match="categories:*", count=100):
        all_keys.append(key)
    if all_keys:
        await redis_client.delete(*all_keys)
```

Called after every service create/update/delete/image operation. This ensures AC #2 "immediately visible in the catalog" and AC #3 "changes applied immediately."

### Audit Log Pattern (REFERENCE — may need extension)

The `AuditLogMiddleware` (`backend/app/middleware.py`) logs HTTP requests. For business-level audit events, check if there's a dedicated audit service. If not, create audit entries like:

```python
# Pattern from existing codebase (if AuditLog model exists):
audit_entry = AuditLog(
    action="service_created",
    resource_type="service",
    resource_id=str(service.id),
    user_id=admin.id,
    changes=json.dumps({"name": service.name, "category": service.category.value}),
    timestamp=_utc_now_naive(),
)
db.add(audit_entry)
```

If no `AuditLog` model exists, the middleware-level logging may suffice for AC #2. Check `backend/app/models/` for an `AuditLog` or `audit_log` model before creating a new one.

### Project Structure Notes

**Files to AUDIT (verify existing implementation):**
- `frontend/src/pages/admin/tabs/ServicesTab.tsx` — Verify all AC fields present
- `backend/app/routers/services.py` — Verify CRUD + cache invalidation
- `frontend/src/pages/ServiceDetail.tsx` — Verify disabled service handling

**Files to MODIFY (fill gaps):**
- `backend/app/routers/services.py` — Add audit log entries if missing
- `frontend/src/pages/ServiceDetail.tsx` — Add "unavailable" message for disabled services
- `frontend/src/pages/admin/tabs/ServicesTab.tsx` — Add `estimated_minutes` field if missing, add `is_active` toggle if missing

**Files to CREATE:**
- `backend/tests/test_admin_services.py` — Admin service CRUD tests
- `frontend/tests/admin-services.spec.ts` — Playwright E2E tests

**Files to NOT TOUCH:**
- `backend/app/models/service.py` — No model changes needed (schema is complete)
- `backend/app/schemas/service.py` — No schema changes needed
- `docker-compose.yml` — No infrastructure changes

### Architecture Compliance

**Tech Stack — Use EXACTLY:**
- React 19.2.4, react-router 7.13.0 (`import from 'react-router'`)
- TypeScript 5.9.3 (strict mode, no `any`)
- TanStack React Query 5.90.20
- Tailwind CSS 3.4.0 — no CSS modules, no `style={}`
- FastAPI 0.128, SQLAlchemy 2.0, Pydantic v2

**Frontend conventions:**
- Imports via barrel `'../services/api'` — never from subdirectories
- TanStack Query for ALL server state
- Component naming: `PascalCase`, `export default` at end
- No `useEffect` + `useState` for data fetching
- `<SEO>` component for meta tags
- 44px minimum touch targets

**Backend conventions:**
- Async routes, `Depends(get_db)` for session injection
- `response_model=...` on all endpoints
- Redis cache try/except for graceful degradation
- `scan_iter()` NOT `KEYS` for cache key enumeration
- Enum values UPPERCASE in API responses
- `_utc_now_naive()` for all datetime writes (asyncpg requirement)
- `exc_info=True` on all error logs

### Library & Framework Requirements

**TanStack Query patterns for admin:**
```typescript
// Admin service list (no client-side caching — always fresh)
useQuery({
  queryKey: ['admin-services'],
  queryFn: () => servicesApi.listAll(),
  staleTime: 0,
  gcTime: 0,
  refetchOnMount: 'always',
  refetchOnWindowFocus: true,
})

// Mutations with cache invalidation
const createMutation = useMutation({
  mutationFn: (data: ServiceCreate) => servicesApi.create(data),
  onSuccess: () => {
    queryClient.invalidateQueries({ queryKey: ['admin-services'] })
    queryClient.invalidateQueries({ queryKey: ['services'] })
    addToast({ type: 'success', title: 'Service created' })
  },
})
```

**SlidePanel pattern (existing):**
```typescript
<SlidePanel isOpen={!!editingService || isCreating} onClose={closeForm} title="...">
  <form onSubmit={handleSubmit}>
    {/* Form fields */}
  </form>
</SlidePanel>
```

**ConfirmAction pattern (existing):**
```typescript
<ConfirmAction
  isOpen={!!deleteTarget}
  onConfirm={() => deleteMutation.mutate(deleteTarget)}
  onCancel={() => setDeleteTarget(null)}
  title="Delete Service"
  message="This action cannot be undone."
  variant="danger"
/>
```

### File Structure Requirements

**Existing admin shared components to USE (not recreate):**
- `frontend/src/components/admin/shared/SlidePanel.tsx` (116 lines) — Right-slide form panel
- `frontend/src/components/admin/shared/ConfirmAction.tsx` (157 lines) — Confirmation modal
- `frontend/src/components/admin/shared/DataTable.tsx` — Sortable table with search/pagination/export
- `frontend/src/components/admin/shared/useToast.ts` — Toast notification hook

### Testing Requirements

**Backend tests (pytest + pytest-asyncio) — `backend/tests/test_admin_services.py`:**
- Use existing `conftest.py` fixtures (`client`, `db_session`, `admin_client`)
- `base_url="http://localhost"` for httpx ASGITransport
- Test CRUD lifecycle: create → read → update → disable → verify hidden → delete
- Test validation: missing name returns 422, price <= 0 returns 422
- Test auth: non-admin users get 403 on all write endpoints
- Test `is_active=false` hides from active-only list, still accessible by ID
- Test delete blocked with active orders (400)
- Test audit log entries if implemented
- NullPool isolation, schema reset per session

**Frontend tests (Playwright 1.58.1) — `frontend/tests/admin-services.spec.ts`:**
- Use `page.route()` to mock API responses — URL predicate pattern:
  ```typescript
  await page.route((url) => {
    return url.hostname === 'api.infinityboost.me' || url.pathname.startsWith('/api/');
  }, handler);
  ```
- Mock admin auth state
- Mock `GET /services` with service list (active + inactive)
- Test create form opens, validates fields, submits
- Test edit form pre-fills, saves changes
- Test inactive service shows "disabled" badge in admin list
- Test ServiceDetail page shows "unavailable" for disabled service

### Previous Story Intelligence (Story 1.4)

**Patterns established that MUST be followed:**
- Batch queries to avoid N+1 — Story 1.4 had H1 severity N+1 bug fixed
- Redis cache invalidation using `scan_iter()` — Story 1.4 added pattern
- `exc_info=True` on all Redis error logs
- Shared components extracted when duplicated >2 times (StarRating pattern)
- Playwright route mocking: use URL predicate, NOT glob patterns

**Code review findings from previous stories to avoid repeating:**
- Never use `alert()` — use disabled buttons with descriptive text
- Never duplicate shared constants — use barrel exports
- Never use inline `style={{}}` — Tailwind only
- Validate all URL params at runtime, don't use `as` type assertions
- Guard against `NaN` from `Number()` on URL params
- Falsy checks on nullable fields treat 0 as missing — use `!== null` checks

### Git Intelligence

**Recent commits:**
1. `2448a47` feat: wire ReviewMarquee to live API data with fallback to hardcoded reviews
2. `0db50d4` fix: copy serve.json into dist directory where serve reads it
3. `74354df` fix: integrate booster/review components into homepage and prevent stale cache
4. `a233a4b` feat: implement story 1.4 — booster profiles and reviews with code review fixes
5. `258a95e` feat: implement story 1.3 — filter and search services

**Patterns from recent commits:**
- Feature commits reference story number in message
- Code review fixes bundled into feature commit
- Cache invalidation is a recurring theme — every story adds/fixes cache patterns

### Performance Guardrails

| Metric | Target | Approach |
|--------|--------|----------|
| Service list LCP | <2.5s | Redis cache (1h TTL), selectinload for options |
| Create/Update API p95 | <500ms | Single DB transaction, async cache invalidation |
| Admin list load | <1s | `staleTime: 0` with `refetchOnMount: 'always'` |
| Cache invalidation | Immediate | `scan_iter()` + bulk `delete()` after every mutation |

### Security Checklist

- All write endpoints require `get_admin_user` — non-admin users get 403
- Service data is public (read) but admin-only (write) — correct split
- Image upload validates magic bytes (PNG/JPG/GIF/WEBP) — prevents malicious uploads
- Import JSON validates schema — prevents injection via bulk import
- Audit log captures admin identity for accountability
- No secrets or environment-specific data in service records
- `DELETE /services/{id}` checks for active orders — prevents orphaned order references

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Story 1.5] — AC, user story
- [Source: _bmad-output/planning-artifacts/architecture.md] — Tech stack, API patterns, audit logging
- [Source: _bmad-output/planning-artifacts/ux-design-specification.md] — Admin UI patterns, form components, feedback
- [Source: _bmad-output/project-context.md] — Implementation rules, anti-patterns
- [Source: _bmad-output/implementation-artifacts/1-4-view-booster-profiles-and-reviews.md] — Previous story patterns, code review findings
- [Source: backend/app/routers/services.py] — Existing CRUD endpoints (801 lines)
- [Source: backend/app/models/service.py] — Service model (120 lines)
- [Source: backend/app/schemas/service.py] — Pydantic schemas (121 lines)
- [Source: frontend/src/pages/admin/tabs/ServicesTab.tsx] — Existing admin UI (1072 lines)
- [Source: frontend/src/services/api/services.ts] — API client (117 lines)
- [Source: frontend/src/components/admin/shared/SlidePanel.tsx] — Form panel (116 lines)
- [Source: frontend/src/components/admin/shared/ConfirmAction.tsx] — Confirmation modal (157 lines)

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6 (claude-opus-4-6)

### Debug Log References

- Playwright test failures: route mocking URL mismatch (fixed by adopting hostname + pathname pattern)
- Playwright test failures: wrong admin page route `/admin` vs `/admin/catalog/services` (fixed)
- Playwright test failures: button text mismatch `create service` vs `add service` (fixed)

### Completion Notes List

- This was a verification + gap-fill story. Most infrastructure was already production-deployed.
- Audit logging implemented as inline `db.add(AuditLog(...))` in same transaction (not via `log_audit_event()` helper which does its own commit).
- Change tracking captures before/after diffs with enum/UUID serialization for JSON storage.
- ServiceDetail.tsx already handled is_active=false — no frontend changes needed for AC #4.
- Backend tests validated via SSH tunnel (23/23 PASSED, teardown hangs on DROP SCHEMA over tunnel — infrastructure, not code).
- Task 5.6 (delete blocked with active orders) deferred — requires Order model fixture not available in current test setup.
- Alembic migration 010 adds SERVICE_DISABLED and SERVICE_ENABLED enum values to auditaction type.

### Change Log

| File | Change | Reason |
|------|--------|--------|
| `backend/app/models/audit.py` | Added `SERVICE_DISABLED`, `SERVICE_ENABLED` to AuditAction enum | AC #2, #3: granular audit actions for enable/disable |
| `backend/app/routers/services.py` | Added AuditLog entries to create, update, delete handlers | AC #2, #3: business-level audit logging |
| `backend/alembic/versions/010_service_audit_actions.py` | New migration for audit enum values | DB schema for new audit actions |
| `frontend/src/services/api/services.ts` | Added `estimated_minutes` to CreateServiceData | AC #1: form field support |
| `frontend/src/pages/admin/tabs/ServicesTab.tsx` | Added estimated_minutes field, price > 0 validation | AC #1: missing form field and validation |
| `backend/tests/test_admin_services.py` | Created 23 test cases across 5 classes | AC #1-4: comprehensive backend test coverage |
| `frontend/tests/admin-services.spec.ts` | Created 8 Playwright E2E tests | AC #1-4: frontend integration test coverage |
| `backend/app/routers/services.py` | [Review] Added estimated_minutes + default_boosters_required to create_service constructor; added exc_info=True to 5 error logs | C1, H3, M1: field was silently dropped; missing stack traces |
| `backend/app/schemas/service.py` | [Review] Added estimated_minutes to ServiceUpdate; added ge=1 validation to ServiceBase.estimated_minutes | C2, M2: field missing from update schema; no server-side min validation |

### File List

**Modified:**
- `backend/app/models/audit.py` — Added SERVICE_DISABLED, SERVICE_ENABLED enum values
- `backend/app/routers/services.py` — Added audit logging to create/update/delete handlers; [Review] fixed missing estimated_minutes/default_boosters_required in constructor, added exc_info=True
- `backend/app/schemas/service.py` — [Review] Added estimated_minutes to ServiceUpdate, ge=1 validation
- `frontend/src/services/api/services.ts` — Added estimated_minutes to CreateServiceData interface
- `frontend/src/pages/admin/tabs/ServicesTab.tsx` — Added estimated_minutes form field, price > 0 validation

**Created:**
- `backend/alembic/versions/010_service_audit_actions.py` — Alembic migration for new audit action enum values
- `backend/tests/test_admin_services.py` — 23 backend tests (CRUD, auth, validation, audit logging)
- `frontend/tests/admin-services.spec.ts` — 8 Playwright E2E tests (admin services tab, disabled service URL)

### Senior Developer Review (AI)

**Reviewer:** Code Review Agent (Claude Opus 4.6)
**Date:** 2026-02-28
**Outcome:** Approved (after fixes + test validation)

**Findings (11 total):**

| ID | Severity | Status | Description |
|----|----------|--------|-------------|
| C1 | CRITICAL | FIXED | `estimated_minutes` silently dropped in create_service constructor |
| C2 | CRITICAL | FIXED | `estimated_minutes` missing from ServiceUpdate schema |
| H1 | HIGH | FIXED | Backend tests executed — 23/23 PASSED (validated C1 fix) |
| H2 | HIGH | FIXED | Task 5.6 marked [x] but explicitly deferred |
| H3 | HIGH | FIXED | `default_boosters_required` not passed in create_service constructor |
| M1 | MEDIUM | FIXED | Missing exc_info=True on 5 error log calls |
| M2 | MEDIUM | FIXED | No server-side ge=1 validation on estimated_minutes |
| M3 | MEDIUM | FIXED | Story test count 19 → 23 corrected |
| L1 | LOW | NOTED | GOLD/GIFT_CARD categories missing from admin dropdown (pre-existing) |
| L2 | LOW | NOTED | Inline style={{}} in image fallback (pre-existing) |
| L3 | LOW | NOTED | Playwright waitForLoadState('networkidle') deprecated |

**Remaining:** Task 5.6 (delete blocked with active orders) deferred — not an AC blocker. L1/L2/L3 pre-existing, tracked for future cleanup.
