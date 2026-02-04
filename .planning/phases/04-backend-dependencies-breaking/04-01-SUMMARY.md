# Phase 4 Plan 1: FastAPI/Pydantic/uvicorn Upgrade + ConfigDict Migration Summary

**One-liner:** Upgraded FastAPI 0.128.0, Pydantic 2.12.5, pydantic-settings 2.12.0, uvicorn 0.40.0 with full ConfigDict migration and strict mode on all request schemas.

## Execution Details

| Field | Value |
|-------|-------|
| Phase | 04-backend-dependencies-breaking |
| Plan | 01 |
| Duration | ~8 min |
| Tasks | 2/2 |
| Completed | 2026-02-04 |

## What Was Done

### Task 1: Upgrade versions and convert Settings class
- Updated `backend/requirements.txt` with four new version pins
- Converted `backend/app/config.py` from `class Config:` to `model_config = SettingsConfigDict(env_file=".env", extra="ignore")`
- Imported `SettingsConfigDict` from `pydantic_settings`
- Verified Settings loads correctly with `get_settings()` returning "Infinity Boost"

### Task 2: Convert all class Config blocks to model_config ConfigDict and apply strict mode
- **Part A (ConfigDict conversion):** Converted 30 response schemas across 14 files from `class Config: from_attributes = True` to `model_config = ConfigDict(from_attributes=True)`
- **Part B (Strict mode):** Applied `model_config = ConfigDict(strict=True)` to 38 request schemas (Create/Update models) across 15 files (6 schemas + 9 routers including bot.py)
- Child response schemas (e.g., `TransactionWithOrderResponse`) correctly inherit `from_attributes=True` from parent without redundant declaration

## Files Modified

### Created
None

### Modified
- `backend/requirements.txt` - Version pins for fastapi, pydantic, pydantic-settings, uvicorn
- `backend/app/config.py` - SettingsConfigDict migration
- `backend/app/schemas/user.py` - ConfigDict(from_attributes) + strict on Create/Update
- `backend/app/schemas/order.py` - ConfigDict(from_attributes) + strict on Create/Update/Roll
- `backend/app/schemas/service.py` - ConfigDict(from_attributes) + strict on Create/Update
- `backend/app/schemas/transaction.py` - ConfigDict(from_attributes) + strict on Create
- `backend/app/schemas/advertiser_application.py` - ConfigDict(from_attributes) + strict on Create/Review/MessageUpdate
- `backend/app/schemas/booster_application.py` - ConfigDict(from_attributes) + strict on Create/Review/MessageUpdate
- `backend/app/routers/customer.py` - ConfigDict(from_attributes) on 4 response schemas + strict on 3 request schemas
- `backend/app/routers/customer_experience.py` - ConfigDict(from_attributes) on 3 response schemas + strict on 3 request schemas
- `backend/app/routers/push.py` - ConfigDict(from_attributes) on 1 response + strict on 2 request schemas
- `backend/app/routers/notifications.py` - ConfigDict(from_attributes) on 1 response schema
- `backend/app/routers/audit.py` - ConfigDict(from_attributes) on 3 response schemas + strict on 2 request schemas
- `backend/app/routers/advertiser.py` - ConfigDict(from_attributes) on 1 response + strict on 1 request schema
- `backend/app/routers/advertiser_payments.py` - ConfigDict(from_attributes) on 3 response schemas + strict on 2 request schemas
- `backend/app/routers/booster_payments.py` - ConfigDict(from_attributes) on 3 response schemas + strict on 2 request schemas
- `backend/app/routers/bot.py` - strict on 7 request schemas (BotOrderCreate, BotOrderUpdate, BotProgressCreate, BotTransactionCreate, BotTrackingUpdate, StartRollBotRequest, RollBotRequest)

## Commits

| Hash | Message |
|------|---------|
| 01214af | chore(04-01): upgrade FastAPI/Pydantic/uvicorn and convert Settings to SettingsConfigDict |
| 574e6ac | feat(04-01): convert all class Config to model_config ConfigDict and apply strict mode |

## Decisions Made

- [04-01-D1]: Child response schemas inherit from_attributes from parent ConfigDict (no redundant declaration needed for TransactionWithOrderResponse, etc.)
- [04-01-D2]: OrderRollCreate gets strict=True even though it has no fields (empty body becomes model_config only) -- consistent pattern
- [04-01-D3]: StatusCheck schemas (AdvertiserApplicationStatusCheck, BoosterApplicationStatusCheck) do NOT get strict=True -- they are read-only response helpers, not input models

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing Critical] Added strict mode to bot.py request schemas**
- **Found during:** Task 2
- **Issue:** Plan listed bot.py request schemas but bot.py was not in files_modified frontmatter
- **Fix:** Applied strict=True to all 7 bot request schemas (BotOrderCreate, BotOrderUpdate, BotProgressCreate, BotTransactionCreate, BotTrackingUpdate, StartRollBotRequest, RollBotRequest)
- **Files modified:** backend/app/routers/bot.py
- **Commit:** 574e6ac

## Verification Results

- Zero `class Config:` blocks remain in backend/app/ (grep returns empty)
- All 15 Python files parse without syntax errors (AST validation)
- FastAPI 0.128.0, Pydantic 2.12.5, pydantic-settings 2.12.0, uvicorn 0.40.0 confirmed
- Settings loads with SettingsConfigDict (env_file, extra="ignore")
- ConfigDict(from_attributes=True): 28 explicit + 2 inherited = 30 response schemas
- ConfigDict(strict=True): 38 request schemas across 14 files

## Next Phase Readiness

- All four core packages upgraded and working
- ConfigDict pattern established -- any new schemas should follow this pattern
- Full app import test (app.main) requires asyncpg/database which is Docker-only; verified through Settings import and AST parsing
- Plans 04-02 and 04-03 can proceed independently
