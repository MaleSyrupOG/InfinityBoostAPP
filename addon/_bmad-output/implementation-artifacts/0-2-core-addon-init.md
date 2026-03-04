# Story 0.2: Core Addon Init

Status: done

## Story

As a **user**,
I want **the addon to initialize correctly on login**,
so that **I can access all functionality via slash commands and minimap**.

## Acceptance Criteria

1. `AceAddon:NewAddon("InfinityBoostTools", "AceConsole-3.0", "AceEvent-3.0")` creates the addon (already exists from 0.1)
2. `OnInitialize()` registers AceDB with full defaults structure, draws minimap button via LibDBIcon
3. Slash command `/ib` registered and functional — dispatches to module panels by subcommand
4. Minimap button with IBLogoNew icon — left-click opens macro panel (or prints "coming soon" until EPIC-1), right-click shows dropdown with module shortcuts
5. `colorString` defined as `"|cff00d4ffIB|r"` (InfinityBoost brand cyan)
6. `GetNextFrameLevel()` helper returns incrementing frame levels for window z-ordering
7. `MigrateOldDatabaseSchema()` stub for future DB version upgrades (checks `db.global.version`)

## Tasks / Subtasks

- [x] Task 1: Define AceDB defaults structure (AC: #2)
  - [x] 1.1: `defaults.global` — colorString, FRAME_LEVEL, version, config table, macro array placeholder
  - [x] 1.2: `defaults.char` — windowPositions table, stats table (macrosSentToday, totalMacrosSent, lastSendTimestamp)
  - [x] 1.3: `defaults.global.minimapIcon` — LibDBIcon settings (hide = false)
- [x] Task 2: Implement `OnInitialize()` (AC: #2, #3, #4)
  - [x] 2.1: `self.db = LibStub("AceDB-3.0"):New("InfinityBoostToolsDB", defaults, true)`
  - [x] 2.2: Register slash commands via global `SLASH_IB1 = "/ib"` + `SlashCmdList.IB`
  - [x] 2.3: Call `self:DrawMinimapButton()`
  - [x] 2.4: Call `self:MigrateOldDatabaseSchema()`
- [x] Task 3: Implement slash command dispatcher (AC: #3)
  - [x] 3.1: Parse input to lowercase, split into subcommand + args
  - [x] 3.2: Dispatch: `""` or `"help"` → print usage, `"macro"` / `"m"` → IBMacros panel, `"invite"` / `"inv"` → IBGroupInviter, `"whisper"` / `"w"` → IBBuyerWhisperer, `"mail"` → IBMailSender, `"maillog"` → IBMailLog, `"tradelog"` → IBTradeLog, `"gold"` → IBGoldPanel, `"config"` → InterfaceOptionsFrame
  - [x] 3.3: Module panels not yet implemented — print `colorString .. " [ModuleName] coming in a future update."` for unready modules
- [x] Task 4: Implement `DrawMinimapButton()` (AC: #4)
  - [x] 4.1: Create LibDataBroker-1.1 data object with icon path, OnClick handler, OnTooltipShow
  - [x] 4.2: Register with LibDBIcon-1.0 using `self.db.global.minimapIcon` for persistence
  - [x] 4.3: Left-click → dispatch to macro panel (or "coming soon")
  - [x] 4.4: Right-click → StdUi or GameTooltip dropdown with module shortcuts
  - [x] 4.5: OnTooltipShow → show addon name, version, hint text
- [x] Task 5: Implement utility functions (AC: #5, #6, #7)
  - [x] 5.1: `colorString = "|cff00d4ffIB|r"` as addon property (NOT in defaults — it's a constant)
  - [x] 5.2: `FRAME_LEVEL = 0` as addon property + `GetNextFrameLevel()` returns self.FRAME_LEVEL + 1
  - [x] 5.3: `MigrateOldDatabaseSchema()` — check `self.db.global.version`, if nil set to 1, future migrations go here
- [x] Task 6: Implement `OnEnable()` (AC: #2)
  - [x] 6.1: Print login message: `colorString .. " v" .. GetAddOnMetadata("InfinityBoostTools", "Version") .. " loaded. Type /ib for help."`
- [x] Task 7: Verify addon loads and initializes in WoW without errors (AC: #1-7)
  - [x] 7.1: Structural verification (Lua syntax, function/end balance)
  - [x] 7.2: In-game verification (requires manual test)

## Dev Notes

### File to Modify

**Only `InfinityBoostTools.lua`** — replace the current stub content entirely. Do NOT modify any other files.

Current stub (from story 0.1):
```lua
-- InfinityBoostTools Core
-- Full initialization in story 0.2
local IBTools = LibStub("AceAddon-3.0"):NewAddon("InfinityBoostTools", "AceConsole-3.0", "AceEvent-3.0")
_G["InfinityBoostTools"] = IBTools

function IBTools:OnInitialize()
    -- Story 0.2
end

function IBTools:OnEnable()
    -- Story 0.2
end
```

### Implementation Reference from Epics

The epics file provides this key implementation pattern:
```lua
IBTools = LibStub("AceAddon-3.0"):NewAddon("InfinityBoostTools", "AceConsole-3.0", "AceEvent-3.0")
_G["InfinityBoostTools"] = IBTools
IBTools.colorString = "|cff00d4ffIB|r"
IBTools.FRAME_LEVEL = 0

function IBTools:GetNextFrameLevel()
    self.FRAME_LEVEL = self.FRAME_LEVEL + 1
    return self.FRAME_LEVEL
end

SLASH_IB1 = "/ib"
function SlashCmdList.IB(input)
    input = string.lower(input or "")
    -- dispatch to modules...
end

function IBTools:OnInitialize()
    self.db = LibStub("AceDB-3.0"):New("InfinityBoostToolsDB", defaults)
    self:DrawMinimapButton()
end
```

### AceDB Defaults Structure

```lua
local defaults = {
    global = {
        version = 1,
        minimapIcon = {
            hide = false,
        },
        config = {
            -- Reserved for future settings
        },
        macro = {},  -- Macro entries array (EPIC-1 uses this)
    },
    char = {
        windowPositions = {},  -- Per-character window positions
        stats = {
            macrosSentToday = 0,
            totalMacrosSent = 0,
            lastSendTimestamp = 0,
            lastResetDate = "",
        },
        mailLog = {},   -- EPIC-5 uses this
        tradeLog = {},  -- EPIC-6 uses this
    },
}
```

**Critical**: The third argument to `AceDB:New()` should be `true` to use "Default" profile. This means `self.db.profile` maps to the default profile for all characters.

### LibDBIcon + LibDataBroker Pattern

```lua
function IBTools:DrawMinimapButton()
    local ldb = LibStub("LibDataBroker-1.1")
    local dataObj = ldb:NewDataObject("InfinityBoostTools", {
        type = "data source",
        icon = "Interface\\AddOns\\InfinityBoostTools\\media\\IBLogoNew",
        text = "IBTools",
        OnClick = function(_, button)
            if button == "LeftButton" then
                -- Open macro panel (EPIC-1) or print coming soon
            elseif button == "RightButton" then
                -- Show module dropdown
            end
        end,
        OnTooltipShow = function(tooltip)
            tooltip:AddLine("|cff00d4ffInfinityBoost Tools|r")
            tooltip:AddLine("Left-click: Open Macros")
            tooltip:AddLine("Right-click: Module Menu")
            tooltip:AddLine("|cff888888Version " .. (GetAddOnMetadata("InfinityBoostTools", "Version") or "?") .. "|r")
        end,
    })
    local dbicon = LibStub("LibDBIcon-1.0")
    dbicon:Register("InfinityBoostTools", dataObj, self.db.global.minimapIcon)
end
```

**Note on icon path**: Use double backslashes in Lua strings (`\\`) but the `.tga` extension is NOT included in the icon path — WoW resolves the extension automatically.

### Slash Command Dispatcher Pattern

Use global slash command registration (NOT AceConsole's `RegisterChatCommand`) for the primary `/ib` command. This ensures it works even before Ace3 is fully loaded:

```lua
SLASH_IB1 = "/ib"
function SlashCmdList.IB(input)
    input = string.lower(input or "")
    local IBTools = _G["InfinityBoostTools"]
    if input == "" or input == "help" then
        -- Print help
    elseif input == "macro" or input == "m" then
        -- Open IBMacros panel
    -- ... etc
    end
end
```

**Important**: Module panels don't exist yet (EPIC-1+). For now, each subcommand should print a "coming in a future update" message using `colorString`.

### Right-Click Dropdown Menu

For the minimap right-click dropdown, use a simple GameTooltip-based menu or EasyMenu pattern (do NOT use LibUIDropDownMenu — we use StdUi per ADR-2). A basic approach:

```lua
local menuFrame = CreateFrame("Frame", "IBToolsMinimapMenu", UIParent, "UIDropDownMenuTemplate")
local menuList = {
    { text = "|cff00d4ffInfinityBoost Tools|r", isTitle = true, notCheckable = true },
    { text = "Macros", func = function() SlashCmdList.IB("macro") end, notCheckable = true },
    { text = "Group Inviter", func = function() SlashCmdList.IB("invite") end, notCheckable = true },
    -- ...
    { text = "Close", func = function() CloseDropDownMenus() end, notCheckable = true },
}
```

**Alternative**: If `UIDropDownMenuTemplate` causes taint issues, fall back to a simple `GameTooltip`-based click handler that just routes to slash commands. The dropdown UI can be improved in later epics.

### Anti-Pattern Prevention

1. **DO NOT use `self:RegisterChatCommand()` for `/ib`** — Use global `SLASH_IB1` + `SlashCmdList.IB` pattern instead. AceConsole's method requires the addon to be fully initialized first.
2. **DO NOT store `colorString` in AceDB defaults** — It's a constant, not a user preference. Define it as `IBTools.colorString = "|cff00d4ffIB|r"` directly on the addon object.
3. **DO NOT store `FRAME_LEVEL` in AceDB** — It resets to 0 each session. It's a runtime counter, not persistent state.
4. **DO NOT create any module UI** — Modules are stubs. Only the core init is in scope.
5. **DO NOT modify any files other than `InfinityBoostTools.lua`** — The .toc, embeds.xml, and module stubs are complete from story 0.1.
6. **DO NOT add business logic to modules** — If a slash subcommand targets a module, print a "coming soon" message.
7. **DO NOT include `Bindings.xml`** — That's story 0.3.
8. **DO NOT omit the `local` keyword** on `IBTools`** — It must be `local IBTools = ...` to avoid polluting global scope unnecessarily (the `_G` assignment is the intentional global reference).

### WoW API Notes

- `GetAddOnMetadata("InfinityBoostTools", "Version")` — Returns the `## Version:` value from .toc
- `LibStub("AceDB-3.0"):New(savedVarName, defaults, defaultProfile)` — `defaultProfile = true` means use "Default" profile
- `LibStub("LibDataBroker-1.1"):NewDataObject(name, dataObj)` — Creates the data object for minimap
- `LibStub("LibDBIcon-1.0"):Register(name, dataObj, savedVarTable)` — Registers minimap icon with persistence
- `EasyMenu(menuList, menuFrame, "cursor", 0, 0, "MENU")` — WoW's built-in dropdown menu API
- `CloseDropDownMenus()` — Closes any open dropdown menus

### Project Structure Notes

- File being modified: `addon/InfinityBoostTools/InfinityBoostTools.lua`
- This file is loaded 9th in the .toc (after all libraries)
- Module stubs in `modules/` call `GetAddon("InfinityBoostTools")` — the core MUST successfully create the addon before modules load
- The `_G["InfinityBoostTools"]` assignment must remain for module access

### Previous Story Intelligence (0.1)

- Addon skeleton complete: 17 library dirs, .toc, embeds.xml, 7 module stubs
- In-game verified: addon loads in WoW addon list without Lua errors
- Libraries are byte-for-byte copies from OblivionAdTools reference (Interface 120000 / TWW 11.0.x)
- CRLF line endings throughout
- `IBMacrosDB` is declared in .toc `## SavedVariables` but NOT initialized in story 0.2 (it's used by IBMacros sync in EPIC-1)

### References

- [Source: addon/_bmad-output/planning-artifacts/epics.md#Story 0.2]
- [Source: addon/_bmad-output/planning-artifacts/architecture.md#ADR-1 through ADR-8]
- [Source: addon/_bmad-output/planning-artifacts/architecture.md#Section 4 UI Architecture]
- [Source: addon/_bmad-output/planning-artifacts/architecture.md#Section 6 Security Considerations]
- [Source: addon/_bmad-output/implementation-artifacts/0-1-toc-and-file-structure.md]
- [Source: addon/OblivionAdTools_extracted/OblivionAdTools/ — core init patterns]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

None — clean implementation, no errors encountered.

### Completion Notes List

- Replaced stub `InfinityBoostTools.lua` (13 lines) with full core init (169 lines)
- AceDB defaults: `global` (version, minimapIcon, config, macro) + `char` (windowPositions, stats, mailLog, tradeLog)
- Constants defined as addon properties: `colorString`, `FRAME_LEVEL` (not in AceDB per anti-pattern rules)
- `GetNextFrameLevel()` increments and returns `self.FRAME_LEVEL`
- `MigrateOldDatabaseSchema()` placeholder for future version-based migrations
- Slash command `/ib` uses global `SLASH_IB1 + SlashCmdList.IB` pattern (not AceConsole)
- Dispatch table pattern for module subcommands (DRY, extensible)
- Input trimmed (`strtrim`) and split into subcommand + args
- Module panels check for `mod.Toggle` existence; fall back to "coming in a future update" message
- Minimap button via LibDataBroker-1.1 + LibDBIcon-1.0 with icon path, tooltip, left/right click handlers
- Right-click dropdown uses EasyMenu + UIDropDownMenuTemplate with deprecation guard (fallback message if APIs removed)
- `OnInitialize()` calls AceDB:New (with `true` for Default profile), DrawMinimapButton, MigrateOldDatabaseSchema
- `OnEnable()` prints branded login message with version from .toc metadata
- Structural verification: 6 functions, 6 ends, all blocks balanced
- CRLF line endings confirmed
- All 8 anti-patterns from Dev Notes avoided
- In-game verification passed (screenshot confirmed slash commands working)

### Senior Developer Review (AI)

**Reviewer:** Claude Opus 4.6 (code-review workflow)
**Date:** 2026-03-04
**Outcome:** Approve (all issues fixed)

**Findings (6 total — 1 High, 3 Medium, 2 Low):**

All issues were fixed in this review session:

- [x] [HIGH] Slash command didn't split input into subcommand + args — `/ib macro help` failed. Fixed: added `strtrim` + `match("^(%S+)%s*(.*)")` splitting.
- [x] [MEDIUM] `config` subcommand called deprecated `InterfaceOptionsFrame_OpenToCategory` with no registered panel. Fixed: prints "coming soon" like other modules.
- [x] [MEDIUM] `UIDropDownMenuTemplate` + `EasyMenu` deprecated since WoW 10.2.5. Fixed: lazy-init with existence guard + fallback message.
- [x] [MEDIUM] No input trimming on slash command. Fixed: added `strtrim()` call.
- [x] [LOW] Repetitive 7x dispatch pattern. Fixed: refactored to `moduleDispatch` lookup table.
- [x] [LOW] Dead nil-check in `MigrateOldDatabaseSchema`. Fixed: removed dead code, kept migration structure comment.

### Change Log

- 2026-03-04: Full implementation of story 0.2 — core addon init with AceDB, slash commands, minimap button, utilities
- 2026-03-04: Code review fixes — 6 issues resolved (input splitting, deprecated API guards, dispatch table refactor)

### File List

- `addon/InfinityBoostTools/InfinityBoostTools.lua` (modified — replaced stub with full implementation, then review fixes applied)
