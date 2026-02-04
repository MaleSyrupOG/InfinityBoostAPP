---
phase: 02-error-handling-resilience
plan: 01
subsystem: backend-error-infrastructure
tags: [error-handling, logging, pii-redaction, fastapi, exception-handlers]
dependency-graph:
  requires: [01-infrastructure-hardening]
  provides: [ErrorType, register_exception_handlers, validate_enum, setup_logging, PIIRedactionFilter]
  affects: [02-02, 02-03, 02-04, 02-05]
tech-stack:
  added: []
  patterns: [structured-error-envelope, pii-redaction-filter, dual-format-response]
key-files:
  created: [backend/app/errors.py, backend/app/logging_config.py]
  modified: [backend/app/main.py]
decisions:
  - id: 02-01-D1
    description: Dual error format -- new `error` envelope alongside legacy `detail` field for backward compatibility with 16+ frontend locations
  - id: 02-01-D2
    description: PII redaction applied to both record.msg and record.args to catch both direct string and %-format logging patterns
  - id: 02-01-D3
    description: settings = get_settings() moved up before logging setup so setup_logging receives debug flag at module load time
metrics:
  duration: ~4.5 min
  completed: 2026-02-04
---

# Phase 02 Plan 01: Error Handling Foundation Summary

Structured JSON error responses with PII-redacted logging replacing bare basicConfig.

## What Was Done

### Task 1: errors.py (df7b8af)

Created `backend/app/errors.py` with:

- **ErrorType** enum: 9 canonical error categories (validation_error, authentication_error, authorization_error, not_found, rate_limited, conflict, bad_request, internal_error, service_unavailable)
- **STATUS_TO_TYPE** mapping: HTTP status codes -> ErrorType values
- **register_exception_handlers(app)**: Three global handlers:
  - `HTTPException` -> maps status to error type, returns `{"error": {...}, "detail": ...}`
  - `RequestValidationError` -> 422 with per-field error list in `fields` array
  - Generic `Exception` -> logs full traceback, returns generic 500 with no stack trace
- **validate_enum(value, enum_class, field_name)**: Safe enum parsing with descriptive 422 error listing valid values (for Plan 03's 9 silent enum failures)
- All responses include top-level `detail` field for backward compatibility

### Task 2: logging_config.py + main.py wiring (973b1db)

Created `backend/app/logging_config.py` with:

- **PII_PATTERNS**: 6 compiled regex patterns covering emails, IPv4 addresses, Bearer tokens, password/secret/token/api_key assignments, Discord @mentions, and legacy username#0000 format
- **PIIRedactionFilter**: Logging filter that scrubs PII from both `record.msg` (direct strings) and `record.args` (%-format arguments). Always returns True (modifies, never drops).
- **setup_logging(debug)**: Configures root logger with format `YYYY-MM-DD HH:MM:SS LEVEL    [module] message`, attaches PIIRedactionFilter, replaces existing handlers

Updated `backend/app/main.py`:

- Added imports for `setup_logging` and `register_exception_handlers`
- Moved `settings = get_settings()` above logging setup for debug flag access
- Replaced `logging.basicConfig(level=logging.INFO)` with `setup_logging(debug=settings.debug)`
- Added `register_exception_handlers(app)` after FastAPI app creation
- Preserved audit file handler (audit_logger + FileHandler) as-is

## Decisions Made

| ID | Decision | Rationale |
|----|----------|-----------|
| 02-01-D1 | Dual error format (error envelope + legacy detail) | Frontend uses `error.response?.data?.detail` in 16+ locations; breaking this would require coordinated frontend changes |
| 02-01-D2 | PII redaction on both msg and args | `logger.info("User %s", email)` puts PII in args, not msg; both paths must be covered |
| 02-01-D3 | Move settings initialization before logging setup | setup_logging needs `settings.debug`; was previously defined after basicConfig |

## Deviations from Plan

None -- plan executed exactly as written. The plan noted "Replace all print() calls in main.py" but these were already converted to logger calls during Phase 1, so no changes needed.

## Verification Results

- [x] errors.py exports ErrorType, register_exception_handlers, validate_enum (AST verified)
- [x] logging_config.py exports setup_logging, PIIRedactionFilter (AST verified)
- [x] main.py integrates both modules (import + call verified)
- [x] logging.basicConfig call removed from main.py (AST walk confirmed)
- [x] No print() calls remain in main.py
- [x] Backward-compatible detail field present in all error responses
- [x] PII redaction tested: emails, IPs, tokens, credentials all scrubbed
- [x] setup_logging configures correct format, level, and filter

## Next Phase Readiness

This plan provides the foundation that all other Phase 02 plans depend on:

- **Plan 02**: Uses structured error responses from rate limiter/login tracker (already committed separately)
- **Plan 03**: Uses `validate_enum` to fix 9 silent enum failures across routers
- **Plan 04**: Uses `logger` from centralized config in bot API client
- **Plan 05**: Uses structured error format in service-layer error propagation
