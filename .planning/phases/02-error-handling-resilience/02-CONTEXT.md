# Phase 2: Error Handling & Resilience - Context

**Gathered:** 2026-02-03
**Status:** Ready for planning

<domain>
## Phase Boundary

Fix silent failures, bound in-memory state, and add structured logging across the backend and Discord bot. The system must fail explicitly with actionable errors instead of swallowing failures. Scope covers: backend exception handler audit, bot exception handlers and session management, and bounded rate limiter / login attempt tracker. No new features, no API changes beyond error response shape.

</domain>

<decisions>
## Implementation Decisions

### Logging format & detail
- Human-readable text format (not JSON lines)
- Standard context fields: timestamp, level, module, request_id, user_id, endpoint
- Redact all PII in logs: emails, Discord usernames, IP addresses, tokens, passwords, API keys replaced with [REDACTED]
- Strict log levels: ERROR only for unrecoverable failures needing immediate attention, WARNING for recoverable degraded states, INFO for normal operations

### Error response style
- Structured error body: `{"error": {"type": "...", "message": "...", "fields": [...]}}`
- User-safe detail only in production: generic messages for 500s ("Internal server error"), detailed messages only for 4xx (validation, auth). No stack traces ever exposed to clients
- Enum validation (422) lists all valid values: e.g., "Invalid status 'foo'. Valid values: pending, confirmed, in_progress, completed, cancelled"
- No machine-readable error codes beyond HTTP status — frontend uses HTTP status + message text

### Bounded state policy
- Rate limiter max capacity: 50,000 entries (~5-10MB memory)
- Rate limiter eviction strategy: Claude's discretion (LRU, TTL, or combined — pick based on current implementation)
- Login attempt tracker: full reset after lockout expires (all failed attempts cleared, user starts fresh)
- Login tracker memory bounding: Claude's discretion (max entries + LRU, periodic sweep, or combined)

### Bot resilience behavior
- Retry policy: Claude's discretion per-operation based on criticality (DM vs channel update vs role assignment)
- Admin alerts: post to a designated Discord admin/log channel when errors exceed a threshold (e.g., 5 failures in 10 minutes)
- Shared aiohttp sessions: per-service sessions (separate sessions for different external services to isolate failures)
- Failure mode: graceful degradation — log error, skip failed operation, keep bot running. Maximize uptime even with partial functionality

### Claude's Discretion
- Rate limiter eviction strategy (LRU, TTL, or combined)
- Login tracker memory bounding mechanism
- Bot retry policy per-operation (log-and-skip vs retry-once vs retry-with-backoff, based on operation criticality)
- Exact error threshold for admin Discord channel alerts
- Internal error type taxonomy for the structured error response `type` field

</decisions>

<specifics>
## Specific Ideas

No specific requirements — open to standard approaches.

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope.

</deferred>

---

*Phase: 02-error-handling-resilience*
*Context gathered: 2026-02-03*
