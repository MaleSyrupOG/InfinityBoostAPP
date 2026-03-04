---
stepsCompleted: ['step-01-init', 'step-02-discovery', 'step-02b-vision', 'step-02c-executive-summary', 'step-03-success', 'step-04-journeys', 'step-05-domain', 'step-06-innovation', 'step-07-project-type', 'step-08-scoping', 'step-09-functional', 'step-10-nonfunctional', 'step-11-polish', 'step-12-complete']
workflowStatus: complete
completedAt: '2026-03-04'
classification:
  projectType: wow_addon
  domain: gaming_tools
  complexity: medium
  projectContext: greenfield
inputDocuments:
  - addon/InfinityBoostTools PRD Epic.pdf
  - addon/OblivionAdTools Analysis InfinityBoost.pdf
  - addon/OblivionAdTools (4).zip
---

# InfinityBoost Tools — Product Requirements Document

## 1. Vision

InfinityBoost Tools (IBTools) is a World of Warcraft addon providing boosters and advertisers of InfinityBoost with an integrated toolkit for managing advertising macros with dynamic variables, group invitations, buyer communication, gold distribution, and transaction logging. The addon must be clean code, maintainable, modular, and branded for InfinityBoost.

### 1.1 Expansion Context

- **Expansion**: World of Warcraft: Midnight (12.x) — 11th expansion, Worldsoul Saga part 2
- **Game version**: 12.0.x (launched March 2, 2026)
- **Interface TOC**: 120001 (update on minor patches)
- **Max level**: 90
- **Main zone**: Quel'Thalas reimagined (Eversong, Zul'Aman, Voidstorm)
- **Faction hub**: Silvermoon City (shared Horde/Alliance)
- **New content**: Player Housing, Labyrinths (replaces Delves), Prey system (Normal/Hard/Nightmare), new raids in phases, 8 new M+ dungeons
- **Advertising channel**: /4 (Services) remains primary for retail boosting

### 1.2 Objectives

1. Enable advertisers to create and send rich advertising macros (with achievement/item/spell links) efficiently and within ToS
2. Automate repetitive boost management tasks (invites, whispers, mail)
3. Maintain an auditable log of all gold transactions
4. Enable macro synchronization between team members
5. Provide a professional UI with InfinityBoost branding

### 1.3 Technical Stack

| Component | Library | Purpose |
|-----------|---------|---------|
| Framework | Ace3 (AceAddon, AceEvent, AceHook, AceConsole, AceTimer, AceDB, AceConfig, AceSerializer) | Modules, events, timers, persistence |
| UI | StdUi | Windows, tables, editboxes, dropdowns, tooltips |
| Minimap | LibDBIcon-1.0 + LibDataBroker-1.1 | Minimap button |
| Serialization | LibSerialize + LibDeflate | Import/export/sync |
| Persistence | SavedVariables (InfinityBoostToolsDB, IBMacrosDB) | Session-persistent data |

### 1.4 File Structure

```
InfinityBoostTools/
├── InfinityBoostTools.toc
├── InfinityBoostTools.lua          -- Core: addon init, slash commands, minimap, DB defaults
├── Bindings.xml                    -- Keybinding definitions
├── embeds.xml                      -- Ace3 embeds
├── libs/
│   ├── LibStub/
│   ├── CallbackHandler-1.0/
│   ├── AceAddon-3.0/
│   ├── AceConfig-3.0/
│   ├── AceConsole-3.0/
│   ├── AceDB-3.0/
│   ├── AceDBOptions-3.0/
│   ├── AceEvent-3.0/
│   ├── AceGUI-3.0/
│   ├── AceHook-3.0/
│   ├── AceSerializer-3.0/
│   ├── AceTimer-3.0/
│   ├── LibDataBroker-1.1/
│   ├── LibDBIcon-1.0/
│   ├── LibDeflate/
│   ├── LibSerialize/
│   ├── StdUi/
│   └── libs.xml
├── media/
│   ├── IBLogo32.tga                -- 32x32 minimap icon
│   └── IBLogoNew.tga               -- UI icon
└── modules/
    ├── IBMacros.lua                -- EPIC-1: Macro system
    ├── IBGroupInviter.lua          -- EPIC-2: Group inviter
    ├── IBBuyerWhisperer.lua        -- EPIC-3: Buyer whisperer
    ├── IBMailSender.lua            -- EPIC-4: Mass gold mail
    ├── IBMailLog.lua               -- EPIC-5: Mail log
    ├── IBTradeLog.lua              -- EPIC-6: Trade log
    └── IBGoldPanel.lua             -- EPIC-7: Gold panel
```

### 1.5 Slash Commands

| Command | Action |
|---------|--------|
| `/ib` | Show help with all commands |
| `/ib macro` or `/ib m` | Open macro panel |
| `/ib invite` | Open group inviter |
| `/ib whisper` | Open buyer whisperer |
| `/ib send` | Open gold mail sender |
| `/ib maillog` | Open mail log |
| `/ib tradelog` | Open trade log |
| `/ib gold` | Open gold panel |
| `/ib realm` | Show current realm |
| `/ib minimap` | Toggle minimap button |
| `/ib version` | Show addon version |

