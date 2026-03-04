---
stepsCompleted: ['step-01-validate-prerequisites', 'step-02-design-epics', 'step-03-create-stories', 'step-04-final-validation']
workflowStatus: complete
completedAt: '2026-03-04'
inputDocuments:
  - addon/_bmad-output/planning-artifacts/prd.md
  - addon/_bmad-output/planning-artifacts/architecture.md
---

# InfinityBoost Tools — Epic & Story Breakdown

## Epic Overview

| Epic | Name | Stories | Priority |
|------|------|---------|----------|
| EPIC-0 | Core & Scaffolding | 0.1–0.4 | Phase 1 |
| EPIC-1 | Macro System (IBMacros) | 1.1–1.13 | Phase 1–2 |
| EPIC-2 | Group Inviter (IBGroupInviter) | 2.1–2.4 | Phase 3 |
| EPIC-3 | Buyer Whisperer (IBBuyerWhisperer) | 3.1–3.3 | Phase 3 |
| EPIC-4 | Mail Sender (IBMailSender) | 4.1–4.3 | Phase 4 |
| EPIC-5 | Mail Log (IBMailLog) | 5.1–5.2 | Phase 4 |
| EPIC-6 | Trade Log (IBTradeLog) | 6.1–6.2 | Phase 4 |
| EPIC-7 | Gold Panel (IBGoldPanel) | 7.1 | Phase 4 |
| EPIC-8 | Quality of Life (Future) | 8.1–8.3 | Phase 5 |

---

## EPIC-0: Core & Scaffolding

Foundation of the addon: initialization, persistence, slash commands, minimap button, branding.

### Story 0.1 — TOC and file structure

**As a** developer **I want** the .toc file and base directory structure created **so that** WoW loads the addon correctly.

**Acceptance Criteria:**
- [ ] .toc with Interface: 120001 (Midnight launch), title with InfinityBoost icon
- [ ] SavedVariables: InfinityBoostToolsDB, IBMacrosDB
- [ ] OptionalDeps: Ace3, LibDataBroker-1.1, LibDBIcon-1.0
- [ ] All .lua and .xml files listed in correct load order
- [ ] Addon appears in WoW addon list without errors

**File:** `InfinityBoostTools.toc`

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

### Story 0.2 — Core addon init (InfinityBoostTools.lua)

**As a** user **I want** the addon to initialize correctly on login **so that** I can access all functionality via slash commands and minimap.

**Acceptance Criteria:**
- [ ] `AceAddon:NewAddon("InfinityBoostTools", "AceConsole-3.0", "AceEvent-3.0")` works
- [ ] `OnInitialize()` registers AceDB with defaults, loads all modules, draws minimap button
- [ ] Slash command `/ib` registered and functional with all subcommands
- [ ] Minimap button with IBLogoNew icon, left-click opens macro panel, right-click dropdown with modules
- [ ] `colorString` defined with InfinityBoost brand color (`|cff00d4ff`)
- [ ] `GetNextFrameLevel()` helper for window z-ordering
- [ ] `MigrateOldDatabaseSchema()` for future DB upgrades

**Key Implementation:**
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

### Story 0.3 — Bindings.xml

**As a** user **I want** to assign a keybind to the main macro **so that** I can execute it with a key without opening the panel.

**Acceptance Criteria:**
- [ ] Bindings.xml defines `BINDING_NAME_CLICK IBMacrosKeybindButton:LeftButton`
- [ ] Keybind appears in WoW Options → Key Bindings → InfinityBoostTools
- [ ] Keybind executes the selected main macro

**File:** `Bindings.xml`
```xml
<Bindings>
  <Binding name="CLICK IBMacrosKeybindButton:LeftButton" category="ADDONS"
           header="INFINITYBOOSTTOOLS" runOnUp="false">
  </Binding>
</Bindings>
```

### Story 0.4 — Media assets

**As a** user **I want** to see InfinityBoost branding in the addon **so that** I can clearly identify it as an official IB tool.

**Acceptance Criteria:**
- [ ] IBLogo32.tga — 32x32 pixels, BLP/TGA format compatible with WoW
- [ ] IBLogoNew.tga — version for UI panels
- [ ] InfinityBoost brand colors applied throughout UI (primary color in colorString)

---

## EPIC-1: Macro System (IBMacros)

The main and highest-value module. Create, edit, send, and share advertising macros with dynamic variables.

### Story 1.1 — Data model and macro persistence

**As a** user **I want** my macros saved between sessions **so that** I don't have to recreate them every login.

