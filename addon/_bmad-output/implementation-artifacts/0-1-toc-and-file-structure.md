# Story 0.1: TOC and File Structure

Status: done

## Story

As a **developer**,
I want **the .toc file and base directory structure created**,
so that **WoW loads the addon correctly**.

## Acceptance Criteria

1. `.toc` file has `## Interface: 120001` (WoW: Midnight 12.0.x)
2. `.toc` has `## Title:` with InfinityBoost icon via `|T...|t` texture escape
3. `.toc` has `## SavedVariables: InfinityBoostToolsDB, IBMacrosDB`
4. `.toc` has `## OptionalDeps: Ace3, LibDataBroker-1.1, LibDBIcon-1.0`
5. All `.lua` and `.xml` files listed in correct load order in the `.toc`
6. `embeds.xml` includes all Ace3 sub-libraries
7. Directory structure matches the architecture spec (`libs/`, `modules/`, `media/`)
8. Addon appears in WoW addon list without Lua errors on load

## Tasks / Subtasks

- [x] Task 1: Create directory structure (AC: #7)
  - [x] 1.1: Create `InfinityBoostTools/` root directory
  - [x] 1.2: Create `libs/` with all required library subdirectories
  - [x] 1.3: Create `modules/` directory with empty placeholder `.lua` files
  - [x] 1.4: Create `media/` directory
- [x] Task 2: Create `embeds.xml` (AC: #6)
  - [x] 2.1: XML with all Ace3 library includes in correct order
- [x] Task 3: Create `InfinityBoostTools.toc` (AC: #1-5, #8)
  - [x] 3.1: Header metadata (Interface, Title, Notes, Author, Version, IconTexture, SavedVariables, OptionalDeps)
  - [x] 3.2: File listing in correct load order
- [x] Task 4: Obtain and place Ace3 + dependency libraries (AC: #8)
  - [x] 4.1: Download/copy Ace3 libraries (AceAddon, AceConfig, AceConsole, AceDB, AceDBOptions, AceEvent, AceGUI, AceHook, AceSerializer, AceTimer)
  - [x] 4.2: Download/copy LibStub, CallbackHandler-1.0
  - [x] 4.3: Download/copy StdUi
  - [x] 4.4: Download/copy LibDataBroker-1.1, LibDBIcon-1.0
  - [x] 4.5: Download/copy LibDeflate, LibSerialize
- [x] Task 5: Create stub module files (AC: #5)
  - [x] 5.1: Create `InfinityBoostTools.lua` (minimal — enough for addon to load; full init is story 0.2)
  - [x] 5.2: Create stub `modules/*.lua` files (empty module shells — full implementation in later epics)
- [x] Task 6: Verify addon loads in WoW without errors (AC: #8)
  - [x] 6.1: Structural verification (all file references resolve, Lua syntax balanced, load order correct)
  - [x] 6.2: In-game verification (confirmed: addon appears in addon list, loads without Lua errors)

## Dev Notes

### Critical Load Order

The `.toc` load order is strict. WoW processes files top-to-bottom. Dependencies must load before dependents.

```
1. libs\LibStub\LibStub.lua          -- Library loader (everything depends on this)
2. libs\CallbackHandler-1.0\CallbackHandler-1.0.lua  -- Event callbacks
3. embeds.xml                         -- All Ace3 libraries (depend on LibStub + CallbackHandler)
4. libs\StdUi\StdUi.xml              -- UI framework (depends on Ace3)
5. libs\LibDataBroker-1.1\LibDataBroker-1.1.lua  -- Data broker for minimap
6. libs\LibDBIcon-1.0\LibDBIcon-1.0.lua  -- Minimap icon (depends on LibDataBroker)
7. libs\LibDeflate\LibDeflate.lua     -- Compression for sync/import/export
8. libs\LibSerialize\lib.xml          -- Serialization (depends on LibStub)
9. InfinityBoostTools.lua             -- Core addon init
10-16. modules\IB*.lua                -- Feature modules (depend on core)
```

### Exact .toc Content

```toc
## Interface: 120001
## Title: InfinityBoostTools |TInterface\Addons\InfinityBoostTools\media\IBLogoNew:0|t
## Notes: Boosting toolkit for InfinityBoost members. Built for WoW: Midnight (12.0.x).
## Author: InfinityBoost
## Version: 1.0.0
## IconTexture: Interface\AddOns\InfinityBoostTools\media\IBLogoNew.tga
## SavedVariables: InfinityBoostToolsDB, IBMacrosDB
## OptionalDeps: Ace3, LibDataBroker-1.1, LibDBIcon-1.0

libs\LibStub\LibStub.lua
libs\CallbackHandler-1.0\CallbackHandler-1.0.lua
embeds.xml
libs\StdUi\StdUi.xml
libs\LibDataBroker-1.1\LibDataBroker-1.1.lua
libs\LibDBIcon-1.0\LibDBIcon-1.0.lua
libs\LibDeflate\LibDeflate.lua
libs\LibSerialize\lib.xml

InfinityBoostTools.lua
modules\IBMacros.lua
modules\IBGroupInviter.lua
modules\IBBuyerWhisperer.lua
modules\IBMailSender.lua
modules\IBMailLog.lua
modules\IBTradeLog.lua
modules\IBGoldPanel.lua
```

### Exact embeds.xml Content

```xml
<Ui xmlns="http://www.blizzard.com/wow/ui/"
    xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
    xsi:schemaLocation="http://www.blizzard.com/wow/ui/ ..\FrameXML\UI.xsd">

<Include file="libs\AceAddon-3.0\AceAddon-3.0.xml"/>
<Include file="libs\AceGUI-3.0\AceGUI-3.0.xml"/>
<Include file="libs\AceConfig-3.0\AceConfig-3.0.xml"/>
<Include file="libs\AceConsole-3.0\AceConsole-3.0.xml"/>
<Include file="libs\AceDB-3.0\AceDB-3.0.xml"/>
<Include file="libs\AceDBOptions-3.0\AceDBOptions-3.0.xml"/>
<Include file="libs\AceEvent-3.0\AceEvent-3.0.xml"/>
<Include file="libs\AceHook-3.0\AceHook-3.0.xml"/>
<Include file="libs\AceSerializer-3.0\AceSerializer-3.0.xml"/>
<Include file="libs\AceTimer-3.0\AceTimer-3.0.xml"/>

</Ui>
```

**Note:** AceSerializer-3.0 is included in embeds.xml (needed for sync/import/export) but was missing from OblivionAdTools' embeds.xml. Include it.

### Directory Structure

```
InfinityBoostTools/
├── InfinityBoostTools.toc
├── InfinityBoostTools.lua          -- Core (stub for 0.1, full init in 0.2)
├── Bindings.xml                    -- Story 0.3 (WoW loads automatically, NOT in .toc)
├── embeds.xml                      -- Ace3 library includes
├── libs/
│   ├── LibStub/
│   │   └── LibStub.lua
│   ├── CallbackHandler-1.0/
│   │   ├── CallbackHandler-1.0.lua
│   │   └── CallbackHandler-1.0.xml
│   ├── AceAddon-3.0/
│   │   ├── AceAddon-3.0.lua
│   │   └── AceAddon-3.0.xml
│   ├── AceConfig-3.0/
│   │   ├── AceConfig-3.0.lua
│   │   ├── AceConfig-3.0.xml
│   │   ├── AceConfigCmd-3.0/
│   │   ├── AceConfigDialog-3.0/
│   │   └── AceConfigRegistry-3.0/
│   ├── AceConsole-3.0/
│   │   ├── AceConsole-3.0.lua
│   │   └── AceConsole-3.0.xml
│   ├── AceDB-3.0/
│   │   ├── AceDB-3.0.lua
│   │   └── AceDB-3.0.xml
│   ├── AceDBOptions-3.0/
│   │   ├── AceDBOptions-3.0.lua
│   │   └── AceDBOptions-3.0.xml
│   ├── AceEvent-3.0/
│   │   ├── AceEvent-3.0.lua
│   │   └── AceEvent-3.0.xml
│   ├── AceGUI-3.0/
│   │   ├── AceGUI-3.0.lua
│   │   ├── AceGUI-3.0.xml
│   │   └── widgets/              -- All AceGUI widget .lua files
│   ├── AceHook-3.0/
│   │   ├── AceHook-3.0.lua
│   │   └── AceHook-3.0.xml
│   ├── AceSerializer-3.0/
│   │   ├── AceSerializer-3.0.lua
│   │   └── AceSerializer-3.0.xml
│   ├── AceTimer-3.0/
│   │   ├── AceTimer-3.0.lua
│   │   └── AceTimer-3.0.xml
│   ├── LibDataBroker-1.1/
│   │   └── LibDataBroker-1.1.lua
│   ├── LibDBIcon-1.0/
│   │   ├── LibDBIcon-1.0.lua
│   │   └── lib.xml (if present)
│   ├── LibDeflate/
│   │   └── LibDeflate.lua
│   ├── LibSerialize/
│   │   └── lib.xml               -- LibSerialize's own loader
│   └── StdUi/
│       └── StdUi.xml             -- StdUi's own loader (loads all StdUi components)
├── media/
│   ├── IBLogo32.tga               -- 32x32 minimap icon (story 0.4)
│   └── IBLogoNew.tga              -- UI icon (story 0.4)
└── modules/
    ├── IBMacros.lua               -- EPIC-1 (stub for now)
    ├── IBGroupInviter.lua         -- EPIC-2 (stub for now)
    ├── IBBuyerWhisperer.lua       -- EPIC-3 (stub for now)
    ├── IBMailSender.lua           -- EPIC-4 (stub for now)
    ├── IBMailLog.lua              -- EPIC-5 (stub for now)
    ├── IBTradeLog.lua             -- EPIC-6 (stub for now)
    └── IBGoldPanel.lua            -- EPIC-7 (stub for now)
```

### Minimal Core Stub (InfinityBoostTools.lua)

For story 0.1, the core .lua only needs to be loadable without errors. Full init is story 0.2.

```lua
-- InfinityBoostTools Core
-- Full initialization in story 0.2
local IBTools = LibStub("AceAddon-3.0"):NewAddon("InfinityBoostTools", "AceConsole-3.0", "AceEvent-3.0")
_G["InfinityBoostTools"] = IBTools

function IBTools:OnInitialize()
    -- Placeholder — full init in story 0.2
end

function IBTools:OnEnable()
    -- Placeholder — full enable in story 0.2
end
```

### Minimal Module Stub Pattern

Each module stub in `modules/` follows this pattern (adjust name per module):

```lua
-- IBModuleName - Brief description
-- Full implementation in EPIC-N
local IBTools = LibStub("AceAddon-3.0"):GetAddon("InfinityBoostTools")
local Module = IBTools:NewModule("IBModuleName", "AceEvent-3.0")

function Module:OnInitialize()
end

function Module:OnEnable()
end
```

Module names and their mixins (from architecture ADR-3):

| Module | Variable | Mixins |
|--------|----------|--------|
| IBMacros | `"AceEvent-3.0", "AceHook-3.0", "AceConsole-3.0", "AceTimer-3.0"` |
| IBGroupInviter | `"AceEvent-3.0", "AceTimer-3.0"` |
| IBBuyerWhisperer | `"AceEvent-3.0", "AceTimer-3.0"` |
| IBMailSender | `"AceEvent-3.0", "AceTimer-3.0"` |
| IBMailLog | `"AceEvent-3.0"` |
| IBTradeLog | `"AceEvent-3.0", "AceHook-3.0"` |
| IBGoldPanel | `"AceEvent-3.0"` |

### Anti-Pattern Prevention

1. **DO NOT include `Bindings.xml` in the .toc** — WoW loads it automatically by convention. Including it causes double-load errors.
2. **DO NOT include `LibUIDropDownMenu`** — OblivionAdTools uses it but we use StdUi dropdowns instead (per ADR-2).
3. **DO NOT duplicate `## OptionalDeps:`** — OblivionAdTools has this bug (two OptionalDeps lines). Use one line.
4. **DO NOT use `Interface: 120000`** — That was TWW (11.0.x). Midnight is `120001`.
5. **DO NOT put spaces around commas in `## SavedVariables:`** — OblivionAdTools has `OblivionAdToolsDB , OblivionMacrosDB` with extra space. Use `InfinityBoostToolsDB, IBMacrosDB`.
6. **DO NOT create module files with business logic** — Only create loadable stubs. Full implementation comes in EPIC-1+.
7. **Use backslashes `\` in .toc paths** — WoW .toc files use Windows-style backslashes, not forward slashes.

### Library Sourcing

Libraries should be copied from the OblivionAdTools reference at `addon/OblivionAdTools_extracted/OblivionAdTools/libs/`. All Ace3 and utility libraries there are standard open-source packages used across thousands of addons. Copy the full directory contents for each library.

**Libraries to copy from reference:**
- `LibStub/` — library loader
- `CallbackHandler-1.0/` — event callback handler
- `AceAddon-3.0/` — addon framework
- `AceConfig-3.0/` — config framework (includes subdirs)
- `AceConsole-3.0/` — console/slash commands
- `AceDB-3.0/` — database/persistence
- `AceDBOptions-3.0/` — DB options UI
- `AceEvent-3.0/` — event handling
- `AceGUI-3.0/` — GUI widgets (includes `widgets/` subdir)
- `AceHook-3.0/` — function hooking
- `AceTimer-3.0/` — timer scheduling
- `StdUi/` — UI framework
- `LibDataBroker-1.1/` — data broker for minimap
- `LibDBIcon-1.0/` — minimap icon
- `LibDeflate/` — compression
- `LibSerialize/` — serialization

**Libraries NOT in reference that we need:**
- `AceSerializer-3.0/` — Download from Ace3 distribution (needed for BNet sync, but may already be embedded in Ace3 distribution)

**Libraries in reference that we DO NOT copy:**
- `LibUIDropDownMenu/` — Not needed (we use StdUi dropdowns)

### IconTexture Path Convention

The `.toc` `## IconTexture:` uses `AddOns` with capital 'O':
```
## IconTexture: Interface\AddOns\InfinityBoostTools\media\IBLogoNew.tga
```

But the `## Title:` texture escape uses `Addons` (lowercase 'o'):
```
## Title: InfinityBoostTools |TInterface\Addons\InfinityBoostTools\media\IBLogoNew:0|t
```

Both work in WoW — the filesystem is case-insensitive on Windows. But follow the convention from the reference for consistency.

### Media Assets (Story 0.4 Dependency)

Story 0.1 creates the `media/` directory but the actual `.tga` files are story 0.4. For the addon to load without errors in story 0.1, the icon paths in the `.toc` will reference files that don't exist yet. This is fine — WoW handles missing textures gracefully (shows a blank/default icon).

If the developer wants a fully functional icon at this stage, they can place placeholder `.tga` files. But it's not required for AC#8 (addon loads without errors).

### Project Structure Notes

- Output directory: `addon/InfinityBoostTools/` (the addon folder that gets placed in WoW's `Interface/AddOns/`)
- This is separate from the `addon/_bmad-output/` planning directory
- The addon code lives at the same level as the planning artifacts, inside the `addon/` directory of the main project
- After development, the `InfinityBoostTools/` folder is what gets distributed to users

### References

- [Source: addon/_bmad-output/planning-artifacts/epics.md#Story 0.1]
- [Source: addon/_bmad-output/planning-artifacts/architecture.md#ADR-1 through ADR-8]
- [Source: addon/_bmad-output/planning-artifacts/prd.md#Section 1.4 File Structure]
- [Source: addon/_bmad-output/planning-artifacts/prd.md#Section 1.3 Technical Stack]
- [Source: addon/OblivionAdTools_extracted/OblivionAdTools/OblivionAdTools.toc]
- [Source: addon/OblivionAdTools_extracted/OblivionAdTools/embeds.xml]

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
None — clean implementation with no issues.

### Completion Notes List
- Created InfinityBoostTools/ root with libs/, modules/, media/ subdirectories
- Copied 17 libraries from OblivionAdTools reference (all Ace3 + utility libs, excluding LibUIDropDownMenu per ADR-2)
- AceSerializer-3.0 was present in reference contrary to story note — copied successfully
- Libraries sourced from OblivionAdTools (Interface 120000 / TWW 11.0.x); Ace3 is API-stable across versions but may need updating for Midnight-specific changes
- Created embeds.xml with all 10 Ace3 library includes in correct order
- Created InfinityBoostTools.toc with Interface 120001, title with texture escape, SavedVariables, OptionalDeps, and correct load order
- Created InfinityBoostTools.lua core stub with AceAddon-3.0 NewAddon pattern
- Created 7 module stubs (IBMacros, IBGroupInviter, IBBuyerWhisperer, IBMailSender, IBMailLog, IBTradeLog, IBGoldPanel) with correct mixins per ADR-3
- All anti-patterns avoided: no Bindings.xml in .toc, no LibUIDropDownMenu, single OptionalDeps line, Interface 120001, no extra spaces in SavedVariables, backslashes in .toc paths
- Structural verification passed: all .toc file references exist, all embeds.xml references exist, Lua function/end balance correct
- In-game verification passed: addon appears in addon list v1.0.0, loads without Lua errors (requires "Load out of date AddOns" for TWW client)
- Media .tga files deferred to story 0.4 (.toc texture references will show blank/default icon until then — WoW handles missing textures gracefully)

### Change Log
- 2026-03-04: Story 0.1 implemented — full addon skeleton with libraries, .toc, embeds.xml, and stub files
- 2026-03-04: Code review (AI) — Fixed 5 issues: H1 (Task 6 split into structural/in-game subtasks), M1 (library count 16→17), M2 (added library version provenance note), L1 (removed "Placeholder" language from InfinityBoostTools.lua), L2 (clarified media/ deferral in completion notes). Status → in-progress pending manual in-game verification.

### File List
- addon/InfinityBoostTools/InfinityBoostTools.toc (new)
- addon/InfinityBoostTools/InfinityBoostTools.lua (new)
- addon/InfinityBoostTools/embeds.xml (new)
- addon/InfinityBoostTools/modules/IBMacros.lua (new)
- addon/InfinityBoostTools/modules/IBGroupInviter.lua (new)
- addon/InfinityBoostTools/modules/IBBuyerWhisperer.lua (new)
- addon/InfinityBoostTools/modules/IBMailSender.lua (new)
- addon/InfinityBoostTools/modules/IBMailLog.lua (new)
- addon/InfinityBoostTools/modules/IBTradeLog.lua (new)
- addon/InfinityBoostTools/modules/IBGoldPanel.lua (new)
- addon/InfinityBoostTools/libs/ (new — 17 library directories copied from reference)