### 1.6 Blizzard ToS Compliance

- All chat sends MUST originate from a user action (click or keypress)
- SecureActionButtonTemplate used for macro keybind — compatible with hardware event requirement
- Timers are ONLY visual (cooldown indicator), never auto-send
- SendChatMessage() via RunScript() is valid when originating from a secure button click
- Respect chat rate limiting post-patch 8.2.5 (minimum ~10s between public channel messages)
- No C_Timer or any mechanism to auto-send without human input

## 2. Database Schema (SavedVariables)

### 2.1 InfinityBoostToolsDB (AceDB)

```lua
local defaults = {
    global = {
        macro = {},                          -- Array of macro entries
        macroSettings = {
            defaultCooldown = 60,            -- Default cooldown in seconds
            defaultChannel = "Trade",        -- Default channel
            rotationEnabled = false,         -- Auto-rotation of macros
            rotationMode = "sequential",     -- "sequential" | "random"
        },
        syncPassword = "IBSYNC",
        syncInterval = 2.0,
        syncTag = "ibsync",                  -- Tag in BNet notes for auto-discovery
        minimap = { hide = false },
        config = {
            reset_on_send = false,
        },
    },
    char = {
        macroWindowPosition = nil,
        editMacroPosition = nil,
        mailLog = {},
        tradeLog = {},
        goldHistory = {},
        stats = {
            macrosSentToday = 0,
            macrosSentTotal = 0,
            lastSentDate = nil,
            goldSentToday = 0,
            goldSentTotal = 0,
        },
    },
}
```

### 2.2 IBMacrosDB (Independent SavedVariable)

```lua
_G.IBMacrosDB = {
    syncPassword = "IBSYNC",
    syncInterval = 2.0,
}
```

### 2.3 Macro Entry Schema

```lua
{
    id = "uuid-string",                      -- Unique ID (improvement over Oblivion's array index)
    text = "Rendered preview text",           -- Visible text in the table
    macrotext = "WTS ..item.. for ..price..g",-- Template with placeholders ..var..
    localvars = "local item = ...",           -- Lua variable code
    macro = "/run ...",                       -- Compiled final macro (auto-generated)
    charactercount = 185,                     -- Char count of final macro (number, not string)
    channel = "Trade",                        -- Target channel
    channels = {"Trade", "Service"},          -- IMPROVEMENT: multi-channel
    icon = "path/to/icon",                   -- Status icon
    countdown = 60,                          -- Current timer
    defaultCD = 60,                          -- Configured cooldown
    isMainMacro = false,                     -- IMPROVEMENT: boolean instead of radioButton 0/1
    enabled = true,                          -- IMPROVEMENT: toggle without deleting
    tags = {"m+", "advertise"},             -- IMPROVEMENT: tags for organization
    createdAt = 1709500000,                  -- IMPROVEMENT: creation timestamp
    lastUsedAt = nil,                        -- IMPROVEMENT: last use timestamp
    useCount = 0,                            -- IMPROVEMENT: usage counter
}
```

## 3. Functional Requirements

### FR-CORE: Core & Scaffolding
- FR-CORE-1: TOC file with Interface 120001, proper SavedVariables, load order
- FR-CORE-2: AceAddon initialization with AceDB defaults, module loading, minimap button
- FR-CORE-3: Slash command `/ib` with all subcommands dispatching to modules
- FR-CORE-4: Bindings.xml for keybind to main macro SecureActionButton
- FR-CORE-5: InfinityBoost branding (color `|cff00d4ff`, logo TGA files)
- FR-CORE-6: GetNextFrameLevel() helper for window z-ordering
- FR-CORE-7: Database schema migration for future upgrades

### FR-MACRO: Macro System
- FR-MACRO-1: Macros stored with UUID-based schema in AceDB global
- FR-MACRO-2: Variable interpolation engine (..variable.. and ..function()..)
- FR-MACRO-3: Predefined variable library (Player Name, Realm, Faction, Achievement, Item, Spell, IB Discord)
- FR-MACRO-4: SecureActionButton keybind for main macro execution
- FR-MACRO-5: Visual cooldown system (AceTimer, 1s tick, configurable per-macro)
- FR-MACRO-6: Macro rotation (sequential/random among enabled macros)
- FR-MACRO-7: Multi-channel simultaneous sending (Trade + Services with 0.5s delay)
- FR-MACRO-8: Real-time preview with debounce (300ms), char counter with color coding
- FR-MACRO-9: Main macro window (910x550, StdUi table with Status/Text/Chars/Channel/Test/Send/Main columns)
- FR-MACRO-10: Macro editor window (450x400, localvars, macrotext, channel, cooldown, variable insert, preview)
- FR-MACRO-11: BNet sync (auto-discovery via tag, LibSerialize+LibDeflate encoding, password-protected)
- FR-MACRO-12: Import/export (individual + profile, EncodeForPrint format)
- FR-MACRO-13: Usage statistics (per-character, daily reset, total counters)