**Acceptance Criteria:**
- [ ] Macros stored in `IBTools.db.global.macro` (array of macro entries)
- [ ] Schema per section 2.3 of the PRD
- [ ] IBMacrosDB as independent SavedVariable for sync settings
- [ ] UUID generation for each macro (`IBMacros:GenerateID()`)
- [ ] Legacy macro migration if old format detected
- [ ] `OnEnable()` loads macros from DB and runs dry-run to pre-resolve variable previews

### Story 1.2 — Variable interpolation engine

**As an** advertiser **I want** to write variables in macros with `..variable..` syntax **so that** messages include dynamic achievement/item/spell links.

**Acceptance Criteria:**
- [ ] `localvars` field accepts arbitrary Lua code (e.g. `local ach = GetAchievementLink(19333)`)
- [ ] `macrotext` uses `..name..` for simple variable interpolation
- [ ] `..function()..` interpolates inline function calls
- [ ] Engine builds `/run` concatenating localvars + SendChatMessage with interpolated text
- [ ] If localvars has syntax error, show error in UI without crashing
- [ ] If compiled macro exceeds 255 chars, mark as invalid visually

**Key Implementation:**
```lua
function IBMacros:CompileMacro(localvars, macrotext, channel)
    macrotext = macrotext:gsub("\r\n", "\n")
    macrotext = macrotext:gsub('"%s*%.%.', '..'):gsub('%.%.%s*"', '..')
    macrotext = macrotext:gsub("'%s*%.%.", '..'):gsub("%.%.%s*'", '..')
    local escaped = macrotext:gsub("\\", "\\\\"):gsub('"', '\\"')
    escaped = escaped:gsub("%.%.(%b())%.%.", '" .. %1 .. "')
    escaped = escaped:gsub("%.%.([_%a][_%w]*)%.%.", '" .. %1 .. "')
    local sendCmd = self:GetSendCommand(channel)
    local script = table.concat({
        localvars or "",
        'local __msg = "' .. escaped .. '"',
        "if type(__msg) ~= 'string' then __msg = tostring(__msg or '') end",
        sendCmd,
    }, "\n")
    return script
end
```

### Story 1.3 — Predefined InfinityBoost variables

**As an** advertiser **I want** predefined variables ready to use **so that** I don't need to remember WoW APIs each time.

**Acceptance Criteria:**
- [ ] "Insert Variable" button in macro editor with dropdown of common variables
- [ ] Categories: Player Info, Achievement Links, Item Links, Realm Info, IB Custom
- [ ] Selecting a variable inserts correct code in localvars and placeholder in macrotext

**Predefined Variables:**

| Variable | localvars | macrotext placeholder |
|----------|-----------|----------------------|
| Player Name | `local pname = UnitName("player")` | `..pname..` |
| Realm | `local realm = GetRealmName()` | `..realm..` |
| Faction | `local faction = UnitFactionGroup("player")` | `..faction..` |
| Achievement | `local ach = GetAchievementLink(ID)` | `..ach..` |
| Item | `local item = select(2, GetItemInfo(ID))` | `..item..` |
| Spell | `local spell = C_Spell.GetSpellLink(ID)` | `..spell..` |
| IB Discord | `local disc = "discord.gg/infinityboost"` | `..disc..` |

### Story 1.4 — SecureActionButton and keybind

**As an** advertiser **I want** to execute my main macro with a key **so that** I can send ads quickly without opening the panel.

**Acceptance Criteria:**
- [ ] SecureActionButtonTemplate created as `IBMacrosKeybindButton`
- [ ] Attribute `type = "macro"`, `macrotext = compiled main macro`
- [ ] When main macro changes, attribute updated automatically
- [ ] HookScript('OnClick') starts visual cooldown
- [ ] If charactercount > 255 → button disabled, tooltip explains why
- [ ] If no macro selected → button disabled

### Story 1.5 — Visual cooldown system

**As an** advertiser **I want** to see a countdown after sending a macro **so that** I know when I can send again without being rate-limited.

**Acceptance Criteria:**
- [ ] Timer uses `AceTimer:ScheduleRepeatingTimer` with 1-second tick
- [ ] Countdown visible in macro table (countdown column)
- [ ] Icon changes when cooldown active vs available
- [ ] At 0: reset state, enable keybind button
- [ ] Cooldown configurable per-macro (default 60s)
- [ ] Cooldown does NOT auto-send when it expires

### Story 1.6 — Macro rotation

**As an** advertiser **I want** to define multiple ad variants **so that** my messages aren't identical each time and avoid spam reports.

