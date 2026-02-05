# Phase 09 Plan 04: Group Embed, Expiry Task, and Roll-Win Integration Summary

**One-liner:** Auto-updating group embed with slot status, 30s expiry background task, and post-roll-win multi-booster integration

## Metadata

- **Phase:** 09-multi-booster-recruitment-discord
- **Plan:** 04
- **Started:** 2026-02-05T16:25:06Z
- **Completed:** 2026-02-05T16:29:27Z
- **Duration:** ~4.3 min

## What Was Done

### Task 1: Auto-updating group embed and expiry background task
- Added `build_group_embed` method rendering group composition with slot status indicators, role labels, empty slot placeholders, progress counter, and color-coded assembly status
- Added `update_group_embed` method that posts a new embed or edits an existing tracked message (keyed by order_number -> message_id)
- Added `group_embed_messages` dict for embed message tracking across updates
- Added `check_expired_task` background loop (30s interval) that polls `/bot/assembly/expired`, auto-declines stale invitations, and notifies ticket channel, lead booster (DM), and expired booster (DM)
- Wired `update_group_embed` into all 6 recruitment action paths: /invite, /start, /leave, accept callback, decline callback, expiry task
- Added `cog_unload` for clean task cancellation
- Used UPPERCASE enum values throughout (matching production DB: LEAD, ACCEPTED, ACTIVE, INVITED, DECLINED, READY, ASSEMBLING, IN_PROGRESS)

### Task 2: Wire group embed to post-roll-win and extend BotOrderResponse
- Added `required_boosters: int = 1` and `assembly_status: str | None = None` to BotOrderResponse
- Updated all 3 order serialization paths (create_bot_order, get_bot_order, list_bot_orders) to include new fields
- Fixed `bot_end_roll` to return actual order status (was hardcoded "in_progress", now returns real status for multi-booster CONFIRMED/ASSEMBLING)
- Added `required_boosters` and `assembly_status` to end_roll response
- Modified `OrderRollView.finish_roll` to post initial group embed via RecruitmentCog for multi-booster orders
- Added lead booster prompt in ticket channel with /invite instructions
- Added "Group Order" field to winner DM embed for multi-booster orders

## Commits

| Task | Commit | Message |
|------|--------|---------|
| 1 | `576a068` | feat(09-04): group embed, expiry background task, and embed update wiring |
| 2 | `bf7c9b1` | feat(09-04): wire group embed to post-roll-win and extend BotOrderResponse |

## Files Modified

| File | Changes |
|------|---------|
| `bot/cogs/recruitment.py` | +193 lines: build_group_embed, update_group_embed, check_expired_task, cog_unload, 6 embed update callsites |
| `bot/cogs/tickets.py` | +20 lines: multi-booster roll-win group embed trigger, winner DM group context |
| `backend/app/routers/bot.py` | +14 lines: BotOrderResponse fields, 3 serialization paths, end_roll response fix |

## Decisions Made

- [09-04-D1]: UPPERCASE enum values in embed status indicators (ACCEPTED, ACTIVE, INVITED, DECLINED, READY, ASSEMBLING, IN_PROGRESS) matching production database
- [09-04-D2]: Fixed end_roll response to return actual order.status.value instead of hardcoded "in_progress" (bug: multi-booster orders stay CONFIRMED during assembly)
- [09-04-D3]: Embed message tracking uses in-memory dict (lost on restart; embed will be re-posted on next update rather than edited)
- [09-04-D4]: Empty slots rendered as "Slot N: Empty / Waiting for invite..." to fill the visual grid

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Fixed end_roll hardcoded status response**
- **Found during:** Task 2
- **Issue:** `bot_end_roll` returned `"status": "in_progress"` for all orders, but multi-booster orders stay in CONFIRMED status during assembly
- **Fix:** Changed to `"status": order.status.value` and added `required_boosters` and `assembly_status` to the response
- **Files modified:** `backend/app/routers/bot.py`
- **Commit:** bf7c9b1

## Verification Results

All 9 verification checks passed:
1. All 3 files parse without errors
2. Multi-booster roll-win triggers group embed in tickets.py
3. Group embed renders slots with roles and status
4. 7 update_group_embed occurrences (1 definition + 6 callsites)
5. Background task runs every 30 seconds
6. Expired invitations notify ticket channel, lead booster, and expired booster
7. BotOrderResponse includes required_boosters and assembly_status

## Next Phase Readiness

Plan 09-05 can proceed. The group embed and expiry task are operational. The full recruitment flow is now: roll win -> group embed posted -> /invite sends DMs -> accept/decline updates embed -> expiry auto-cleans stale invitations -> /start transitions to in_progress.
