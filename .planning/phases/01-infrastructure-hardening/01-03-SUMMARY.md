---
phase: 01-infrastructure-hardening
plan: 03
subsystem: backend-security
tags: [upload-validation, magic-bytes, filetype, security-hardening]
depends_on:
  requires: []
  provides: ["centralized-upload-validation", "magic-byte-detection"]
  affects: ["any-future-upload-endpoints"]
tech-stack:
  added: ["filetype==1.2.0"]
  patterns: ["centralized-validation-module", "magic-byte-content-detection"]
key-files:
  created:
    - backend/app/upload_validation.py
  modified:
    - backend/requirements.txt
    - backend/app/routers/services.py
    - backend/app/routers/customer_experience.py
    - backend/app/routers/operations.py
decisions:
  - id: "01-03-D1"
    title: "Magic bytes over Content-Type/extension for file validation"
    rationale: "Content-Type headers and file extensions are trivially forged; magic bytes detect actual file content"
  - id: "01-03-D2"
    title: "Generic rejection message for all upload failures"
    rationale: "Avoids leaking the server's allowlist to attackers probing the upload surface"
  - id: "01-03-D3"
    title: "Synchronous validation functions (not async)"
    rationale: "Both validators do CPU-only work (byte inspection), no I/O; safe to call from async endpoints"
metrics:
  duration: "3 minutes"
  completed: "2026-02-03"
---

# Phase 01 Plan 03: Upload Validation Hardening Summary

Centralized magic-byte upload validation via filetype library replacing ad-hoc Content-Type and extension checks across three upload endpoints.

## What Was Done

### Task 1: Add filetype dependency and centralized upload validation module
**Commit:** `c792781`

Created `backend/app/upload_validation.py` providing two validators:

- **`validate_image_upload(content: bytes) -> str`** -- Validates JPEG, PNG, GIF, WebP via magic bytes with 5 MB limit. Returns canonical file extension.
- **`validate_evidence_upload(content: bytes) -> tuple[str, str]`** -- Validates images plus PDF, MP4, WebM with 10 MB limit. Returns extension and category ("image", "video", "document").

Both raise `ValueError` with `GENERIC_REJECTION` ("Upload failed. Please try a different file.") on any failure, intentionally hiding the allowlist from attackers.

Added `filetype==1.2.0` to `backend/requirements.txt`.

### Task 2: Replace ad-hoc validation in three router files
**Commit:** `456c4c1`

**services.py** (`upload_service_image`):
- Removed `MAX_FILE_SIZE` constant, `allowed_types` list, `content_type` check, extension-matching check, `safe_ext` logic
- Now calls `validate_image_upload(content)` and uses returned extension for filename
- JSON import endpoint (`import_services`) unchanged

**customer_experience.py** (`upload_order_screenshot`):
- Removed `content_type.startswith("image/")` check and manual 5 MB size check
- Now calls `validate_image_upload(content)` and uses returned extension
- Screenshot count limit (max 20) preserved as business logic

**operations.py** (`add_dispute_evidence`):
- Removed `file.size` check, extension allowlist, `os.path.splitext` extraction, and ternary file_type determination
- Now reads content first, calls `validate_evidence_upload(content)`, then saves
- Uses returned `(ext, file_type)` for filename and evidence record category

## Deviations from Plan

None -- plan executed exactly as written.

## Decisions Made

| ID | Decision | Rationale |
|----|----------|-----------|
| 01-03-D1 | Magic bytes over Content-Type/extension | Headers and extensions are trivially forged; filetype.guess() reads binary signatures |
| 01-03-D2 | Generic rejection message for all failures | Prevents attackers from probing to discover the allowlist |
| 01-03-D3 | Synchronous validation functions | CPU-only byte inspection has no I/O; async wrapper unnecessary |

## Verification Results

- `filetype==1.2.0` present in requirements.txt
- `upload_validation.py` exports `validate_image_upload`, `validate_evidence_upload`, `GENERIC_REJECTION`
- No `UploadFile` or `HTTPException` imports in validation module (router concerns separated)
- `services.py` has no `content_type` checks in upload function
- `customer_experience.py` has no `content_type.startswith("image/")` pattern
- `operations.py` has no `allowed = [...]` extension list
- `services.py` has no "Invalid file type. Allowed:" error messages
- All three router files pass Python syntax validation
- JSON import endpoint in services.py unchanged
- All `os.path.splitext` usage removed from operations.py

## Security Impact

**Before:** Upload endpoints trusted client-provided `Content-Type` headers and file extensions. An attacker could upload arbitrary content (e.g., executable, HTML with XSS) by setting the correct header/extension while providing malicious bytes.

**After:** All upload endpoints validate actual file content via magic byte signatures. Even with a forged Content-Type header or extension, a file with non-matching magic bytes is rejected. Error messages reveal nothing about what types are accepted.

## Next Phase Readiness

No blockers. The upload validation module is self-contained and any future upload endpoints can import from `app.upload_validation`.
