# Story 1.7: Multi-Channel Simultaneous Sending

Status: done

## Story

As an advertiser,
I want to send a macro to Trade and Services channels at the same time,
so that I maximize reach with a single keypress.

## Acceptance Criteria

1. **AC1: Channel Array Data Model** — Each macro stores a `channels` array (e.g., `{"Trade", "Services"}`) as the authoritative channel list. The legacy `channel` (string) field is maintained for backward compatibility but `channels` is the source of truth.
2. **AC2: CompileMacro Multi-Channel Output** — `CompileMacro()` produces a script that sends to ALL channels in the `channels` array sequentially within a single `/run` execution.
3. **AC3: Rate-Limited Sending** — When sending to multiple channels, each `SendChatMessage` call is staggered by a minimum of 0.5s using `C_Timer.After()` to avoid Blizzard rate-limiting.
4. **AC4: SecureActionButton 255-Char Constraint** — If the compiled multi-channel macro exceeds 255 characters, the keybind button is disabled with a tooltip explaining the character limit. The character count displayed reflects the full multi-channel script.
5. **AC5: Backward Compatibility** — Existing macros with only a `channel` string and empty/default `channels` array are migrated: `channels = { macro.channel }`. Single-channel macros continue to work identically to before.
6. **AC6: Cooldown Per-Send** — A single keybind press that sends to N channels triggers ONE cooldown cycle (the macro's `defaultCD`). The cooldown does NOT multiply by channel count.
7. **AC7: Stats Tracking** — Each multi-channel send counts as ONE send in `useCount`, `macrosSentToday`, and `macrosSentTotal` (it's one user action, not N).
8. **AC8: Rotation Compatibility** — Multi-channel macros work with rotation (sequential/random). `AdvanceRotation()` advances once per keybind press regardless of channel count.

## Tasks / Subtasks

- [x] **Task 1: Activate `channels` array as source of truth** (AC: 1, 5)
  - [x] 1.1 In `MACRO_DEFAULTS`, keep `channels = { "Trade" }` (already present)
  - [x] 1.2 Add migration in `OnEnable()`: for each macro, if `channels` is nil or empty, set `channels = { macro.channel or "Trade" }`
  - [x] 1.3 Ensure `AddMacro()` and `UpdateMacro()` always sync: when `channels` is updated, set `channel = channels[1]` for compat; when `channel` is updated (legacy), set `channels = { channel }`
  - [x] 1.4 `ValidateMacroEntry()`: validate `channels` is a non-empty table of strings

- [x] **Task 2: Extend `CompileMacro()` for multi-channel** (AC: 2, 3)
  - [x] 2.1 Change signature: `CompileMacro(localvars, macrotext, channels)` where `channels` is an array
  - [x] 2.2 If `#channels == 1`: produce identical output to current single-channel behavior (no timer, no overhead)
  - [x] 2.3 If `#channels > 1`: build script that calls `SendChatMessage` for first channel immediately, then wraps subsequent calls in `C_Timer.After(0.5 * i, function() ... end)` for i=1..N-1
  - [x] 2.4 Update all callers of `CompileMacro()` to pass `macro.channels` instead of `macro.channel`

- [x] **Task 3: Update `RecompileMacro()` and `RecompileAllMacros()`** (AC: 2, 4)
  - [x] 3.1 `RecompileMacro(id)`: pass `macro.channels` to `CompileMacro()`
  - [x] 3.2 Character count check: compiled macro length checked against 255; set `syntaxError` if exceeded
  - [x] 3.3 `SyncKeybindButton()` already checks `charactercount > 250` — verified threshold still appropriate for multi-channel scripts

- [x] **Task 4: Cooldown and stats integration** (AC: 6, 7, 8)
  - [x] 4.1 `OnKeybindPostClick()`: no changes needed — already increments stats once and starts one cooldown per press
  - [x] 4.2 Verify: `AdvanceRotation()` is called once per press (already the case)
  - [x] 4.3 Verify: `StartCooldown()` uses `macro.defaultCD` unchanged regardless of channel count

- [x] **Task 5: `GetSendCommand()` refactor** (AC: 2, 3)
  - [x] 5.1 Extract `BuildSendLine(channel)` from `GetSendCommand()` — returns a single `SendChatMessage(...)` statement string for one channel
  - [x] 5.2 New `GetMultiChannelScript(channels)`: for single channel, returns `BuildSendLine(channels[1])`; for multiple, wraps in timer cascade
  - [x] 5.3 `CompileMacro()` calls `GetMultiChannelScript(channels)` instead of `GetSendCommand(channel)`

- [x] **Task 6: Legacy migration** (AC: 5)
  - [x] 6.1 In `OnEnable()`, after existing migration block, iterate all macros: if `macro.channels == nil` or `#macro.channels == 0`, set `macro.channels = { macro.channel or "Trade" }`
  - [x] 6.2 Recompile affected macros after migration

## Dev Notes

### Architecture Constraints

- **ADR-4 (SecureActionButton for ToS compliance):** All chat sends MUST originate from user hardware events through the SecureActionButton. The multi-channel script is executed as the `macrotext` attribute of `IBMacrosKeybindButton`. `C_Timer.After()` callbacks are allowed because the initial hardware event already occurred — WoW permits delayed `SendChatMessage` from timers started by a secure action. This is the same pattern used by other popular addons.
- **255-character limit:** The compiled `/run` script set as `macrotext` attribute cannot exceed 255 characters (WoW engine limit). Multi-channel scripts with N channels consume ~60-80 extra characters per additional channel (the `C_Timer.After(...)` wrapper + duplicated `SendChatMessage` call). For 2 channels, expect ~180-220 chars for the send portion alone. If localvars + macrotext + multi-send exceed 255, the macro MUST be marked invalid.
- **Rate limiting:** Blizzard throttles rapid `SendChatMessage` calls. 0.5s spacing via `C_Timer.After()` is the safe minimum per the PRD (FR-MACRO).

### Critical Implementation Pattern: Timer-Based Multi-Send

The compiled macro for 2 channels (e.g., Trade + Services) should look like:

```lua
/run local name=UnitName("player")
local __msg="Boosting! "..name..""
if type(__msg)~='string' then __msg=tostring(__msg or '') end
SendChatMessage(__msg,"CHANNEL",nil,GetChannelName("Trade"))
C_Timer.After(0.5,function() SendChatMessage(__msg,"CHANNEL",nil,GetChannelName("Services")) end)
```

For 3 channels, add `C_Timer.After(1.0, function() ... end)` for the third.

### Existing Code to Modify

| File | Function | Change |
|------|----------|--------|
| `modules/IBMacros.lua` | `CompileMacro()` | Accept `channels` array, build multi-send script |
| `modules/IBMacros.lua` | `GetSendCommand()` | Refactor into `BuildSendLine()` + `GetMultiChannelScript()` |
| `modules/IBMacros.lua` | `RecompileMacro()` | Pass `macro.channels` instead of `macro.channel` |
| `modules/IBMacros.lua` | `OnEnable()` | Add `channels` migration block |
| `modules/IBMacros.lua` | `AddMacro()` | Sync `channel`/`channels` fields |
| `modules/IBMacros.lua` | `UpdateMacro()` | Sync `channel`/`channels` fields |

### Anti-Patterns to Avoid

- **DO NOT** create multiple SecureActionButtons (one per channel). One button, one script.
- **DO NOT** use `C_Timer.NewTicker()` for the staggered sends. Use individual `C_Timer.After()` calls with increasing delays — ticker would require state management and cancellation logic.
- **DO NOT** multiply cooldown by channel count. One press = one cooldown cycle.
- **DO NOT** multiply stats by channel count. One press = one send action from the user's perspective.
- **DO NOT** break existing single-channel macros. The `#channels == 1` path must produce identical output to the current `GetSendCommand()`.

### Edge Cases

1. **Empty channels array after migration** — Should never happen if migration runs correctly, but `CompileMacro()` should guard: if `#channels == 0`, treat as `{"Trade"}`.
2. **Channel not joined** — `GetChannelName("Trade")` returns `nil` if user hasn't joined Trade channel. Current behavior: `SendChatMessage` silently fails. No change needed — this is WoW's default behavior.
3. **Combat lockdown** — `SyncKeybindButton()` already defers to `PLAYER_REGEN_ENABLED` if in combat. Multi-channel changes don't affect this since we're only changing the `macrotext` attribute content, not the button itself.
4. **Rotation + multi-channel** — Each rotation macro can have different channel sets. `GetCurrentMacro()` returns the macro; its `channels` array is used during compilation. No special handling needed.

### Project Structure Notes

- All changes are in `InfinityBoostTools/modules/IBMacros.lua` — no new files needed
- No UI changes in this story (UI for channel multi-select is Story 1.10)
- Data model changes are backward-compatible via migration in `OnEnable()`
- No changes to `InfinityBoostTools.lua` or `Bindings.xml`

### Previous Story Learnings (from 1.6 Macro Rotation)

- **Code review caught:** Missing validation on mode parameter in `SetRotationMode()` — always validate input parameters
- **Pattern:** Config helper functions follow `Set*()` / `Get*()` / `Reset*()` convention
- **Pattern:** Defensive clamping of indices (rotationIndex clamped to [1, #enabledMacros])
- **Pattern:** `SyncKeybindButton()` must be called after any state change that affects the keybind macro content
- **Pattern:** Runtime-only fields (countdown, icon) are reset in `OnEnable()`, persistent fields survive sessions via AceDB

### References

- [Source: addon/_bmad-output/planning-artifacts/epics.md#Story 1.7]
- [Source: addon/_bmad-output/planning-artifacts/architecture.md#ADR-4]
- [Source: addon/_bmad-output/planning-artifacts/prd.md#FR-MACRO]
- [Source: addon/_bmad-output/implementation-artifacts/1-6-macro-rotation.md#Completion Notes]
- [Source: InfinityBoostTools/modules/IBMacros.lua#CompileMacro, GetSendCommand, RecompileMacro]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

No issues encountered during implementation.

### Completion Notes List

- **Task 1 (Data Model):** `channels` array activated as source of truth. `MACRO_DEFAULTS` already had `channels = { "Trade" }`. Added bidirectional sync in `AddMacro()` and `UpdateMacro()` — updating `channels` sets `channel = channels[1]`, updating `channel` (legacy) sets `channels = { channel }`. `ValidateMacroEntry()` extended with channels array validation (non-empty table of strings).
- **Task 5 (GetSendCommand Refactor):** Extracted `BuildSendLine(channel)` as the single-channel send statement builder. Created `GetMultiChannelScript(channels)` that produces timer-cascaded sends for N>1 channels (0.5s * (i-1) delay per additional channel). Kept `GetSendCommand()` as backward-compatible wrapper.
- **Task 2 (CompileMacro Multi-Channel):** Changed third parameter from `channel` (string) to `channels` (array). Added backward compat: string input wrapped in table. Empty/nil channels defaults to `{"Trade"}`. Single-channel path produces identical output to prior version.
- **Task 3 (RecompileMacro):** Updated to pass `macro.channels` instead of `macro.channel`. Character count check via `SyncKeybindButton()` threshold (>250) remains appropriate — the full multi-channel script length is captured by `#macro.macro`.
- **Task 4 (Verification):** Confirmed `OnKeybindPostClick()` increments stats once and starts one cooldown per press. `AdvanceRotation()` called once per press. `StartCooldown()` uses `macro.defaultCD` unchanged. No code changes needed.
- **Task 6 (Migration):** Added channels migration block in `OnEnable()` after `MigrateLegacyMacros()`. Iterates all macros and backfills `channels = { macro.channel or "Trade" }` for entries with nil or empty channels array. Migration message printed if any macros migrated.

### File List

- `InfinityBoostTools/modules/IBMacros.lua` (modified)
- `InfinityBoostTools/InfinityBoostTools.lua` (modified — prior stories 1.4-1.6, uncommitted)
- `_bmad-output/implementation-artifacts/1-7-multi-channel-simultaneous-sending.md` (modified)
- `_bmad-output/implementation-artifacts/sprint-status.yaml` (modified)

### Senior Developer Review (AI)

**Reviewer:** MaleSyrup on 2026-03-04
**Agent:** Claude Opus 4.6

**Findings (5 total: 1 HIGH, 2 MEDIUM, 2 LOW) — All Fixed:**

1. **[HIGH] NFR-6 Cooldown Bypass (FIXED):** `StartCooldown()` used `macro.channel` (channels[1]) for public-channel minimum check. If channels[1] was "Say"/"Print" but array included public channels, 10s minimum was bypassed. Fixed to iterate ALL channels — if any is public, enforce 10s.
2. **[MEDIUM] UpdateMacro Empty Channels Guard (FIXED):** Passing `channels = {}` to `UpdateMacro()` left macro in inconsistent state (empty channels, stale channel). Fixed to normalize empty channels array by restoring from `macro.channel` or defaulting to "Trade".
3. **[MEDIUM] Git vs Story File List (FIXED):** `InfinityBoostTools.lua` modified in git but not documented. Changes are from prior stories (rotationIndex/lastRotationMacroId defaults, GetAddonMetadata compat). Added to File List with note.
4. **[LOW] No Duplicate Channel Validation (FIXED):** `ValidateMacroEntry()` now rejects duplicate entries in channels array.
5. **[LOW] Nil Channels Allowed (FIXED):** `ValidateMacroEntry()` now requires channels to always be a non-empty table (source of truth per AC1).
