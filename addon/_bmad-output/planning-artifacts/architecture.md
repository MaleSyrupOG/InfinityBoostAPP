---
stepsCompleted: [1, 2, 3, 4, 5, 6, 7, 8]
lastStep: 8
status: complete
completedAt: '2026-03-04'
inputDocuments:
  - addon/_bmad-output/planning-artifacts/prd.md
  - addon/_bmad-output/planning-artifacts/product-brief.md
  - addon/OblivionAdTools Analysis InfinityBoost.pdf
  - addon/OblivionAdTools (4).zip
workflowType: architecture
project_name: InfinityBoost Tools
date: '2026-03-04'
---

# Architecture Decision Document — InfinityBoost Tools

## 1. System Overview

InfinityBoost Tools is a modular WoW addon built on the Ace3 framework with StdUi for the user interface. The addon follows a core + modules architecture where each functional area (macros, invites, whispers, mail, logging, gold) is an independent AceAddon module registered with the core.

```
┌─────────────────────────────────────────────────────┐
│                  WoW Client (12.0.x)                │
│  ┌───────────────────────────────────────────────┐  │
│  │          InfinityBoostTools (Core)             │  │
│  │  - AceAddon init, AceDB, slash commands       │  │
│  │  - Minimap button (LibDBIcon)                 │  │
│  │  - Frame level manager                        │  │
│  │  - DB migration                               │  │
│  ├───────────────────────────────────────────────┤  │
│  │                   Modules                      │  │
│  │  ┌──────────┐ ┌──────────┐ ┌──────────────┐  │  │
│  │  │IBMacros  │ │IBGroup   │ │IBBuyer       │  │  │
│  │  │(EPIC-1)  │ │Inviter   │ │Whisperer     │  │  │
│  │  │          │ │(EPIC-2)  │ │(EPIC-3)      │  │  │
│  │  └──────────┘ └──────────┘ └──────────────┘  │  │
│  │  ┌──────────┐ ┌──────────┐ ┌──────────────┐  │  │
│  │  │IBMail    │ │IBMailLog │ │IBTradeLog    │  │  │
│  │  │Sender    │ │(EPIC-5)  │ │(EPIC-6)      │  │  │
│  │  │(EPIC-4)  │ │          │ │              │  │  │
│  │  └──────────┘ └──────────┘ └──────────────┘  │  │
│  │  ┌──────────┐                                 │  │
│  │  │IBGold    │                                 │  │
│  │  │Panel     │                                 │  │
│  │  │(EPIC-7)  │                                 │  │
│  │  └──────────┘                                 │  │
│  ├───────────────────────────────────────────────┤  │
│  │                  Libraries                     │  │
│  │  Ace3 | StdUi | LibDBIcon | LibDeflate |      │  │
│  │  LibSerialize | LibDataBroker | LibStub        │  │
│  └───────────────────────────────────────────────┘  │
│  ┌───────────────────────────────────────────────┐  │
│  │            SavedVariables                      │  │
│  │  InfinityBoostToolsDB (AceDB)                 │  │
│  │  IBMacrosDB (sync settings)                   │  │
│  └───────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────┘
```

## 2. Core Architecture Decisions

### ADR-1: Ace3 Framework as Foundation

**Decision**: Use Ace3 (AceAddon, AceEvent, AceHook, AceConsole, AceTimer, AceDB, AceConfig, AceSerializer) as the primary framework.

**Rationale**: Ace3 is the de facto standard for WoW addon development. It provides module lifecycle management, event handling, timer scheduling, persistent storage (AceDB with SavedVariables), and console commands. OblivionAdTools uses the same stack, confirming its suitability.

**Consequences**: All modules inherit from AceAddon with mixin capabilities. Data persistence uses AceDB profiles (global + per-character).

### ADR-2: StdUi for User Interface

**Decision**: Use StdUi library for all UI elements (windows, tables, buttons, editboxes, dropdowns, tooltips).

**Rationale**: StdUi provides a higher-level API than WoW's raw frame/widget system. It enables rapid UI development with consistent styling. The reference addon uses it successfully for complex UIs (scrollable tables, multi-line editors).

**Consequences**: All UI code goes through StdUi abstractions. Custom styling applied via StdUi's theming for InfinityBoost branding.

### ADR-3: Module-Per-Feature Architecture

**Decision**: Each functional area is an independent Ace3 module with its own .lua file.

**Rationale**: Clear separation of concerns. Each module can be developed, tested, and maintained independently. Modules communicate through the core addon reference (`IBTools`) and shared AceDB.

**Modules**:
| Module | File | Mixins |
|--------|------|--------|
| Core | InfinityBoostTools.lua | AceConsole-3.0, AceEvent-3.0 |
| IBMacros | modules/IBMacros.lua | AceEvent-3.0, AceHook-3.0, AceConsole-3.0, AceTimer-3.0 |
| IBGroupInviter | modules/IBGroupInviter.lua | AceEvent-3.0, AceTimer-3.0 |
| IBBuyerWhisperer | modules/IBBuyerWhisperer.lua | AceEvent-3.0, AceTimer-3.0 |
| IBMailSender | modules/IBMailSender.lua | AceEvent-3.0, AceTimer-3.0 |
| IBMailLog | modules/IBMailLog.lua | AceEvent-3.0 |
| IBTradeLog | modules/IBTradeLog.lua | AceEvent-3.0, AceHook-3.0 |
| IBGoldPanel | modules/IBGoldPanel.lua | AceEvent-3.0 |

### ADR-4: SecureActionButton for ToS Compliance

**Decision**: Use SecureActionButtonTemplate for the macro keybind system. All chat message sending originates from a hardware event (player keypress/click).

