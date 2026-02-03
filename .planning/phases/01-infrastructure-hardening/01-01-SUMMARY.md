---
phase: 01-infrastructure-hardening
plan: 01
subsystem: docker-infrastructure
tags: [docker, compose, dockerfile, python, uvicorn, production-hardening]

dependency_graph:
  requires: []
  provides:
    - "Production-ready docker-compose.yml without deprecated keys or dev overrides"
    - "Python 3.12-slim base images for backend and bot"
    - "Exec-form CMD with graceful shutdown for backend"
  affects:
    - "01-02 (compose config is now clean for further changes)"
    - "01-03 (Dockerfile base images updated for dependency work)"

tech_stack:
  added: []
  patterns:
    - "Exec-form CMD for proper SIGTERM propagation"
    - "Graceful shutdown timeout (10s) for in-flight request completion"
    - "Compose V2 format (no version key)"

files:
  created: []
  modified:
    - docker-compose.yml
    - backend/Dockerfile
    - bot/Dockerfile

decisions:
  - id: "01-01-D1"
    decision: "Keep ./backend:/app volume mount in compose"
    reason: "Removing it changes the deployment workflow; deferred to future plan"
  - id: "01-01-D2"
    decision: "Set graceful shutdown timeout to 10 seconds"
    reason: "Balances allowing in-flight requests to complete vs. not delaying deployments"

metrics:
  duration: "~1.5 minutes"
  completed: "2026-02-03"
  tasks: "2/2"
---

# Phase 01 Plan 01: Docker Hardening Summary

**One-liner:** Remove Compose V2 deprecation warnings, eliminate --reload dev override, upgrade to Python 3.12-slim, add exec-form CMD with 10s graceful shutdown.

## What Was Done

### Task 1: Remove deprecated version key and --reload command override
- **Commit:** `352a292`
- Removed `version: '3.8'` key from docker-compose.yml (Compose V2 deprecation)
- Removed `command: uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload` from backend service
- Backend now uses Dockerfile CMD instead of compose override
- Verified: zero occurrences of `version:` and `reload` in docker-compose.yml

### Task 2: Upgrade Python base images and set production CMD
- **Commit:** `e340124`
- Upgraded `backend/Dockerfile` from `python:3.11-slim` to `python:3.12-slim`
- Upgraded `bot/Dockerfile` from `python:3.11-slim` to `python:3.12-slim`
- Backend CMD changed to exec form with graceful shutdown: `CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "10"]`
- Bot CMD unchanged: `CMD ["python", "main.py"]`

## Verification Results

| Check | Result |
|-------|--------|
| `version:` in docker-compose.yml | 0 occurrences |
| `reload` in docker-compose.yml | 0 occurrences |
| `3.12-slim` in backend/Dockerfile | Present (line 1) |
| `3.12-slim` in bot/Dockerfile | Present (line 1) |
| `timeout-graceful-shutdown` in backend/Dockerfile | Present (line 16) |
| Backend service `command:` key | Absent (only db and bot have command) |

## Deviations from Plan

None -- plan executed exactly as written.

## Known Limitations

1. **Volume mount `./backend:/app` retained** -- This mount overlays the container's `/app` with the host directory, meaning the `COPY . .` in the Dockerfile is effectively bypassed at runtime. Removing it requires a deployment workflow change (tracked for future).

2. **Bot service still has `command: python main.py`** -- This duplicates the Dockerfile CMD but is harmless; not in scope for this plan.

## Next Phase Readiness

- Docker configuration is now clean for subsequent infrastructure work
- Python 3.12 base images are ready for dependency upgrades in plans 01-02 and 01-03
- No blockers identified