**Acceptance Criteria:**
- [ ] Toggle "Rotation Mode" in settings (off / sequential / random)
- [ ] When active, keybind button rotates among enabled macros
- [ ] Sequential: advances to next macro in order after each send
- [ ] Random: picks a random macro different from previous
- [ ] Rotation state persists between sessions
- [ ] UI shows visual indicator of which macro will be used next

### Story 1.7 — Multi-channel simultaneous sending

**As an** advertiser **I want** to send a macro to Trade and Services at the same time **so that** I maximize reach with a single keypress.

**Acceptance Criteria:**
- [ ] Each macro has `channels` (array) field in addition to `channel` (compatibility)
- [ ] Macro editor allows selecting multiple channels with checkboxes
- [ ] When executing with multiple channels, script sends to all sequentially
- [ ] Rate limiting between channels: minimum 0.5s between SendChatMessage calls
- [ ] Preview shows which channels will be targeted

### Story 1.8 — Real-time preview

**As an** advertiser **I want** to see how my macro will look while editing **so that** I can verify variables resolve correctly before sending.

**Acceptance Criteria:**
- [ ] Preview panel below editor, updates on each keystroke (300ms debounce)
- [ ] Preview executes dry-run: localvars + macrotext → print() captured
- [ ] Achievement/item links shown as `[Name]` with color
- [ ] Real-time character counter (green <200, yellow 200-255, red >255)
- [ ] Lua errors shown in red in preview panel

### Story 1.9 — UI: Main macro window

**As a** user **I want** a clean, functional panel for managing macros.

**Acceptance Criteria:**
- [ ] StdUi window 910x550 with title "InfinityBoost Macros" and logo
- [ ] Scrollable table with columns: Status (20px), Text (400px), Chars (50px), Channel (80px), Test (80px), Send (80px), Main (60px)
- [ ] Action buttons: Add Macro, Edit Macro, Delete Macro, Import Macro, Export Profile, Export Main, Sync, Settings
- [ ] Status bar: "Cooldown: 45s" / "Ready" / Daily stats
- [ ] Window position persistent per-character

### Story 1.10 — UI: Macro editor

**As a** user **I want** a comfortable editor for creating/editing macros.

**Acceptance Criteria:**
- [ ] StdUi window 450x400 with title "Add Macro" / "Edit Macro"
- [ ] Field "Local Variables" (MultiLineBox, 100px height)
- [ ] Field "Macro Text" (MultiLineBox, 100px height)
- [ ] Dropdown "Channel" (Trade / Service / Say / Print) or multi-select checkboxes
- [ ] Slider "Cooldown" (10-300 seconds, default 60)
- [ ] Button "Insert Variable" with predefined dropdown (Story 1.3)
- [ ] Real-time preview panel (Story 1.8)
- [ ] "Save" / "Cancel" buttons
- [ ] On save: compile macro, validate char count, save to DB, refresh table

### Story 1.11 — BNet macro sync

**As a** team lead **I want** to sync macros with my boosters via BattleNet **so that** everyone uses the same updated macros.

**Acceptance Criteria:**
- [ ] Auto-discovery: find BNet friends with configurable tag in note (default "ibsync")
- [ ] Protocol: `[IBSync] PASSWORD|MacroName|ENCODED_DATA`
- [ ] Encoding: LibSerialize → LibDeflate → EncodeForPrint
- [ ] "Sync Main Macro" button sends to all friends with tag
- [ ] Staggered sending with C_Timer.NewTicker (configurable interval, default 2.0s)
- [ ] Configurable sync password in UI
- [ ] Receiver: on BN_WHISPER with [IBSync] format, decode and auto-add macro
- [ ] Password validation before accepting sync
- [ ] Visual notification: "Received macro from [FriendName]"
- [ ] "Cancel Sync" button to abort in progress
- [ ] Listener on CHAT_MSG_BN_WHISPER for incoming syncs

### Story 1.12 — Import/export macros

**As a** user **I want** to import and export macros as strings **so that** I can share them outside BNet (Discord, pastebin, etc.).

**Acceptance Criteria:**
- [ ] Export individual: select macro → Export → window with copyable string
- [ ] Export profile: export all macros as a single string
- [ ] Import: window with textarea, paste string → Import → macros added
- [ ] Encoding consistent with sync (LibSerialize + LibDeflate + EncodeForPrint)
- [ ] Import validation: if string invalid, show error
- [ ] If importing a full profile, ask whether to replace or append

### Story 1.13 — Usage statistics