**Rationale**: Blizzard's ToS requires that SendChatMessage in public channels originate from a user hardware event. SecureActionButton provides a sanctioned mechanism: the player binds a key, presses it, the button executes a `/run` script containing the macro. This is the same pattern OblivionAdTools uses.

**Consequences**:
- The compiled macro is stored as the `macrotext` attribute on the SecureActionButton
- Cooldown timers are purely visual — they never trigger auto-sending
- The keybind button is disabled when char count > 255 or no macro is selected

### ADR-5: UUID-Based Macro Identification

**Decision**: Each macro entry has a generated UUID string as its `id` field instead of relying on array indices.

**Rationale**: OblivionAdTools uses array indices which break when macros are reordered or deleted. UUIDs provide stable references for sync, import/export, and main macro selection.

### ADR-6: LibSerialize + LibDeflate for Data Exchange

**Decision**: Use LibSerialize → LibDeflate → EncodeForPrint pipeline for all data serialization (sync, import, export).

**Rationale**: Same pipeline used by OblivionAdTools and many other addons (WeakAuras, etc.). Produces compact, copy-pasteable strings. LibSerialize handles Lua table serialization; LibDeflate compresses; EncodeForPrint makes it clipboard-safe.

### ADR-7: BNet Whisper Protocol for Sync

**Decision**: Sync macros between team members via BattleNet whispers with tag-based auto-discovery.

**Rationale**: BNet whispers work cross-realm and cross-faction. The tag-based discovery (checking BNet friend notes for a configurable tag like "ibsync") avoids manual configuration. Password protection prevents unauthorized syncs.

**Protocol**: `[IBSync] PASSWORD|MacroName|ENCODED_DATA`

### ADR-8: Dual SavedVariables

**Decision**: Use two SavedVariables: `InfinityBoostToolsDB` (main AceDB for all module data) and `IBMacrosDB` (independent, for sync settings).

**Rationale**: Separating sync settings into IBMacrosDB allows the sync password and interval to be shared independently of the main DB profile system. This matches the pattern from OblivionAdTools.

## 3. Data Flow

### Macro Compilation Flow

```
localvars (Lua code) + macrotext (template with ..var..)
    → CompileMacro()
        → Clean line breaks
        → Normalize concatenations
        → Escape for string embedding
        → Interpolate: ..function().. → '" .. function() .. "'
        → Interpolate: ..variable.. → '" .. variable .. "'
        → Build: localvars + '__msg = "..."' + SendChatMessage
    → compiled script string
        → Set on SecureActionButton macrotext attribute
```

### Macro Execution Flow

```
Player presses keybind
    → SecureActionButton fires OnClick
        → WoW executes macrotext (/run script)
            → localvars evaluate (GetAchievementLink, GetItemInfo, etc.)
            → __msg assembled from interpolated template
            → SendChatMessage(__msg, channel)
        → HookScript starts visual cooldown timer
        → Stats updated (macrosSentToday, useCount)
```

### BNet Sync Flow

```
Sender: Click "Sync Main Macro"
    → Find BNet friends with tag "ibsync" in note
    → For each friend (staggered by syncInterval):
        → LibSerialize(macro_entry)
        → LibDeflate:CompressDeflate()
        → LibDeflate:EncodeForPrint()
        → BNSendWhisper(id, "[IBSync] PASSWORD|Name|ENCODED")

Receiver: CHAT_MSG_BN_WHISPER event
    → Parse [IBSync] prefix
    → Validate password
    → LibDeflate:DecodeForPrint()
    → LibDeflate:DecompressDeflate()
    → LibSerialize:Deserialize()
    → Add macro to local DB
    → Print notification in chat
```

## 4. UI Architecture

All windows use StdUi and follow consistent patterns:
- Draggable with persistent position (stored in `IBTools.db.char`)
- Z-ordered via `IBTools:GetNextFrameLevel()`
- InfinityBoost branding color: `|cff00d4ff`
- Close button and ESC to close

### Window Sizes
| Window | Size | Purpose |
|--------|------|---------|
| Macro Main | 910x550 | Macro table with all controls |
| Macro Editor | 450x400 | Add/edit macro with preview |
| Group Inviter | 450x400 | Name input + progress table |
| Buyer Whisperer | 450x400 | Name input + template + progress |
| Mail Sender | 450x350 | Name:amount input + progress |
| Mail Log | 700x450 | Searchable mail history table |
| Trade Log | 700x450 | Searchable trade history table |
| Gold Panel | 250x100 | Current gold display |

## 5. Event Subscriptions

| Module | Events |
|--------|--------|
| IBMacros | CHAT_MSG_BN_WHISPER (sync receive) |
| IBGroupInviter | GROUP_ROSTER_UPDATE, CHAT_MSG_SYSTEM |
| IBBuyerWhisperer | CHAT_MSG_SYSTEM (whisper failures) |
| IBMailSender | MAIL_SEND_SUCCESS, MAIL_FAILED |
| IBMailLog | MAIL_SHOW, MAIL_INBOX_UPDATE, MAIL_SEND_SUCCESS |
| IBTradeLog | TRADE_ACCEPT_UPDATE, UI_INFO_MESSAGE |
| IBGoldPanel | PLAYER_MONEY |

## 6. Security Considerations

- No obfuscation — clean source for auditability
- BNet sync password-protected (configurable, never sent in plain text beyond the whisper)
- No auto-sending: all timers are visual only
- RunScript pcall-wrapped for error isolation
- Macro character limit enforced (255 max)
- Gold validation before mail sending
- No external network calls (WoW addons cannot make HTTP requests)
