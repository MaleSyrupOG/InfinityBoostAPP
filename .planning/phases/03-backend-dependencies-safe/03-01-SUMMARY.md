---
phase: 03-backend-dependencies-safe
plan: 01
subsystem: database
tags: [sqlalchemy, asyncpg, alembic, migrations, verification]

dependency_graph:
  requires: []
  provides:
    - "SQLAlchemy 2.0.46 + asyncpg 0.31.0 in backend and bot"
    - "Alembic 1.18.3 migration infrastructure with async env.py"
    - "Baseline migration covering all 42 tables and 23 enum types"
    - "Post-deploy verification script (health, DB, WebSocket, bot)"
  affects:
    - "All future schema migrations (Alembic baseline prerequisite)"
    - "Phase 8 multi-booster data model (depends on Alembic)"
    - "Production deployments (verify_deploy.py)"

tech_stack:
  added: []
  upgraded:
    - "sqlalchemy[asyncio]: 2.0.25 -> 2.0.46"
    - "asyncpg: 0.29.0 -> 0.31.0"
    - "alembic: 1.13.1 -> 1.18.3"
  patterns:
    - "Async Alembic migrations via asyncio.run + async_engine_from_config"
    - "Baseline migration as stamp target (not executed)"

key_files:
  created:
    - backend/alembic.ini
    - backend/alembic/__init__.py
    - backend/alembic/env.py
    - backend/alembic/script.py.mako
    - backend/alembic/versions/001_baseline.py
    - scripts/verify_deploy.py
  modified:
    - backend/requirements.txt
    - bot/requirements.txt
    - backend/app/database.py

decisions:
  - id: "03-01-D1"
    decision: "Remove future=True from create_async_engine"
    rationale: "No-op in SQLAlchemy 2.0+, emits deprecation warning in future versions"
  - id: "03-01-D2"
    decision: "Manual baseline migration instead of autogenerate"
    rationale: "Database runs inside Docker on VPS, not accessible from local dev environment"
  - id: "03-01-D3"
    decision: "Baseline migration uses alembic stamp (not upgrade) for production"
    rationale: "Tables already exist in production; stamp marks the starting point without executing DDL"

metrics:
  duration: "~5.5 min"
  completed: "2026-02-04"
  tasks: "3/3"
---

# Phase 03 Plan 01: DB Stack Upgrade & Alembic Bootstrap Summary

**SQLAlchemy 2.0.46, asyncpg 0.31.0, Alembic 1.18.3 with 42-table baseline migration and deploy verification script**

## What Was Done

### Task 1: Dependency Upgrades
- Updated `sqlalchemy[asyncio]` from 2.0.25 to 2.0.46 in both backend and bot
- Updated `asyncpg` from 0.29.0 to 0.31.0 in both backend and bot
- Updated `alembic` from 1.13.1 to 1.18.3 in backend
- Removed deprecated `future=True` parameter from `create_async_engine()` in `backend/app/database.py`

### Task 2: Alembic Migration Infrastructure
- Created `backend/alembic.ini` with async configuration (DB URL loaded from app settings, not hardcoded)
- Created `backend/alembic/env.py` with async-aware migration runner:
  - Imports `Base` from `app.database` for `target_metadata`
  - Imports `app.models` to trigger model registration
  - Loads `database_url` from `get_settings()`
  - Uses `async_engine_from_config` with `NullPool` for migrations
- Created `backend/alembic/script.py.mako` template for future migrations
- Created `backend/alembic/versions/001_baseline.py` -- manual baseline capturing:
  - 42 tables across all 13 model modules
  - 23 PostgreSQL enum types
  - All indexes, foreign keys, unique constraints, and server defaults
  - Proper downgrade function dropping tables in reverse dependency order

### Task 3: Post-Deploy Verification Script
- Created `scripts/verify_deploy.py` (204 lines) with 4 async checks:
  - **Backend Health**: GET /health, expects `{"status": "healthy"}`
  - **Database Connectivity**: `SELECT 1` + isolation level verification
  - **WebSocket Connection**: Handshake to `/ws/orders`
  - **Bot Webhook Reachability**: Any HTTP response from bot server
- CLI arguments: `--backend-url`, `--db-dsn`, `--ws-url`, `--bot-url`
- Exits 0/1 for CI integration

## Decisions Made

| ID | Decision | Rationale |
|----|----------|-----------|
| 03-01-D1 | Remove `future=True` from engine | No-op in SA 2.0+, will emit deprecation in future |
| 03-01-D2 | Manual baseline migration (not autogenerate) | DB is on VPS, not locally accessible |
| 03-01-D3 | Baseline uses `alembic stamp` for prod | Tables already exist; stamp without DDL |

## Deviations from Plan

None -- plan executed exactly as written.

## Production Deployment Notes

When deploying to VPS:

1. **Build and deploy containers** -- the updated requirements.txt files will pull new package versions
2. **Stamp Alembic baseline** (inside backend container):
   ```bash
   docker exec -it <backend_container> alembic stamp 001_baseline
   ```
3. **Verify deployment**:
   ```bash
   docker exec -it <backend_container> python /app/scripts/verify_deploy.py \
     --backend-url http://localhost:8000 \
     --db-dsn postgresql+asyncpg://... \
     --bot-url http://bot:8080
   ```

## Next Phase Readiness

- Alembic infrastructure is ready for future schema migrations
- No blockers for remaining Phase 03 plans
- The `asyncpg` isolation level pitfall (research item) should be monitored via the verification script's isolation_level output
