# Phase 1: Infrastructure Hardening - Context

**Gathered:** 2026-02-03
**Status:** Ready for planning

<domain>
## Phase Boundary

Remove production anti-patterns from Docker configuration, add health checks with graceful shutdown, and implement file upload MIME validation. The backend becomes stable, observable, and safe to iterate on. No new features — this is operational hardening of the existing deployment.

</domain>

<decisions>
## Implementation Decisions

### Health check depth
- `/health` checks both PostgreSQL connectivity and Discord bot gateway connection status
- Simple `/health` returns pass/fail (200/503), `/health?detail=true` returns per-component breakdown: `{"db": "ok", "discord": "connected", "uptime": ...}`
- Simple endpoint is public (no auth); detailed endpoint requires authentication (internal/admin access only)

### Claude's Discretion: Degraded state handling
- Claude decides whether Discord bot disconnection returns 200-degraded or 503, based on what makes sense for the deployment setup (no external orchestrator, docker compose only)

### Shutdown behavior
- 10-second drain timeout for in-flight HTTP requests before force-stop
- Each shutdown step logged individually: closing WebSockets, draining N requests, stopping SLA monitor, shutdown complete
- Startup also logs full component status: DB connected, Discord bot ready, SLA monitor started, listening on port X

### Claude's Discretion: WebSocket and SLA monitor shutdown
- Claude decides WebSocket close strategy (close frame then drop vs wait) and whether SLA monitor finishes current cycle or cancels immediately, based on codebase analysis

### File upload rules
- Images only: JPEG, PNG, GIF, WebP
- Maximum file size: 5 MB per upload
- Generic error messages on rejection: "Upload failed. Please try a different file." — do not reveal specific validation rules to the client

### Claude's Discretion: MIME validation strategy
- Claude picks the file type validation approach (magic bytes, declared MIME, or combination) that is secure without breaking legitimate uploads

### Logging & observability
- Human-readable text format (not structured JSON) — logs go to stdout, consumed via `docker logs`
- No external log aggregation service; just docker logs
- Full component status at startup (each component logged individually)
- Shutdown steps logged individually
- Health check requests: suppress successful checks from access logs, log failures only

</decisions>

<specifics>
## Specific Ideas

- Error messages for file uploads should be intentionally generic to avoid revealing validation internals to potential attackers
- Detailed health endpoint behind auth prevents information leakage about system components
- Logs are consumed directly via `docker logs` / `docker compose logs` — no need for machine-parseable format

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope

</deferred>

---

*Phase: 01-infrastructure-hardening*
*Context gathered: 2026-02-03*
