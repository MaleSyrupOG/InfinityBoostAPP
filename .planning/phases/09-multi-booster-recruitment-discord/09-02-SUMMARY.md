# Phase 9 Plan 02: Recruitment Bot API Endpoints Summary

**One-liner:** 8 bot API endpoints for multi-booster invitation, acceptance, decline, leave, start, group status, and expiry

---

## Metadata

| Field | Value |
|-------|-------|
| Phase | 09-multi-booster-recruitment-discord |
| Plan | 02 |
| Type | execute |
| Duration | ~2.3 min |
| Completed | 2026-02-05 |

## What Was Built

8 new endpoints added to `backend/app/routers/bot.py` for the multi-booster recruitment flow:

### Mutation Endpoints (POST)
1. **POST /bot/orders/{order_number}/invite** -- Batch invite boosters by Discord ID. Looks up each user, validates booster role, delegates to `assembly_service.invite_booster()`. Returns per-booster success/error results. Uses service-level `invitation_timeout_minutes` with fallback to global default.

2. **POST /bot/assembly/accept/{order_booster_id}** -- Accept an invitation. Triggers `auto_transition_to_ready` on the parent order. Returns `group_ready` boolean so the bot can announce when the group is complete.

3. **POST /bot/assembly/decline/{order_booster_id}** -- Decline an invitation. Sets status to DECLINED, freeing the slot for new invitations.

4. **POST /bot/assembly/leave/{order_booster_id}** -- Leave a group before the order starts. Delegates to `assembly_service.leave_group()` which validates state and reverts READY to ASSEMBLING if the group drops below required count.

5. **POST /bot/orders/{order_number}/start** -- Lead booster starts the order. Resolves lead by Discord ID, validates lead role and group readiness, transitions ACCEPTED boosters to ACTIVE and order to IN_PROGRESS.

6. **POST /bot/assembly/expire/{order_booster_id}** -- Expire a stale invitation (mark as DECLINED). Called by background task after polling expired list.

### Read Endpoints (GET)
7. **GET /bot/orders/{order_number}/group** -- Full group composition with Discord info per booster. Uses `selectinload` to avoid N+1 queries. Returns filled/remaining slots, is_ready flag.

8. **GET /bot/assembly/expired** -- List all INVITED OrderBoosters past their `invitation_expires_at`. Uses `joinedload` for order and booster data in single query.

## Key Technical Decisions

| ID | Decision | Rationale |
|----|----------|-----------|
| 09-02-D1 | SELECT FOR UPDATE on all mutation endpoints | Prevents race conditions from concurrent Discord button presses |
| 09-02-D2 | Batch invite with per-booster error reporting | Bot can report individual failures without aborting the entire batch |
| 09-02-D3 | Read endpoints skip FOR UPDATE | No mutations occur; locking would reduce throughput unnecessarily |
| 09-02-D4 | Expired endpoint uses inline query with joinedload | Assembly service's `get_expired_invitations` doesn't eager-load relationships; endpoint needs order_number and discord_id |
| 09-02-D5 | Accept returns group_ready boolean | Bot can immediately announce group completion without a separate API call |

## Files Modified

| File | Change |
|------|--------|
| `backend/app/routers/bot.py` | +366 lines: 8 endpoints, 2 request body schemas, new imports |

## Deviations from Plan

None -- plan executed exactly as written.

## Commits

| Hash | Message |
|------|---------|
| 3974e09 | feat(09-02): invite, accept, decline, and leave recruitment endpoints |
| fef1b77 | feat(09-02): start, group status, and expiry recruitment endpoints |

## Verification Results

- All 8 endpoints registered in FastAPI router with correct HTTP methods
- All 6 mutation endpoints use `with_for_update()` for race condition safety
- All endpoints delegate state logic to `assembly_service` methods
- Import chain resolves cleanly: `assembly_service` singleton, `selectinload`, `joinedload`, `UUID`

## Dependencies

| Direction | Item |
|-----------|------|
| Requires | 09-01 (AssemblyService methods, schemas, migration) |
| Provides | Bot-callable API for recruitment flow |
| Affects | 09-03 (Discord bot cog will call these endpoints) |
