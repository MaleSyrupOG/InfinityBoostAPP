# Story 14.4: Booster Custom Service Listings

Status: skipped

## Story

As a booster,
I want to list custom services beyond the standard admin-managed catalog,
so that I can offer specialized services based on my unique skills and availability.

## Context: What Already Exists

**Backend:**
- `Service` model: name, category, description, prices, game_id, is_active, image_url, estimated_minutes — owned by admins
- `GET/POST/PUT/DELETE /admin/services` — admin CRUD
- No booster-submitted services or moderation queue

**Frontend:**
- Admin ServicesTab with full CRUD
- Booster dashboard pages: queue, rolling, assigned, earnings, performance — no service management
- ServiceDetail page shows services to customers

**What's needed:**
- Booster-submitted service model (or extend Service with `created_by_booster_id` + `moderation_status`)
- Moderation queue for admin review (pending → approved → rejected)
- Booster UI to create/edit their custom services
- "Booster Offering" label on approved custom services in catalog
- Auto-flag on poor reviews

## Acceptance Criteria

1. **Given** booster navigates to service management **When** clicks "Create Custom Service" **Then** form for: name, description, category, gold price, duration, availability
2. **Given** booster submits listing **When** reviewed **Then** enters moderation queue, booster notified of status
3. **Given** custom service approved **When** appears in catalog **Then** labeled "Booster Offering" with booster profile link
4. **Given** poor reviews/complaints **When** threshold exceeded **Then** auto-flagged for admin review

## Tasks / Subtasks

- [ ] Task 1: Extend Service model for booster submissions (AC: #1, #2, #3)
  - [ ] 1.1 Add `created_by_booster_id` (UUID FK, nullable) to Service — NULL = admin-managed, set = booster-submitted
  - [ ] 1.2 Add `moderation_status` enum column: PENDING, APPROVED, REJECTED (default NULL for admin services)
  - [ ] 1.3 Add `moderation_notes` text column (admin rejection reason)
  - [ ] 1.4 Create Alembic migration `047_booster_services`

- [ ] Task 2: Booster service submission endpoints (AC: #1, #2)
  - [ ] 2.1 `POST /booster/services` — create custom service (auto-sets created_by_booster_id, moderation_status=PENDING, is_active=false)
  - [ ] 2.2 `GET /booster/services` — list booster's own submitted services with moderation status
  - [ ] 2.3 `PUT /booster/services/{id}` — edit own pending/rejected service (resubmits to PENDING)
  - [ ] 2.4 `DELETE /booster/services/{id}` — delete own pending/rejected service

- [ ] Task 3: Admin moderation endpoints (AC: #2)
  - [ ] 3.1 `GET /admin/services/moderation` — list pending booster submissions
  - [ ] 3.2 `PUT /admin/services/{id}/moderate` — approve or reject with notes (approved → is_active=true, moderation_status=APPROVED)

- [ ] Task 4: Frontend — booster service management page (AC: #1, #2)
  - [ ] 4.1 Add "My Services" page to booster dashboard (`/booster/services`)
  - [ ] 4.2 Create service form: name, description, category (from game), price per region, estimated duration
  - [ ] 4.3 Show submission status (Pending/Approved/Rejected with admin notes)
  - [ ] 4.4 Add sidebar link to booster nav

- [ ] Task 5: Frontend — catalog labeling + admin moderation (AC: #3, #4)
  - [ ] 5.1 ServiceDetail + Services listing: show "Booster Offering" badge + booster profile link for booster-submitted services
  - [ ] 5.2 Admin moderation queue in ServicesTab or new ModerationTab
  - [ ] 5.3 Auto-flag: if avg rating < 2.5 after 5+ reviews, set moderation_status=PENDING for re-review

## Dev Notes

### Service Model Extension
```python
# New columns on services table
created_by_booster_id: UUID | None (FK users.id, nullable)
moderation_status: Enum('PENDING','APPROVED','REJECTED') | None (nullable — NULL = admin service)
moderation_notes: Text | None
```

Admin-created services: `created_by_booster_id=NULL, moderation_status=NULL`
Booster-submitted: `created_by_booster_id=UUID, moderation_status=PENDING/APPROVED/REJECTED`

### Catalog Visibility Rules
- Admin services: shown if `is_active=True` (existing behavior)
- Booster services: shown if `is_active=True AND moderation_status='APPROVED'`
- Existing service listing query needs: `WHERE is_active AND (moderation_status IS NULL OR moderation_status = 'APPROVED')`

### "Booster Offering" Badge
Frontend checks `created_by_booster_id != null` → show badge with link to `/boosters/{booster_id}`

### Auto-Flag Logic
On review submission, if service has `created_by_booster_id` and avg_rating drops below 2.5 with 5+ reviews → set `moderation_status = 'PENDING'` and `is_active = False`

### Key Files
- `backend/app/models/service.py` — add columns
- `backend/alembic/versions/047_booster_services.py` — migration
- `backend/app/routers/orders.py` or new `backend/app/routers/booster_services.py` — booster endpoints
- `backend/app/routers/admin.py` — moderation endpoints
- `frontend/src/pages/booster/MyServicesPage.tsx` — NEW
- `frontend/src/components/booster/BoosterSidebar.tsx` — add nav link
- `frontend/src/pages/ServiceDetail.tsx` — add "Booster Offering" badge
- `frontend/src/pages/Services.tsx` — filter catalog visibility

## Dev Agent Record

### Agent Model Used

### Debug Log References

### Completion Notes List

### File List