**As an** advertiser **I want** to see how many macros I've sent today and total **so that** I can track my productivity.

**Acceptance Criteria:**
- [ ] Status bar in main window: "Today: 47 sent | Total: 1,283"
- [ ] Stats per-character in `IBTools.db.char.stats`
- [ ] Auto-reset of `macrosSentToday` when date changes
- [ ] Last send timestamp visible
- [ ] History of sent macros with timestamp (last 100) in tooltip or expandable panel

---

## EPIC-2: Group Inviter (IBGroupInviter)

Tool for mass-inviting players to group with progress tracking.

### Story 2.1 — Inviter data model

**As a** group leader **I want** to paste a list of names and have them invited automatically.

**Acceptance Criteria:**
- [ ] Input accepts multiple formats: one name per line, comma-separated, name-realm
- [ ] Auto-append current realm if not specified
- [ ] Robust parsing: ignore empty lines, extra spaces, duplicates
- [ ] Each player tracked with state: Waiting, Invited, Joined, Declined, Offline, NotFound

### Story 2.2 — Sequential invitation engine

**As a** group leader **I want** invitations sent sequentially with delay **so that** I'm not rate-limited by Blizzard.

**Acceptance Criteria:**
- [ ] Invitation via `C_PartyInfo.InviteUnit(name)` with 0.5s delay between each
- [ ] Listen to events: GROUP_ROSTER_UPDATE, CHAT_MSG_SYSTEM
- [ ] Real-time status update for each player
- [ ] If group fills (5/5 or 40/40 raid), pause and notify
- [ ] Start / Pause / Cancel buttons

### Story 2.3 — UI: Invitation window

**As a** user **I want** a clean panel for managing invitations with real-time progress.

**Acceptance Criteria:**
- [ ] Window with MultiLineBox for pasting names
- [ ] "Parse & Invite" button to start the process
- [ ] Progress table: Name, Status (color coded), Time
- [ ] Color: Waiting=gray, Invited=yellow, Joined=green, Declined=red, Offline=orange
- [ ] Counter: "12/20 joined" in header
- [ ] "Reinvite Failed" button to retry failures

### Story 2.4 — Gold formatting in invites

**As a** group leader **I want** gold amounts formatted **so that** I can verify payments quickly.

**Acceptance Criteria:**
- [ ] `FormatRawCurrency(amount)` helper: 1234567 → 123g 45s 67c

---

## EPIC-3: Buyer Whisperer (IBBuyerWhisperer)

Tool for sending automated whispers to buyers.

### Story 3.1 — Buyer input and parsing

**As an** advertiser **I want** to paste a list of buyers with messages **so that** I can send informational whispers quickly.

**Acceptance Criteria:**
- [ ] Input accepts: one name per line, or name:custom_message
- [ ] If no custom message, use configurable default template
- [ ] Template supports variables: {buyer}, {booster}, {service}, {realm}
- [ ] Auto-append realm if missing

### Story 3.2 — Sequential whisper engine

**As an** advertiser **I want** whispers sent with appropriate delay.

**Acceptance Criteria:**
- [ ] `SendChatMessage(msg, "WHISPER", nil, targetName)` with 1.0s delay
- [ ] Status tracking: Sent, Failed, Offline
- [ ] Auto-retry once on "Player not found"
- [ ] Log of sent whispers with timestamp

### Story 3.3 — UI: Whisper window

**As a** user **I want** a panel for managing mass whispers.

**Acceptance Criteria:**
- [ ] MultiLineBox for pasting names/messages
- [ ] EditBox for default message template
- [ ] Start / Cancel buttons
- [ ] Progress table: Name, Status, Message Sent
- [ ] Info icon with tooltip explaining input format

---

## EPIC-4: Mail Sender (IBMailSender)

Tool for mass gold distribution via in-game mail.

### Story 4.1 — Mail input and parsing

**As a** booster/collector **I want** to paste a list of recipients with amounts **so that** I can distribute gold quickly after a boost.

**Acceptance Criteria:**
- [ ] Input format: name:amount (one per line)
- [ ] Amount parseable: 50000, 50k, 50,000, 50000g
- [ ] Validation: total gold required vs gold available
- [ ] If insufficient gold, show error before starting
- [ ] Auto-append realm if missing

### Story 4.2 — Sequential mail sending engine

**As a** collector **I want** gold sent sequentially **so that** distribution completes reliably.

