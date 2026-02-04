---
phase: 07-code-quality-testing
plan: 03
subsystem: backend
tags: [pytest, testing, fixtures, asyncio, database, conftest]
---

# Summary: Test Infrastructure

## What Was Built

Pytest test infrastructure for the FastAPI backend with async database fixtures, user/JWT factories, and authenticated HTTP clients.

## Deliverables

| Artifact | Purpose |
|----------|---------|
| `backend/pyproject.toml` | pytest config with `asyncio_mode = "auto"` |
| `backend/requirements.txt` | Added pytest>=8.0, pytest-asyncio>=0.24, httpx |
| `backend/tests/__init__.py` | Package marker for test discovery |
| `backend/tests/conftest.py` | Full fixture hierarchy (260 lines) |

## Key Technical Decisions

- **[07-03-D1]**: Use `http://localhost` as test client base_url (bypasses HTTPSRedirectMiddleware which exempts localhost)
- **[07-03-D2]**: Supply naive UTC datetimes explicitly in fixtures via `_utc_now_naive()` helper (model defaults produce tz-aware datetimes but columns are `TIMESTAMP WITHOUT TIME ZONE`; asyncpg rejects the mismatch)
- **[07-03-D3]**: `loop_scope="session"` on all fixtures that depend on db_engine (shares event loop across test session)
- **[07-03-D4]**: `pytest.skip()` when TEST_DATABASE_URL not set (graceful degradation, not hard failure)

## Fixture Hierarchy

```
db_engine (session) → db_session (per-test, rollback)
                    → test_app (FastAPI + get_db override)
                    → client (unauthenticated httpx.AsyncClient)
                    → customer_user → customer_token → customer_client
                    → booster_user  → booster_token  → booster_client
                    → admin_user    → admin_token    → admin_client
                    → test_service
```

## Commits

| Hash | Description |
|------|-------------|
| `faef179` | feat(07-03): install pytest deps and configure pyproject.toml |
| `e3f59b8` | feat(07-03): create conftest with database, user, JWT, client fixtures |
| `6a41be8` | fix(07-03): conftest base_url and naive datetime fixes |

## Verification

- `python -m pytest tests/ --collect-only`: 0 tests, 0 errors ✓
- Smoke test (health endpoint): PASSED ✓
- Smoke test (admin auth client): PASSED ✓
- SSH tunnel + VPS PostgreSQL connectivity: verified ✓

## Issues Discovered

- **Timezone mismatch**: Model `DateTime` columns are naive but defaults use `datetime.now(timezone.utc)` (aware). asyncpg strict validation catches this. Fixed in fixtures with `_utc_now_naive()`. Production works because PostgreSQL silently strips tzinfo on insert to `TIMESTAMP WITHOUT TIME ZONE`.
- **HTTPS redirect middleware**: Test clients with non-localhost base_url trigger 301 redirect. Fixed by using `http://localhost` base_url.