### FR-INVITE: Group Inviter
- FR-INVITE-1: Multi-format name parsing (one per line, comma-separated, name-realm)
- FR-INVITE-2: Sequential invites via C_PartyInfo.InviteUnit with 0.5s delay
- FR-INVITE-3: Real-time status tracking (Waiting/Invited/Joined/Declined/Offline/NotFound)
- FR-INVITE-4: UI with name input, progress table, Start/Pause/Cancel, Reinvite Failed
- FR-INVITE-5: Gold formatting helper (FormatRawCurrency)

### FR-WHISPER: Buyer Whisperer
- FR-WHISPER-1: Name parsing with optional custom messages (name:message format)
- FR-WHISPER-2: Configurable default template with variables ({buyer}, {booster}, {service}, {realm})
- FR-WHISPER-3: Sequential whispers with 1.0s delay, status tracking (Sent/Failed/Offline)
- FR-WHISPER-4: Single auto-retry on "Player not found"
- FR-WHISPER-5: UI with name input, template editor, progress table

### FR-MAIL: Mail Sender
- FR-MAIL-1: Input parsing (name:amount format, supports 50k/50,000/50000g)
- FR-MAIL-2: Gold validation (total required vs available)
- FR-MAIL-3: Sequential mail sending requiring open mailbox (SetSendMailMoney + SendMail)
- FR-MAIL-4: Event-driven status tracking (MAIL_SEND_SUCCESS/MAIL_FAILED)
- FR-MAIL-5: UI with input, total/available display, progress table

### FR-MAILLOG: Mail Log
- FR-MAILLOG-1: Automatic capture of MAIL_SHOW, MAIL_INBOX_UPDATE, MAIL_SEND_SUCCESS events
- FR-MAILLOG-2: Per-character storage with 1000-entry retention (configurable)
- FR-MAILLOG-3: Searchable, sortable table UI (Date, From/To, Subject, Gold, Items)
- FR-MAILLOG-4: Toggle all characters / current character
- FR-MAILLOG-5: Clear with confirmation

### FR-TRADE: Trade Log
- FR-TRADE-1: Automatic capture via TRADE_ACCEPT_UPDATE and UI_INFO_MESSAGE hooks
- FR-TRADE-2: Per-character storage with full trade details (both sides' gold and items)
- FR-TRADE-3: Searchable, sortable table UI (Date, Traded With, Gold In, Gold Out, Items)
- FR-TRADE-4: Summary header (Total Gold In/Out/Net)

### FR-GOLD: Gold Panel
- FR-GOLD-1: Current gold display formatted as XXg XXs XXc
- FR-GOLD-2: Character name and realm display

## 4. Non-Functional Requirements

- **NFR-1**: All Lua code must be clean, readable, and maintainable (no obfuscation)
- **NFR-2**: 100% Blizzard ToS compliance (no automated sending, all chat from user input)
- **NFR-3**: Addon must load without errors on WoW 12.0.x with TOC 120001
- **NFR-4**: UI windows must be draggable with persistent positions per-character
- **NFR-5**: All DB operations must handle nil/missing fields gracefully (migration support)
- **NFR-6**: Cooldowns must enforce minimum 10s for public channels
- **NFR-7**: Macro character count must not exceed 255 (validated and visually indicated)
- **NFR-8**: BNet sync must not exceed rate limits (configurable interval, default 2.0s)
- **NFR-9**: InfinityBoost branding applied consistently (color, logo, addon name)

## 5. WoW API Reference

```lua
-- Chat
SendChatMessage(msg, chatType, language, channel)
GetChannelName(index)  -- 2 = Trade, 4 = Services (may vary)

-- Links
GetAchievementLink(achievementID)
GetItemInfo(itemID)  -- returns: name, link, ...
C_Spell.GetSpellLink(spellID)

-- Player
UnitName("player")
GetRealmName()
UnitFactionGroup("player")
GetGuildInfo("player")
GetMoney()  -- in copper

-- BNet
BNGetNumFriends()
C_BattleNet.GetFriendAccountInfo(index)
BNSendWhisper(bnetAccountID, message)

-- Mail
SendMail(recipient, subject, body)
SetSendMailMoney(copper)

-- Group
C_PartyInfo.InviteUnit(name)

-- Secure Button
CreateFrame("Button", name, parent, "SecureActionButtonTemplate")
button:SetAttribute("type", "macro")
button:SetAttribute("macrotext", script)

-- Timers
self:ScheduleRepeatingTimer(callback, interval)  -- AceTimer
self:CancelTimer(handle)
C_Timer.After(delay, callback)
C_Timer.NewTicker(interval, callback)
```
