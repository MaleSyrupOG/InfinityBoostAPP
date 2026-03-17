# Story 8.4: Customer Dispute Creation with Evidence

Status: done

## Story

As a customer,
I want to open disputes with category selection, description, and evidence upload,
so that I can formally raise concerns about order quality or fulfillment issues.

## Acceptance Criteria

1. **Given** a customer has a completed or in-progress order with an issue **When** they click "Open Dispute" **Then** a dispute form is presented with: category selection (quality, timing, wrong service, communication, other), description field, and evidence upload (screenshots, chat logs)
2. **Given** a customer fills out the dispute form **When** they submit the dispute **Then** a dispute record is created linked to the order **And** the dispute status is set to OPEN **And** the admin team is notified
3. **Given** a customer uploads evidence files **When** the files are processed **Then** file types are validated (images, PDFs only) **And** file sizes are limited to prevent abuse **And** files are stored securely with access restricted to dispute participants and admins
4. **Given** a customer attempts to open multiple disputes for the same order **When** the duplicate is detected **Then** the system rejects it with a message to update the existing dispute

## Tasks / Subtasks

- [x] Task 1: Add duplicate dispute prevention in backend (AC: #4)
  - [x] 1.1 Added check in `create_dispute()`: queries for existing non-CLOSED/RESOLVED dispute on same order_id; raises ValueError
  - [x] 1.2 Router catches ValueError and returns 409 Conflict
  - [x] 1.3 Test: test_duplicate_dispute_returns_409, test_service_raises_on_duplicate

- [x] Task 2: Add evidence upload UI to dispute view modal (AC: #1, #3)
  - [x] 2.1 Evidence section in view modal: lists evidence with file_type icon, filename link, description, date
  - [x] 2.2 Inline file input with accept filter, 10 MB client-side validation, Sonner toast errors
  - [x] 2.3 Wired to operationsApi.uploadDisputeEvidence(), invalidates dispute-detail query on success
  - [x] 2.4 Client-side validation: file size and MIME type checked before upload

- [x] Task 3: Add evidence upload during dispute creation flow (AC: #1)
  - [x] 3.1 File attachment section in create modal with drag-zone, file list, remove buttons
  - [x] 3.2 After dispute creation, attached files uploaded sequentially via uploadDisputeEvidence()
  - [x] 3.3 Partial failure handled: dispute created, failed uploads show toast error

- [x] Task 4: Add static file serving for evidence files (AC: #3)
  - [x] 4.1 Verified: main.py line 1214 mounts `/uploads` via StaticFiles
  - [x] 4.2 Already mounted, no changes needed
  - [x] 4.3 Upload dir created on-the-fly via os.makedirs(upload_dir, exist_ok=True) in evidence endpoint

- [x] Task 5: Write backend tests for dispute creation and evidence (AC: #1, #2, #3, #4)
  - [x] 5.1 test_create_dispute_via_api: valid creation returns 200 with dispute record
  - [x] 5.2 test_duplicate_dispute_returns_409: second dispute on same order → 409
  - [x] 5.3 test_upload_valid_image: valid PNG → 200 with file_url
  - [x] 5.4 test_upload_oversized_file_returns_413: >10 MB → 413
  - [x] 5.5 test_upload_invalid_type_returns_400: invalid magic bytes → 400
  - [x] 5.6 test_non_participant_cannot_upload_evidence: non-participant → 403
  - [x] 5.7 test_booster_cannot_create_dispute_on_others_order: access control → 403/422

- [x] Task 6: Verify Discord ticket creation on dispute (AC: #2)
  - [x] 6.1 Verified: POST handler sends webhook with order_number, category, subject, customer info (lines 632-649)
  - [x] 6.2 Verified: bot handle_dispute_created() creates ticket channel in DISPUTE_CATEGORY_ID (lines 1100-1261)
  - [x] 6.3 Verified: dispute.discord_channel_id updated from bot response (lines 654-657)

## Dev Notes

### Critical Context: Backend Already Built

The dispute system backend is **90% complete** from earlier work. Models, services, endpoints, bot handlers, and file upload validation all exist. Story 8.4 focuses on:

1. **Duplicate prevention** — missing check in `create_dispute()` service
2. **Evidence upload UI** — frontend component missing from DisputesPage.tsx
3. **Tests** — no dispute tests exist yet; need `test_disputes.py`

### Existing Infrastructure (DO NOT REBUILD)

**Models** (`backend/app/models/operations.py`):
- `Dispute` — status, category, priority, assignment, resolution; FK to order, customer, booster, admin
- `DisputeEvidence` — file_url, file_type ('image'/'video'/'document'), description, uploaded_by
- `DisputeMessage` — message text, is_internal flag
- Enums: `DisputeStatus` (OPEN, UNDER_REVIEW, AWAITING_RESPONSE, RESOLVED, ESCALATED, CLOSED), `DisputeCategory` (7 values), `DisputeResolution` (7 values)

**Service** (`backend/app/services/operations_service.py` lines 357-540):
- `create_dispute()`, `get_disputes()`, `get_dispute()`, `update_dispute_status()`, `resolve_dispute()`, `add_dispute_message()`, `add_dispute_evidence()`, `get_dispute_stats()`

**Router** (`backend/app/routers/operations.py`):
- `POST /operations/disputes` — customer creates dispute
- `GET /operations/disputes` — admin lists all
- `GET /operations/disputes/my` — customer/booster lists own
- `GET /operations/disputes/{id}` — detail with auth check
- `POST /operations/disputes/{id}/evidence` — file upload (1 MB chunks, 10 MB max, magic byte validation)
- `POST /operations/disputes/{id}/messages` — add comment
- `PATCH /operations/disputes/{id}/status` — admin updates status
- `POST /operations/disputes/{id}/resolve` — admin resolves

**File Upload** (`backend/app/upload_validation.py`):
- `validate_evidence_upload()` — magic byte detection via `filetype` library
- Allowed: JPEG, PNG, GIF, WebP, PDF, MP4, WebM
- Max size: 10 MB
- Returns `(extension, file_type)` tuple

**Bot** (`bot/main.py` lines 1100-1261):
- `handle_dispute_created()` — creates Discord ticket channel, posts embed, returns channel_id
- `handle_dispute_resolved()` — notifies users, archives channel
- Config: `DISPUTE_CATEGORY_ID` for Discord category

**Frontend API** (`frontend/src/services/api/operations.ts` lines 194-216):
- `createDispute()`, `getMyDisputes()`, `getDispute()`, `uploadDisputeEvidence()` — all already defined
- `uploadDisputeEvidence` uses FormData with file + description

**Frontend Page** (`frontend/src/pages/DisputesPage.tsx`):
- List disputes, create dispute modal (category, priority, subject, description), view dispute modal (status, messages)
- **MISSING**: Evidence upload component in view modal, evidence attachment during creation

**Audit** (`backend/app/models/audit.py`):
- `AuditAction.DISPUTE_CREATED`, `AuditAction.DISPUTE_RESOLVED` already defined

### Architecture Compliance

**Backend patterns:**
- Service functions use `db.flush()`, NOT `db.commit()`
- All datetimes via `_utc_now_naive()` helper
- Use `selectinload()` for eager loading relationships
- Per-item error isolation in batch loops
- File upload validation via magic bytes, not client MIME type

**Frontend patterns:**
- TanStack Query for server state (`useQuery`, `useMutation`, `queryClient.invalidateQueries`)
- Sonner for toast notifications
- Form validation inline before submission
- Responsive: mobile-functional, desktop-first

**Security:**
- Evidence files stored at `/app/uploads/disputes/{uuid}.{ext}` — UUID prevents path traversal
- File type validated server-side via magic bytes
- Access control: only dispute participants (customer, booster) and admins can view evidence
- File size validated both client-side (UX) and server-side (security)

### Previous Story Intelligence

**From Story 8.3:**
- Service functions must use `db.flush()` not `db.commit()`
- Falsy-zero checks: use `is not None` not truthiness
- Bot webhook pattern: POST to `bot:8080/webhook/*` with `X-Bot-Key` header
- Test pattern: real PostgreSQL via SSH tunnel, NullPool isolation

**Git commits (recent):**
- `9143852` feat: Story 8.3 — Discord notifications on SLA breaches with review fixes
- `544db89` feat: Story 8.2 — automated SLA threshold warnings with review fixes

### Testing Standards

- Real PostgreSQL via SSH tunnel (`TEST_DATABASE_URL`)
- Redis required (for auth client tests) — `docker run -d --name redis-test -p 6379:6379 redis:7-alpine`
- Fixtures: `admin_client`, `booster_client`, `customer_client`, `db_session`, `test_service`
- Create new `backend/tests/test_disputes.py`
- Test file upload with in-memory bytes (create valid JPEG/PNG headers for magic byte validation)
- Current total test count: 38 SLA tests; target: 45+ after adding dispute tests

### References

- [Source: _bmad-output/planning-artifacts/epics.md — Story 8.4, lines 2125-2152]
- [Source: backend/app/models/operations.py — Dispute, DisputeEvidence, DisputeMessage models]
- [Source: backend/app/services/operations_service.py — create_dispute(), add_dispute_evidence()]
- [Source: backend/app/routers/operations.py — dispute endpoints, evidence upload handler]
- [Source: backend/app/upload_validation.py — validate_evidence_upload()]
- [Source: frontend/src/pages/DisputesPage.tsx — dispute list and modals]
- [Source: frontend/src/services/api/operations.ts — API client with uploadDisputeEvidence()]
- [Source: bot/main.py — handle_dispute_created(), handle_dispute_resolved()]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6 (1M context)

### Debug Log References

### Completion Notes List

- Added duplicate dispute prevention: create_dispute() checks for existing non-CLOSED/RESOLVED dispute on same order; raises ValueError → 409 Conflict
- Changed create_dispute() from db.commit() to db.flush() (service functions don't own commit boundary)
- Added evidence upload UI in view dispute modal: evidence list with icons, file links, upload button, Sonner toasts
- Added file attachment during dispute creation: drag-zone, file list, sequential upload after creation, partial failure handling
- Verified static file serving at /uploads already mounted in main.py
- Created test_disputes.py with 9 tests: creation, duplicate prevention, evidence upload (valid/oversized/invalid), access control, service-level dedup
- 47/47 tests passing (38 SLA + 9 dispute)

### Change Log

- 2026-03-17: Story 8.4 implemented — Customer dispute creation with evidence upload, duplicate prevention, 9 tests

### File List

- backend/app/services/operations_service.py (modified) — duplicate dispute check in create_dispute(), flush instead of commit
- backend/app/routers/operations.py (modified) — catch ValueError → 409 Conflict
- frontend/src/pages/DisputesPage.tsx (modified) — evidence upload UI in view + create modals
- backend/tests/test_disputes.py (new) — 9 tests for dispute creation and evidence
