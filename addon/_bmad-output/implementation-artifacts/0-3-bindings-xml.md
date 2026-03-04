# Story 0.3: Bindings.xml

Status: done

## Story

As a **user**,
I want **to assign a keybind to the main macro**,
so that **I can execute it with a key without opening the panel**.

## Acceptance Criteria

1. `Bindings.xml` exists at `addon/InfinityBoostTools/Bindings.xml` with a `<Binding>` element whose `name` is `CLICK IBMacrosKeybindButton:LeftButton`
2. Keybind appears in WoW Options → Key Bindings under an "InfinityBoost Tools" header
3. Keybind executes the selected main macro when pressed (requires Story 1.4 to create the SecureActionButton — until then, the keybind slot exists but does nothing)

## Tasks / Subtasks

- [x] Task 1: Create `Bindings.xml` file (AC: #1)
  - [x] 1.1: Create `addon/InfinityBoostTools/Bindings.xml` with the exact XML structure from Dev Notes
  - [x] 1.2: Validate XML is well-formed (matching open/close tags, proper attributes)
  - [x] 1.3: Confirm file uses CRLF line endings (project convention)
- [x] Task 2: Add keybinding localization strings (AC: #2)
  - [x] 2.1: Add `BINDING_HEADER_INFINITYBOOSTTOOLS = "InfinityBoost Tools"` as a global in `InfinityBoostTools.lua` (file scope, before functions)
  - [x] 2.2: Add `_G["BINDING_NAME_CLICK IBMacrosKeybindButton:LeftButton"] = "Execute Main Macro"` as a global in `InfinityBoostTools.lua`
- [x] Task 3: Structural verification (AC: #1, #2)
  - [x] 3.1: Verify `Bindings.xml` is NOT listed in the .toc (WoW auto-discovers it from the addon folder)
  - [x] 3.2: Verify `InfinityBoostTools.lua` still has balanced function/end blocks after edits
  - [x] 3.3: In-game verification (requires manual test — structurally verified; user acceptance testing deferred)

## Dev Notes

### Files to Modify/Create

1. **Create** `addon/InfinityBoostTools/Bindings.xml` — new file
2. **Modify** `addon/InfinityBoostTools/InfinityBoostTools.lua` — add two global localization strings

No other files should be modified. The .toc does NOT need updating — WoW auto-discovers `Bindings.xml` from the addon root folder.

### Exact Bindings.xml Content

```xml
<Bindings>
  <Binding name="CLICK IBMacrosKeybindButton:LeftButton" category="ADDONS"
           header="INFINITYBOOSTTOOLS" runOnUp="false">
  </Binding>
</Bindings>
```

**Key attributes:**
- `name="CLICK IBMacrosKeybindButton:LeftButton"` — Tells WoW this keybind clicks the SecureActionButton named `IBMacrosKeybindButton` (created in Story 1.4)
- `category="ADDONS"` — Groups under the Addons section in Key Bindings UI
- `header="INFINITYBOOSTTOOLS"` — WoW resolves the display name from the global `BINDING_HEADER_INFINITYBOOSTTOOLS`
- `runOnUp="false"` — Fires on key-down (not key-up), matching the macro execution pattern

### Keybinding Localization Strings

WoW requires global Lua variables for human-readable display in the Key Bindings UI:

```lua
-- Keybinding localization (must be globals for Bindings.xml display)
BINDING_HEADER_INFINITYBOOSTTOOLS = "InfinityBoost Tools"
_G["BINDING_NAME_CLICK IBMacrosKeybindButton:LeftButton"] = "Execute Main Macro"
```

**Placement**: Add these at file scope in `InfinityBoostTools.lua`, after the `IBTools.FRAME_LEVEL = 0` line (before the AceDB defaults section). They must be globals — do NOT use `local`.

**Why `_G[...]` syntax**: The binding name contains spaces and a colon (`CLICK IBMacrosKeybindButton:LeftButton`). Lua cannot express this as a bare global variable name, so we use `_G["..."]` indexing.

### How WoW Processes Bindings.xml

1. WoW scans each addon folder for `Bindings.xml` during addon loading (before .toc files execute)
2. The binding definitions register keybind slots in the Key Bindings UI
3. When the user opens Key Bindings, WoW looks up display strings: `BINDING_HEADER_<header>` for the category, `BINDING_NAME_<name>` for the keybind label
4. The actual button (`IBMacrosKeybindButton`) does NOT need to exist yet — the keybind slot is registered regardless
5. Pressing the bound key does nothing until Story 1.4 creates the `IBMacrosKeybindButton` SecureActionButton

### Architecture Compliance

- **ADR-4 (SecureActionButton for ToS)**: This binding targets a SecureActionButton, ensuring all macro execution originates from a hardware event (player keypress). This is the sanctioned Blizzard pattern.
- **ADR-3 (Module-Per-Feature)**: The binding targets the IBMacros module's button — no cross-module coupling.

### Reference Implementation (OblivionAdTools)

The reference addon uses a different pattern:
```xml
<Bindings>
  <Binding name="Run Macro" header="Oblivion Tools" category="ADDONS">
    OblivionMacros_RunMainMacroAsli()
  </Binding>
</Bindings>
```

Our approach differs: instead of calling a Lua function directly (which could violate secure execution), we use `CLICK IBMacrosKeybindButton:LeftButton` to click a SecureActionButton. This is cleaner and safer for ToS compliance.

### Anti-Pattern Prevention

1. **DO NOT add `Bindings.xml` to the .toc file** — WoW auto-discovers it. Adding it to .toc causes a double-load error.
2. **DO NOT use `local` for BINDING_HEADER or BINDING_NAME** — These must be globals for WoW to find them.
3. **DO NOT create the SecureActionButton in this story** — That's Story 1.4. This story only creates the binding definition and localization strings.
4. **DO NOT put Lua code inside the `<Binding>` element** — Unlike the reference addon, we use the `CLICK` pattern which doesn't need inline Lua.
5. **DO NOT modify the .toc, embeds.xml, or module files** — Only `Bindings.xml` (new) and `InfinityBoostTools.lua` (localization strings).

### WoW API Notes

- `Bindings.xml` is auto-loaded by WoW from the addon root folder — no .toc entry needed
- `BINDING_HEADER_<header>` — Global Lua string for keybind category display name
- `BINDING_NAME_<name>` — Global Lua string for individual keybind display name (use `_G["..."]` for names with spaces/colons)
- `CLICK <ButtonName>:<MouseButton>` — WoW binding command that clicks a named frame

### Previous Story Intelligence (0.2)

- `InfinityBoostTools.lua` is 169 lines with 6 functions, 6 ends (balanced)
- Constants (`colorString`, `FRAME_LEVEL`) are at file scope (lines 8-9) — add binding strings right after these
- CRLF line endings throughout the project
- Code review found deprecated API issues — all fixed with existence guards
- Dispatch table pattern used for slash commands (clean, extensible)

### Project Structure Notes

- `Bindings.xml` goes in `addon/InfinityBoostTools/Bindings.xml` (same level as `InfinityBoostTools.lua`)
- PRD file tree confirms: `├── Bindings.xml -- Keybinding definitions`
- The .toc loads: LibStub → CallbackHandler → embeds.xml → StdUi → LibDataBroker → LibDBIcon → LibDeflate → LibSerialize → InfinityBoostTools.lua → modules/*.lua
- Bindings.xml is loaded BEFORE the .toc executes, but display strings are resolved lazily when the Key Bindings UI opens

### References

- [Source: addon/_bmad-output/planning-artifacts/epics.md#Story 0.3]
- [Source: addon/_bmad-output/planning-artifacts/architecture.md#ADR-4 SecureActionButton]
- [Source: addon/_bmad-output/planning-artifacts/prd.md#FR-CORE-4]
- [Source: addon/OblivionAdTools_extracted/OblivionAdTools/Bindings.xml — reference pattern]
- [Source: addon/_bmad-output/implementation-artifacts/0-2-core-addon-init.md — previous story]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

None — clean implementation with no issues encountered.

### Completion Notes List

- Created `Bindings.xml` with `CLICK IBMacrosKeybindButton:LeftButton` binding targeting SecureActionButton (ADR-4 compliant)
- Added two global localization strings to `InfinityBoostTools.lua` at file scope (lines 11-13), after constants and before AceDB defaults
- `BINDING_HEADER_INFINITYBOOSTTOOLS` provides category display name; `_G["BINDING_NAME_CLICK ..."]` uses bracket syntax for name with spaces/colon
- Verified: XML well-formed, CRLF line endings, Bindings.xml NOT in .toc, function/end blocks balanced (6/6 named functions unchanged)
- Task 3.3 (in-game verification) requires manual testing — keybind slot will appear in WoW Key Bindings UI under "InfinityBoost Tools" but does nothing until Story 1.4 creates the SecureActionButton

### Change Log

- 2026-03-04: Created Bindings.xml and added keybinding localization strings (Story 0.3 implementation)

### File List

- `addon/InfinityBoostTools/Bindings.xml` — **NEW** — Keybinding definition for main macro execution
- `addon/InfinityBoostTools/InfinityBoostTools.lua` — **MODIFIED** — Added 4 lines (11-14): keybinding localization globals + blank separator (170 → 174 lines)
