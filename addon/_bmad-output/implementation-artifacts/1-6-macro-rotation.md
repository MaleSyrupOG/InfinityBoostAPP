# Story 1.6: Macro Rotation

Status: done

## Story

As an **advertiser**,
I want to define multiple ad variants and have them rotate automatically,
so that my messages aren't identical each time and I avoid spam reports.

## Acceptance Criteria

1. A "Rotation Mode" toggle exists in macro settings with three states: `"off"` / `"sequential"` / `"random"`
2. When rotation is active (`rotationEnabled == true`), the keybind button rotates among enabled macros instead of always sending the main macro
3. Sequential mode: advances to the next enabled macro in array order after each send, wrapping to the first when the end is reached
4. Random mode: picks a random enabled macro different from the one just sent (if only one enabled macro exists, sends it)
5. Rotation state (current index) persists between sessions via AceDB (`macroSettings.rotationIndex`)
6. When rotation is disabled, behavior reverts to existing main-macro-only mode (no regression)

## Tasks / Subtasks

- [x] Task 1: Add rotation state fields to AceDB defaults (AC: #1, #5)
  - [x] 1.1: In `InfinityBoostTools.lua`, add `rotationIndex = 1` to `macroSettings` in the `defaults` table (line 35-37 area)
  - [x] 1.2: In `InfinityBoostTools.lua`, add `lastRotationMacroId = ""` to `macroSettings` (for random mode "different from previous")
  - [x] 1.3: `rotationEnabled` and `rotationMode` already exist in `macroSettings` defaults — do NOT re-add them

- [x] Task 2: Implement `GetEnabledMacros()` helper (AC: #2, #3, #4)
  - [x] 2.1: Create `Module:GetEnabledMacros()` — returns a new array containing only macros where `macro.enabled == true`, preserving DB array order
  - [x] 2.2: If no macros are enabled, return an empty table `{}`
  - [x] 2.3: This is a filtered view only — never mutate the source array

- [x] Task 3: Implement `GetCurrentMacro()` — rotation-aware macro selector (AC: #2, #6)
  - [x] 3.1: Create `Module:GetCurrentMacro()` — returns the macro that the keybind button should execute
  - [x] 3.2: If rotation is disabled (`settings.rotationEnabled == false`): delegate to `self:GetMainMacro()` (existing behavior)
  - [x] 3.3: If rotation is enabled: call `self:GetEnabledMacros()`, clamp `settings.rotationIndex` to valid range `[1, #enabledMacros]`, return `enabledMacros[settings.rotationIndex]`
  - [x] 3.4: If rotation is enabled but no macros are enabled: fall back to `self:GetMainMacro()`
  - [x] 3.5: Access settings via `self:GetDB().global.macroSettings`

- [x] Task 4: Implement `AdvanceRotation()` (AC: #3, #4, #5)
  - [x] 4.1: Create `Module:AdvanceRotation()` — advances the rotation index based on current mode
  - [x] 4.2: Get `settings` from `self:GetDB().global.macroSettings` and `enabledMacros` from `self:GetEnabledMacros()`
  - [x] 4.3: If `#enabledMacros <= 1`: no advance needed (only one or zero macros), return early
  - [x] 4.4: Sequential mode (`settings.rotationMode == "sequential"`): increment `settings.rotationIndex` by 1; if exceeds `#enabledMacros`, wrap to 1
  - [x] 4.5: Random mode (`settings.rotationMode == "random"`): pick a random index `[1, #enabledMacros]` that differs from the current index; loop until different (guaranteed to terminate since `#enabledMacros >= 2`)
  - [x] 4.6: Update `settings.lastRotationMacroId` to the ID of the macro at the new index
  - [x] 4.7: AceDB auto-persists changes to `settings.rotationIndex` — no explicit save needed

- [x] Task 5: Modify `SyncKeybindButton()` to use rotation (AC: #2, #6)
  - [x] 5.1: Replace `local macro = self:GetMainMacro()` with `local macro = self:GetCurrentMacro()`
  - [x] 5.2: All existing validation logic (nil, syntaxError, charactercount > 250) remains unchanged
  - [x] 5.3: This is the ONLY change to SyncKeybindButton — the rest of the method stays as-is

- [x] Task 6: Modify `OnKeybindPostClick()` to advance rotation after send (AC: #3, #4)
  - [x] 6.1: Replace `local macro = self:GetMainMacro()` with `local macro = self:GetCurrentMacro()`
  - [x] 6.2: After existing stats tracking and `self:StartCooldown(macro.id)`, add rotation advance block:
    ```lua
    -- Advance macro rotation for next send (Story 1.6)
    local settings = self:GetDB().global.macroSettings
    if settings.rotationEnabled then
        self:AdvanceRotation()
        self:SyncKeybindButton()
    end
    ```
  - [x] 6.3: The `SyncKeybindButton()` call loads the NEXT macro onto the button for the next keypress

- [x] Task 7: Rotation config helpers for future UI (AC: #1)
  - [x] 7.1: Create `Module:SetRotationEnabled(enabled)` — sets `settings.rotationEnabled = enabled`, calls `self:SyncKeybindButton()` to load correct macro
  - [x] 7.2: Create `Module:SetRotationMode(mode)` — validates mode is `"sequential"` or `"random"`, sets `settings.rotationMode = mode`, resets `settings.rotationIndex = 1`
  - [x] 7.3: Create `Module:GetRotationSettings()` — returns `settings.rotationEnabled`, `settings.rotationMode`, `settings.rotationIndex` for UI consumption
  - [x] 7.4: Create `Module:ResetRotation()` — sets `settings.rotationIndex = 1`, `settings.lastRotationMacroId = ""`, calls `self:SyncKeybindButton()`

- [x] Task 8: OnEnable integration (AC: #5, #6)
  - [x] 8.1: No explicit rotation initialization needed in `OnEnable()` — AceDB handles defaults, and `SyncKeybindButton()` (already called in OnEnable) will use `GetCurrentMacro()` automatically after Task 5

## Dev Notes

### Rotation Design (ADR-4 Compliant)

Rotation is purely a data-layer operation that changes which macro's compiled script is set on the SecureActionButton. There is no auto-sending — the player must press the keybind each time. This complies with Blizzard ToS (ADR-4).

**Execution flow with rotation:**
```
OnEnable → SyncKeybindButton → GetCurrentMacro → sets macrotext to rotation[index]
Player clicks → WoW executes macrotext (sends macro X)
PostClick → OnKeybindPostClick:
  1. Stats + cooldown for macro X (using GetCurrentMacro which still returns X)
  2. AdvanceRotation() — index moves to next
  3. SyncKeybindButton() — loads macro Y onto button
Player clicks again → WoW executes macro Y
```

### AceDB Settings Location

Rotation settings live in `self:GetDB().global.macroSettings`:
```lua
macroSettings = {
    defaultCooldown = 60,
    defaultChannel = "Trade",
    rotationEnabled = false,       -- already exists (line 35)
    rotationMode = "sequential",   -- already exists (line 36)
    rotationIndex = 1,             -- NEW: add this
    lastRotationMacroId = "",      -- NEW: add this
},
```

Do NOT add these to `MACRO_DEFAULTS` — rotation state is a global setting, not per-macro.

### Enabled Macro Filtering

The `macro.enabled` field (default `true` in MACRO_DEFAULTS, line 23) controls whether a macro participates in rotation. `GetEnabledMacros()` filters the `db.global.macro` array to only return `enabled == true` entries, preserving array order.

### Edge Cases

1. **Rotation enabled, 0 enabled macros**: `GetCurrentMacro()` falls back to `GetMainMacro()`. Rotation has no candidates — degrade gracefully.
2. **Rotation enabled, 1 enabled macro**: Sends the same macro each time. Sequential increments and wraps to 1. Random has no alternative, picks the same.
3. **Macro deleted/disabled during rotation**: `rotationIndex` may exceed `#enabledMacros` — `GetCurrentMacro()` clamps to valid range with `math.min(index, #enabledMacros)` and `math.max(index, 1)`.
4. **Random with 2 macros**: Always alternates (guaranteed different from previous).
5. **Combat lockdown**: `SyncKeybindButton()` already defers to `PLAYER_REGEN_ENABLED` — rotation advance is safe. The index advances immediately; the button update defers.

### Relationship to Cooldown System (Story 1.5)

The rotation system does NOT skip macros based on cooldown state. Cooldowns are advisory (ADR-4) — the user may intentionally re-send. Rotation considers all enabled macros regardless of cooldown. If cooldown-aware rotation is desired in the future, `IsOnCooldown(id)` is already available from Story 1.5.

### File to Modify

1. **`InfinityBoostTools/InfinityBoostTools.lua`** — Add `rotationIndex` and `lastRotationMacroId` to `macroSettings` defaults (2 lines)
2. **`modules/IBMacros.lua`** — Add "Macro Rotation (Story 1.6)" section with `GetEnabledMacros`, `GetCurrentMacro`, `AdvanceRotation`, `SetRotationEnabled`, `SetRotationMode`, `GetRotationSettings`, `ResetRotation`. Modify `SyncKeybindButton` and `OnKeybindPostClick` (2 line changes each).

### Files NOT to Modify

- `Bindings.xml` — No binding changes
- `.toc` — No new files or dependencies
- Any files in `libs/` — Never modify vendored libraries
- Any UI/window files — UI is Story 1.9/1.10

### Section Placement

Place the "Macro Rotation (Story 1.6)" section between the "Visual Cooldown System (Story 1.5)" section and the "OnEnable Lifecycle" section. Follow the same section header convention:
```lua
------------------------------------------------------------------------
-- Macro Rotation (Story 1.6)
------------------------------------------------------------------------
```

### Anti-Pattern Prevention

1. **DO NOT auto-send on rotation advance** — Rotation only changes which macro is loaded on the button. The player must press the keybind. No C_Timer, no ScheduleTimer triggering sends. This violates ToS (ADR-4).
2. **DO NOT modify MACRO_DEFAULTS** — Rotation state is global (`macroSettings`), not per-macro. No new fields on individual macro entries.
3. **DO NOT implement rotation UI** — Settings toggle and visual indicator are Story 1.9/1.10. Only provide the data layer and config helpers.
4. **DO NOT skip macros based on cooldown** — Cooldowns are advisory. Rotation considers all enabled macros. Cooldown-aware rotation is a future enhancement.
5. **DO NOT use `C_Timer` or `C_Timer.After`** — No timers needed for rotation. It's a synchronous index advance in PostClick.
6. **DO NOT modify `GetMainMacro()`** — It must continue to work unchanged for non-rotation mode. Add new `GetCurrentMacro()` as the rotation-aware wrapper.
7. **DO NOT create a separate rotation state table** — Use `macroSettings` in AceDB. It auto-persists.

### Previous Story Intelligence (Story 1.5)

**Patterns established:**
- Module methods use `Module:MethodName()` (colon syntax, self-referencing)
- `IBTools.colorString` for print messages (not `self:GetParent().colorString`)
- Print output pattern: `print(cs .. " [Macros] message")`
- File is currently ~755 lines after Story 1.5 + code review fixes
- `self:GetDB().global.macro` for macro array access
- `self:GetDB().global.macroSettings` for global settings access
- `self:GetMainMacro()` returns the macro entry where `isMainMacro == true`, or nil
- `self:GetMacro(id)` returns a macro by UUID
- `self:IsOnCooldown(id)` returns boolean for cooldown state
- Section headers: `-- Section Name (Story X.Y)` with dashes above and below
- CRLF line endings throughout the project

**Code review fixes from 1.5 to carry forward:**
- Icon values use `""` (empty string) not `"ready"` to match MACRO_DEFAULTS default
- Guard against nil state: check macro exists before accessing fields
- `DeleteMacro` proactively cancels cooldown before removing
- CRLF line endings required

### Git Intelligence

Recent addon commit: `c79e46d chore: add WoW addon folder`. Stories 1.1-1.5 changes are uncommitted. All recent commits are backend/platform work (stories 4.5-5.2). No merge conflicts expected since addon code is isolated from backend.

### Project Structure Notes

- All module code in `addon/InfinityBoostTools/modules/`
- Module naming: `IB<ModuleName>.lua`
- Core addon settings in `addon/InfinityBoostTools/InfinityBoostTools.lua`
- AceDB defaults in `InfinityBoostTools.lua` lines 22-59
- `macroSettings` is at lines 32-37 of InfinityBoostTools.lua
- Line endings: CRLF throughout the project

### References

- [Source: addon/_bmad-output/planning-artifacts/epics.md#Story 1.6 — Macro rotation]
- [Source: addon/_bmad-output/planning-artifacts/prd.md#FR-MACRO-6 — Macro rotation (sequential/random among enabled macros)]
- [Source: addon/_bmad-output/planning-artifacts/prd.md#Section 1.6 — Blizzard ToS Compliance (all sends from hardware event)]
- [Source: addon/_bmad-output/planning-artifacts/prd.md#Section 2.3 — Macro Entry Schema (enabled field)]
- [Source: addon/_bmad-output/planning-artifacts/prd.md#Section 2.3 — macroSettings schema (rotationEnabled, rotationMode)]
- [Source: addon/_bmad-output/planning-artifacts/architecture.md#ADR-4 — SecureActionButton for ToS Compliance]
- [Source: addon/_bmad-output/implementation-artifacts/1-5-visual-cooldown-system.md — Previous story patterns, IsOnCooldown helper]
- [Source: addon/InfinityBoostTools/InfinityBoostTools.lua:32-37 — macroSettings AceDB defaults]
- [Source: addon/InfinityBoostTools/modules/IBMacros.lua:547-585 — SyncKeybindButton implementation]
- [Source: addon/InfinityBoostTools/modules/IBMacros.lua:589-610 — OnKeybindPostClick implementation]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

None — clean implementation, no issues encountered.

### Completion Notes List

- Task 1: Added `rotationIndex = 1` and `lastRotationMacroId = ""` to `macroSettings` AceDB defaults in InfinityBoostTools.lua. Confirmed `rotationEnabled` and `rotationMode` already existed — not duplicated.
- Task 2: Implemented `GetEnabledMacros()` at IBMacros.lua:732. Filters `db.global.macro` array for `enabled == true` entries, returns new array preserving order. Returns empty table `{}` when no macros enabled.
- Task 3: Implemented `GetCurrentMacro()` at IBMacros.lua:746. Delegates to `GetMainMacro()` when rotation disabled or zero enabled macros. Clamps index to valid `[1, #enabledMacros]` range when rotation active.
- Task 4: Implemented `AdvanceRotation()` at IBMacros.lua:769. Sequential mode increments and wraps. Random mode uses repeat-until loop for guaranteed different index. Updates `lastRotationMacroId`. Early return when <=1 enabled macros.
- Task 5: Changed `SyncKeybindButton()` line 558 from `GetMainMacro()` to `GetCurrentMacro()`. All validation logic (nil, syntaxError, charactercount) unchanged.
- Task 6: Changed `OnKeybindPostClick()` line 593 from `GetMainMacro()` to `GetCurrentMacro()`. Added rotation advance block after `StartCooldown()` that calls `AdvanceRotation()` + `SyncKeybindButton()` when rotation enabled.
- Task 7: Implemented 4 config helpers: `SetRotationEnabled`, `SetRotationMode` (with validation), `GetRotationSettings`, `ResetRotation`. All call `SyncKeybindButton()` to keep button state consistent.
- Task 8: Verified no OnEnable changes needed — AceDB handles defaults, existing `SyncKeybindButton()` call now uses `GetCurrentMacro()` automatically.

### File List

- `addon/InfinityBoostTools/InfinityBoostTools.lua` — Added 2 lines to macroSettings defaults (rotationIndex, lastRotationMacroId)
- `addon/InfinityBoostTools/modules/IBMacros.lua` — Added ~100 lines for Macro Rotation section (7 new methods), modified 4 existing methods (SyncKeybindButton, OnKeybindPostClick, RecompileMacro, UpdateMacro, DeleteMacro)
- `addon/_bmad-output/implementation-artifacts/sprint-status.yaml` — Status tracking (ready-for-dev → in-progress → review → done)

### Change Log

- 2026-03-04: Story 1.6 implemented — Macro rotation system with sequential/random modes, rotation-aware keybind button, config helpers for future UI
- 2026-03-04: Code review fixes — M1: RecompileMacro/UpdateMacro/DeleteMacro now sync keybind when rotation enabled. M2: File List updated with sprint-status.yaml. M3: GetCurrentMacro docstring documents side-effect. L2: SetRotationMode returns false with error message for invalid modes. L3: AdvanceRotation clamps index before advancing.

## Senior Developer Review (AI)

**Reviewer:** Claude Opus 4.6
**Date:** 2026-03-04
**Outcome:** Approve (after fixes applied)

### Findings Summary

- 0 Critical, 3 Medium (all fixed), 3 Low (2 fixed, 1 accepted)

### Action Items

- [x] [AI-Review][Medium] RecompileMacro/UpdateMacro/DeleteMacro only sync keybind for isMainMacro, not for rotation targets — fixed by adding `settings.rotationEnabled` check
- [x] [AI-Review][Medium] Story File List missing sprint-status.yaml — added to File List
- [x] [AI-Review][Medium] GetCurrentMacro writes to persistent state as side-effect of reading — documented with NOTE in docstring
- [ ] [AI-Review][Low] Triple GetEnabledMacros() call per PostClick — accepted as-is, <20 element array iteration is negligible
- [x] [AI-Review][Low] SetRotationMode silently ignores invalid modes — now returns false with error print
- [x] [AI-Review][Low] AdvanceRotation doesn't independently clamp rotationIndex — added clamping before advance logic