**Acceptance Criteria:**
- [ ] REQUIREMENT: Mailbox must be open (`MailFrame:IsVisible()`)
- [ ] Sequence per recipient: SetSendMailMoney → SendMail → wait for MAIL_SEND_SUCCESS/MAIL_FAILED
- [ ] Minimum 0.5s delay between sends
- [ ] Auto-log each send in `IBTools.db.char.mailLog`
- [ ] If a send fails: mark as failed, continue to next, report at end

### Story 4.3 — UI: Mail sender window

**As a** user **I want** a panel for managing mass gold sends.

**Acceptance Criteria:**
- [ ] MultiLineBox for pasting name:amount
- [ ] Label: "Total: 500,000g | Available: 1,200,000g" in real-time
- [ ] "Send All" button (disabled if insufficient gold or mailbox closed)
- [ ] Progress table: Recipient, Amount, Status
- [ ] Warning if mailbox not open

---

## EPIC-5: Mail Log (IBMailLog)

Searchable log of all sent and received mail.

### Story 5.1 — Mail event capture

**As a** user **I want** all mail automatically logged **so that** I have an auditable history.

**Acceptance Criteria:**
- [ ] Listen to: MAIL_SHOW, MAIL_INBOX_UPDATE, MAIL_SEND_SUCCESS
- [ ] Entry: {timestamp, from, to, subject, goldAmount, itemsAttached, character, realm}
- [ ] Storage in `IBTools.db.char.mailLog` (per-character)
- [ ] Retention: last 1000 entries (configurable)

### Story 5.2 — UI: Mail log viewer

**As a** user **I want** to search and filter my mail history.

**Acceptance Criteria:**
- [ ] Scrollable table: Date, From/To, Subject, Gold, Items
- [ ] Search bar with free-text filter
- [ ] Toggle "All Characters" / "Current Character"
- [ ] "Clear Character Log" / "Clear All" with confirmation
- [ ] Sorting by any column
- [ ] Gold formatted as 500,000g

---

## EPIC-6: Trade Log (IBTradeLog)

Automatic log of all trades performed.

### Story 6.1 — Trade event capture

**As a** user **I want** every trade automatically logged **so that** I have proof of all gold transactions.

**Acceptance Criteria:**
- [ ] Listen to: TRADE_ACCEPT_UPDATE, UI_INFO_MESSAGE (trade complete)
- [ ] Entry: {timestamp, playerName, theirGold, myGold, theirItems[], myItems[], character, realm}
- [ ] Hook TradeFrame to capture data before it closes
- [ ] Storage in `IBTools.db.char.tradeLog`

### Story 6.2 — UI: Trade log viewer

**As a** user **I want** to search and filter my trade history.

**Acceptance Criteria:**
- [ ] Similar to Mail Log: table, search, filters, sorting
- [ ] Columns: Date, Traded With, Gold In, Gold Out, Items
- [ ] Summary header: "Total Gold In: X | Total Gold Out: Y | Net: Z"

---

## EPIC-7: Gold Panel (IBGoldPanel)

Simple panel showing current gold and history.

### Story 7.1 — Current gold display

**As a** user **I want** to see my current gold formatted **so that** I have a quick reference without opening the character panel.

**Acceptance Criteria:**
- [ ] Small window showing current gold formatted as XXg XXs XXc with coloring
- [ ] Character name + realm
- [ ] Optionally: gold of all alts (if data available in DB)

---

## EPIC-8: Quality of Life (Future / v1.1+)

### Story 8.1 — Macro Templates Library

**As a** new advertiser **I want** pre-made macro templates for each IB service **so that** I can start advertising without creating macros from scratch.

**Acceptance Criteria:**
- [ ] "Templates" button in macro panel
- [ ] Categories: M+ Dungeons, Raids, Labyrinths, PvP, Leveling, Achievements
- [ ] Each template includes pre-configured localvars and macrotext
- [ ] Selecting a template creates a new editable macro

### Story 8.2 — Discord Bot integration

**As an** admin **I want** the addon to receive updates from the IB Discord bot **so that** macros/prices update centrally.

**Acceptance Criteria:**
- [ ] Protocol via SavedVariables + companion app (WeakAura-style import string)
- [ ] Or addon-to-addon communication if bridge implemented
- [ ] Service prices update from an importable string generated by the bot

### Story 8.3 — Advanced statistics dashboard

**As a** manager **I want** detailed advertiser statistics **so that** I can measure productivity and volume.

**Acceptance Criteria:**
- [ ] Panel with charts (if possible with StdUi or chart addon)
- [ ] Metrics: macros/day, gold moved/day, boosts/day
- [ ] 30-day history
- [ ] Export stats as CSV (clipboard-copyable)
