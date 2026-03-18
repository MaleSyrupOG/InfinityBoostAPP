# Story 10.8: Auto-Availability from Discord Presence

Status: done

## Story

As a booster,
I want my availability to automatically update based on my Discord presence (online/offline),
so that the platform knows when I'm available for orders without me manually toggling.

## Context: What Already Exists

**Manual availability toggle is fully implemented:**
- `is_available` boolean on User model (default False)
- `POST /boosters/{discord_id}/toggle-availability` backend endpoint
- `/booster available` slash command with green/gray status embeds
- Order recommendation scoring uses `is_available` (1.0 vs 0.0)
- Admin booster list supports `available_only` filter
- Recruitment cog already detects Discord status for display (online/idle/dnd/offline emojis)

**What's missing:** No `on_presence_update()` listener to auto-sync Discord status → `is_available`.

**Bot intents:** `intents.members = True` already enabled — ready for presence events. `intents.presences` needs to be enabled.

## Acceptance Criteria

1. **Given** a booster goes online in Discord **When** their presence changes to `online` **Then** `is_available` is set to `True` in the backend
2. **Given** a booster goes offline or DND in Discord **When** their presence changes **Then** `is_available` is set to `False` after a configurable grace period (default 5 min)
3. **Given** a booster has manually set availability via `/booster available` **When** Discord presence changes **Then** manual override is respected — auto-sync only applies if booster hasn't toggled within the last hour
4. **Given** the bot starts **When** it connects to Discord **Then** it syncs all boosters' current presence to the backend
5. **Given** rapid presence changes (flapping) **When** multiple transitions occur within the grace period **Then** only the final state is applied (debounce)

## Tasks / Subtasks

- [x] Task 1: Enable presences intent and add presence listener (AC: #1, #2)
  - [x] 1.1 Enabled `intents.presences = True` in main.py
  - [x] 1.2 Created `PresenceCog` in `bot/cogs/presence.py` with `on_presence_update` listener
  - [x] 1.3 Filters: only processes members with BOOSTER_ROLE_ID, only in Config.GUILD_ID
  - [x] 1.4 Mapping: online/idle → available, offline/dnd/invisible → unavailable
  - [x] 1.5 New backend endpoint `PUT /boosters/{discord_id}/availability?available=true` (explicit set, not toggle)

- [x] Task 2: Add grace period / debounce for offline transitions (AC: #2, #5)
  - [x] 2.1 Added `PRESENCE_GRACE_MINUTES` (default 5) and `PRESENCE_MANUAL_OVERRIDE_MINUTES` (default 60) to config
  - [x] 2.2 Offline → schedules delayed toggle via asyncio.create_task with sleep
  - [x] 2.3 Back online before grace expires → cancels pending task
  - [x] 2.4 In-memory `_pending_offline: dict[str, asyncio.Task]` with cleanup in cog_unload

- [x] Task 3: Manual override respect (AC: #3)
  - [x] 3.1 In-memory `_manual_overrides: dict[str, float]` tracks last manual toggle (monotonic time)
  - [x] 3.2 Skips auto-sync if booster toggled within PRESENCE_MANUAL_OVERRIDE_MINUTES
  - [x] 3.3 `/booster available` command calls `presence_cog.record_manual_toggle()`

- [x] Task 4: Initial sync on bot startup (AC: #4)
  - [x] 4.1 on_ready listener in PresenceCog iterates all guild members with booster role
  - [x] 4.2 Calls `PUT /boosters/{id}/availability` for each based on current Discord status
  - [x] 4.3 100ms delay between calls to avoid rate limiting

## Dev Notes

### Presence Intent
Discord requires `intents.presences = True` to receive `on_presence_update` events. This is a **privileged intent** — must be enabled in the Discord Developer Portal (Bot → Privileged Gateway Intents → Presence Intent). Without this, presence events are silently dropped.

### Presence Status Mapping
```python
AVAILABLE_STATUSES = {discord.Status.online, discord.Status.idle}
UNAVAILABLE_STATUSES = {discord.Status.offline, discord.Status.dnd}
```

`idle` is treated as available because boosters may be AFK but still responsive via DM notifications.

### Debounce Pattern
```python
# In-memory pending offline toggles
pending_offline: dict[str, asyncio.Task] = {}

async def _delayed_toggle_off(discord_id: str, delay: int):
    await asyncio.sleep(delay)
    await api.toggle_availability(discord_id)  # Set to False
    del pending_offline[discord_id]

# On presence change:
if new_status in UNAVAILABLE_STATUSES:
    if discord_id not in pending_offline:
        pending_offline[discord_id] = asyncio.create_task(_delayed_toggle_off(discord_id, 300))
elif new_status in AVAILABLE_STATUSES:
    if discord_id in pending_offline:
        pending_offline[discord_id].cancel()
        del pending_offline[discord_id]
    await api.toggle_availability(discord_id)  # Set to True
```

### Key Files
- `bot/main.py` — intents configuration (line 21-24)
- `bot/config.py` — add PRESENCE_GRACE_MINUTES
- `bot/cogs/presence.py` — new cog (to create)
- `bot/cogs/tickets.py` — existing `/booster available` command
- `backend/app/routers/bot.py` — existing toggle_availability endpoint
- `backend/app/models/user.py` — `is_available` field

### Risk Assessment
- **Medium risk**: Presence intent is privileged — must be enabled in Discord Developer Portal
- **Low risk**: Debounce prevents API flooding from rapid presence changes
- **Low risk**: Manual override prevents unwanted auto-toggles for boosters who prefer manual control

## Dev Agent Record

### Agent Model Used

### Debug Log References

### Completion Notes List

### File List
