# Story 1.5: Visual Cooldown System

Status: done

## Story

As an **advertiser**,
I want to see a countdown after sending a macro,
so that I know when I can send again without being rate-limited by Blizzard.

## Acceptance Criteria

1. A repeating timer uses `AceTimer:ScheduleRepeatingTimer` with a 1-second tick to count down after each macro send
2. Each macro's `countdown` field decrements every tick and reflects the current remaining cooldown (0 = ready)
3. An icon/state change distinguishes cooldown-active macros from ready macros (stored in `macro.icon` field)
4. When countdown reaches 0: the timer is cancelled, the `countdown` field resets to 0, the keybind button re-enables (if macro is main), and the state resets to "ready"
5. Cooldown duration is configurable per-macro via `macro.defaultCD` (default 60 seconds, minimum 10 seconds per NFR-6)
6. Cooldown does NOT auto-send when it expires — it only indicates readiness (ToS compliance per ADR-4)
7. `OnKeybindPostClick()` starts the cooldown for the sent macro instead of (or in addition to) just printing

## Tasks / Subtasks

- [x] Task 1: Implement `StartCooldown(id)` method (AC: #1, #2, #5, #6)
  - [x] 1.1: Create `Module:StartCooldown(id)` — finds macro by id, sets `macro.countdown = macro.defaultCD`, starts AceTimer repeating at 1s interval
  - [x] 1.2: Enforce minimum 10s cooldown (`math.max(macro.defaultCD, 10)` per NFR-6 for public channels; Print/Say channels can use the raw value)
  - [x] 1.3: Store the timer handle: `self.cooldownTimers[id] = timerHandle` (module-level table initialized in OnEnable)
  - [x] 1.4: If a cooldown timer already exists for this macro id, cancel it first before starting a new one (prevents double-timers)

- [x] Task 2: Implement `OnCooldownTick(id)` callback (AC: #2, #3, #4)
  - [x] 2.1: Create `Module:OnCooldownTick(id)` — gets macro by id, decrements `macro.countdown` by 1
  - [x] 2.2: If `macro.countdown <= 0`: set `macro.countdown = 0`, cancel timer via `self:CancelTimer(self.cooldownTimers[id])`, set `self.cooldownTimers[id] = nil`
  - [x] 2.3: On cooldown completion: print ready message `print(cs .. " [Macros] Cooldown complete: " .. macro.text)`
  - [x] 2.4: Handle edge case: if macro was deleted during cooldown (GetMacro returns nil), cancel timer silently

- [x] Task 3: Integrate cooldown with `OnKeybindPostClick()` (AC: #7)
  - [x] 3.1: In `OnKeybindPostClick()`, after stats tracking, call `self:StartCooldown(macro.id)`
  - [x] 3.2: Keep the existing print confirmation message (it's useful feedback)

- [x] Task 4: Cooldown state query helpers (AC: #3, #4)
  - [x] 4.1: Create `Module:IsOnCooldown(id)` — returns `true` if `self.cooldownTimers[id]` is not nil
  - [x] 4.2: Create `Module:GetCooldownRemaining(id)` — returns `macro.countdown` or 0 if no macro found
  - [x] 4.3: Create `Module:CancelCooldown(id)` — cancels timer, resets countdown to 0 (for manual override by user)
  - [x] 4.4: Create `Module:CancelAllCooldowns()` — iterates `self.cooldownTimers`, cancels all, resets all countdowns

- [x] Task 5: Initialize and cleanup cooldown state (AC: #1, #4)
  - [x] 5.1: In `Module:OnEnable()`, initialize `self.cooldownTimers = {}` before the existing countdown reset loop
  - [x] 5.2: The existing loop `macros[i].countdown = 0` already resets persisted countdown state — keep it
  - [x] 5.3: In `Module:OnDisable()` (new method), call `self:CancelAllCooldowns()` to clean up AceTimers on module disable

- [x] Task 6: Keybind button interaction during cooldown (AC: #4, #6)
  - [x] 6.1: The keybind button should NOT be disabled during cooldown — WoW's native macro system handles rate limiting, and users may want to re-send early. The cooldown is advisory only.
  - [x] 6.2: If the user sends while a cooldown is active, the existing cooldown resets (StartCooldown handles this via Task 1.4)
  - [x] 6.3: No changes to `SyncKeybindButton()` are needed — cooldown does not affect button enable/disable state

## Dev Notes

### AceTimer Pattern (ADR-1)

IBMacros already has the `AceTimer-3.0` mixin (line 4 of IBMacros.lua). The timer API:

```lua
local handle = self:ScheduleRepeatingTimer(callback, interval)
self:CancelTimer(handle)
```

The callback receives `self` as first argument when using the colon syntax. For per-macro callbacks, use a closure:

```lua
self.cooldownTimers[id] = self:ScheduleRepeatingTimer(function()
    self:OnCooldownTick(id)
end, 1)
```

### Cooldown is Advisory Only (ADR-4, NFR-2)

**Critical**: Cooldowns are purely visual/advisory. They NEVER prevent the user from pressing the keybind. They NEVER auto-send. This is a ToS compliance requirement. The keybind button remains enabled at all times (as long as the macro itself is valid). If the user presses the keybind during cooldown, it sends and restarts the timer.

### Minimum Cooldown Enforcement (NFR-6)

The PRD states minimum ~10s between public channel messages post-patch 8.2.5. Enforce `math.max(defaultCD, 10)` when starting cooldowns for Trade/Service/General channels. Print and Say channels are exempt from the minimum.

### Icon State Convention

The `macro.icon` field is currently unused (empty string in MACRO_DEFAULTS). Story 1.9 (UI) will define the actual icon assets. For now, set `macro.icon` to descriptive string values that the UI can key off:
- `""` — macro is ready to send (matches MACRO_DEFAULTS, avoids unnecessary AceDB persistence)
- `"cooldown"` — macro is on cooldown

Do NOT import actual texture paths or create UI elements — that's Story 1.9.

### Existing Code Integration Points

1. **`OnKeybindPostClick()` (line 589-607)**: Add `self:StartCooldown(macro.id)` after stats tracking
2. **`OnEnable()` (line 622-644)**: Add `self.cooldownTimers = {}` initialization before the countdown reset loop
3. **New section**: Place all cooldown methods between the "Keybind Button" section and "OnEnable Lifecycle" section, titled "Visual Cooldown System"

### Countdown Field Semantics

- `macro.countdown` (number): Runtime state tracking seconds remaining. Reset to 0 on login. Technically stored in AceDB macro entry but always reset in OnEnable before use.
- `macro.defaultCD` (number): Persisted per-macro cooldown duration in seconds. Default 60. Configurable via macro editor (Story 1.10, future).
- `self.cooldownTimers` (table): Runtime-only map of `{[macroId] = timerHandle}`. Initialized in OnEnable.

### Relationship to Other Stories

- **Story 1.4 (done)**: `OnKeybindPostClick()` exists and is the integration point for starting cooldowns. The placeholder print stays; cooldown logic is added.
- **Story 1.6 (future)**: Macro rotation will need to check cooldown state to determine which macro to use next. The `IsOnCooldown(id)` helper supports this.
- **Story 1.7 (future)**: Multi-channel sending may start cooldowns on each send. The per-macro timer design supports this.
- **Story 1.9 (future)**: The main macro window will display the countdown column using `macro.countdown` values and color-code rows based on `IsOnCooldown()`.
- **Story 1.10 (future)**: The macro editor will expose a slider for `defaultCD` (10-300 seconds).

### File to Modify

1. **`modules/IBMacros.lua`** — Add "Visual Cooldown System" section with `StartCooldown`, `OnCooldownTick`, `IsOnCooldown`, `GetCooldownRemaining`, `CancelCooldown`, `CancelAllCooldowns`. Modify `OnKeybindPostClick` and `OnEnable`. Add `OnDisable`.

### Files NOT to Modify

- `InfinityBoostTools.lua` — No core changes needed
- `Bindings.xml` — No binding changes
- `.toc` — No new files or dependencies
- Any files in `libs/` — Never modify vendored libraries
- Any UI/window files — Cooldown is data/timer logic only; UI is Story 1.9

### Anti-Pattern Prevention

1. **DO NOT auto-send on cooldown expiry** — Cooldowns are visual only. No C_Timer.After triggering SendChatMessage. This violates ToS (ADR-4).
2. **DO NOT disable the keybind button during cooldown** — The cooldown is advisory. Users can re-send if they choose. Disabling the button would block legitimate user input.
3. **DO NOT create UI elements** (progress bars, countdown frames, StdUi widgets) — Visual display is Story 1.9. Only maintain the `countdown` data field and `icon` state string.
4. **DO NOT persist cooldown timers across sessions** — The `OnEnable` loop already resets `countdown` to 0. Timer handles are runtime-only.
5. **DO NOT implement macro rotation logic** — That's Story 1.6. Only track cooldown for whichever macro was sent.
6. **DO NOT modify MACRO_DEFAULTS** — `countdown` (0) and `defaultCD` (60) already exist in the schema. No new fields needed.
7. **DO NOT use `C_Timer.After` or `C_Timer.NewTicker`** — Use AceTimer consistently (the module already has the mixin). AceTimer integrates with Ace3 lifecycle management (auto-cancel on disable).

### Previous Story Intelligence (Story 1.4)

**Patterns established:**
- Module methods use `Module:MethodName()` (colon syntax, self-referencing)
- Module-scope constants (like `PREDEFINED_VARIABLES`, `MACRO_DEFAULTS`) are local tables defined before any function
- `self:GetParent().colorString` — not used; use `IBTools.colorString` directly (per existing pattern)
- Print output pattern: `print(cs .. " [Macros] message")`
- File is currently ~645 lines after Story 1.4 + code review fixes
- `self:GetDB().global.macro` for macro array access
- `self:GetMainMacro()` returns the macro entry where `isMainMacro == true`, or nil
- `self:GetMacro(id)` returns a macro by UUID
- `entry.macro` holds the compiled script from `CompileMacro()`
- `entry.charactercount` holds `#entry.macro`
- CRLF line endings throughout the project
- Code review fix: charactercount threshold is 250 (not 255) to account for "/run " prefix

**Code review fixes from 1.4 to carry forward:**
- Double method calls on same path should be deduplicated (e.g., M2: UpdateMacro calling SyncKeybindButton twice)
- Guard against nil state: check macro exists before accessing fields
- CRLF line endings required

### Git Intelligence

Recent addon commit: `c79e46d chore: add WoW addon folder`. Stories 1.1-1.4 changes are uncommitted. All recent commits are backend/platform work (stories 4.5-5.2). No merge conflicts expected since addon code is isolated from backend.

### Project Structure Notes

- All module code in `addon/InfinityBoostTools/modules/`
- Module naming: `IB<ModuleName>.lua`
- New section should be placed between "Keybind Button (Story 1.4)" section and "OnEnable Lifecycle" section
- Section header format: `-- Visual Cooldown System (Story 1.5)` with dashes above and below
- Line endings: CRLF throughout the project

### References

- [Source: addon/_bmad-output/planning-artifacts/epics.md#Story 1.5 — Visual cooldown system]
- [Source: addon/_bmad-output/planning-artifacts/prd.md#FR-MACRO-5 — Visual cooldown system (AceTimer, 1s tick, configurable per-macro)]
- [Source: addon/_bmad-output/planning-artifacts/prd.md#NFR-6 — Cooldowns must enforce minimum 10s for public channels]
- [Source: addon/_bmad-output/planning-artifacts/prd.md#Section 1.6 — Blizzard ToS Compliance (timers are ONLY visual, never auto-send)]
- [Source: addon/_bmad-output/planning-artifacts/architecture.md#ADR-4 — SecureActionButton for ToS Compliance (cooldown timers are purely visual)]
- [Source: addon/_bmad-output/planning-artifacts/architecture.md#ADR-1 — Ace3 Framework (AceTimer for scheduling)]
- [Source: addon/_bmad-output/planning-artifacts/prd.md#Section 2.3 — Macro Entry Schema (countdown, defaultCD fields)]
- [Source: addon/_bmad-output/planning-artifacts/prd.md#Section 5 — WoW API Reference (ScheduleRepeatingTimer, CancelTimer)]
- [Source: addon/_bmad-output/implementation-artifacts/1-4-secureactionbutton-and-keybind.md — Previous story patterns, OnKeybindPostClick integration point]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

N/A — WoW addon (Lua), no automated test framework available. Implementation verified through code review against all ACs and anti-patterns.

### Completion Notes List

- Implemented `StartCooldown(id)` with NFR-6 minimum 10s enforcement for public channels (Trade, Service, General); Print/Say exempt
- Implemented `OnCooldownTick(id)` with 1s decrement, expiry handling (cancel timer, reset icon to "ready", print completion message), and deleted-macro edge case guard
- Integrated cooldown start into `OnKeybindPostClick()` after stats tracking — existing print confirmation preserved
- Implemented 4 query helpers: `IsOnCooldown(id)`, `GetCooldownRemaining(id)`, `CancelCooldown(id)`, `CancelAllCooldowns()`
- Added `self.cooldownTimers = {}` initialization in `OnEnable()` before existing countdown reset loop
- Added `OnDisable()` method calling `CancelAllCooldowns()` for clean lifecycle management
- Keybind button remains enabled during cooldown (advisory only, ToS compliant per ADR-4)
- Re-sending during active cooldown restarts the timer (via existing cancel-before-start in StartCooldown)
- Used AceTimer consistently (no C_Timer.After or C_Timer.NewTicker)
- No MACRO_DEFAULTS modifications needed — `countdown` and `defaultCD` already exist
- No UI elements created — visual display deferred to Story 1.9
- Icon state set to "cooldown" / "" string values for future UI consumption (uses "" to match MACRO_DEFAULTS, avoids unnecessary AceDB persistence)
- File grew from 645 lines to 755 lines

### Code Review Fixes (2026-03-04)

- **H1 fixed**: Added `icon = ""` reset in OnEnable loop alongside countdown reset — prevents stale "cooldown" icon persisting across sessions
- **M1 fixed**: Added `self:CancelCooldown(id)` in DeleteMacro before table.remove — proactively cleans up timer instead of relying on next tick's nil guard
- **M2 fixed**: Changed all icon reset values from `"ready"` to `""` to match MACRO_DEFAULTS — prevents unnecessary AceDB persistence
- **L1 fixed**: Corrected misleading comment about countdown persistence in OnEnable
- **L2 fixed**: Added `math.max(duration, 1)` floor for Print/Say channels — prevents zero/negative cooldown edge case

### File List

- `addon/InfinityBoostTools/modules/IBMacros.lua` — Modified: added Visual Cooldown System section (StartCooldown, OnCooldownTick, IsOnCooldown, GetCooldownRemaining, CancelCooldown, CancelAllCooldowns), modified OnKeybindPostClick to call StartCooldown, added cooldownTimers init in OnEnable, added OnDisable method
